"""
验证MinIO上传和RabbitMQ消息
"""

import logging
import json

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def verify_minio():
    """验证MinIO中的文件"""
    logger.info("=" * 60)
    logger.info("验证MinIO上传")
    logger.info("=" * 60)

    try:
        from storage.minio_storage import MinIOStorageManager

        # 连接MinIO
        minio_manager = MinIOStorageManager(
            endpoint='localhost:9000',
            access_key='admin',
            secret_key='adminpassword',
            bucket_name='violations',
            secure=False
        )

        if not minio_manager.connect():
            logger.error("❌ MinIO连接失败")
            return False

        # 列出violations存储桶中的所有对象
        logger.info("\n列出violations存储桶中的对象...")
        objects = minio_manager._client.list_objects('violations', recursive=True)

        object_list = []
        for obj in objects:
            object_list.append(obj.object_name)
            logger.info(f"  📄 {obj.object_name} ({obj.size} bytes)")

        if not object_list:
            logger.warning("⚠️ MinIO存储桶为空,没有找到违规视频")
            logger.info("\n提示: 运行测试脚本上传视频:")
            logger.info("  uv run python test_violation_full_pipeline.py")
            return False

        logger.info(f"\n✅ 找到 {len(object_list)} 个文件")

        # 检查测试文件
        test_files = [obj for obj in object_list if 'test_channel' in obj]
        if test_files:
            logger.info(f"\n✅ 找到测试文件: {len(test_files)}个")
            for test_file in test_files:
                logger.info(f"   - {test_file}")

                # 生成预签名URL
                url = minio_manager.get_presigned_url(test_file, expires=3600)
                logger.info(f"   预签名URL: {url[:100]}...")
        else:
            logger.warning("⚠️ 没有找到test_channel的文件")

        return True

    except Exception as e:
        logger.error(f"❌ 验证失败: {e}", exc_info=True)
        return False


def verify_rabbitmq():
    """验证RabbitMQ消息"""
    logger.info("\n" + "=" * 60)
    logger.info("验证RabbitMQ消息")
    logger.info("=" * 60)

    try:
        import pika

        # 连接RabbitMQ
        credentials = pika.PlainCredentials('admin', 'adminpassword')
        parameters = pika.ConnectionParameters(
            host='localhost',
            port=5672,
            virtual_host='/',
            credentials=credentials
        )

        connection = pika.BlockingConnection(parameters)
        channel = connection.channel()

        # 声明队列
        channel.queue_declare(queue='violations', durable=True)

        # 检查队列中的消息数量
        method = channel.queue_declare(queue='violations', durable=True, passive=True)
        message_count = method.method.message_count

        logger.info(f"队列 'violations' 中的消息数量: {message_count}")

        if message_count > 0:
            logger.info("\n读取队列中的消息:")
            for i in range(min(message_count, 5)):  # 最多读取5条
                method_frame, properties, body = channel.basic_get(queue='violations')

                if method_frame:
                    try:
                        message = json.loads(body.decode('utf-8'))
                        logger.info(f"\n  消息 {i+1}:")
                        logger.info(f"    violation_id: {message.get('violation_id')}")
                        logger.info(f"    channel_id: {message.get('channel_id')}")
                        logger.info(f"    door_id: {message.get('door_id')}")
                        logger.info(f"    violation_type: {message.get('violation_type')}")
                        logger.info(f"    timestamp: {message.get('timestamp')}")
                        logger.info(f"    video_url: {message.get('video_url', 'N/A')}")
                    except:
                        logger.info(f"  消息 {i+1}: {body[:200]}...")
                else:
                    break

            logger.info(f"\n✅ 队列中有 {message_count} 条消息")
        else:
            logger.warning("⚠️ 队列为空,没有消息")
            logger.info("\n提示: 运行测试脚本发送消息:")
            logger.info("  uv run python test_violation_full_pipeline.py")

        connection.close()
        return True

    except Exception as e:
        logger.error(f"❌ 验证失败: {e}", exc_info=True)
        return False


if __name__ == "__main__":
    import sys

    logger.info("开始验证MinIO和RabbitMQ...\n")

    # 验证MinIO
    minio_ok = verify_minio()

    # 验证RabbitMQ
    rabbitmq_ok = verify_rabbitmq()

    # 总结
    logger.info("\n" + "=" * 60)
    logger.info("验证总结")
    logger.info("=" * 60)
    logger.info(f"MinIO验证: {'✅ 通过' if minio_ok else '❌ 失败'}")
    logger.info(f"RabbitMQ验证: {'✅ 通过' if rabbitmq_ok else '❌ 失败'}")

    if minio_ok and rabbitmq_ok:
        logger.info("\n🎉 验证通过! MinIO和RabbitMQ都正常工作!")
        sys.exit(0)
    else:
        logger.warning("\n⚠️ 验证失败,请检查配置")
        sys.exit(1)
