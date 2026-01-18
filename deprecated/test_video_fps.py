"""
测试违规视频保存的fps是否正确
"""

import sys
import io
import time

# 修复Windows控制台编码问题
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from config.multi_channel_config_manager import MultiChannelConfigManager
from core.multi_channel_engine import MultiChannelMonitorEngine

def test_video_fps():
    """测试违规视频fps"""
    print("=" * 70)
    print("测试违规视频保存fps")
    print("=" * 70)
    print()

    # 加载配置
    print("加载配置...")
    config_manager = MultiChannelConfigManager()
    config = config_manager.load_config()

    if not config:
        print("❌ 配置加载失败")
        return

    print(f"✅ 配置已加载, 通道数量: {len(config.channels)}")
    print()

    # 创建引擎
    print("创建多通道监控引擎...")
    engine = MultiChannelMonitorEngine(config)

    # 初始化
    print("初始化引擎...")
    if not engine.initialize():
        print("❌ 引擎初始化失败")
        return

    print("✅ 引擎初始化成功")
    print()

    # 获取视频源fps
    print("检查视频源fps...")
    for monitor in engine.channel_monitors.values():
        video_fps = monitor.video_input.get_fps()
        print(f"通道 {monitor.channel_id}: 视频源原始fps = {video_fps:.2f}")
    print()

    # 启动监控
    print("启动监控 (等待15秒以触发违规)...")
    engine.start()

    # 等待15秒
    time.sleep(15)

    # 获取统计
    stats = engine.get_all_stats()
    print()
    print("=" * 70)
    print("监控统计")
    print("=" * 70)
    for stat in stats:
        print(f"通道 {stat['channel_id']}: 处理 {stat['frame_count']} 帧")
    print()

    # 停止监控
    print("停止监控...")
    engine.stop()
    print("✅ 监控已停止")
    print()

    print("=" * 70)
    print("测试完成")
    print("=" * 70)
    print()
    print("请检查MinIO中上传的违规视频:")
    print("1. 视频应该以原始视频fps(约57fps)保存")
    print("2. 播放速度应该与原始视频一致")
    print("3. 如果视频播放过快,说明fps设置错误")


if __name__ == "__main__":
    test_video_fps()
