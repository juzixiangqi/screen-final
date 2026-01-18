"""
测试真实的违规视频生成
使用实际的测试视频文件来验证违规检测和存储
"""

import logging
import time
import sys
import numpy as np
import cv2

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def test_real_video_frames():
    """使用真实视频帧测试违规处理"""
    logger.info("=" * 60)
    logger.info("测试真实视频帧的违规处理")
    logger.info("=" * 60)

    try:
        from storage.storage_manager import StorageManager
        from config.multi_channel_config_manager import MultiChannelConfigManager

        # 1. 加载配置
        logger.info("1. 加载配置...")
        config_manager = MultiChannelConfigManager()
        config = config_manager.load_config()

        # 2. 初始化StorageManager
        logger.info("2. 初始化StorageManager...")
        minio_config = {
            'minio_endpoint': config.common.minio_endpoint,
            'minio_access_key': config.common.minio_access_key,
            'minio_secret_key': config.common.minio_secret_key,
            'minio_bucket_name': config.common.minio_bucket_name,
            'minio_secure': config.common.minio_secure
        }

        rabbitmq_config = {
            'rabbitmq_host': config.common.rabbitmq_host,
            'rabbitmq_port': config.common.rabbitmq_port,
            'rabbitmq_username': config.common.rabbitmq_username,
            'rabbitmq_password': config.common.rabbitmq_password,
            'rabbitmq_queue': config.common.rabbitmq_queue,
            'rabbitmq_exchange': config.common.rabbitmq_exchange,
            'rabbitmq_virtual_host': config.common.rabbitmq_virtual_host,
            'message_max_retries': config.common.message_max_retries,
            'message_retry_delay': config.common.message_retry_delay
        }

        storage_manager = StorageManager(minio_config, rabbitmq_config)

        if not storage_manager.start():
            logger.error("❌ StorageManager启动失败")
            return False

        logger.info("✅ StorageManager启动成功")

        # 3. 从测试视频读取真实帧
        logger.info("\n3. 从测试视频读取真实帧...")
        test_video_path = "data/video/666.mp4"

        cap = cv2.VideoCapture(test_video_path)
        if not cap.isOpened():
            logger.error(f"❌ 无法打开测试视频: {test_video_path}")
            return False

        # 读取30帧
        real_frames = []
        frame_count = 0
        while frame_count < 30:
            ret, frame = cap.read()
            if not ret:
                break

            # 调整大小(如果需要)
            frame = cv2.resize(frame, (640, 480))

            # 添加违规标注
            cv2.rectangle(frame, (200, 200), (440, 400), (0, 0, 255), 2)  # 红色框标记违规
            cv2.putText(frame, "VIOLATION", (230, 300),
                       cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)

            real_frames.append(frame)
            frame_count += 1

        cap.release()

        if not real_frames:
            logger.error("❌ 未能读取任何帧")
            return False

        logger.info(f"✅ 从视频读取了 {len(real_frames)} 帧")

        # 4. 创建违规事件
        logger.info("\n4. 创建违规事件...")
        violation_event = {
            'channel_id': 'channel_1',
            'door_id': 'door_1',
            'violation_type': 'reverse_entry',
            'frames': real_frames,  # numpy数组格式
            'fps': 30.0,
            'timestamp': time.time()
        }

        logger.info("✅ 违规事件创建成功:")
        logger.info(f"   - 通道ID: {violation_event['channel_id']}")
        logger.info(f"   - 门ID: {violation_event['door_id']}")
        logger.info(f"   - 违规类型: {violation_event['violation_type']}")
        logger.info(f"   - 帧数: {len(violation_event['frames'])}")
        logger.info(f"   - 帧格式: {violation_event['frames'][0].shape}")
        logger.info(f"   - 帧数据类型: {violation_event['frames'][0].dtype}")

        # 5. 处理违规事件
        logger.info("\n5. 处理违规事件...")
        logger.info("正在保存视频、上传MinIO、发送RabbitMQ消息...")

        success = storage_manager.handle_violation_event(violation_event)

        if success:
            logger.info("✅ 违规事件处理成功!")
            logger.info("   - 视频已保存到临时文件")
            logger.info("   - 视频已上传到MinIO")
            logger.info("   - 消息已发送到RabbitMQ")
        else:
            logger.error("❌ 违规事件处理失败")
            return False

        # 6. 等待异步消息发送完成
        logger.info("\n6. 等待异步消息发送...")
        time.sleep(2)

        # 7. 验证MinIO中的视频
        logger.info("\n7. 验证MinIO中的视频...")
        objects = storage_manager.minio_manager._client.list_objects('violations', recursive=True)

        latest_video = None
        for obj in objects:
            if 'channel_1' in obj.object_name:
                latest_video = obj.object_name
                logger.info(f"✅ 找到视频: {latest_video}")
                logger.info(f"   大小: {obj.size} bytes")

                # 生成预签名URL
                url = storage_manager.minio_manager.get_presigned_url(latest_video, expires=3600)
                logger.info(f"   预签名URL: {url[:80]}...")
                break

        if not latest_video:
            logger.warning("⚠️ 未找到上传的视频")
            return False

        # 8. 停止StorageManager
        logger.info("\n8. 停止StorageManager...")
        storage_manager.stop()
        logger.info("✅ StorageManager已停止")

        logger.info("\n" + "=" * 60)
        logger.info("🎉 真实视频测试成功!")
        logger.info("=" * 60)
        logger.info("\n提示: 可以通过预签名URL查看上传的视频")
        return True

    except Exception as e:
        logger.error(f"❌ 测试异常: {e}", exc_info=True)
        return False


if __name__ == "__main__":
    logger.info("开始测试真实视频帧的违规处理...\n")

    success = test_real_video_frames()

    if success:
        logger.info("\n✅ 测试通过! 真实视频已成功上传到MinIO")
        sys.exit(0)
    else:
        logger.error("\n❌ 测试失败")
        sys.exit(1)
