"""
快速测试AI分析和RabbitMQ消息修复
"""

import sys
import io

# 修复Windows控制台编码问题
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from config.multi_channel_config_manager import MultiChannelConfigManager
from core.multi_channel_engine import MultiChannelMonitorEngine
import time

def test_ai_analysis_and_rabbitmq():
    """测试AI分析和RabbitMQ消息"""
    print("=" * 70)
    print("测试AI分析和RabbitMQ消息修复")
    print("=" * 70)
    print()

    print("修复内容:")
    print("1. ✅ 添加AI分析功能(_analyze_video方法)")
    print("2. ✅ 在RabbitMQ消息中包含AI分析结果")
    print("3. ✅ 修复预签名URL生成(timedelta类型)")
    print()

    # 加载配置
    print("加载配置...")
    config_manager = MultiChannelConfigManager()
    config = config_manager.load_config()

    if not config:
        print("❌ 配置加载失败")
        return

    print(f"✅ 配置已加载")
    print(f"   - AI分析: {'启用' if config.common.enable_ai_analysis else '禁用'}")
    print(f"   - AI采样帧数: {config.common.ai_analysis_frames}")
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
    print("启动监控 (运行15秒以触发违规)...")
    engine.start()
    time.sleep(15)

    # 停止监控
    print("停止监控...")
    engine.stop()
    print("✅ 监控已停止")
    print()

    # 获取统计
    stats = engine.get_all_stats()
    print("=" * 70)
    print("监控统计")
    print("=" * 70)
    for stat in stats:
        print(f"通道 {stat['channel_id']}: 处理 {stat['frame_count']} 帧")
    print()

    print("=" * 70)
    print("预期效果")
    print("=" * 70)
    print()
    print("RabbitMQ消息应该包含:")
    print("  ✅ video_url: 预签名URL(不为null)")
    print("  ✅ ai_analysis: AI分析结果")
    print("    - object_count: 检测到的对象数量")
    print("    - class_distribution: 类别分布")
    print("    - avg_confidence: 平均置信度")
    print("    - max_confidence: 最大置信度")
    print("    - detected_objects: 详细的对象列表")
    print()

    print("=" * 70)
    print("验证方法")
    print("=" * 70)
    print()
    print("运行以下命令读取RabbitMQ消息:")
    print("  uv run python read_rabbitmq_messages.py")
    print()
    print("检查新消息是否包含:")
    print("  1. video_url字段不为null")
    print("  2. ai_analysis字段存在且有数据")
    print()

if __name__ == "__main__":
    test_ai_analysis_and_rabbitmq()
