"""
测试MinIO和RabbitMQ连接
"""

import logging

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def test_minio():
    """测试MinIO连接"""
    logger.info("=" * 60)
    logger.info("测试MinIO连接")
    logger.info("=" * 60)

    try:
        from storage.minio_storage import MinIOStorageManager

        # 创建MinIO管理器
        minio_manager = MinIOStorageManager(
            endpoint='localhost:9000',
            access_key='admin',
            secret_key='adminpassword',
            bucket_name='violations',
            secure=False
        )

        # 连接
        logger.info("正在连接MinIO...")
        if minio_manager.connect():
            logger.info("✅ MinIO连接成功!")

            # 健康检查
            if minio_manager.health_check():
                logger.info("✅ MinIO健康检查通过!")
            else:
                logger.warning("⚠️ MinIO健康检查失败")

            return True
        else:
            logger.error("❌ MinIO连接失败")
            logger.info("提示: 请检查MinIO服务是否启动")
            logger.info("启动命令: docker run -p 9000:9000 -p 9001:9001 minio/minio server /data --console-address ':9001'")
            return False

    except Exception as e:
        logger.error(f"❌ MinIO测试异常: {e}", exc_info=True)
        return False


def test_rabbitmq():
    """测试RabbitMQ连接"""
    logger.info("=" * 60)
    logger.info("测试RabbitMQ连接")
    logger.info("=" * 60)

    try:
        from storage.rabbitmq_publisher import RabbitMQPublisher

        # 创建RabbitMQ发布器
        rabbitmq_publisher = RabbitMQPublisher(
            host='localhost',
            port=5672,
            username='admin',
            password='adminpassword',
            queue='violations',
            virtual_host='/',
            exchange='',
            max_retries=3,
            retry_delay=2,
            enable_async=True
        )

        # 连接
        logger.info("正在连接RabbitMQ...")
        if rabbitmq_publisher.connect():
            logger.info("✅ RabbitMQ连接成功!")

            # 健康检查
            if rabbitmq_publisher.health_check():
                logger.info("✅ RabbitMQ健康检查通过!")
            else:
                logger.warning("⚠️ RabbitMQ健康检查失败")

            # 关闭连接
            rabbitmq_publisher.close()
            return True
        else:
            logger.error("❌ RabbitMQ连接失败")
            logger.info("提示: 请检查RabbitMQ服务是否启动")
            logger.info("启动命令: docker run -p 5672:5672 -p 15672:15672 rabbitmq:3-management")
            return False

    except Exception as e:
        logger.error(f"❌ RabbitMQ测试异常: {e}", exc_info=True)
        return False


def test_storage_manager():
    """测试StorageManager"""
    logger.info("=" * 60)
    logger.info("测试StorageManager")
    logger.info("=" * 60)

    try:
        from storage.storage_manager import StorageManager

        # 创建配置
        minio_config = {
            'minio_endpoint': 'localhost:9000',
            'minio_access_key': 'admin',
            'minio_secret_key': 'adminpassword',
            'minio_bucket_name': 'violations',
            'minio_secure': False
        }

        rabbitmq_config = {
            'rabbitmq_host': 'localhost',
            'rabbitmq_port': 5672,
            'rabbitmq_username': 'admin',
            'rabbitmq_password': 'adminpassword',
            'rabbitmq_queue': 'violations',
            'rabbitmq_exchange': '',
            'rabbitmq_virtual_host': '/',
            'message_max_retries': 3,
            'message_retry_delay': 2
        }

        # 创建存储管理器
        storage_manager = StorageManager(minio_config, rabbitmq_config)

        # 启动
        logger.info("正在启动StorageManager...")
        if storage_manager.start():
            logger.info("✅ StorageManager启动成功!")

            # 健康检查
            health = storage_manager.health_check()
            logger.info(f"健康状态: {health}")

            # 停止
            storage_manager.stop()
            return True
        else:
            logger.error("❌ StorageManager启动失败")
            return False

    except Exception as e:
        logger.error(f"❌ StorageManager测试异常: {e}", exc_info=True)
        return False


if __name__ == "__main__":
    import sys

    logger.info("开始测试存储服务...")

    # 测试MinIO
    minio_ok = test_minio()
    logger.info("")

    # 测试RabbitMQ
    rabbitmq_ok = test_rabbitmq()
    logger.info("")

    # 测试StorageManager
    storage_ok = test_storage_manager()
    logger.info("")

    # 总结
    logger.info("=" * 60)
    logger.info("测试总结")
    logger.info("=" * 60)
    logger.info(f"MinIO: {'✅ 通过' if minio_ok else '❌ 失败'}")
    logger.info(f"RabbitMQ: {'✅ 通过' if rabbitmq_ok else '❌ 失败'}")
    logger.info(f"StorageManager: {'✅ 通过' if storage_ok else '❌ 失败'}")

    if minio_ok and rabbitmq_ok and storage_ok:
        logger.info("\n🎉 所有测试通过!")
        sys.exit(0)
    else:
        logger.warning("\n⚠️ 部分测试失败,请检查服务配置")
        sys.exit(1)
