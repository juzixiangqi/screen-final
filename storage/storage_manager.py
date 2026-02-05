"""
多进程架构下的存储管理器
在主进程中统一管理MinIO和RabbitMQ连接,通过IPC接收Worker进程的违规事件
"""

import logging
import os
import tempfile
import threading
import time
import asyncio
import platform
import queue
from typing import Optional, Dict, Any
from pathlib import Path
from datetime import datetime
import cv2
import numpy as np
from uuid_extensions import uuid7

# 平台特定的导入
if platform.system() == "Windows":
    import msvcrt
else:
    import fcntl

logger = logging.getLogger(__name__)


class StorageManager:
    """
    存储管理器 - 主进程专用

    职责:
    - 管理MinIO连接
    - 管理RabbitMQ连接
    - 接收来自Worker进程的违规事件
    - 处理视频上传和消息发送
    - AI智能分析(可选)
    """

    def __init__(
        self,
        minio_config: Dict[str, Any],
        rabbitmq_config: Dict[str, Any],
        enable_ai_analysis: bool = False,
        ai_analysis_frames: int = 5,
        glm_api_key: str = "",
    ):
        """
        初始化存储管理器

        Args:
            minio_config: MinIO配置字典
            rabbitmq_config: RabbitMQ配置字典
            enable_ai_analysis: 是否启用AI智能分析
            ai_analysis_frames: AI分析提取帧数
            glm_api_key: GLM-4 API密钥
        """
        # MinIO配置
        self.minio_endpoint = minio_config.get("minio_endpoint", "10.190.80.131:9000")
        self.minio_access_key = minio_config.get("minio_access_key", "myminioadmin")
        self.minio_secret_key = minio_config.get(
            "minio_secret_key", "myStrongPassword123"
        )
        self.minio_bucket_name = minio_config.get("minio_bucket_name", "violations")
        self.minio_secure = minio_config.get("minio_secure", False)

        # RabbitMQ配置
        self.rabbitmq_host = rabbitmq_config.get("rabbitmq_host", "10.190.196.147")
        self.rabbitmq_port = rabbitmq_config.get("rabbitmq_port", 5672)
        self.rabbitmq_username = rabbitmq_config.get("rabbitmq_username", "75492617")
        self.rabbitmq_password = rabbitmq_config.get("rabbitmq_password", "110919tzh")
        self.rabbitmq_exchange = rabbitmq_config.get("rabbitmq_exchange", "vision.test")
        self.rabbitmq_virtual_host = rabbitmq_config.get(
            "rabbitmq_virtual_host", "test"
        )
        self.message_max_retries = rabbitmq_config.get("message_max_retries", 3)
        self.message_retry_delay = rabbitmq_config.get("message_retry_delay", 2)

        # AI分析配置
        self.enable_ai_analysis = enable_ai_analysis
        self.ai_analysis_frames = ai_analysis_frames
        self.glm_api_key = glm_api_key

        # 存储管理器实例
        self.minio_manager: Optional["MinIOStorageManager"] = None
        self.rabbitmq_publisher: Optional["RabbitMQPublisher"] = None
        self.glm_analyzer: Optional["GLMVideoAnalyzer"] = None

        # 违规视频临时存储目录
        self.temp_video_dir = tempfile.mkdtemp(prefix="violation_videos_")

        # 线程锁
        self._lock = threading.Lock()

        # AI分析线程管理
        self._analysis_threads: list[threading.Thread] = []
        self._stop_flag = threading.Event()  # 用于优雅停止的标志

        # 上传任务队列和线程
        self._upload_queue: queue.Queue = queue.Queue()
        self._upload_thread: Optional[threading.Thread] = None
        self._upload_threads: list[threading.Thread] = []

        logger.info("存储管理器初始化完成")

    def start(self) -> bool:
        """
        启动存储管理器,连接MinIO和RabbitMQ

        Returns:
            是否成功启动
        """
        try:
            # 1. 初始化MinIO
            logger.info("连接MinIO...")
            from storage.minio_storage import MinIOStorageManager

            self.minio_manager = MinIOStorageManager(
                endpoint=self.minio_endpoint,
                access_key=self.minio_access_key,
                secret_key=self.minio_secret_key,
                bucket_name=self.minio_bucket_name,
                secure=self.minio_secure,
            )

            if not self.minio_manager.connect():
                logger.warning("MinIO连接失败,系统将降级运行(不上传视频)")

            # 2. 初始化RabbitMQ
            logger.info("连接RabbitMQ...")
            from storage.rabbitmq_publisher import RabbitMQPublisher

            self.rabbitmq_publisher = RabbitMQPublisher(
                host=self.rabbitmq_host,
                port=self.rabbitmq_port,
                username=self.rabbitmq_username,
                password=self.rabbitmq_password,
                virtual_host=self.rabbitmq_virtual_host,
                exchange=self.rabbitmq_exchange,
                max_retries=self.message_max_retries,
                retry_delay=self.message_retry_delay,
                enable_async=True,  # 使用异步发送
            )

            if not self.rabbitmq_publisher.connect():
                logger.warning("RabbitMQ连接失败,系统将降级运行(不发送消息)")

            # 3. 初始化AI分析器(可选)
            if self.enable_ai_analysis and self.glm_api_key:
                logger.info("初始化GLM-4 AI分析器...")
                from core.ai_video_analyzer import GLMVideoAnalyzer

                self.glm_analyzer = GLMVideoAnalyzer(
                    api_key=self.glm_api_key,
                    model="glm-4v-plus",
                    timeout=120.0,
                    max_retries=3,
                )
                logger.info("✅ GLM-4 AI分析器初始化完成")
            elif self.enable_ai_analysis and not self.glm_api_key:
                logger.warning("AI分析已启用但未配置GLM_API_KEY,跳过AI分析")

            logger.info("✅ 存储管理器启动完成")
            return True

        except Exception as e:
            logger.error(f"存储管理器启动失败: {e}", exc_info=True)
            return False

    def handle_violation_event(self, event_data: Dict[str, Any]) -> bool:
        """
        处理来自Worker进程的违规事件 (异步处理,不阻塞主流程)

        Args:
            event_data: 违规事件数据,包含:
                - channel_id: 通道ID
                - door_id: 门ID
                - violation_type: 违规类型
                - video_path: 本地视频文件路径 (Worker已保存)
                - frames: 视频帧列表 (可选,用于兼容旧方式)
                - fps: 帧率
                - timestamp: 事件时间戳

        Returns:
            是否成功提交处理任务
        """
        try:
            channel_id = event_data.get("channel_id")
            door_id = event_data.get("door_id", "unknown")
            violation_type = event_data.get("violation_type", "unknown")
            video_path = event_data.get("video_path")
            frames = event_data.get("frames", [])

            logger.info(f"📥 收到违规事件: {channel_id} - {door_id} - {violation_type}")

            # 快速验证数据有效性（只检查路径是否存在，不检查文件是否已写入完成）
            if video_path:
                logger.info(f"✅ 收到视频路径: {video_path}")
            elif frames:
                logger.info(f"✅ 收到帧数据: {len(frames)}帧")
            else:
                logger.error(f"❌ 违规事件无视频数据: {channel_id} - {violation_type}")
                return False

            # 将任务提交到后台线程处理,避免阻塞主流程
            upload_thread = threading.Thread(
                target=self._process_violation_event,
                args=(event_data.copy(),),
                daemon=True,
                name=f"upload_{channel_id}_{int(time.time())}",
            )

            with self._lock:
                self._upload_threads.append(upload_thread)

            upload_thread.start()
            logger.info(f"🚀 违规事件已提交后台处理: {channel_id}")

            return True

        except Exception as e:
            logger.error(f"❌ 提交违规事件处理失败: {e}", exc_info=True)
            return False

    def _process_violation_event(self, event_data: Dict[str, Any]):
        """
        在后台线程中处理违规事件 (实际的上传和发送逻辑)

        Args:
            event_data: 违规事件数据
        """
        thread_name = threading.current_thread().name
        logger.info(f"🧵 [后台线程 {thread_name}] 启动处理")

        try:
            channel_id = event_data.get("channel_id")
            door_id = event_data.get("door_id", "unknown")
            violation_type = event_data.get("violation_type", "unknown")
            video_path = event_data.get("video_path")
            frames = event_data.get("frames", [])
            fps = event_data.get("fps", 30.0)
            event_timestamp = event_data.get("timestamp", time.time())

            logger.info(
                f"🔄 [后台] 开始处理违规事件: {channel_id} - {door_id} - {violation_type}, "
                f"video_path={video_path}, fps={fps}"
            )

            # 检查MinIO连接状态
            if self.minio_manager:
                logger.info(
                    f"📡 [后台] MinIO连接状态: {self.minio_manager.is_connected()}"
                )
            else:
                logger.error(f"❌ [后台] MinIO管理器未初始化")

            temp_video_path = None

            # 方案1: 优先使用Worker已保存的视频文件
            if video_path:
                # 等待文件出现（Worker可能还在编码中）
                logger.info(f"⏳ [后台] 等待视频文件出现: {video_path}")
                max_wait_file = 60.0  # 最多等待60秒
                wait_interval = 0.5
                waited = 0.0

                while waited < max_wait_file:
                    if os.path.exists(video_path):
                        logger.info(
                            f"✅ [后台] 视频文件已出现: {video_path} (等待{waited:.1f}秒)"
                        )
                        temp_video_path = video_path
                        break
                    time.sleep(wait_interval)
                    waited += wait_interval

                if not temp_video_path:
                    logger.error(f"❌ [后台] 等待视频文件出现超时: {video_path}")

            # 方案2: 兼容旧的帧列表方式
            if not temp_video_path and frames:
                logger.info(
                    f"[后台] 处理帧数据: {channel_id} - {door_id} - {violation_type}, {len(frames)}帧"
                )

                # 确保frames是numpy数组格式
                if frames and isinstance(frames[0], list):
                    frames = [np.array(frame, dtype=np.uint8) for frame in frames]

                # 保存视频到临时文件
                temp_video_path = self._save_video_to_temp(
                    frames, fps, door_id, violation_type
                )
                if not temp_video_path:
                    logger.error(
                        f"[后台] 保存视频失败: {channel_id} - {violation_type}"
                    )
                    return

            # 检查是否成功获取到视频路径
            if not temp_video_path:
                logger.error(
                    f"[后台] 违规事件无视频数据: {channel_id} - {violation_type}"
                )
                return

            # 上传到MinIO
            video_url = None
            object_name = None
            logger.info(
                f"📡 [后台] 检查MinIO状态: minio_manager={self.minio_manager is not None}"
            )
            if self.minio_manager:
                is_connected = self.minio_manager.is_connected()
                logger.info(f"📡 [后台] MinIO连接状态: {is_connected}")
                if is_connected:
                    logger.info(f"📤 [后台] 开始上传视频到MinIO: {temp_video_path}")
                    object_name = self._upload_to_minio(temp_video_path, event_data)
                    if object_name:
                        video_url = self.minio_manager.get_presigned_url(
                            object_name, expires=86400
                        )
                        logger.info(f"✅ [后台] 视频已上传到MinIO: {object_name}")
                    else:
                        logger.error(
                            f"❌ [后台] MinIO上传失败，返回None: {temp_video_path}"
                        )
                else:
                    logger.warning(f"⚠️ [后台] MinIO未连接,跳过上传")
            else:
                logger.error(f"❌ [后台] MinIO管理器未初始化")

            # 发送RabbitMQ消息
            if self.rabbitmq_publisher and self.rabbitmq_publisher.is_connected():
                violation_id = str(uuid7())

                if object_name:
                    file_name = object_name
                else:
                    file_name = (
                        f"{channel_id}/{Path(temp_video_path).name}"
                        if temp_video_path
                        else f"{channel_id}/unknown.mp4"
                    )

                message_data = {
                    "violation_id": violation_id,
                    "violation_type": violation_type,
                    "message_type": "violation_detected",
                    "violation_date": datetime.fromtimestamp(event_timestamp).strftime(
                        "%Y-%m-%d %H:%M:%S"
                    ),
                    "file_name": file_name,
                    "bucket": self.minio_bucket_name,
                }

                self.rabbitmq_publisher.publish_violation_message(message_data)
                logger.info(
                    f"✅ [后台] RabbitMQ违规消息已发送: {message_data['violation_id']}"
                )
            else:
                logger.warning(f"⚠️ [后台] RabbitMQ未连接,跳过消息发送")

            # AI智能分析(异步)
            if (
                self.enable_ai_analysis
                and self.glm_analyzer
                and temp_video_path
                and not self._stop_flag.is_set()
            ):
                logger.info(f"🧠 [后台] 开始AI智能分析: {temp_video_path}")
                analysis_thread = threading.Thread(
                    target=self._run_ai_analysis,
                    args=(
                        channel_id,
                        door_id,
                        violation_type,
                        temp_video_path,
                        event_timestamp,
                        video_url,
                        object_name,
                    ),
                    daemon=True,
                )
                with self._lock:
                    self._analysis_threads.append(analysis_thread)
                analysis_thread.start()

            logger.info(f"✅ [后台] 违规事件处理完成: {channel_id}")

        except Exception as e:
            logger.error(f"❌ [后台] 处理违规事件失败: {e}", exc_info=True)
        finally:
            # 从活跃线程列表中移除
            with self._lock:
                current_thread = threading.current_thread()
                if current_thread in self._upload_threads:
                    self._upload_threads.remove(current_thread)

    def _run_ai_analysis(
        self,
        channel_id: str,
        door_id: str,
        violation_type: str,
        video_path: str,
        event_timestamp: float,
        video_url: Optional[str],
        object_name: Optional[str] = None,
    ):
        """
        在后台线程中运行AI分析

        Args:
            channel_id: 通道ID
            door_id: 门ID
            violation_type: 违规类型
            video_path: 视频文件路径
            event_timestamp: 事件时间戳
            video_url: MinIO视频URL
            object_name: MinIO对象名
        """
        try:
            # 检查是否已停止
            if self._stop_flag.is_set():
                logger.warning("⚠️ 存储管理器已停止,取消AI分析")
                return

            # 使用同步版本的分析
            result = self.glm_analyzer.analyze_video_sync(
                video_path=video_path,
                violation_type=violation_type,
                num_frames=self.ai_analysis_frames,
            )

            # 再次检查是否已停止
            if self._stop_flag.is_set():
                logger.warning("⚠️ 存储管理器已停止,取消发送AI分析结果")
                return

            # 发送第二次消息:AI分析结果
            if self.rabbitmq_publisher and self.rabbitmq_publisher.is_connected():
                # 使用UUID v7生成违规ID
                violation_id = str(uuid7())

                # 生成MinIO对象名
                if object_name:
                    file_name = object_name
                else:
                    file_name = (
                        f"{channel_id}/{Path(video_path).name}"
                        if video_path
                        else f"{channel_id}/unknown.mp4"
                    )

                ai_message_data = {
                    "violation_id": violation_id,
                    "violation_type": violation_type,
                    "message_type": "ai_analysis_completed",
                    "violation_date": datetime.fromtimestamp(event_timestamp).strftime(
                        "%Y-%m-%d %H:%M:%S"
                    ),
                    "file_name": file_name,
                    "bucket": self.minio_bucket_name,
                    "ai_analysis": result.get("analysis_result", ""),
                }

                self.rabbitmq_publisher.publish_violation_message(ai_message_data)
                logger.info(
                    f"✅ RabbitMQ AI分析消息已发送(第二次): {ai_message_data['violation_id']}"
                )
                logger.info(f"🧠 AI分析结果: {result.get('analysis_result', 'N/A')}")
            else:
                logger.warning(f"⚠️ RabbitMQ未连接,无法发送AI分析结果")

        except Exception as e:
            logger.error(f"❌ AI分析失败: {e}", exc_info=True)

            # 发送AI分析失败消息(如果未停止)
            if (
                not self._stop_flag.is_set()
                and self.rabbitmq_publisher
                and self.rabbitmq_publisher.is_connected()
            ):
                # 使用UUID v7生成违规ID
                violation_id = str(uuid7())

                # 生成MinIO对象名
                if object_name:
                    file_name = object_name
                else:
                    file_name = (
                        f"{channel_id}/{Path(video_path).name}"
                        if video_path
                        else f"{channel_id}/unknown.mp4"
                    )

                ai_message_data = {
                    "violation_id": violation_id,
                    "violation_type": violation_type,
                    "message_type": "ai_analysis_completed",
                    "violation_date": datetime.fromtimestamp(event_timestamp).strftime(
                        "%Y-%m-%d %H:%M:%S"
                    ),
                    "file_name": file_name,
                    "bucket": self.minio_bucket_name,
                    "ai_analysis": f"AI分析失败: {str(e)}",
                }

                self.rabbitmq_publisher.publish_violation_message(ai_message_data)
        finally:
            # 从活跃线程列表中移除自己
            with self._lock:
                current_thread = threading.current_thread()
                if current_thread in self._analysis_threads:
                    self._analysis_threads.remove(current_thread)

    def _encode_with_ffmpeg(self, frames: list, output_path: str, fps: float) -> bool:
        """
        使用ffmpeg编码视频 - 确保最大兼容性

        Args:
            frames: 视频帧列表
            output_path: 输出文件路径
            fps: 视频帧率

        Returns:
            是否成功
        """
        if not frames:
            return False

        height, width = frames[0].shape[:2]

        try:
            import subprocess

            cmd = [
                "ffmpeg",
                "-y",
                "-f",
                "rawvideo",
                "-vcodec",
                "rawvideo",
                "-s",
                f"{width}x{height}",
                "-pix_fmt",
                "bgr24",
                "-r",
                str(fps),
                "-i",
                "-",
                "-c:v",
                "libx264",
                "-profile:v",
                "baseline",
                "-level",
                "3.0",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                "-crf",
                "23",
                "-preset",
                "medium",
                output_path,
            ]

            # Windows 上需要重定向 stdout/stderr 到 DEVNULL 避免管道缓冲区满导致死锁
            import platform

            if platform.system() == "Windows":
                process = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                process = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )

            for frame in frames:
                process.stdin.write(frame.tobytes())

            process.stdin.close()
            process.wait(timeout=120)

            if process.returncode != 0:
                logger.error(f"ffmpeg编码失败，返回码: {process.returncode}")
                return False

            return True

        except subprocess.TimeoutExpired:
            process.kill()
            logger.error("ffmpeg编码超时")
            return False
        except Exception as e:
            logger.error(f"ffmpeg编码异常: {e}")
            return False

    def _save_video_to_temp(
        self, frames: list, fps: float, door_id: str, violation_type: str
    ) -> Optional[str]:
        """
        保存视频到临时文件

        Args:
            frames: 视频帧列表
            fps: 帧率
            door_id: 门ID
            violation_type: 违规类型

        Returns:
            临时文件路径,失败返回None
        """
        try:
            # ✅ 使用统一的违规类型管理器获取文件名前缀
            from rules.violation_types import get_violation_type_manager

            violation_type_manager = get_violation_type_manager()
            violation_prefix = violation_type_manager.get_code_prefix(violation_type)

            timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
            filename = f"{violation_prefix}_{door_id}_{timestamp_str}.mp4"
            filepath = os.path.join(self.temp_video_dir, filename)

            # 使用ffmpeg编码视频（确保最大兼容性）
            if self._encode_with_ffmpeg(frames, filepath, fps):
                logger.info(f"视频已保存到临时文件(ffmpeg): {filepath}")
            else:
                logger.error(f"ffmpeg编码失败，降级到imageio")
                # 降级到imageio
                import imageio.v3 as iio

                rgb_frames = [
                    cv2.cvtColor(frame, cv2.COLOR_BGR2RGB) for frame in frames
                ]
                iio.imwrite(
                    filepath,
                    rgb_frames,
                    fps=fps,
                    codec="libx264",
                    plugin="pyav",
                    out_pixel_format="yuv420p",
                )
                logger.info(f"视频已保存到临时文件(imageio): {filepath}")

            return filepath

        except Exception as e:
            logger.error(f"保存视频到临时文件失败: {e}", exc_info=True)
            return None

    def _is_file_accessible(self, video_path: str) -> bool:
        """
        检查文件是否可以访问（确保文件没有被其他进程独占锁定）

        Args:
            video_path: 视频文件路径

        Returns:
            是否可以访问
        """
        try:
            # 尝试以只读模式打开文件
            # 如果文件被其他进程以独占模式打开，这会失败
            with open(video_path, "rb") as f:
                # 尝试读取文件头部，验证文件可读
                header = f.read(8)
                if len(header) < 8:
                    return False
                return True
        except PermissionError:
            logger.debug(
                f"🔒 [文件访问检查] 文件被占用（PermissionError）: {video_path}"
            )
            return False
        except Exception as e:
            logger.debug(f"🔒 [文件访问检查] 无法访问文件: {e}")
            return False

    def _verify_mp4_integrity(self, video_path: str) -> bool:
        """
        验证MP4文件完整性（检查moov box是否存在且有效）

        Args:
            video_path: 视频文件路径

        Returns:
            文件是否完整
        """
        try:
            with open(video_path, "rb") as f:
                # 检查文件大小
                f.seek(0, 2)
                file_size = f.tell()
                if file_size < 100:
                    logger.debug(f"🔍 [MP4验证] 文件太小: {file_size} bytes")
                    return False

                # 读取文件头
                f.seek(0)
                header = f.read(8)
                if len(header) < 8:
                    logger.debug(f"🔍 [MP4验证] 无法读取文件头")
                    return False

                # 检查文件签名
                # MP4文件通常以ftyp开头，但也可能以moov开头（罕见）
                box_type = header[4:8]
                if box_type not in [b"ftyp", b"moov", b"mdat"]:
                    logger.debug(f"🔍 [MP4验证] 文件头无效: {box_type}")
                    return False

                # 搜索moov box（包含视频索引信息）
                # 方法1: 检查文件开头（faststart模式）
                f.seek(0)
                start_data = f.read(min(1024 * 1024, file_size))  # 读取前1MB
                if b"moov" in start_data:
                    logger.debug(f"🔍 [MP4验证] 在文件开头找到moov box")
                    return True

                # 方法2: 检查文件末尾
                search_size = min(1024 * 1024, file_size)
                f.seek(max(0, file_size - search_size))
                tail_data = f.read()
                if b"moov" in tail_data:
                    logger.debug(f"🔍 [MP4验证] 在文件末尾找到moov box")
                    return True

                # 方法3: 检查mdat box之后是否有moov（标准MP4格式）
                # 读取整个文件搜索moov（对于小文件）
                if file_size <= 10 * 1024 * 1024:  # 小于10MB的文件
                    f.seek(0)
                    full_data = f.read()
                    if b"moov" in full_data:
                        logger.debug(f"🔍 [MP4验证] 在文件中找到moov box")
                        return True

                logger.debug(f"🔍 [MP4验证] 未找到moov box，文件可能不完整")
                return False

        except Exception as e:
            logger.debug(f"🔍 [MP4验证] 验证失败: {e}")
            return False

    def _wait_for_file_ready(
        self, video_path: str, max_wait: float = 60.0, stable_checks: int = 5
    ) -> bool:
        """
        等待视频文件完全写入并稳定

        通过检查文件大小是否连续稳定、文件是否可独占访问、MP4完整性来判断文件是否写入完成

        Args:
            video_path: 视频文件路径
            max_wait: 最大等待时间（秒），默认60秒
            stable_checks: 需要连续稳定的检查次数，默认5次

        Returns:
            文件是否已就绪
        """
        if not os.path.exists(video_path):
            logger.error(f"❌ [文件等待] 视频文件不存在: {video_path}")
            return False

        start_time = time.time()
        last_size = -1
        stable_count = 0
        check_interval = 0.5  # 每次检查间隔0.5秒

        logger.info(f"⏳ [文件等待] 等待视频文件写入完成: {video_path}")
        logger.info(
            f"📋 [文件等待] 检查策略: 大小稳定{stable_checks}次 + 文件可访问 + MP4完整性"
        )

        while time.time() - start_time < max_wait:
            try:
                current_size = os.path.getsize(video_path)

                if current_size == 0:
                    logger.warning(f"⚠️ [文件等待] 文件大小为0，继续等待...")
                    time.sleep(check_interval)
                    continue

                if current_size == last_size:
                    stable_count += 1
                    if stable_count >= stable_checks:
                        # 文件大小连续稳定，进行额外检查
                        logger.info(
                            f"📊 [文件等待] 文件大小已稳定: {current_size / 1024 / 1024:.2f}MB"
                        )

                        # 检查1: 文件是否可以独占访问
                        if not self._is_file_accessible(video_path):
                            logger.debug(f"🔒 [文件等待] 文件被占用，继续等待...")
                            time.sleep(check_interval)
                            continue

                        # 检查2: MP4文件完整性（moov box）
                        if not self._verify_mp4_integrity(video_path):
                            logger.debug(f"🔍 [文件等待] MP4文件不完整，继续等待...")
                            time.sleep(check_interval)
                            continue

                        # 所有检查通过
                        logger.info(
                            f"✅ [文件等待] 文件已就绪: {video_path} ({current_size / 1024 / 1024:.2f}MB, 等待{time.time() - start_time:.1f}秒)"
                        )
                        return True
                else:
                    # 文件大小变化，重置稳定计数
                    stable_count = 0
                    last_size = current_size
                    if current_size != last_size:
                        logger.debug(
                            f"📝 [文件等待] 文件大小变化: {current_size / 1024 / 1024:.2f}MB"
                        )

                time.sleep(check_interval)

            except Exception as e:
                logger.warning(f"⚠️ [文件等待] 检查文件时出错: {e}")
                time.sleep(check_interval)

        # 超时前的最后一次检查
        logger.warning(
            f"⚠️ [文件等待] 等待超时({max_wait}秒)，进行最终检查: {video_path}"
        )

        # 超时后必须确保MP4完整才允许上传
        try:
            final_size = os.path.getsize(video_path)
            if final_size == 0:
                logger.error(f"❌ [文件等待] 文件大小为0: {video_path}")
                return False

            # 检查MP4完整性（必须）
            is_mp4_valid = self._verify_mp4_integrity(video_path)
            if is_mp4_valid:
                logger.info(
                    f"✅ [文件等待] 最终检查通过(MP4完整): {video_path} ({final_size / 1024 / 1024:.2f}MB)"
                )
                return True
            else:
                logger.error(
                    f"❌ [文件等待] MP4文件不完整，无法上传: {video_path} ({final_size / 1024 / 1024:.2f}MB)"
                )
                return False
        except Exception as e:
            logger.error(f"❌ [文件等待] 最终检查失败: {video_path}, 错误: {e}")
            return False

    def _upload_to_minio(
        self, video_path: str, metadata: Dict[str, Any]
    ) -> Optional[str]:
        """
        上传视频到MinIO

        Args:
            video_path: 视频文件路径
            metadata: 元数据

        Returns:
            MinIO对象名,失败返回None
        """
        try:
            logger.info(f"🚀 [MinIO上传] 开始上传流程: {video_path}")

            # Worker进程已经等待视频编码完成，但低性能机器上可能还在写入
            # 这里需要等待文件完全就绪
            if not os.path.exists(video_path):
                logger.error(f"❌ [MinIO上传] 视频文件不存在: {video_path}")
                return None

            logger.info(f"📁 [MinIO上传] 文件存在，开始等待文件就绪")

            # 等待文件完全写入并稳定（关键修复：低性能机器上ffmpeg可能还在flush数据）
            wait_result = self._wait_for_file_ready(
                video_path, max_wait=30.0, stable_checks=3
            )
            if not wait_result:
                logger.error(f"❌ [MinIO上传] 等待视频文件就绪超时或失败: {video_path}")
                return None

            logger.info(f"✅ [MinIO上传] 文件已就绪，开始验证MP4完整性")

            # 验证MP4完整性（moov box）
            if not self._verify_mp4_integrity(video_path):
                logger.error(
                    f"❌ [MinIO上传] 视频文件不完整（缺少moov box）: {video_path}"
                )
                return None

            logger.info(f"✅ [MinIO上传] MP4验证通过，准备上传")

            # 生成对象名
            object_name = (
                f"{metadata.get('channel_id', 'unknown')}/{Path(video_path).name}"
            )

            # 🔍 诊断日志: 检查文件信息
            file_size = os.path.getsize(video_path)
            file_size_mb = file_size / (1024 * 1024)
            logger.info(f"📁 [MinIO上传] 准备上传: {video_path}")
            logger.info(
                f"📊 [MinIO上传] 文件大小: {file_size_mb:.2f}MB ({file_size} bytes)"
            )
            logger.info(f"🎯 [MinIO上传] 对象名: {object_name}")

            # 使用fput_object直接上传文件(更高效)
            # ⚠️ 关键修复: 必须设置content_type='video/mp4'，否则浏览器无法正确识别
            upload_start = time.time()
            self.minio_manager._client.fput_object(
                bucket_name=self.minio_bucket_name,
                object_name=object_name,
                file_path=video_path,
                content_type="video/mp4",  # ✅ 设置正确的Content-Type
            )
            upload_time = time.time() - upload_start

            logger.info(f"✅ [MinIO上传] 上传成功: {object_name}")
            logger.info(f"⏱️ [MinIO上传] 上传耗时: {upload_time:.2f}秒")
            logger.info(f"📦 [MinIO上传] Content-Type: video/mp4")

            return object_name

        except Exception as e:
            logger.error(f"❌ [MinIO上传] 上传失败: {e}", exc_info=True)
            return None

    def stop(self, timeout: float = 5.0):
        """
        停止存储管理器

        Args:
            timeout: 等待AI分析线程的最大总时间（秒），默认5秒
        """
        logger.info("停止存储管理器...")

        # 设置停止标志,阻止新的AI分析任务
        self._stop_flag.set()

        # AI分析线程和上传线程都是daemon线程，不需要等待，主程序退出时会自动终止
        # 只需要记录当前活跃的线程数量用于日志
        with self._lock:
            active_analysis_count = sum(
                1 for t in self._analysis_threads if t.is_alive()
            )
            active_upload_count = sum(1 for t in self._upload_threads if t.is_alive())
            total_active = active_analysis_count + active_upload_count

            if total_active > 0:
                logger.info(
                    f"📊 当前有 {active_analysis_count} 个AI分析线程和 {active_upload_count} 个上传线程运行中（daemon线程，将在程序退出时自动终止）"
                )
            # 清空线程列表
            self._analysis_threads.clear()
            self._upload_threads.clear()

        # 关闭RabbitMQ连接
        if self.rabbitmq_publisher:
            try:
                self.rabbitmq_publisher.close()
            except Exception as e:
                logger.warning(f"关闭RabbitMQ连接失败: {e}")

        # 清理临时文件（不阻塞）
        try:
            import shutil

            if os.path.exists(self.temp_video_dir):
                shutil.rmtree(self.temp_video_dir, ignore_errors=True)
                logger.info(f"已清理临时文件目录: {self.temp_video_dir}")
        except Exception as e:
            logger.warning(f"清理临时文件目录失败: {e}")

        logger.info("存储管理器已停止")

    def health_check(self) -> Dict[str, bool]:
        """
        健康检查

        Returns:
            健康状态字典
        """
        status = {"minio": False, "rabbitmq": False}

        if self.minio_manager:
            status["minio"] = self.minio_manager.health_check()

        if self.rabbitmq_publisher:
            status["rabbitmq"] = self.rabbitmq_publisher.health_check()

        return status
