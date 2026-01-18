"""
多通道监控引擎
支持同时处理8路视频流的违规检测和录制
"""

import logging
import time
import threading
import cv2
from typing import Dict, List, Optional
from concurrent.futures import ThreadPoolExecutor
import numpy as np

from config.multi_channel_config import MultiChannelSystemConfig, ChannelConfig
from core.video_input import VideoInput
from core.detector import YOLODetector
from core.tracker import ObjectTracker
from core.violation_detector import ViolationDetector
from core.video_buffer import BufferManager
from core.violation_recording_manager import ViolationRecordingManager
from core.video_writer_pool import VideoWriterPool
from storage.minio_storage import MinIOStorageManager
from storage.rabbitmq_publisher import RabbitMQPublisher


logger = logging.getLogger(__name__)

# 常量定义
DEFAULT_FPS = 10.0  # 默认视频帧率
URL_EXPIRES_SECONDS = 86400  # 预签名URL有效期(24小时)
SECONDS_PER_DAY = 86400  # 一天的秒数


class SingleChannelMonitor:
    """单通道监控器 - 处理一路视频流（优化版）"""

    def __init__(self, channel_config: ChannelConfig, common_config,
                 minio_storage: MinIOStorageManager,
                 rabbitmq_publisher: RabbitMQPublisher,
                 writer_pool: VideoWriterPool,
                 shared_detector: Optional[YOLODetector] = None):
        """
        初始化单通道监控器

        Args:
            channel_config: 通道配置
            common_config: 公共配置
            minio_storage: MinIO存储管理器
            rabbitmq_publisher: RabbitMQ发布器
            writer_pool: 视频写入线程池
            shared_detector: 共享YOLO检测器(可选，节省GPU内存)
        """
        self.channel_config = channel_config
        self.common_config = common_config
        self.minio_storage = minio_storage
        self.rabbitmq_publisher = rabbitmq_publisher
        self.writer_pool = writer_pool
        self.shared_detector = shared_detector  # 共享检测器

        self.channel_id = channel_config.channel_id

        # 初始化组件
        self.video_input: Optional[VideoInput] = None
        self.detector: Optional[YOLODetector] = None
        self.tracker: Optional[ObjectTracker] = None
        self.violation_detector: Optional[ViolationDetector] = None
        self.buffer_manager: Optional[BufferManager] = None
        self.recording_manager: Optional[ViolationRecordingManager] = None

        # GLM-4 AI分析器(可选)
        self.glm_analyzer = None
        if common_config.enable_ai_analysis and common_config.glm_api_key:
            try:
                from core.ai_video_analyzer import GLMVideoAnalyzer, MinIOVideoAnalyzer
                self.glm_analyzer = MinIOVideoAnalyzer(
                    minio_endpoint=common_config.minio_endpoint,
                    minio_access_key=common_config.minio_access_key,
                    minio_secret_key=common_config.minio_secret_key,
                    minio_bucket_name=common_config.minio_bucket_name,
                    glm_analyzer=GLMVideoAnalyzer(
                        api_key=common_config.glm_api_key,
                        api_url=common_config.glm_api_url,
                        model=common_config.glm_model,
                        timeout=common_config.glm_timeout,
                        max_retries=common_config.glm_max_retries
                    )
                )
                # 连接到MinIO
                self.glm_analyzer.connect()
                logger.info(f"GLM-4 AI分析器已初始化: {common_config.glm_model}")
            except Exception as e:
                logger.warning(f"GLM-4 AI分析器初始化失败: {e}")
                self.glm_analyzer = None

        # AI分析线程池(用于异步调用GLM-4 API)
        self.ai_executor = None
        if self.glm_analyzer:
            self.ai_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix=f"AI分析-{self.channel_id}")

        # 运行状态
        self.is_running = False
        self.frame_count = 0

        # 当前帧(用于Web流)
        self._current_frame: Optional[np.ndarray] = None
        self._frame_lock = threading.Lock()

        # 统计信息（使用锁保护）
        self._violation_count_lock = threading.Lock()
        self.violation_count = 0

    def initialize(self) -> bool:
        """初始化单通道所有组件"""
        try:
            logger.info(f"{'='*60}")
            logger.info(f"开始初始化通道: {self.channel_id}")
            logger.info(f"通道名称: {self.channel_config.channel_name}")
            logger.info(f"视频源类型: {self.channel_config.video_source.type}")
            logger.info(f"视频源路径: {self.channel_config.video_source.path}")
            logger.info(f"{'='*60}")

            # 1. 初始化视频输入
            logger.info(f"[1/6] 正在初始化视频输入...")
            self.video_input = VideoInput(
                source_type=self.channel_config.video_source.type,
                source_path=self.channel_config.video_source.path
            )

            if not self.video_input.start():  # 修改: open() -> start()
                logger.error(f"❌ 通道 {self.channel_id} 视频源打开失败")
                return False

            fps = self.video_input.get_fps()
            frame_size = self.video_input.get_resolution()  # 修改: get_frame_size() -> get_resolution()
            logger.info(f"✅ 视频输入初始化成功")
            logger.info(f"   - 分辨率: {frame_size[0]}x{frame_size[1]}")
            logger.info(f"   - FPS: {fps:.2f}")

            # 2. 初始化YOLO检测器 - 优先使用共享检测器
            logger.info(f"[2/6] 正在初始化YOLO检测器...")
                        
            if self.shared_detector is not None:
                # 使用共享检测器 - 节省GPU内存
                self.detector = self.shared_detector
                logger.info(f"✓ 使用共享YOLO检测器 (节省GPU内存)")
            else:
                # 创建独立检测器
                device = 'cpu' if self.common_config.force_cpu else None
                logger.info(f"通道 {self.channel_id} YOLO检测器使用设备: {device if device else '自动选择'}")
            
                self.detector = YOLODetector(
                    model_path=self.common_config.model_path,
                    confidence_threshold=self.common_config.detection_confidence,
                    imgsz=self.common_config.yolo_imgsz,
                    device=device,
                    enable_performance_logging=self.common_config.enable_performance_logging
                )
            
                # 加载YOLO模型
                if not self.detector.load_model():
                    logger.error(f"❌ 通道 {self.channel_id} YOLO模型加载失败")
                    return False
            
                logger.info(f"✓ YOLO检测器初始化成功")
                logger.info(f"   - 模型路径: {self.common_config.model_path}")
                logger.info(f"   - 置信度阈值: {self.common_config.detection_confidence}")
                logger.info(f"   - 图像尺寸: {self.common_config.yolo_imgsz}")
                logger.info(f"   - 运行设备: {device if device else '自动选择'}")

            # 3. 初始化跟踪器
            logger.info(f"[3/6] 正在初始化跟踪器...")
            self.tracker = ObjectTracker(
                max_age=self.common_config.tracking_max_age,
                min_hits=self.common_config.tracking_min_hits
            )
            logger.info(f"✅ 跟踪器初始化成功")

            # 为每个门区域添加跟踪器
            door_count = len(self.channel_config.doors)
            if door_count > 0:
                logger.info(f"   - 为 {door_count} 个门区域添加跟踪器")
                for door in self.channel_config.doors:
                    door_area_dict = {
                        'x1': door.door_area.x1,
                        'y1': door.door_area.y1,
                        'x2': door.door_area.x2,
                        'y2': door.door_area.y2
                    }
                    self.tracker.add_door_tracker(door.door_id, door_area_dict)
                    logger.info(f"     门 {door.door_id}: 区域({door_area_dict['x1']}, {door_area_dict['y1']}) -> ({door_area_dict['x2']}, {door_area_dict['y2']})")
            else:
                logger.info(f"   - 当前通道未配置门区域")

            # 4. 初始化违规检测器
            logger.info(f"[4/6] 正在初始化违规检测器...")
            # 优先使用通道自己的违规规则，如果为空则使用common的规则
            if hasattr(self.channel_config, 'violation_rules') and self.channel_config.violation_rules:
                violation_rules = [rule.model_dump() for rule in self.channel_config.violation_rules]
                logger.info(f"   - 使用通道专属违规规则")
            else:
                violation_rules = [rule.model_dump() for rule in self.common_config.violation_rules]
                logger.info(f"   - 使用公共违规规则")

            self.violation_detector = ViolationDetector({'violation_rules': violation_rules})
            enabled_rules = [r['rule_name'] for r in violation_rules if r.get('enabled', True)]
            logger.info(f"✅ 违规检测器初始化成功")
            logger.info(f"   - 启用的规则: {', '.join(enabled_rules) if enabled_rules else '无'}")

            # 5. 初始化缓冲管理器
            logger.info(f"[5/6] 正在初始化缓冲管理器...")
            # 多通道系统使用MinIO存储，但仍需提供临时路径用于VideoSaver初始化
            # 实际视频通过save_callback上传到MinIO，不保存到本地
            import tempfile
            temp_output_path = tempfile.gettempdir()

            # 获取原始视频fps用于计算缓冲区容量
            # 这确保缓冲区能够存储足够的帧,覆盖完整的buffer_duration时长
            original_fps = self.video_input.get_fps()
            if original_fps and original_fps > 0:
                buffer_fps = original_fps
                logger.info(f"   - 使用原始视频fps计算缓冲区容量: {buffer_fps:.2f} fps")
            else:
                # 回退到较高的fps值,确保不会溢出
                buffer_fps = 60.0
                logger.warning(f"   - 无法获取原始视频fps,使用默认值: {buffer_fps} fps")

            logger.info(f"   - 缓冲时长: {self.common_config.buffer_duration} 秒")
            logger.info(f"   - 预计最大缓冲帧数: {int(self.common_config.buffer_duration * buffer_fps)} 帧")

            self.buffer_manager = BufferManager(
                buffer_duration=self.common_config.buffer_duration,
                fps=buffer_fps,  # 设置容量上限,实际不进行降采样
                output_path=temp_output_path,  # 临时路径，实际使用MinIO
                video_codec=self.common_config.video_codec,
                video_quality=self.common_config.video_quality,
                max_buffer_size_mb=self.common_config.max_buffer_size_mb,
                enable_ai_analysis=self.common_config.enable_ai_analysis
            )
            logger.info(f"✅ 缓冲管理器初始化成功")
            logger.info(f"   - 缓冲时长: {self.common_config.buffer_duration}秒")
            logger.info(f"   - 最大缓冲: {self.common_config.max_buffer_size_mb}MB")
            logger.info(f"   - 视频编码: {self.common_config.video_codec}")
            logger.info(f"   - 视频质量: {self.common_config.video_quality}")
            logger.info(f"   - AI分析: {'启用' if self.common_config.enable_ai_analysis else '禁用'}")

            # 6. 初始化录制管理器
            logger.info(f"[6/6] 正在初始化录制管理器...")
            self.recording_manager = ViolationRecordingManager()
            logger.info(f"✅ 录制管理器初始化成功")

            logger.info(f"{'='*60}")
            logger.info(f"✅ 通道 {self.channel_id} 初始化完成")
            logger.info(f"{'='*60}")
            return True

        except Exception as e:
            logger.error(f"{'='*60}")
            logger.error(f"❌ 通道 {self.channel_id} 初始化失败")
            logger.error(f"错误信息: {e}")
            logger.error(f"{'='*60}")
            import traceback
            traceback.print_exc()
            return False

    def _save_violation_video(self, frames: list, start_ts: float, end_ts: float,
                              violation_info: dict, actual_fps: float = None) -> bool:
        """
        异步保存违规视频到MinIO并发送消息(使用线程池,不阻塞主线程)

        Args:
            frames: 视频帧列表
            start_ts: 开始时间戳
            end_ts: 结束时间戳
            violation_info: 违规信息
            actual_fps: 实际帧率(根据时间戳计算),如果为None则使用默认值

        Returns:
            是否成功(仅表示任务提交成功)
        """
        try:
            # 使用实际计算的fps,如果未提供则使用默认值
            fps = actual_fps if actual_fps is not None else DEFAULT_FPS
            logger.info(f"[异步保存] 提交任务到线程池,使用fps: {fps:.2f}")

            # 提交到线程池异步执行,不等待结果
            future = self.writer_pool.submit_save_task(
                self._do_save_and_upload,
                frames, start_ts, end_ts, violation_info, fps
            )

            logger.info(f"[异步保存] 任务已提交,通道{self.channel_id}继续处理帧")
            return True

        except Exception as e:
            logger.error(f"通道 {self.channel_id} 提交异步保存任务异常: {e}", exc_info=True)
            # 即使异常也计数违规,避免阻塞
            self._increment_violation_count()
            return False

    def _do_save_and_upload(self, frames: list, start_ts: float, end_ts: float,
                            violation_info: dict, fps: float) -> bool:
        """
        在线程池中执行视频保存、上传和消息发送(完全异步)

        Args:
            frames: 视频帧列表
            start_ts: 开始时间戳
            end_ts: 结束时间戳
            violation_info: 违规信息
            fps: 帧率

        Returns:
            是否成功
        """
        try:
            logger.info(f"[异步保存-开始] 开始处理违规视频: {violation_info.get('violation_id')}")

            # 1. 上传到MinIO(阻塞操作,但在后台线程中执行)
            object_name = self.minio_storage.upload_violation_video(
                frames=frames,
                fps=fps,
                metadata=violation_info
            )

            if not object_name:
                logger.warning(f"[异步保存-MinIO] MinIO不可用,跳过视频上传")
                # 即使MinIO不可用,仍然计数违规
                self._increment_violation_count()
                return False

            logger.info(f"[异步保存-MinIO] 视频已上传: {object_name}")

            # 2. 生成预签名URL
            video_url = self.minio_storage.get_presigned_url(object_name, expires=URL_EXPIRES_SECONDS)

            # 3. 发送RabbitMQ消息(使用异步发送,不阻塞)
            # 先发送基础消息(不包含AI分析结果)
            message_data = {
                'violation_id': violation_info.get('violation_id'),
                'channel_id': self.channel_id,
                'channel_name': self.channel_config.channel_name,
                'violation_type': violation_info.get('violation_type'),
                'timestamp': violation_info.get('timestamp'),
                'video_object_name': object_name,
                'video_url': video_url,
                'ai_analysis': None,  # 稍后异步更新
                'ai_analysis_status': 'pending',  # 标记AI分析进行中
                'start_timestamp': start_ts,
                'end_timestamp': end_ts,
                'details': violation_info.get('details', {})
            }

            # 发送RabbitMQ消息
            success = self.rabbitmq_publisher.publish_violation_message(message_data)
            if success:
                logger.info(f"[异步保存-完成] 违规视频已上传到MinIO并通过RabbitMQ发送通知")
                if video_url:
                    logger.info(f"[异步保存-完成] 视频URL: {video_url[:80]}...")
            else:
                logger.warning(f"[异步保存-RabbitMQ] RabbitMQ消息发送失败,但视频已上传到MinIO")

            # 4. 异步AI分析(如果启用且线程池可用)
            if self.glm_analyzer and self.ai_executor and self.common_config.enable_ai_analysis:
                logger.info(f"[异步保存-AI] 提交GLM-4异步分析任务")
                # 提交异步分析任务
                future = self.ai_executor.submit(
                    self._analyze_video_with_glm_async,
                    object_name,
                    violation_info.get('violation_type', 'unknown'),
                    violation_info.get('violation_id')
                )
                # 不等待结果,让它在后台执行
                logger.debug(f"[异步保存-AI] GLM-4分析任务已提交到线程池")
            else:
                if self.common_config.enable_ai_analysis:
                    logger.warning(f"[异步保存-AI] AI分析已启用但GLM分析器或线程池不可用")

            self._increment_violation_count()
            return True

        except Exception as e:
            logger.error(f"[异步保存-异常] 处理违规视频异常: {e}", exc_info=True)
            # 即使异常也计数违规,避免阻塞
            self._increment_violation_count()
            return False

    def _analyze_video_with_glm_async(self, object_name: str, violation_type: str,
                                     violation_id: str) -> None:
        """
        异步调用GLM-4分析视频(在后台线程中执行)

        Args:
            object_name: MinIO对象名称
            violation_type: 违规类型
            violation_id: 违规ID

        这个方法在线程池中异步执行,分析完成后发送更新消息到RabbitMQ
        """
        try:
            logger.info(f"[GLM-4分析] 开始分析视频: {object_name}")

            # 调用GLM-4分析(同步调用,但在独立线程中)
            result = self.glm_analyzer.analyze_video_from_minio_sync(
                object_name=object_name,
                violation_type=violation_type,
                num_frames=self.common_config.ai_analysis_frames
            )

            logger.info(f"[GLM-4分析] 分析完成: {object_name}")
            logger.info(f"[GLM-4分析] 是否违规: {result.get('is_violation')}")
            logger.info(f"[GLM-4分析] 置信度: {result.get('confidence')}")
            logger.info(f"[GLM-4分析] 分析结果: {result.get('analysis_result', '')[:100]}...")

            # 发送更新消息到RabbitMQ(包含AI分析结果)
            self._send_ai_analysis_update(violation_id, result)

        except Exception as e:
            logger.error(f"[GLM-4分析] 分析失败: {object_name}, 错误: {e}", exc_info=True)
            # 发送失败消息
            error_result = {
                'is_violation': True,  # 分析失败时默认保留
                'analysis_result': f"GLM-4分析失败: {str(e)}",
                'confidence': "低",
                'error': str(e)
            }
            self._send_ai_analysis_update(violation_id, error_result)

    def _send_ai_analysis_update(self, violation_id: str, ai_result: dict) -> None:
        """
        发送AI分析结果更新到RabbitMQ

        Args:
            violation_id: 违规ID
            ai_result: AI分析结果
        """
        try:
            # 构建更新消息
            update_message = {
                'violation_id': violation_id,
                'channel_id': self.channel_id,
                'channel_name': self.channel_config.channel_name,
                'update_type': 'ai_analysis_completed',  # 标记这是AI分析更新
                'ai_analysis': ai_result,
                'ai_analysis_status': 'completed',  # 标记AI分析完成
                'timestamp': time.time()
            }

            # 发送到RabbitMQ
            success = self.rabbitmq_publisher.publish_violation_message(update_message)

            if success:
                logger.info(f"[GLM-4分析] AI分析结果已发送到RabbitMQ: {violation_id}")
            else:
                logger.warning(f"[GLM-4分析] AI分析结果发送失败: {violation_id}")

        except Exception as e:
            logger.error(f"[GLM-4分析] 发送AI分析结果失败: {e}", exc_info=True)

    def _analyze_video(self, frames: list, violation_info: dict) -> Optional[dict]:
        """
        对违规视频进行AI分析

        Args:
            frames: 视频帧列表
            violation_info: 违规信息

        Returns:
            AI分析结果字典,失败返回None
        """
        try:
            if not frames:
                return None

            # 采样分析(避免分析所有帧,提高性能)
            # 配置文件中ai_analysis_frames指定采样帧数
            sample_frames = self.common_config.ai_analysis_frames
            if len(frames) <= sample_frames:
                # 如果帧数少于采样数,分析所有帧
                sampled_indices = range(len(frames))
            else:
                # 均匀采样
                step = len(frames) / sample_frames
                sampled_indices = [int(i * step) for i in range(sample_frames)]

            logger.info(f"[AI分析] 开始分析 {len(frames)} 帧视频,采样 {len(sampled_indices)} 帧")

            detected_objects = []
            confidences = []
            class_counts = {}

            for idx in sampled_indices:
                frame = frames[idx]

                # 使用YOLO检测
                if self.detector:
                    detections = self.detector.detect(frame)

                    for detection in detections:
                        # 记录检测到的对象
                        bbox = detection.bbox
                        # bbox可能是tuple或numpy数组,统一转换为list
                        if hasattr(bbox, 'tolist'):
                            bbox_list = bbox.tolist()
                        else:
                            bbox_list = list(bbox)

                        detected_objects.append({
                            'class_name': detection.class_name,
                            'confidence': float(detection.confidence),
                            'bbox': bbox_list
                        })

                        # 统计各类别数量
                        class_name = detection.class_name
                        class_counts[class_name] = class_counts.get(class_name, 0) + 1

                        # 记录置信度
                        confidences.append(detection.confidence)

            # 统计分析
            if confidences:
                avg_confidence = float(np.mean(confidences))
                max_confidence = float(np.max(confidences))
                min_confidence = float(np.min(confidences))
            else:
                avg_confidence = 0.0
                max_confidence = 0.0
                min_confidence = 0.0

            ai_result = {
                'detected_objects': detected_objects,
                'object_count': len(detected_objects),
                'class_distribution': class_counts,
                'avg_confidence': avg_confidence,
                'max_confidence': max_confidence,
                'min_confidence': min_confidence,
                'analysis_type': 'yolo_detection',
                'sampled_frames': len(sampled_indices),
                'total_frames': len(frames),
                'violation_type': violation_info.get('violation_type', 'unknown')
            }

            logger.info(f"[AI分析] 分析完成: 检测到 {len(detected_objects)} 个对象, "
                       f"平均置信度 {avg_confidence:.2f}, "
                       f"类别分布: {class_counts}")

            return ai_result

        except Exception as e:
            logger.error(f"[AI分析] 分析失败: {e}", exc_info=True)
            return {
                'error': str(e),
                'analysis_type': 'yolo_detection',
                'status': 'failed',
                'violation_type': violation_info.get('violation_type', 'unknown')
            }

    def _save_recording_task(self, task) -> None:
        """
        保存录制任务的视频到MinIO

        Args:
            task: 录制任务对象 (RecordingTask)
        """
        try:
            start_time, end_time = task.get_time_range()
            primary_type = task.get_primary_violation_type()

            logger.info(f"[保存任务] {task.task_id}: 门{task.door_id}, "
                       f"类型={primary_type}, 时间范围=[{start_time:.2f}, {end_time:.2f}], "
                       f"违规次数={task.violation_count}")

            # 检查缓冲区状态
            buffer_status = self.buffer_manager.get_buffer_status()
            logger.info(f"[保存任务] 缓冲区状态: {buffer_status}")

            # 从缓冲管理器获取指定时间范围的帧
            # 直接使用违规时间窗口,不进行扩大
            frames_data = self.buffer_manager.get_frames_around_timestamp(
                target_timestamp=(start_time + end_time) / 2,
                pre_seconds=(end_time - start_time) / 2,
                post_seconds=(end_time - start_time) / 2
            )

            if not frames_data:
                logger.warning(f"[保存任务] ✗ 无法从缓冲区获取视频帧: {task.task_id}")
                logger.warning(f"[保存任务]   请求时间范围: [{start_time:.2f}, {end_time:.2f}]")
                logger.warning(f"[保存任务]   缓冲区帧数: {buffer_status['frame_count']}")
                return

            logger.info(f"[保存任务] ✓ 成功获取 {len(frames_data)} 帧")

            # 提取帧和时间戳
            frames = [frame for frame, ts in frames_data]
            timestamps = [ts for frame, ts in frames_data]

            # 使用视频源的原始帧率保存视频,确保播放速度与原始视频一致
            # 不使用实际处理帧率,因为处理速度远快于原始视频速度
            original_fps = self.video_input.get_fps()

            # 如果无法获取原始fps,使用计算的实际fps
            save_fps = original_fps if original_fps and original_fps > 0 else DEFAULT_FPS

            logger.info(f"[保存任务] 视频源原始fps: {original_fps:.2f}, 保存fps: {save_fps:.2f}")
            logger.info(f"[保存任务] 保存视频: {len(frames)}帧, {save_fps:.2f}fps, 预计时长={len(frames)/save_fps:.2f}秒")

            # 构建违规信息
            violation_info = {
                'violation_id': task.task_id,
                'violation_type': primary_type,
                'timestamp': start_time,
                'door_id': task.door_id,
                'violation_count': task.violation_count,
                'violation_types': task.violation_types,
                'details': {
                    'start_timestamp': start_time,
                    'end_timestamp': end_time,
                    'channel_id': self.channel_id,
                    'channel_name': self.channel_config.channel_name,
                    'original_fps': original_fps,  # 视频源原始fps
                    'save_fps': save_fps,         # 实际保存fps
                    'frame_count': len(frames)
                }
            }

            # 保存到MinIO (使用原始视频fps)
            success = self._save_violation_video(
                frames=frames,
                start_ts=timestamps[0] if timestamps else start_time,
                end_ts=timestamps[-1] if timestamps else end_time,
                violation_info=violation_info,
                actual_fps=save_fps  # 使用实际帧率
            )

            if success:
                logger.info(f"录制任务 {task.task_id} 已保存到MinIO")
            else:
                logger.warning(f"录制任务 {task.task_id} 保存失败")

        except Exception as e:
            logger.error(f"保存录制任务异常: {e}", exc_info=True)

    def _draw_detections_and_areas(self, frame: np.ndarray, detections: list) -> np.ndarray:
        """
        在帧上绘制YOLO检测框和区域标记

        Args:
            frame: 原始帧
            detections: 检测结果列表

        Returns:
            绘制后的帧
        """
        annotated_frame = frame.copy()

        # 1. 绘制检测区域（绿色矩形）
        detection_area = self.channel_config.detection_area
        cv2.rectangle(annotated_frame,
                     (detection_area.x1, detection_area.y1),
                     (detection_area.x2, detection_area.y2),
                     (0, 255, 0), 2)  # 绿色
        cv2.putText(annotated_frame, 'Detection Area',
                   (detection_area.x1, detection_area.y1 - 10),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

        # 2. 绘制门区域（如果有）
        for door in self.channel_config.doors:
            door_area = door.door_area
            cv2.rectangle(annotated_frame,
                         (door_area.x1, door_area.y1),
                         (door_area.x2, door_area.y2),
                         (255, 0, 255), 2)  # 紫色
            cv2.putText(annotated_frame, f'Door: {door.door_id}',
                       (door_area.x1, door_area.y1 - 10),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 0, 255), 2)

        # 3. 绘制YOLO检测框
        for detection in detections:
            bbox = detection.bbox
            x1, y1, x2, y2 = int(bbox[0]), int(bbox[1]), int(bbox[2]), int(bbox[3])

            # 根据类别选择颜色
            class_name = detection.class_name.lower()
            if class_name == 'person':
                color = (0, 255, 255)  # 黄色
            elif class_name == 'door_open':
                color = (255, 0, 0)  # 蓝色
            elif class_name == 'warning_light':
                color = (0, 0, 255)  # 红色
            elif class_name == 'squat':
                color = (255, 255, 0)  # 青色
            else:
                color = (128, 128, 128)  # 灰色

            # 绘制边界框
            cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), color, 2)

            # 绘制标签（类别名 + 置信度）
            label = f'{detection.class_name} {detection.confidence:.2f}'
            label_size, _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 2)
            cv2.rectangle(annotated_frame,
                         (x1, y1 - label_size[1] - 5),
                         (x1 + label_size[0], y1),
                         color, -1)
            cv2.putText(annotated_frame, label,
                       (x1, y1 - 5),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2)

        # 4. 绘制通道信息
        info_text = f'Channel: {self.channel_id} | Frame: {self.frame_count}'
        cv2.putText(annotated_frame, info_text, (10, 30),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)

        return annotated_frame

    def process_frame(self) -> bool:
        """处理单帧"""
        if not self.is_running:
            return False

        try:
            # 1. 读取帧 - 使用视频返回的时间戳（基于帧号和fps计算）
            ret, frame, video_timestamp = self.video_input.read()
            if not ret:
                logger.warning(f"通道 {self.channel_id} 无法读取帧")
                return False

            # 2. YOLO检测(在检测区域内) - 使用视频时间戳
            detection_area = self.channel_config.detection_area
            detections = self.detector.detect(
                frame=frame,
                detection_area=(detection_area.x1, detection_area.y1,
                               detection_area.x2, detection_area.y2),
                timestamp=video_timestamp  # 使用视频时间戳
            )

            # 调试日志: 输出检测结果
            if self.frame_count % 30 == 0:  # 每30帧输出一次，避免日志过多
                logger.info(f"[通道{self.channel_id}] 帧{self.frame_count}: 检测到 {len(detections)} 个目标, "
                           f"视频时间={video_timestamp:.2f}s")
                # 统计各类别数量
                class_counts = {}
                for det in detections:
                    class_counts[det.class_name] = class_counts.get(det.class_name, 0) + 1
                logger.info(f"[通道{self.channel_id}] 类别统计: {class_counts}")
                # 显示前5个目标详情
                for i, det in enumerate(detections[:5]):
                    logger.info(f"  目标{i+1}: {det.class_name}(id={det.class_id}) conf={det.confidence:.2f} bbox={det.bbox}")

                # 特别检查person类
                person_dets = [d for d in detections if d.class_name == 'person']
                if person_dets:
                    logger.info(f"[通道{self.channel_id}] ✓ 检测到 {len(person_dets)} 个person")
                else:
                    logger.warning(f"[通道{self.channel_id}] ✗ 未检测到person目标")
                    # 输出所有检测到的类别名称供调试
                    all_class_names = [d.class_name for d in detections]
                    logger.warning(f"[通道{self.channel_id}] 检测到的类别: {set(all_class_names)}")

            # 3. 更新跟踪器
            tracked_objects = self.tracker.update(detections, frame)

            # 4. 更新当前帧（仅当stream_active时才绘制,节省性能）
            if self.channel_config.stream_active:
                # 需要Web显示时才进行绘制
                annotated_frame = self._draw_detections_and_areas(frame, detections)
                with self._frame_lock:
                    self._current_frame = annotated_frame
            else:
                # 不需要Web显示时,直接保存原始帧
                with self._frame_lock:
                    self._current_frame = frame

            # 5. 违规检测 - 使用视频时间戳
            # 检查是否有配置门区域
            if self.channel_config.doors:
                # 有门区域配置：对每个门区域进行违规检测
                for door in self.channel_config.doors:
                    context = {
                        'door_id': door.door_id,
                        'detections': detections,
                        'tracked_objects': tracked_objects,
                        'frame': frame,
                        'frame_timestamp': video_timestamp  # 使用视频时间戳
                    }

                    violations = self.violation_detector.check_violations(context)

                    for violation in violations:
                        logger.info(f"通道 {self.channel_id} 门 {door.door_id} 检测到违规: {violation.violation_type}")

                        # 触发录制（使用正确的API）
                        if self.recording_manager:
                            completed_task = self.recording_manager.on_violation_detected(
                                door_id=door.door_id,
                                violation_type=violation.violation_type,
                                event_timestamp=violation.event_timestamp if violation.event_timestamp is not None else video_timestamp,
                                current_timestamp=video_timestamp  # 使用视频时间戳
                            )

                            # 如果有已完成的任务需要保存
                            if completed_task:
                                self._save_recording_task(completed_task)
            else:
                # 没有门区域配置：对整个检测区域进行违规检测
                # 使用通道ID作为door_id
                context = {
                    'door_id': self.channel_id,  # 使用通道ID作为区域ID
                    'detections': detections,
                    'tracked_objects': tracked_objects,
                    'frame': frame,
                    'frame_timestamp': video_timestamp  # 使用视频时间戳
                }

                violations = self.violation_detector.check_violations(context)

                for violation in violations:
                    logger.info(f"通道 {self.channel_id} 检测到违规: {violation.violation_type}")

                    # 触发录制（使用正确的API）
                    if self.recording_manager:
                        completed_task = self.recording_manager.on_violation_detected(
                            door_id=self.channel_id,  # 使用通道ID
                            violation_type=violation.violation_type,
                            event_timestamp=violation.event_timestamp if violation.event_timestamp is not None else video_timestamp,
                            current_timestamp=video_timestamp  # 使用视频时间戳
                        )

                        # 如果有已完成的任务需要保存
                        if completed_task:
                            self._save_recording_task(completed_task)

            # 6. 始终维护缓冲区（优化：确保捕获违规前画面）
            # 无论是否有活跃录制任务，都始终维护缓冲区
            self.buffer_manager.add_frame(frame, video_timestamp)

            # 7. 检查并完成录制任务（使用视频时间戳）
            if self.recording_manager:
                completed_tasks = self.recording_manager.check_and_complete_tasks(video_timestamp)
                for task in completed_tasks:
                    self._save_recording_task(task)

            self.frame_count += 1
            return True

        except Exception as e:
            logger.error(f"通道 {self.channel_id} 处理帧异常: {e}")
            return False

    def get_current_frame(self) -> Optional[np.ndarray]:
        """获取当前帧(用于Web流传输)"""
        with self._frame_lock:
            if self._current_frame is not None:
                return self._current_frame.copy()
        return None

    def start(self) -> None:
        """启动监控"""
        if not self.video_input or self.video_input.video_source is None:
            logger.error(f"通道 {self.channel_id} 视频源未初始化,无法启动")
            return

        if not self.video_input.video_source.is_opened:
            logger.error(f"通道 {self.channel_id} 视频源未打开,无法启动")
            return

        self.is_running = True
        logger.info(f"通道 {self.channel_id} 监控已启动")

    def stop(self) -> None:
        """停止监控"""
        self.is_running = False

        # 录制管理器会自动完成所有活跃任务（通过check_and_complete_tasks）
        # 不需要手动调用停止方法

        # 关闭视频输入
        if self.video_input:
            self.video_input.stop()  # 修改: release() -> stop()

        logger.info(f"通道 {self.channel_id} 监控已停止")

    def get_stats(self) -> dict:
        """获取统计信息"""
        with self._violation_count_lock:
            return {
                'channel_id': self.channel_id,
                'channel_name': self.channel_config.channel_name,
                'is_running': self.is_running,
                'frame_count': self.frame_count,
                'violation_count': self.violation_count,
                'video_source': self.channel_config.video_source.path,
                'stream_active': self.channel_config.stream_active
            }

    def _increment_violation_count(self) -> None:
        """线程安全地增加违规计数"""
        with self._violation_count_lock:
            self.violation_count += 1


class MultiChannelMonitorEngine:
    """多通道监控引擎 - 同时处理多路视频（优化版）
    
    优化点:
    1. 共享YOLO检测器 - 节省GPU内存
    2. 性能监控 - 跟踪FPS和资源使用
    3. 智能缓冲 - 始终维护缓冲区确保捕获违规前画面
    """

    def __init__(self, config: MultiChannelSystemConfig):
        """
        初始化多通道监控引擎

        Args:
            config: 多通道系统配置
        """
        self.config = config

        # 初始化存储和消息队列
        self.minio_storage = MinIOStorageManager(
            endpoint=config.common.minio_endpoint,
            access_key=config.common.minio_access_key,
            secret_key=config.common.minio_secret_key,
            bucket_name=config.common.minio_bucket_name,
            secure=config.common.minio_secure
        )

        # 初始化RabbitMQ发布器
        self.rabbitmq_publisher = RabbitMQPublisher(
            host=config.common.rabbitmq_host,
            port=config.common.rabbitmq_port,
            username=config.common.rabbitmq_username,
            password=config.common.rabbitmq_password,
            queue=config.common.rabbitmq_queue,
            virtual_host=config.common.rabbitmq_virtual_host,
            exchange=config.common.rabbitmq_exchange,
            max_retries=config.common.message_max_retries,
            retry_delay=config.common.message_retry_delay,
            enable_async=True
        )

        # 视频写入线程池
        self.writer_pool = VideoWriterPool(max_workers=4)

        # 单通道监控器字典
        self.channel_monitors: Dict[str, SingleChannelMonitor] = {}

        # 线程池(用于并行处理多通道)
        self.executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="channel_monitor")

        # 运行状态
        self.is_running = False
        
        # 共享YOLO检测器 - 节省GPU内存
        self.shared_detector: Optional[YOLODetector] = None
        
        # 性能监控统计
        self._perf_start_time: Optional[float] = None
        self._total_frames_processed = 0
    
    def _init_shared_detector(self) -> bool:
        """
        初始化共享YOLO检测器 - 所有通道共享一个检测器以节省GPU内存
        
        Returns:
            是否初始化成功
        """
        try:
            # 根据force_cpu配置选择设备
            device = 'cpu' if self.config.common.force_cpu else None
            
            self.shared_detector = YOLODetector(
                model_path=self.config.common.model_path,
                confidence_threshold=self.config.common.detection_confidence,
                imgsz=self.config.common.yolo_imgsz,
                device=device,
                enable_performance_logging=self.config.common.enable_performance_logging
            )
            
            if not self.shared_detector.load_model():
                logger.error("共享YOLO检测器加载模型失败")
                return False
            
            logger.info(f"✓ 共享YOLO检测器初始化成功")
            logger.info(f"   - 模型: {self.config.common.model_path}")
            logger.info(f"   - 设备: {device if device else '自动选择(GPU优先)'}")
            logger.info(f"   - 置信度阈值: {self.config.common.detection_confidence}")
            logger.info(f"   - 图像尺寸: {self.config.common.yolo_imgsz}")
            return True
            
        except Exception as e:
            logger.error(f"初始化共享YOLO检测器失败: {e}")
            return False
    
    def get_performance_stats(self) -> dict:
        """
        获取性能统计信息
        
        Returns:
            性能统计字典
        """
        stats = {
            'is_running': self.is_running,
            'channels': {},
            'total_violations': 0,
            'shared_detector': self.shared_detector is not None
        }
        
        for channel_id, monitor in self.channel_monitors.items():
            channel_stats = monitor.get_stats()
            stats['channels'][channel_id] = channel_stats
            stats['total_violations'] += channel_stats.get('violation_count', 0)
        
        # 计算总体FPS
        if self._perf_start_time:
            elapsed = time.time() - self._perf_start_time
            if elapsed > 0:
                stats['elapsed_seconds'] = elapsed
                stats['avg_fps'] = self._total_frames_processed / elapsed
        
        return stats

    def initialize(self) -> bool:
        """初始化所有组件 - 优化版，共享YOLO检测器"""
        try:
            logger.info("="*60)
            logger.info("初始化多通道监控引擎 (优化版)")
            logger.info("="*60)

            # 1. 连接MinIO (非致命错误,仅警告)
            logger.info("[1/5] 连接MinIO存储服务...")
            if not self.minio_storage.connect():
                logger.warning("⚠️ 连接MinIO失败,违规视频将无法上传到对象存储")
            else:
                logger.info("✓ MinIO连接成功")

            # 2. 连接RabbitMQ (非致命错误,仅警告)
            logger.info("[2/5] 连接RabbitMQ消息队列...")
            if not self.rabbitmq_publisher.connect():
                logger.warning("⚠️ 连接RabbitMQ失败,违规通知将无法发送")
            else:
                logger.info("✓ RabbitMQ连接成功")

            # 3. 预热线程池
            logger.info("[3/5] 预热视频写入线程池...")
            if not self.writer_pool.warm_up():
                logger.warning("视频写入线程池预热失败,可能导致首次保存卡顿")
            else:
                logger.info("✓ 线程池预热成功")
            
            # 4. 初始化共享YOLO检测器 (节省GPU内存)
            logger.info("[4/5] 初始化共享YOLO检测器...")
            if not self._init_shared_detector():
                logger.error("共享YOLO检测器初始化失败")
                return False

            # 5. 初始化所有启用的通道 - 使用共享检测器
            logger.info("[5/5] 初始化视频通道...")
            enabled_channels = self.config.get_enabled_channels()
            logger.info(f"发现 {len(enabled_channels)} 个启用的通道")

            for channel_config in enabled_channels:
                monitor = SingleChannelMonitor(
                    channel_config=channel_config,
                    common_config=self.config.common,
                    minio_storage=self.minio_storage,
                    rabbitmq_publisher=self.rabbitmq_publisher,
                    writer_pool=self.writer_pool,
                    shared_detector=self.shared_detector  # 传递共享检测器
                )

                if monitor.initialize():
                    self.channel_monitors[channel_config.channel_id] = monitor
                    logger.info(f"✓ 通道 {channel_config.channel_id} 初始化成功")
                else:
                    logger.error(f"✗ 通道 {channel_config.channel_id} 初始化失败,跳过")

            logger.info("="*60)
            logger.info(f"多通道监控引擎初始化完成")
            logger.info(f"成功初始化 {len(self.channel_monitors)} 个通道")
            logger.info(f"GPU内存优化: 共享YOLO检测器")
            logger.info("="*60)

            # 至少需要一个通道成功初始化
            if len(self.channel_monitors) == 0:
                logger.error("没有成功初始化任何通道,无法启动监控")
                return False

            return True

        except Exception as e:
            logger.error(f"多通道监控引擎初始化失败: {e}", exc_info=True)
            return False

    def start(self) -> None:
        """启动所有通道监控"""
        if self.is_running:
            logger.warning("监控已经在运行")
            return

        logger.info("启动所有通道监控...")
        self.is_running = True

        # 启动所有通道
        for monitor in self.channel_monitors.values():
            monitor.start()

        # 在线程池中并行处理每个通道
        for channel_id, monitor in self.channel_monitors.items():
            self.executor.submit(self._monitor_loop, monitor)

        logger.info(f"已启动 {len(self.channel_monitors)} 个通道的监控")

    def _monitor_loop(self, monitor: SingleChannelMonitor) -> None:
        """单通道监控循环"""
        logger.info(f"通道 {monitor.channel_id} 监控循环开始")

        while monitor.is_running and self.is_running:
            monitor.process_frame()

            # 帧率控制
            fps = self.config.common.detection_fps
            if fps > 0:
                time.sleep(1.0 / fps)

        logger.info(f"通道 {monitor.channel_id} 监控循环结束")

    def stop(self) -> None:
        """停止所有通道监控"""
        if not self.is_running:
            return

        logger.info("停止所有通道监控...")
        self.is_running = False

        # 停止每个通道（这会让处理线程自然退出）
        for monitor in self.channel_monitors.values():
            monitor.stop()

        # 关闭线程池 - 不等待，让现有任务自然完成
        # wait=False 避免阻塞HTTP响应
        try:
            self.executor.shutdown(wait=False)
        except Exception as e:
            logger.warning(f"线程池关闭时出现警告: {e}")

        # 关闭视频写入池 - 不等待
        try:
            self.writer_pool.shutdown(wait=False)
        except Exception as e:
            logger.warning(f"视频写入池关闭时出现警告: {e}")

        # 关闭RabbitMQ连接
        try:
            self.rabbitmq_publisher.close()
        except Exception as e:
            logger.warning(f"RabbitMQ关闭时出现警告: {e}")

        logger.info("所有通道监控已停止")

    def get_channel_frame(self, channel_id: str) -> Optional[np.ndarray]:
        """获取指定通道的当前帧"""
        monitor = self.channel_monitors.get(channel_id)
        if monitor:
            return monitor.get_current_frame()
        return None

    def get_all_stats(self) -> List[dict]:
        """获取所有通道的统计信息"""
        return [monitor.get_stats() for monitor in self.channel_monitors.values()]

    def get_active_channels(self) -> List[ChannelConfig]:
        """获取所有激活的通道配置"""
        return [monitor.channel_config for monitor in self.channel_monitors.values()
                if monitor.channel_config.stream_active]

    def activate_channel_stream(self, channel_id: str) -> bool:
        """激活通道的视频流(Web按需推流)"""
        monitor = self.channel_monitors.get(channel_id)
        if monitor:
            monitor.channel_config.stream_active = True
            logger.info(f"通道 {channel_id} 视频流已激活")
            return True
        return False

    def deactivate_channel_stream(self, channel_id: str) -> bool:
        """停用通道的视频流"""
        monitor = self.channel_monitors.get(channel_id)
        if monitor:
            monitor.channel_config.stream_active = False
            logger.info(f"通道 {channel_id} 视频流已停用")
            return True
        return False
