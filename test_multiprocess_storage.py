"""
测试多进程架构下的MinIO和RabbitMQ存储
"""

import logging
import time
import numpy as np
import cv2

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def test_storage_manager():
    """测试存储管理器"""
    from storage.storage_manager import StorageManager

    logger.info("=" * 60)
    logger.info("测试存储管理器")
    logger.info("=" * 60)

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
        'rabbitmq_exchange': 'vision.test',
        'rabbitmq_virtual_host': '/',
        'message_max_retries': 3,
        'message_retry_delay': 2
    }

    # 初始化存储管理器(禁用AI分析以便快速测试)
    storage_manager = StorageManager(
        minio_config,
        rabbitmq_config,
        enable_ai_analysis=False,
        ai_analysis_frames=5,
        glm_api_key=""
    )

    # 启动存储管理器
    logger.info("启动存储管理器...")
    if not storage_manager.start():
        logger.error("存储管理器启动失败")
        return

    # 健康检查
    health = storage_manager.health_check()
    logger.info(f"健康检查: {health}")

    # 创建测试视频帧
    logger.info("创建测试视频帧...")
    test_frames = []
    for i in range(30):  # 30帧
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        # 绘制帧号
        cv2.putText(frame, f"Frame {i}", (50, 240),
                   cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 255, 0), 3)
        test_frames.append(frame)

    # 创建违规事件
    violation_event = {
        'channel_id': 'test_channel',
        'door_id': 'test_door',
        'violation_type': 'multi_person',
        'frames': test_frames,
        'fps': 30.0,
        'timestamp': time.time()
    }

    # 处理违规事件
    logger.info("处理违规事件...")
    success = storage_manager.handle_violation_event(violation_event)

    if success:
        logger.info("✅ 违规事件处理成功")
    else:
        logger.error("❌ 违规事件处理失败")

    # 停止存储管理器
    logger.info("停止存储管理器...")
    storage_manager.stop()

    logger.info("=" * 60)
    logger.info("测试完成")
    logger.info("=" * 60)


def test_ipc_violation_event():
    """测试IPC违规事件传递"""
    from core.ipc_handler import IPCHandler, IPCMessage

    logger.info("=" * 60)
    logger.info("测试IPC违规事件传递")
    logger.info("=" * 60)

    # 创建IPC处理器
    ipc = IPCHandler("test_channel")

    # 创建测试帧
    test_frames = []
    for i in range(10):
        frame = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
        test_frames.append(frame)

    # 发送违规事件
    logger.info("发送违规事件...")
    ipc.report_violation_event(
        door_id="test_door",
        violation_type="multi_person",
        frames=test_frames,
        fps=30.0,
        timestamp=time.time()
    )

    # 接收违规事件
    logger.info("接收违规事件...")
    report = ipc.get_status_report(timeout=1.0)

    if report:
        logger.info(f"✅ 收到违规事件: {report['type']}")
        logger.info(f"   channel_id: {report['channel_id']}")
        logger.info(f"   door_id: {report['data']['door_id']}")
        logger.info(f"   violation_type: {report['data']['violation_type']}")
        logger.info(f"   frames: {len(report['data']['frames'])}帧")
    else:
        logger.error("❌ 未收到违规事件")

    # 清理
    ipc.cleanup()

    logger.info("=" * 60)
    logger.info("测试完成")
    logger.info("=" * 60)


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        test_name = sys.argv[1]
        if test_name == "storage":
            test_storage_manager()
        elif test_name == "ipc":
            test_ipc_violation_event()
        else:
            logger.error(f"未知测试: {test_name}")
            logger.info("可用测试: storage, ipc")
    else:
        # 运行所有测试
        logger.info("运行所有测试...")
        test_ipc_violation_event()
        logger.info("")
        test_storage_manager()
