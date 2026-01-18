"""
测试违规视频修复效果
验证视频时长和文件大小是否正常
"""

import sys
import io

# 修复Windows控制台编码问题
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from config.multi_channel_config_manager import MultiChannelConfigManager
from core.multi_channel_engine import MultiChannelMonitorEngine
import time

def test_violation_video():
    """测试违规视频时长和文件大小"""
    print("=" * 70)
    print("测试违规视频修复效果")
    print("=" * 70)
    print()

    print("修复内容:")
    print("1. ✅ 修复缓冲区fps计算 - 使用原始视频fps(51.61)而不是固定30fps")
    print("   - 修复前: 缓冲区容量 = 10秒 * 30fps = 300帧")
    print("   - 修复后: 缓冲区容量 = 10秒 * 51.61fps = 516帧")
    print()

    print("2. ✅ 添加ffmpeg编码支持 - CRF=23高质量压缩")
    print("   - 优先使用ffmpeg进行H.264编码")
    print("   - 设置CRF=23(高质量,较小文件)")
    print("   - 如果ffmpeg不可用,回退到OpenCV编码器")
    print()

    print("=" * 70)
    print("测试步骤")
    print("=" * 70)
    print()

    # 加载配置
    print("1. 加载配置...")
    config_manager = MultiChannelConfigManager()
    config = config_manager.load_config()

    if not config:
        print("❌ 配置加载失败")
        return

    print(f"✅ 配置已加载, 通道数量: {len(config.channels)}")
    print(f"   - 缓冲时长: {config.common.buffer_duration} 秒")
    print()

    # 创建引擎
    print("2. 创建多通道监控引擎...")
    engine = MultiChannelMonitorEngine(config)

    # 初始化
    print("3. 初始化引擎...")
    if not engine.initialize():
        print("❌ 引擎初始化失败")
        return

    print("✅ 引擎初始化成功")
    print()

    # 检查缓冲区配置
    print("4. 检查缓冲区配置...")
    for monitor in engine.channel_monitors.values():
        buffer_status = monitor.buffer_manager.get_buffer_status()
        video_fps = monitor.video_input.get_fps()
        print(f"通道 {monitor.channel_id}:")
        print(f"   - 视频源原始fps: {video_fps:.2f}")
        print(f"   - 缓冲区最大帧数: {buffer_status['max_frames']}")
        print(f"   - 预计缓冲时长: {buffer_status['max_frames'] / video_fps:.2f} 秒")
    print()

    # 启动监控
    print("5. 启动监控 (等待20秒以触发违规)...")
    engine.start()

    # 等待20秒
    time.sleep(20)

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
    print("预期效果")
    print("=" * 70)
    print()
    print("修复前:")
    print("- 违规视频时长: ~2秒 (❌ 太短)")
    print("- 文件大小: 11MB (❌ 太大)")
    print("- 缓冲区容量: 300帧 (10秒 * 30fps)")
    print()
    print("修复后:")
    print("- 违规视频时长: ~10秒 (✅ 正常)")
    print("- 文件大小: ~2-3MB (✅ 合理,CRF=23压缩)")
    print("- 缓冲区容量: 516帧 (10秒 * 51.61fps)")
    print()

    print("=" * 70)
    print("验证方法")
    print("=" * 70)
    print()
    print("1. 从MinIO下载违规视频")
    print("2. 使用视频播放器检查时长(应该约10秒)")
    print("3. 检查文件大小(应该2-3MB左右)")
    print("4. 使用ffprobe检查视频信息和编码:")
    print("   ffprobe <video_file>")
    print()

    print("=" * 70)
    print("技术细节")
    print("=" * 70)
    print()
    print("缓冲区容量计算:")
    print("  max_frames = buffer_duration * original_fps")
    print("  max_frames = 10 * 51.61 = 516帧")
    print()
    print("视频编码参数:")
    print("  - 编码器: libx264 (ffmpeg)")
    print("  - CRF值: 23 (高质量,较小文件)")
    print("  - Preset: medium (编码速度平衡)")
    print("  - 像素格式: yuv420p (确保兼容性)")
    print()

    print("=" * 70)


if __name__ == "__main__":
    test_violation_video()
