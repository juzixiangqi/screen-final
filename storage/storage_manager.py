"""
多进程架构下的存储管理器
在主进程中统一管理MinIO和RabbitMQ连接,通过IPC接收Worker进程的违规事件
"""

import logging
import os
import tempfile
import threading
import time
from typing import Optional, Dict, Any
from pathlib import Path
from datetime import datetime
import cv2
import numpy as np

logger = logging.getLogger(__name__)


class StorageManager:
    """
    存储管理器 - 主进程专用

    职责:
    - 管理MinIO连接
    - 管理RabbitMQ连接
    - 接收来自Worker进程的违规事件
    - 处理视频上传和消息发送
    """

    def __init__(self, minio_config: Dict[str, Any], rabbitmq_config: Dict[str, Any]):
        """
        初始化存储管理器

        Args:
            minio_config: MinIO配置字典
            rabbitmq_config: RabbitMQ配置字典
        """
        # MinIO配置
        self.minio_endpoint = minio_config.get('minio_endpoint', 'localhost:9000')
        self.minio_access_key = minio_config.get('minio_access_key', 'admin')
        self.minio_secret_key = minio_config.get('minio_secret_key', 'adminpassword')
        self.minio_bucket_name = minio_config.get('minio_bucket_name', 'violations')
        self.minio_secure = minio_config.get('minio_secure', False)

        # RabbitMQ配置
        self.rabbitmq_host = rabbitmq_config.get('rabbitmq_host', 'localhost')
        self.rabbitmq_port = rabbitmq_config.get('rabbitmq_port', 5672)
        self.rabbitmq_username = rabbitmq_config.get('rabbitmq_username', 'admin')
        self.rabbitmq_password = rabbitmq_config.get('rabbitmq_password', 'adminpassword')
        self.rabbitmq_queue = rabbitmq_config.get('rabbitmq_queue', 'violations')
        self.rabbitmq_exchange = rabbitmq_config.get('rabbitmq_exchange', '')
        self.rabbitmq_virtual_host = rabbitmq_config.get('rabbitmq_virtual_host', '/')
        self.message_max_retries = rabbitmq_config.get('message_max_retries', 3)
        self.message_retry_delay = rabbitmq_config.get('message_retry_delay', 2)

        # 存储管理器实例
        self.minio_manager: Optional['MinIOStorageManager'] = None
        self.rabbitmq_publisher: Optional['RabbitMQPublisher'] = None

        # 违规视频临时存储目录
        self.temp_video_dir = tempfile.mkdtemp(prefix='violation_videos_')

        # 线程锁
        self._lock = threading.Lock()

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
                secure=self.minio_secure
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
                queue=self.rabbitmq_queue,
                virtual_host=self.rabbitmq_virtual_host,
                exchange=self.rabbitmq_exchange,
                max_retries=self.message_max_retries,
                retry_delay=self.message_retry_delay,
                enable_async=True  # 使用异步发送
            )

            if not self.rabbitmq_publisher.connect():
                logger.warning("RabbitMQ连接失败,系统将降级运行(不发送消息)")

            logger.info("✅ 存储管理器启动完成")
            return True

        except Exception as e:
            logger.error(f"存储管理器启动失败: {e}", exc_info=True)
            return False

    def handle_violation_event(self, event_data: Dict[str, Any]) -> bool:
        """
        处理来自Worker进程的违规事件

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
            是否处理成功
        """
        try:
            with self._lock:
                channel_id = event_data.get('channel_id')
                door_id = event_data.get('door_id', 'unknown')
                violation_type = event_data.get('violation_type', 'unknown')
                video_path = event_data.get('video_path')  # 优先使用文件路径
                frames = event_data.get('frames', [])
                fps = event_data.get('fps', 30.0)
                event_timestamp = event_data.get('timestamp', time.time())

                logger.info(f"处理违规事件: {channel_id} - {door_id} - {violation_type}")

                temp_video_path = None

                # 方案1: 优先使用Worker已保存的视频文件 (更高效)
                if video_path and os.path.exists(video_path):
                    logger.info(f"✅ 使用Worker已保存的视频文件: {video_path}")
                    temp_video_path = video_path

                # 方案2: 兼容旧的帧列表方式 (需要重新编码)
                elif frames:
                    if not frames:
                        logger.warning(f"违规事件无视频数据: {channel_id} - {violation_type}")
                        return False

                    logger.info(f"处理违规事件: {channel_id} - {door_id} - {violation_type}, {len(frames)}帧")

                    # 确保frames是numpy数组格式(从IPC列表转换)
                    if frames and isinstance(frames[0], list):
                        # 从IPC接收的是列表格式,需要转换回numpy数组
                        frames = [np.array(frame, dtype=np.uint8) for frame in frames]
                        logger.debug(f"已将 {len(frames)} 帧从列表转换为numpy数组")

                    # 保存视频到临时文件
                    temp_video_path = self._save_video_to_temp(frames, fps, door_id, violation_type)
                    if not temp_video_path:
                        logger.error(f"保存视频失败: {channel_id} - {violation_type}")
                        return False
                else:
                    logger.error(f"违规事件无视频数据: {channel_id} - {violation_type}")
                    return False

                # 上传到MinIO
                video_url = None
                if self.minio_manager and self.minio_manager.is_connected():
                    object_name = self._upload_to_minio(temp_video_path, event_data)
                    if object_name:
                        # 生成预签名URL (24小时有效期)
                        video_url = self.minio_manager.get_presigned_url(object_name, expires=86400)
                        logger.info(f"✅ 视频已上传到MinIO: {object_name}")
                    else:
                        logger.warning(f"⚠️ MinIO上传失败: {temp_video_path}")
                else:
                    logger.warning(f"⚠️ MinIO未连接,跳过上传")

                # 发送RabbitMQ消息
                if self.rabbitmq_publisher and self.rabbitmq_publisher.is_connected():
                    message_data = {
                        'violation_id': f"{channel_id}_{door_id}_{int(event_timestamp)}",
                        'channel_id': channel_id,
                        'door_id': door_id,
                        'violation_type': violation_type,
                        'timestamp': datetime.fromtimestamp(event_timestamp).isoformat(),
                        'video_url': video_url,
                        'video_path': temp_video_path if video_url is None else None,
                        'frame_count': len(frames) if frames else 0,
                        'fps': fps
                    }

                    self.rabbitmq_publisher.publish_violation_message(message_data)
                    logger.info(f"✅ RabbitMQ消息已发送: {message_data['violation_id']}")
                else:
                    logger.warning(f"⚠️ RabbitMQ未连接,跳过消息发送")

                # 注意: 不删除Worker保存的原始视频文件
                # 只删除我们临时创建的文件(如果有)
                # if temp_video_path and temp_video_path != video_path and os.path.exists(temp_video_path):
                #     try:
                #         os.unlink(temp_video_path)
                #     except Exception as e:
                #         logger.warning(f"清理临时文件失败: {e}")

                return True

        except Exception as e:
            logger.error(f"❌ 处理违规事件失败: {e}", exc_info=True)
            return False

    def _save_video_to_temp(self, frames: list, fps: float, door_id: str,
                           violation_type: str) -> Optional[str]:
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
            import time

            # 生成文件名
            violation_prefix_map = {
                'multi_person': 'MP',
                'warning_light': 'WL',
                'squat': 'SQ',
                'person_in_area': 'PA',
                'reverse_entry': 'RE',
                'mixed': 'MX'
            }
            violation_prefix = violation_prefix_map.get(violation_type, 'VI')
            timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
            filename = f"{violation_prefix}_{door_id}_{timestamp_str}.mp4"
            filepath = os.path.join(self.temp_video_dir, filename)

            # 使用imageio保存视频
            import imageio.v3 as iio

            # BGR转RGB
            rgb_frames = [cv2.cvtColor(frame, cv2.COLOR_BGR2RGB) for frame in frames]

            iio.imwrite(
                filepath,
                rgb_frames,
                fps=fps,
                codec='libx264',
                plugin='pyav'
            )

            logger.info(f"视频已保存到临时文件: {filepath}")
            return filepath

        except Exception as e:
            logger.error(f"保存视频到临时文件失败: {e}", exc_info=True)
            return None

    def _upload_to_minio(self, video_path: str, metadata: Dict[str, Any]) -> Optional[str]:
        """
        上传视频到MinIO

        Args:
            video_path: 视频文件路径
            metadata: 元数据

        Returns:
            MinIO对象名,失败返回None
        """
        try:
            # 生成对象名
            object_name = f"{metadata.get('channel_id', 'unknown')}/{Path(video_path).name}"

            # 使用fput_object直接上传文件(更高效)
            self.minio_manager._client.fput_object(
                bucket_name=self.minio_bucket_name,
                object_name=object_name,
                file_path=video_path
            )

            logger.info(f"视频已上传到MinIO: {object_name}")
            return object_name

        except Exception as e:
            logger.error(f"上传MinIO失败: {e}", exc_info=True)
            return None

    def stop(self):
        """停止存储管理器"""
        logger.info("停止存储管理器...")

        # 关闭RabbitMQ连接
        if self.rabbitmq_publisher:
            self.rabbitmq_publisher.close()

        # 清理临时文件
        try:
            import shutil
            if os.path.exists(self.temp_video_dir):
                shutil.rmtree(self.temp_video_dir)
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
        status = {
            'minio': False,
            'rabbitmq': False
        }

        if self.minio_manager:
            status['minio'] = self.minio_manager.health_check()

        if self.rabbitmq_publisher:
            status['rabbitmq'] = self.rabbitmq_publisher.health_check()

        return status
