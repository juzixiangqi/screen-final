"""
测试RabbitMQ连接和消息发送
"""

import sys
import io

# 修复Windows控制台编码问题
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from config.multi_channel_config_manager import MultiChannelConfigManager
from storage.rabbitmq_publisher import RabbitMQPublisher

def test_rabbitmq():
    """测试RabbitMQ连接"""
    print("=" * 60)
    print("测试RabbitMQ连接")
    print("=" * 60)

    # 加载配置
    config_manager = MultiChannelConfigManager()
    config = config_manager.load_config()

    if not config:
        print("❌ 配置加载失败")
        return

    print(f"✅ 配置已加载")
    print(f"   RabbitMQ主机: {config.common.rabbitmq_host}")
    print(f"   RabbitMQ端口: {config.common.rabbitmq_port}")
    print(f"   RabbitMQ用户名: {config.common.rabbitmq_username}")
    print(f"   RabbitMQ队列: {config.common.rabbitmq_queue}")
    print()

    # 创建RabbitMQ发布器
    print("创建RabbitMQ发布器...")
    publisher = RabbitMQPublisher(
        host=config.common.rabbitmq_host,
        port=config.common.rabbitmq_port,
        username=config.common.rabbitmq_username,
        password=config.common.rabbitmq_password,
        queue=config.common.rabbitmq_queue,
        virtual_host=config.common.rabbitmq_virtual_host,
        exchange=config.common.rabbitmq_exchange,
        max_retries=config.common.message_max_retries,
        retry_delay=config.common.message_retry_delay,
        enable_async=True
    )

    # 连接
    print("连接RabbitMQ...")
    if not publisher.connect():
        print("❌ 连接失败")
        return

    print("✅ 连接成功")
    print()

    # 发送测试消息
    print("发送测试消息...")
    test_message = {
        'violation_id': 'test-001',
        'channel_id': 'test_channel',
        'violation_type': 'test_violation',
        'timestamp': '2025-01-09T00:00:00',
        'video_url': 'http://test.com/video.mp4',
        'message': '这是一条测试消息'
    }

    success = publisher.publish_violation_message(test_message)
    if success:
        print("✅ 测试消息发送成功")
    else:
        print("❌ 测试消息发送失败")

    print()

    # 等待异步发送完成
    import time
    print("等待异步发送完成...")
    time.sleep(2)

    # 关闭连接
    print("关闭连接...")
    publisher.close()
    print("✅ 连接已关闭")

    print()
    print("=" * 60)
    print("测试完成")
    print("=" * 60)

if __name__ == "__main__":
    test_rabbitmq()
