"""
测试完整的违规检测流程
包括检测、存储、MinIO上传、RabbitMQ消息发送
"""

import logging
import time
import sys

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def test_full_pipeline():
    """测试完整的违规检测流程"""
    logger.info("=" * 60)
    logger.info("测试完整的违规检测流程")
    logger.info("=" * 60)

    try:
        # 1. 加载配置
        logger.info("1. 加载配置...")
        from config.multi_channel_config_manager import MultiChannelConfigManager
        config_manager = MultiChannelConfigManager()
        config = config_manager.load_config()

        if not config:
            logger.error("❌ 配置加载失败")
            return False

        logger.info("✅ 配置加载成功")
        logger.info(f"   - 通道数量: {len(config.channels)}")
        logger.info(f"   - 启用通道: {len([c for c in config.channels if c.enabled])}")
        logger.info(f"   - 违规规则: {len(config.common.violation_rules)}")

        # 2. 初始化StorageManager
        logger.info("\n2. 初始化StorageManager...")
        from storage.storage_manager import StorageManager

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

        # 3. 创建测试违规事件
        logger.info("\n3. 创建测试违规事件...")
        import numpy as np
        import cv2

        # 创建测试视频帧
        test_frames = []
        for i in range(30):  # 30帧 (约1秒)
            frame = np.zeros((480, 640, 3), dtype=np.uint8)

            # 绘制模拟违规场景
            cv2.rectangle(frame, (200, 200), (440, 400), (0, 255, 0), 2)  # 模拟检测区域
            cv2.putText(frame, f"Test Frame {i}", (50, 50),
                       cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
            cv2.putText(frame, "Reverse Entry Violation", (50, 100),
                       cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)

            test_frames.append(frame)

        logger.info(f"✅ 创建了 {len(test_frames)} 个测试帧")

        # 4. 创建违规事件
        violation_event = {
            'channel_id': 'test_channel',
            'door_id': 'test_door',
            'violation_type': 'reverse_entry',
            'frames': test_frames,
            'fps': 30.0,
            'timestamp': time.time()
        }

        logger.info("✅ 创建违规事件:")
        logger.info(f"   - 通道ID: {violation_event['channel_id']}")
        logger.info(f"   - 门ID: {violation_event['door_id']}")
        logger.info(f"   - 违规类型: {violation_event['violation_type']}")
        logger.info(f"   - 帧数: {len(violation_event['frames'])}")
        logger.info(f"   - 帧率: {violation_event['fps']}")

        # 5. 处理违规事件
        logger.info("\n4. 处理违规事件...")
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
        logger.info("\n5. 等待异步消息发送...")
        time.sleep(2)

        # 7. 健康检查
        logger.info("\n6. 健康检查...")
        health = storage_manager.health_check()
        logger.info(f"健康状态: {health}")

        # 8. 停止StorageManager
        logger.info("\n7. 停止StorageManager...")
        storage_manager.stop()
        logger.info("✅ StorageManager已停止")

        logger.info("\n" + "=" * 60)
        logger.info("🎉 完整流程测试成功!")
        logger.info("=" * 60)
        return True

    except Exception as e:
        logger.error(f"❌ 测试异常: {e}", exc_info=True)
        return False


def test_ipc_violation_event():
    """测试IPC违规事件传递"""
    logger.info("=" * 60)
    logger.info("测试IPC违规事件传递")
    logger.info("=" * 60)

    try:
        from core.ipc_handler import IPCHandler, IPCMessage
        import numpy as np

        # 创建IPC处理器
        ipc = IPCHandler("test_channel")
        logger.info("✅ IPC处理器创建成功")

        # 创建测试帧
        test_frames = []
        for i in range(10):
            frame = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
            test_frames.append(frame)

        logger.info(f"✅ 创建了 {len(test_frames)} 个测试帧")

        # 发送违规事件
        logger.info("发送违规事件到IPC...")
        ipc.report_violation_event(
            door_id="test_door",
            violation_type="reverse_entry",
            frames=test_frames,
            fps=30.0,
            timestamp=time.time()
        )
        logger.info("✅ 违规事件已发送")

        # 接收违规事件
        logger.info("从IPC接收违规事件...")
        report = ipc.get_status_report(timeout=1.0)

        if report:
            logger.info("✅ 收到违规事件:")
            logger.info(f"   - 类型: {report['type']}")
            logger.info(f"   - 通道ID: {report['channel_id']}")
            logger.info(f"   - 门ID: {report['data']['door_id']}")
            logger.info(f"   - 违规类型: {report['data']['violation_type']}")
            logger.info(f"   - 帧数: {len(report['data']['frames'])}")
        else:
            logger.error("❌ 未收到违规事件")
            return False

        # 清理
        ipc.cleanup()
        logger.info("✅ IPC资源已清理")

        logger.info("\n" + "=" * 60)
        logger.info("🎉 IPC违规事件传递测试成功!")
        logger.info("=" * 60)
        return True

    except Exception as e:
        logger.error(f"❌ 测试异常: {e}", exc_info=True)
        return False


if __name__ == "__main__":
    logger.info("开始测试完整的违规检测流程...\n")

    # 测试IPC违规事件传递
    ipc_ok = test_ipc_violation_event()
    logger.info("\n")

    # 测试完整流程
    pipeline_ok = test_full_pipeline()
    logger.info("\n")

    # 总结
    logger.info("=" * 60)
    logger.info("测试总结")
    logger.info("=" * 60)
    logger.info(f"IPC违规事件传递: {'✅ 通过' if ipc_ok else '❌ 失败'}")
    logger.info(f"完整违规流程: {'✅ 通过' if pipeline_ok else '❌ 失败'}")

    if ipc_ok and pipeline_ok:
        logger.info("\n🎉 所有测试通过!")
        logger.info("\n系统已准备就绪,可以开始监控!")
        sys.exit(0)
    else:
        logger.warning("\n⚠️ 部分测试失败")
        sys.exit(1)
