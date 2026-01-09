"""
多进程架构主程序入口
使用多进程替代线程池,绕过GIL限制
"""

import multiprocessing
import logging
import sys
import signal
import time
from pathlib import Path

# 添加项目根目录到Python路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from config.multi_channel_config_manager import MultiChannelConfigManager
from core.multi_process_manager import MultiProcessManager


# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - [%(name)s] - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('logs/multi_process.log', encoding='utf-8')
    ]
)

logger = logging.getLogger(__name__)


def setup_signal_handlers(manager: MultiProcessManager):
    """设置信号处理器"""

    def signal_handler(signum, frame):
        """信号处理函数"""
        logger.info(f"收到信号: {signum}")
        if signum in (signal.SIGINT, signal.SIGTERM):
            logger.info("正在停止多进程管理器...")
            manager.stop_all_workers()
            sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)


def print_banner():
    """打印横幅"""
    banner = """
╔═══════════════════════════════════════════════════════════╗
║         YOLO安防违规检测系统 - 多进程版本                ║
║         Multi-Process Architecture v1.0                   ║
║                                                           ║
║         特性:                                              ║
║         • 8路通道并行处理(独立进程)                        ║
║         • 绕过GIL限制,GPU利用率提升8倍                    ║
║         • 高精度帧率控制(本地视频)                         ║
║         • 最新帧优先模式(摄像头)                           ║
║         • 进程崩溃自动重启                                 ║
╚═══════════════════════════════════════════════════════════╝
    """
    print(banner)


def print_system_info():
    """打印系统信息"""
    import platform
    import psutil

    logger.info(f"系统信息:")
    logger.info(f"  操作系统: {platform.system()} {platform.release()}")
    logger.info(f"  Python版本: {sys.version}")
    logger.info(f"  CPU核心数: {psutil.cpu_count(logical=False)} 物理核心")
    logger.info(f"  CPU线程数: {psutil.cpu_count(logical=True)} 逻辑线程")
    logger.info(f"  内存总量: {psutil.virtual_memory().total / (1024**3):.2f} GB")

    # GPU信息
    try:
        import torch
        if torch.cuda.is_available():
            gpu_count = torch.cuda.device_count()
            logger.info(f"  GPU数量: {gpu_count}")
            for i in range(gpu_count):
                gpu_name = torch.cuda.get_device_name(i)
                gpu_memory = torch.cuda.get_device_properties(i).total_memory / (1024**3)
                logger.info(f"    GPU {i}: {gpu_name} ({gpu_memory:.2f} GB)")
        else:
            logger.info(f"  GPU: 不可用(CPU模式)")
    except ImportError:
        logger.info(f"  GPU: 未安装PyTorch")


def print_worker_status(manager: MultiProcessManager):
    """打印Worker状态"""
    stats = manager.get_all_stats()

    print("\n" + "="*60)
    print(f"{'通道ID':<15} {'运行中':<8} {'帧数':<10} {'违规':<8} {'FPS':<8}")
    print("="*60)

    for stat in stats:
        channel_id = stat['channel_id']
        is_running = '✅' if stat['is_running'] else '❌'
        frame_count = stat['frame_count']
        violation_count = stat['violation_count']
        fps = stat['fps']

        print(f"{channel_id:<15} {is_running:<8} {frame_count:<10} {violation_count:<8} {fps:<8.2f}")

    print("="*60)
    print(f"活跃Worker数: {manager.get_active_worker_count()}/{len(manager.workers)}")
    print()


def main():
    """主函数"""
    print_banner()
    print_system_info()

    # Windows多进程支持
    if sys.platform == 'win32':
        multiprocessing.freeze_support()

    # 加载配置
    logger.info("加载配置文件...")
    config_manager = MultiChannelConfigManager()

    if not config_manager.config_exists():
        logger.error("配置文件不存在,请先运行初始化")
        logger.info("提示: python main_multi.py init")
        return 1

    config = config_manager.load_config()
    if not config:
        logger.error("加载配置失败")
        return 1

    logger.info(f"✅ 配置已加载, 通道数量: {len(config.channels)}")

    # 打印通道信息
    enabled_channels = [ch for ch in config.channels if ch.enabled]
    logger.info(f"启用的通道: {len(enabled_channels)}")
    for ch in enabled_channels:
        logger.info(f"  - {ch.channel_id}: {ch.channel_name} ({ch.video_source.path})")

    # 创建多进程管理器
    logger.info("初始化多进程管理器...")
    manager = MultiProcessManager(config)

    # 设置信号处理器
    setup_signal_handlers(manager)

    # 启动所有Worker
    logger.info("启动所有Worker进程...")
    if not manager.start_all_workers():
        logger.error("启动Worker失败")
        return 1

    logger.info("✅ 所有Worker已启动")

    # 主循环: 定期打印状态
    try:
        logger.info("进入主循环...")
        last_stats_time = time.time()
        stats_interval = 10  # 每10秒打印一次状态

        while manager.is_running:
            time.sleep(1)

            # 定期打印状态
            if time.time() - last_stats_time >= stats_interval:
                print_worker_status(manager)
                last_stats_time = time.time()

    except KeyboardInterrupt:
        logger.info("收到键盘中断")
    except Exception as e:
        logger.error(f"主循环异常: {e}", exc_info=True)
    finally:
        # 停止所有Worker
        logger.info("正在停止...")
        manager.stop_all_workers()
        logger.info("✅ 已停止")

    return 0


if __name__ == "__main__":
    # 创建日志目录
    Path("logs").mkdir(exist_ok=True)

    # 运行主程序
    exit_code = main()
    sys.exit(exit_code)
