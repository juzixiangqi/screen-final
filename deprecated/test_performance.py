"""
性能测试脚本 - 测试视频处理帧率
"""

import sys
import io
import time
import threading

# 修复Windows控制台编码问题
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from config.multi_channel_config_manager import MultiChannelConfigManager
from core.multi_channel_engine import MultiChannelMonitorEngine


def test_performance():
    """测试视频处理性能"""
    print("=" * 70)
    print("多通道系统性能测试")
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

    # 启动监控
    print("启动监控...")
    engine.start()
    print("✅ 监控已启动")
    print()

    # 监控性能
    print("开始性能测试 (30秒)...")
    print("-" * 70)
    print(f"{'时间':<10} {'通道ID':<15} {'帧数':<10} {'违规':<8} {'FPS':<10}")
    print("-" * 70)

    start_time = time.time()
    last_check_time = start_time
    test_duration = 30  # 测试30秒

    # 记录初始帧数
    initial_stats = {}
    for monitor in engine.channel_monitors.values():
        initial_stats[monitor.channel_id] = monitor.frame_count

    try:
        while time.time() - start_time < test_duration:
            time.sleep(5)  # 每5秒输出一次

            current_time = time.time()
            elapsed = current_time - last_check_time

            # 获取当前统计
            stats = engine.get_all_stats()

            for stat in stats:
                channel_id = stat['channel_id']
                frame_count = stat['frame_count']
                initial_count = initial_stats.get(channel_id, 0)
                frames_processed = frame_count - initial_count

                fps = frames_processed / elapsed if elapsed > 0 else 0

                print(f"{time.strftime('%H:%M:%S'):<10} {channel_id:<15} {frames_processed:<10} {stat['violation_count']:<8} {fps:<10.2f}")

            last_check_time = current_time
            print("-" * 70)

    except KeyboardInterrupt:
        print("\n用户中断测试")

    # 计算总体性能
    total_time = time.time() - start_time
    print()
    print("=" * 70)
    print("测试完成 - 总体性能统计")
    print("=" * 70)

    final_stats = engine.get_all_stats()

    print(f"{'通道ID':<15} {'处理帧数':<12} {'总FPS':<10} {'平均FPS':<12}")
    print("-" * 70)

    total_frames_all = 0
    for stat in final_stats:
        channel_id = stat['channel_id']
        frame_count = stat['frame_count']
        initial_count = initial_stats.get(channel_id, 0)
        frames_processed = frame_count - initial_count
        avg_fps = frames_processed / total_time if total_time > 0 else 0

        print(f"{channel_id:<15} {frames_processed:<12} {avg_fps:<10.2f} {avg_fps:<12.2f}")
        total_frames_all += frames_processed

    print("-" * 70)
    total_fps = total_frames_all / total_time if total_time > 0 else 0
    print(f"{'总计':<15} {total_frames_all:<12} {total_fps:<10.2f} {total_fps / len(final_stats) if final_stats else 0:<12.2f}")

    # 评估结果
    print()
    print("=" * 70)
    print("性能评估")
    print("=" * 70)

    min_fps = min([stat['frame_count'] - initial_stats.get(stat['channel_id'], 0)
                   for stat in final_stats]) / total_time if final_stats and total_time > 0 else 0

    print(f"最低FPS: {min_fps:.2f}")
    print(f"目标FPS: 24.00")
    print()

    if min_fps >= 24:
        print("✅ 性能达标! 所有通道帧率超过24fps")
    elif min_fps >= 15:
        print("⚠️ 性能一般,建议继续优化")
    else:
        print("❌ 性能不达标,需要进一步优化")

    # 停止监控
    print()
    print("停止监控...")
    engine.stop()
    print("✅ 监控已停止")

    print()
    print("=" * 70)
    print("测试结束")
    print("=" * 70)


if __name__ == "__main__":
    test_performance()
