"""
读取并分析RabbitMQ中的违规消息
检查消息结构,特别是AI分析结果和视频URL
"""

import sys
import io
import json
import pika
from pika.exceptions import AMQPConnectionError

# 修复Windows控制台编码问题
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from config.multi_channel_config_manager import MultiChannelConfigManager

def read_messages(count=10):
    """读取指定数量的消息"""
    print("=" * 70)
    print("读取RabbitMQ违规消息")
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
    except AMQPConnectionError as e:
        print(f"❌ 连接失败: {e}")
        return
    except Exception as e:
        print(f"❌ 异常: {e}")
        return
    print()

    # 声明队列
    try:
        method = channel.queue_declare(queue=config.common.rabbitmq_queue, durable=True, passive=True)
        message_count = method.method.message_count
        print(f"✅ 队列中有 {message_count} 条消息")
        print()
    except Exception as e:
        print(f"❌ 队列声明失败: {e}")
        connection.close()
        return

    # 读取消息
    actual_count = min(count, message_count)
    print(f"读取最近 {actual_count} 条消息:")
    print()

    messages_with_ai = 0
    messages_with_video_url = 0
    messages_test = 0

    for i in range(actual_count):
        method_frame, properties, body = channel.basic_get(
            queue=config.common.rabbitmq_queue,
            auto_ack=False
        )

        if method_frame:
            try:
                message = json.loads(body.decode('utf-8'))

                print("=" * 70)
                print(f"消息 {i+1}")
                print("=" * 70)

                # 基本信息显示
                print(f"违规ID: {message.get('violation_id', 'N/A')}")
                print(f"违规类型: {message.get('violation_type', 'N/A')}")
                print(f"通道ID: {message.get('channel_id', 'N/A')}")
                print(f"时间戳: {message.get('timestamp', 'N/A')}")

                # 检查是否是测试消息
                is_test = message.get('test', False)
                if is_test:
                    messages_test += 1
                    print("✅ 测试消息")

                # 检查AI分析
                has_ai = 'ai_analysis' in message or 'ai_result' in message
                if has_ai:
                    messages_with_ai += 1
                    print("✅ 包含AI分析结果")

                    if 'ai_analysis' in message:
                        ai_data = message['ai_analysis']
                        print(f"  AI分析: {json.dumps(ai_data, indent=2, ensure_ascii=False)}")
                    elif 'ai_result' in message:
                        ai_data = message['ai_result']
                        print(f"  AI结果: {json.dumps(ai_data, indent=2, ensure_ascii=False)}")
                else:
                    print("❌ 未包含AI分析结果")

                # 检查视频URL
                if 'video_url' in message and message['video_url']:
                    messages_with_video_url += 1
                    print(f"✅ 视频URL: {message['video_url']}")
                else:
                    print("❌ 视频URL为空")

                # 显示完整消息(可选)
                print("\n完整消息内容:")
                print(json.dumps(message, indent=2, ensure_ascii=False))
                print()

                # 重新放回队列
                channel.basic_nack(method_frame.delivery_tag, requeue=True)

            except json.JSONDecodeError as e:
                print(f"❌ JSON解析失败: {e}")
                channel.basic_nack(method_frame.delivery_tag, requeue=True)
                print()

    # 统计总结
    print("=" * 70)
    print("统计总结")
    print("=" * 70)
    print()
    print(f"总消息数: {actual_count}")
    print(f"包含AI分析: {messages_with_ai}/{actual_count} ({messages_with_ai/actual_count*100:.1f}%)")
    print(f"包含视频URL: {messages_with_video_url}/{actual_count} ({messages_with_video_url/actual_count*100:.1f}%)")
    print(f"测试消息: {messages_test}/{actual_count}")
    print()

    # 分析
    print("=" * 70)
    print("问题分析")
    print("=" * 70)
    print()

    if messages_with_ai == 0:
        print("❌ 问题: 所有消息都没有AI分析结果")
        print()
        print("可能原因:")
        print("  1. AI分析功能未启用")
        print("  2. 违规视频保存时未触发AI分析")
        print("  3. AI分析结果未添加到RabbitMQ消息中")
        print()
        print("解决方案:")
        print("  - 检查配置: enable_ai_analysis 是否为 true")
        print("  - 检查VideoBuffer或ViolationRecordingManager是否调用了AI分析")
        print("  - 检查RabbitMQ消息构建逻辑是否包含AI结果")
    else:
        print(f"✅ 有 {messages_with_ai} 条消息包含AI分析结果")

    print()

    if messages_with_video_url == 0:
        print("❌ 问题: 所有消息都没有视频URL")
        print()
        print("可能原因:")
        print("  1. MinIO上传失败")
        print("  2. 预签名URL生成失败")
        print("  3. URL未添加到RabbitMQ消息中")
        print()
        print("解决方案:")
        print("  - 检查MinIO连接状态")
        print("  - 检查预签名URL生成逻辑")
        print("  - 检查RabbitMQ消息构建逻辑")
    else:
        print(f"✅ 有 {messages_with_video_url} 条消息包含视频URL")

    print()

    # 关闭连接
    channel.close()
    connection.close()
    print("✅ 连接已关闭")
    print()

if __name__ == "__main__":
    read_messages(count=5)
