"""
优化的存储管理器(使用异步队列)
基于async_storage_queue的存储管理器实现
"""

import logging
import os
import time
from typing import Dict, Any, Optional
from pathlib import Path
from datetime import datetime
from uuid_extensions import uuid7

from storage.async_storage_queue import (
    AsyncStorageQueue,
    StorageTask,
    StorageTaskType,
    StorageTaskPriority,
)
from storage.minio_storage import MinIOStorageManager
from storage.rabbitmq_publisher import RabbitMQPublisher


logger = logging.getLogger(__name__)


class OptimizedStorageManager:
    """
    优化的存储管理器

    改进:
    - 使用AsyncStorageQueue进行任务缓冲
    - 检测流程零阻塞
    - 支持批量处理和优先级
    - 自动重试和错误恢复
    """

    def __init__(
        self,
        minio_config: Dict[str, Any],
        rabbitmq_config: Dict[str, Any],
        enable_ai_analysis: bool = False,
        ai_analysis_frames: int = 5,
        glm_api_key: str = "",
        queue_size: int = 1000,
        worker_count: int = 3,
    ):
        """
        初始化优化的存储管理器

        Args:
            minio_config: MinIO配置
            rabbitmq_config: RabbitMQ配置
            enable_ai_analysis: 是否启用AI分析
            ai_analysis_frames: AI分析帧数
            glm_api_key: GLM API密钥
            queue_size: 队列大小
            worker_count: 工作线程数
        """
        # 配置保存
        self.minio_config = minio_config
        self.rabbitmq_config = rabbitmq_config
        self.enable_ai_analysis = enable_ai_analysis
        self.ai_analysis_frames = ai_analysis_frames
        self.glm_api_key = glm_api_key

        # 组件
        self.minio_manager: Optional[MinIOStorageManager] = None
        self.rabbitmq_publisher: Optional[RabbitMQPublisher] = None
        self.glm_analyzer: Optional[Any] = None
        self.async_queue: Optional[AsyncStorageQueue] = None

        # 队列配置
        self.queue_size = queue_size
        self.worker_count = worker_count

        # 状态
        self._initialized = False

        logger.info("优化的存储管理器初始化完成")

    def start(self) -> bool:
        """
        启动存储管理器

        Returns:
            是否成功启动
        """
        try:
            # 1. 初始化MinIO
            logger.info("连接MinIO...")
            self.minio_manager = MinIOStorageManager(
                endpoint=self.minio_config.get("minio_endpoint", "10.190.80.131:9000"),
                access_key=self.minio_config.get("minio_access_key", "myminioadmin"),
                secret_key=self.minio_config.get(
                    "minio_secret_key", "myStrongPassword123"
                ),
                bucket_name=self.minio_config.get("minio_bucket_name", "violations"),
                secure=self.minio_config.get("minio_secure", False),
            )

            minio_connected = self.minio_manager.connect()
            if not minio_connected:
                logger.warning("MinIO连接失败,系统将降级运行")

            # 2. 初始化RabbitMQ
            logger.info("连接RabbitMQ...")
            self.rabbitmq_publisher = RabbitMQPublisher(
                host=self.rabbitmq_config.get("rabbitmq_host", "10.190.196.147"),
                port=self.rabbitmq_config.get("rabbitmq_port", 5672),
                username=self.rabbitmq_config.get("rabbitmq_username", "75492617"),
                password=self.rabbitmq_config.get("rabbitmq_password", "110919tzh"),
                virtual_host=self.rabbitmq_config.get("rabbitmq_virtual_host", "test"),
                exchange=self.rabbitmq_config.get("rabbitmq_exchange", "vision.test"),
                max_retries=self.rabbitmq_config.get("message_max_retries", 3),
                retry_delay=self.rabbitmq_config.get("message_retry_delay", 2),
                enable_async=False,  # 我们使用自己的异步队列
            )

            rabbitmq_connected = self.rabbitmq_publisher.connect()
            if not rabbitmq_connected:
                logger.warning("RabbitMQ连接失败,系统将降级运行")

            # 3. 初始化AI分析器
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

            # 4. 初始化异步队列
            logger.info("初始化异步存储队列...")
            self.async_queue = AsyncStorageQueue(
                max_queue_size=self.queue_size,
                worker_count=self.worker_count,
                batch_size=5,
                batch_timeout_ms=100,
            )

            # 注册处理器
            self._register_handlers()

            # 启动队列
            self.async_queue.start()

            self._initialized = True
            logger.info("✅ 优化的存储管理器启动完成")
            return True

        except Exception as e:
            logger.error(f"存储管理器启动失败: {e}", exc_info=True)
            return False

    def _register_handlers(self):
        """注册任务处理器"""
        # MinIO上传处理器
        self.async_queue.register_handler(
            StorageTaskType.MINIO_UPLOAD, self._handle_minio_upload
        )

        # RabbitMQ发送处理器
        self.async_queue.register_handler(
            StorageTaskType.RABBITMQ_SEND, self._handle_rabbitmq_send
        )

        # AI分析处理器
        if self.enable_ai_analysis:
            self.async_queue.register_handler(
                StorageTaskType.AI_ANALYSIS, self._handle_ai_analysis
            )

    def _handle_minio_upload(self, task: StorageTask) -> bool:
        """处理MinIO上传任务"""
        if not self.minio_manager or not self.minio_manager.is_connected():
            logger.warning("MinIO未连接,跳过上传")
            return False

        try:
            data = task.data
            video_path = data.get("video_path")
            object_name = data.get("object_name")

            if not video_path or not os.path.exists(video_path):
                logger.error(f"视频文件不存在: {video_path}")
                return False

            # 执行上传
            self.minio_manager._client.fput_object(
                bucket_name=self.minio_config.get("minio_bucket_name", "violations"),
                object_name=object_name,
                file_path=video_path,
                content_type="video/mp4",
            )

            logger.info(f"✅ MinIO上传成功: {object_name}")
            return True

        except Exception as e:
            logger.error(f"MinIO上传失败: {e}")
            return False

    def _handle_rabbitmq_send(self, task: StorageTask) -> bool:
        """处理RabbitMQ发送任务"""
        if not self.rabbitmq_publisher or not self.rabbitmq_publisher.is_connected():
            logger.warning("RabbitMQ未连接,跳过发送")
            return False

        try:
            message = task.data.get("message", {})

            # 使用同步发送
            success = self.rabbitmq_publisher._send_sync(message)

            if success:
                logger.info(f"✅ RabbitMQ消息发送成功: {message.get('violation_id')}")

            return success

        except Exception as e:
            logger.error(f"RabbitMQ发送失败: {e}")
            return False

    def _handle_ai_analysis(self, task: StorageTask) -> bool:
        """处理AI分析任务"""
        if not self.glm_analyzer:
            logger.warning("AI分析器未初始化,跳过分析")
            return False

        try:
            data = task.data
            video_path = data.get("video_path")
            violation_type = data.get("violation_type")
            event_data = data.get("event_data", {})

            # 执行AI分析
            result = self.glm_analyzer.analyze_video_sync(
                video_path=video_path,
                violation_type=violation_type,
                num_frames=self.ai_analysis_frames,
            )

            # 发送AI分析结果消息
            if self.rabbitmq_publisher and self.rabbitmq_publisher.is_connected():
                violation_id = str(uuid7())

                ai_message = {
                    "violation_id": violation_id,
                    "violation_type": violation_type,
                    "message_type": "ai_analysis_completed",
                    "violation_date": datetime.fromtimestamp(
                        event_data.get("timestamp", time.time())
                    ).strftime("%Y-%m-%d %H:%M:%S"),
                    "file_name": event_data.get("object_name", "unknown.mp4"),
                    "bucket": self.minio_config.get("minio_bucket_name", "violations"),
                    "ai_analysis": result.get("analysis_result", ""),
                }

                # 提交到队列(低优先级)
                self.async_queue.submit_rabbitmq_message(
                    message=ai_message, priority=StorageTaskPriority.LOW
                )

            logger.info(f"✅ AI分析完成: {violation_type}")
            return True

        except Exception as e:
            logger.error(f"AI分析失败: {e}")
            return False

    def handle_violation_event(self, event_data: Dict[str, Any]) -> bool:
        """
        处理违规事件(非阻塞接口)

        Args:
            event_data: 违规事件数据

        Returns:
            是否成功提交任务
        """
        if not self._initialized or not self.async_queue:
            logger.error("存储管理器未初始化")
            return False

        try:
            channel_id = event_data.get("channel_id", "unknown")
            violation_type = event_data.get("violation_type", "unknown")
            video_path = event_data.get("video_path")

            logger.info(f"提交违规事件到异步队列: {channel_id} - {violation_type}")

            # 生成对象名
            timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
            object_name = f"{channel_id}/{violation_type}_{timestamp_str}.mp4"

            # 1. 提交MinIO上传任务(高优先级)
            if video_path and os.path.exists(video_path):
                self.async_queue.submit_minio_upload(
                    video_path=video_path,
                    object_name=object_name,
                    metadata=event_data,
                    priority=StorageTaskPriority.HIGH,
                )

            # 2. 提交RabbitMQ发送任务(高优先级)
            violation_id = str(uuid7())
            message = {
                "violation_id": violation_id,
                "violation_type": violation_type,
                "message_type": "violation_detected",
                "violation_date": datetime.fromtimestamp(
                    event_data.get("event_timestamp", time.time())
                ).strftime("%Y-%m-%d %H:%M:%S"),
                "file_name": object_name,
                "bucket": self.minio_config.get("minio_bucket_name", "violations"),
            }

            self.async_queue.submit_rabbitmq_message(
                message=message, priority=StorageTaskPriority.HIGH
            )

            # 3. 提交AI分析任务(低优先级,异步执行)
            if self.enable_ai_analysis and video_path:
                self.async_queue.submit_ai_analysis(
                    video_path=video_path,
                    violation_type=violation_type,
                    event_data={
                        **event_data,
                        "object_name": object_name,
                    },
                    priority=StorageTaskPriority.LOW,
                )

            logger.info(f"✅ 违规事件已提交到异步队列: {violation_id}")
            return True

        except Exception as e:
            logger.error(f"提交违规事件失败: {e}", exc_info=True)
            return False

    def get_queue_stats(self) -> Dict[str, Any]:
        """获取队列统计信息"""
        if self.async_queue:
            return self.async_queue.get_stats()
        return {}

    def stop(self):
        """停止存储管理器"""
        logger.info("停止优化的存储管理器...")

        # 停止异步队列
        if self.async_queue:
            self.async_queue.stop(wait_timeout=60.0)

        # 关闭连接
        if self.rabbitmq_publisher:
            self.rabbitmq_publisher.close()

        logger.info("✅ 优化的存储管理器已停止")

    def health_check(self) -> Dict[str, bool]:
        """
        健康检查

        Returns:
            健康状态字典
        """
        status = {
            "minio": False,
            "rabbitmq": False,
            "queue": False,
        }

        if self.minio_manager:
            status["minio"] = self.minio_manager.health_check()

        if self.rabbitmq_publisher:
            status["rabbitmq"] = self.rabbitmq_publisher.health_check()

        if self.async_queue:
            stats = self.async_queue.get_stats()
            # 队列健康:未丢弃过多任务
            total = stats.get("submitted", 0)
            dropped = stats.get("dropped", 0)
            status["queue"] = total == 0 or (dropped / total) < 0.1

        return status
