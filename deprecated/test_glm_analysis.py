"""
测试GLM-4视频分析功能
验证异步分析、RabbitMQ消息发送等完整流程
"""

import sys
import io

# 修复Windows控制台编码问题
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from config.multi_channel_config_manager import MultiChannelConfigManager
from core.multi_channel_engine import MultiChannelMonitorEngine
import time

def test_glm_analysis():
    """测试GLM-4分析功能"""
    print("=" * 70)
    print("测试GLM-4视频分析功能")
    print("=" * 70)
    print()

    print("功能说明:")
    print("1. ✅ 使用硅基流动的zai-org/GLM-4.6模型")
    print("2. ✅ 异步调用GLM-4 API分析违规视频")
    print("3. ✅ 线程池优化,不阻塞主流程")
    print("4. ✅ 分析结果通过RabbitMQ发送")
    print()

    # 加载配置
    print("加载配置...")
    config_manager = MultiChannelConfigManager()
    config = config_manager.load_config()

    if not config:
        print("❌ 配置加载失败")
        return

    print(f"✅ 配置已加载")
    print(f"   - GLM-4模型: {config.common.glm_model}")
    print(f"   - API地址: {config.common.glm_api_url}")
    print(f"   - AI分析: {'启用' if config.common.enable_ai_analysis else '禁用'}")
    print(f"   - 采样帧数: {config.common.ai_analysis_frames}")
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
    print("启动监控 (运行20秒以触发违规)...")
    print("提示: GLM-4分析将在后台异步执行,不阻塞违规检测")
    print()
    engine.start()
    time.sleep(20)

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
    print("1. 违规视频上传到MinIO")
    print("2. 立即发送RabbitMQ消息(ai_analysis_status=pending)")
    print("3. 后台异步调用GLM-4 API分析视频")
    print("4. 分析完成后发送更新消息(ai_analysis_status=completed)")
    print()
    print("RabbitMQ消息包含:")
    print("  - 违规视频信息(违规ID、类型、时间等)")
    print("  - MinIO视频URL")
    print("  - AI分析结果(是否真的违规、置信度、详细分析)")
    print()

    print("=" * 70)
    print("验证方法")
    print("=" * 70)
    print()
    print("1. 读取RabbitMQ消息:")
    print("   uv run python read_rabbitmq_messages.py")
    print()
    print("2. 检查消息内容:")
    print("   - 第一条消息: ai_analysis_status='pending'(等待分析)")
    print("   - 第二条消息: ai_analysis_status='completed'(分析完成)")
    print("   - 包含完整的AI分析结果:")
    print("     * is_violation: 是否真的违规")
    print("     * analysis_result: GLM-4详细分析")
    print("     * confidence: 置信度")
    print()

if __name__ == "__main__":
    test_glm_analysis()
