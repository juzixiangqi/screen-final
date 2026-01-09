"""
存储与消息队列集成模块
包含MinIO对象存储和RabbitMQ消息队列
"""

from .minio_storage import MinIOStorageManager
from .rabbitmq_publisher import RabbitMQPublisher

__all__ = ['MinIOStorageManager', 'RabbitMQPublisher']
