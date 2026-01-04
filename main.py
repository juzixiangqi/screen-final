#!/usr/bin/env python3
"""
YOLO安防违规监控平台 - 主入口

命令说明:
  python main.py run         - 启动监控系统（命令行模式）
  python main.py run --web   - 启动监控系统并开启Web界面
  python main.py init        - 强制重新初始化配置
  python main.py test --video <path>  - 使用本地视频测试
  python main.py config --show   - 显示当前配置
"""

import sys
import argparse
import logging
from pathlib import Path

from config.config_manager import ConfigManager
from core.monitor_engine import MonitorEngine
from web.app import run_web_server


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def run_command(args):
    """运行监控系统"""
    config_manager = ConfigManager()

    if args.web:
        # Web模式：启动Web服务器
        # Web服务器会自己检查配置文件是否存在，并跳转到对应页面
        logger.info("启动Web界面模式...")

        # 如果配置文件存在，加载配置以获取端口号
        if config_manager.config_exists():
            try:
                config_manager.load_config()
                config = config_manager.get_config()
                host = config.web_host
                port = config.web_port
            except Exception as e:
                logger.warning(f"配置加载失败，使用默认端口: {e}")
                host = '127.0.0.1'
                port = 8080
        else:
            # 配置文件不存在，使用默认端口
            logger.info("配置文件不存在，将进入初始化页面")
            host = '127.0.0.1'
            port = 8080

        run_web_server(host=host, port=port)
    else:
        # 命令行模式：需要配置文件
        # 检查配置文件是否存在
        if not config_manager.config_exists():
            logger.error("配置文件不存在，请先运行初始化或通过Web界面配置")
            logger.info("运行 'python main.py run --web' 启动Web界面进行配置")
            return

        # 加载配置
        try:
            config_manager.load_config()
        except Exception as e:
            logger.error(f"配置文件加载失败: {e}")
            return

        # 直接运行监控引擎
        logger.info("启动命令行模式...")
        monitor_engine = MonitorEngine(config_manager)
        monitor_engine.run()


def init_command(args):
    """强制重新初始化"""
    logger.info("开始重新初始化...")
    logger.info("请访问Web界面进行配置: http://localhost:8080/init")
    logger.info("启动Web服务器...")
    run_web_server()


def test_command(args):
    """测试模式"""
    if not args.video:
        logger.error("请指定测试视频路径: --video <path>")
        return
    
    logger.info(f"使用测试视频: {args.video}")
    
    config_manager = ConfigManager()
    
    if not config_manager.config_exists():
        logger.error("配置文件不存在，请先初始化")
        return
    
    # 加载配置
    config = config_manager.load_config()
    
    # 临时修改视频源为测试视频
    original_source = config.video_source.path
    config.video_source.type = 'file'
    config.video_source.path = args.video
    config_manager.save_config(config)
    
    # 运行监控
    logger.info("开始测试检测效果...")
    monitor_engine = MonitorEngine(config_manager)
    try:
        monitor_engine.run()
    finally:
        # 恢复原始配置
        config.video_source.path = original_source
        config_manager.save_config(config)
        logger.info("测试完成，配置已恢复")


def config_command(args):
    """显示配置"""
    config_manager = ConfigManager()
    
    if not config_manager.config_exists():
        logger.info("配置文件不存在")
        return
    
    config = config_manager.load_config()
    
    print("\n=" * 50)
    print("系统配置信息")
    print("=" * 50)
    print(f"视频源类型: {config.video_source.type}")
    print(f"视频源路径: {config.video_source.path}")
    print(f"模型路径: {config.model_path}")
    print(f"违规视频存储: {config.violation_video_path}")
    print(f"检测置信度: {config.detection_confidence}")
    print(f"检测帧率: {config.detection_fps}")
    print(f"缓冲时长: {config.buffer_duration}秒")
    print(f"\n门数量: {len(config.doors)}")
    for door in config.doors:
        print(f"  - {door.door_name} ({door.door_id})")
    print("\n启用的违规规则:")
    for rule in config.violation_rules:
        if rule.enabled:
            print(f"  - {rule.rule_name}")
    print("=" * 50 + "\n")


def main():
    parser = argparse.ArgumentParser(
        description='YOLO安防违规监控平台',
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    
    subparsers = parser.add_subparsers(dest='command', help='命令')
    
    # run命令
    run_parser = subparsers.add_parser('run', help='启动监控系统')
    run_parser.add_argument('--web', action='store_true', help='开启Web界面')
    
    # init命令
    init_parser = subparsers.add_parser('init', help='重新初始化配置')
    
    # test命令
    test_parser = subparsers.add_parser('test', help='测试模式')
    test_parser.add_argument('--video', type=str, help='测试视频路径')
    
    # config命令
    config_parser = subparsers.add_parser('config', help='配置管理')
    config_parser.add_argument('--show', action='store_true', help='显示当前配置')
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return
    
    # 执行对应命令
    if args.command == 'run':
        run_command(args)
    elif args.command == 'init':
        init_command(args)
    elif args.command == 'test':
        test_command(args)
    elif args.command == 'config':
        if args.show:
            config_command(args)
        else:
            config_parser.print_help()


if __name__ == '__main__':
    main()
