"""
测试IPC状态报告功能
"""

import logging
import time
import multiprocessing

logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(process)d - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def worker_process(ipc_handler):
    """Worker进程:发送状态报告"""
    logger.info("Worker进程启动")

    for i in range(5):
        # 发送状态报告
        from core.ipc_handler import IPCStatus
        status = IPCStatus("test_channel")
        status.is_running = True
        status.frame_count = i * 10
        status.fps = 30.0

        logger.info(f"发送状态报告 {i+1}/5")
        ipc_handler.report_status(status)

        time.sleep(1)

    logger.info("Worker进程退出")


def main():
    """主进程:接收状态报告"""
    from core.ipc_handler import IPCHandler

    logger.info("创建IPC处理器")
    ipc = IPCHandler("test_channel")

    # 启动Worker进程
    logger.info("启动Worker进程")
    worker = multiprocessing.Process(target=worker_process, args=(ipc,))
    worker.start()

    # 收集状态报告
    logger.info("开始收集状态报告...")
    received_count = 0

    start_time = time.time()
    timeout = 10  # 10秒超时

    while time.time() - start_time < timeout:
        report = ipc.get_status_report(timeout=0.5)
        if report:
            received_count += 1
            logger.info(f"✅ 收到状态报告 {received_count}: {report['data']}")
        else:
            logger.debug("未收到状态报告,继续等待...")

        if received_count >= 5:
            logger.info("✅ 已收到所有5个状态报告")
            break

    # 等待Worker进程结束
    worker.join(timeout=2)

    logger.info(f"总共收到 {received_count} 个状态报告")

    if received_count == 5:
        logger.info("✅ IPC状态报告测试成功!")
        return True
    else:
        logger.error(f"❌ IPC状态报告测试失败! 期望5个,实际收到{received_count}个")
        return False


if __name__ == "__main__":
    import sys

    success = main()
    sys.exit(0 if success else 1)
