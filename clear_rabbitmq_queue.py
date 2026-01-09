"""
清空RabbitMQ队列中的旧消息
"""

import sys
import io
import pika

# 修复Windows控制台编码问题
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from config.multi_channel_config_manager import MultiChannelConfigManager

def clear_queue():
    """清空RabbitMQ队列"""
    print("=" * 70)
    print("清空RabbitMQ队列")
    print("=" * 70)
    print()

    # 加载配置
    config_manager = MultiChannelConfigManager()
    config = config_manager.load_config()

    # 创建连接
    print("连接RabbitMQ...")
    try:
        credentials = pika.PlainCredentials(
            config.common.rabbitmq_username,
            config.common.rabbitmq_password
        )
        parameters = pika.ConnectionParameters(
            host=config.common.rabbitmq_host,
            port=config.common.rabbitmq_port,
            virtual_host=config.common.rabbitmq_virtual_host,
            credentials=credentials
        )
        connection = pika.BlockingConnection(parameters)
        channel = connection.channel()
        print("✅ 连接成功")
    except Exception as e:
        print(f"❌ 连接失败: {e}")
        return
    print()

    # 检查队列状态
    print("检查队列状态...")
    try:
        method = channel.queue_declare(queue=config.common.rabbitmq_queue, durable=True, passive=True)
        message_count = method.method.message_count
        print(f"✅ 队列中有 {message_count} 条消息")
        print()
    except Exception as e:
        print(f"❌ 获取队列状态失败: {e}")
        connection.close()
        return

    if message_count == 0:
        print("队列为空,无需清空")
        connection.close()
        return

    # 清空队列
    print("清空队列...")
    try:
        # 方法1: 使用queue_purge
        method = channel.queue_purge(queue=config.common.rabbitmq_queue)
        purged_count = method.method.message_count
        print(f"✅ 已清空 {purged_count} 条消息")
    except Exception as e:
        print(f"❌ 清空队列失败: {e}")
        connection.close()
        return
    print()

    # 验证
    print("验证...")
    try:
        method = channel.queue_declare(queue=config.common.rabbitmq_queue, durable=True, passive=True)
        new_count = method.method.message_count
        if new_count == 0:
            print(f"✅ 队列已清空,当前消息数: {new_count}")
        else:
            print(f"⚠️ 队列中仍有 {new_count} 条消息")
    except Exception as e:
        print(f"❌ 验证失败: {e}")
    print()

    # 关闭连接
    connection.close()
    print("✅ 连接已关闭")
    print()

    print("=" * 70)
    print("下一步")
    print("=" * 70)
    print()
    print("队列已清空,现在可以:")
    print("1. 运行 test_ai_analysis.py 触发新的违规")
    print("2. 运行 read_rabbitmq_messages.py 读取新消息")
    print("3. 验证新消息包含AI分析和video_url")
    print()

if __name__ == "__main__":
    clear_queue()
