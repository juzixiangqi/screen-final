#!/usr/bin/env python3
"""
多通道YOLO安防违规监控平台 - 主入口

命令说明:
  python main_multi.py run         - 启动多通道监控系统（命令行模式）
  python main_multi.py run --web   - 启动多通道监控系统并开启Web界面
  python main_multi.py init        - 强制重新初始化配置
  python main_multi.py test --video <path>  - 使用本地视频测试
  python main_multi.py config --show   - 显示当前配置
"""

import sys
import argparse
import logging
from pathlib import Path

from config.multi_channel_config_manager import MultiChannelConfigManager
from core.multi_channel_engine import MultiChannelMonitorEngine
from web.app import run_web_server


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def run_command(args):
    """运行多通道监控系统"""
    try:
        # 加载多通道配置
        config_manager = MultiChannelConfigManager()
        config = config_manager.load_config()

        if args.web:
            # Web模式：启动Web服务器
            logger.info("启动Web界面模式...")
            host = config.common.web_host
            port = config.common.web_port
            run_web_server(host=host, port=port)
        else:
            # 命令行模式
            logger.info("启动命令行模式...")
            engine = MultiChannelMonitorEngine(config)
            engine.start()
            engine.wait_for_completion()

    except Exception as e:
        logger.error(f"启动失败: {e}", exc_info=True)
        sys.exit(1)


def init_command(args):
    """初始化配置"""
    logger.info("初始化多通道配置...")
    # TODO: 实现配置初始化向导
    logger.info("请手动编辑 config_multi.json 文件")


def test_command(args):
    """测试模式"""
    if not args.video:
        logger.error("请指定测试视频文件: --video <path>")
        sys.exit(1)

    logger.info(f"测试视频: {args.video}")
    # TODO: 实现测试模式


def config_command(args):
    """配置管理"""
    try:
        config_manager = MultiChannelConfigManager()
        config = config_manager.load_config()

        if args.show:
            print("=" * 60)
            print("多通道系统配置")
            print("=" * 60)
            print(f"视频源数量: {len(config.channels)}")
            for channel in config.channels:
                print(f"\n通道: {channel.channel_id}")
                print(f"  名称: {channel.channel_name}")
                print(f"  启用: {channel.enabled}")
                print(f"  视频源: {channel.video_source.path}")
            print("\n公共配置:")
            print(f"  模型路径: {config.common.model_path}")
            print(f"  强制CPU: {config.common.force_cpu}")
            print(f"  检测置信度: {config.common.detection_confidence}")
            print(f"  检测FPS: {config.common.detection_fps}")
            print(f"  YOLO图像尺寸: {config.common.yolo_imgsz}")
            print(f"  Web端口: {config.common.web_port}")
    except Exception as e:
        logger.error(f"配置加载失败: {e}")


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description='多通道YOLO安防违规监控平台')
    subparsers = parser.add_subparsers(dest='command', help='可用命令')

    # run命令
    run_parser = subparsers.add_parser('run', help='运行监控系统')
    run_parser.add_argument('--web', action='store_true', help='启用Web界面')
    run_parser.add_argument('--config', default='config_multi.json', help='配置文件路径')

    # init命令
    init_parser = subparsers.add_parser('init', help='初始化配置')

    # test命令
    test_parser = subparsers.add_parser('test', help='测试模式')
    test_parser.add_argument('--video', help='测试视频文件路径')

    # config命令
    config_parser = subparsers.add_parser('config', help='配置管理')
    config_parser.add_argument('--show', action='store_true', help='显示当前配置')
    config_parser.add_argument('--config', default='config_multi.json', help='配置文件路径')

    args = parser.parse_args()

    if args.command == 'run':
        run_command(args)
    elif args.command == 'init':
        init_command(args)
    elif args.command == 'test':
        test_command(args)
    elif args.command == 'config':
        config_command(args)
    else:
        parser.print_help()


if __name__ == '__main__':
    main()
