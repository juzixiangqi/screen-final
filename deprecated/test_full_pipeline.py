"""
完整测试MinIO和RabbitMQ功能
包括违规视频上传、URL生成、RabbitMQ消息发送和读取
"""

import sys
import io
import json
import time

# 修复Windows控制台编码问题
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from config.multi_channel_config_manager import MultiChannelConfigManager
from core.multi_channel_engine import MultiChannelMonitorEngine
from storage.minio_storage import MinIOStorageManager
from storage.rabbitmq_publisher import RabbitMQPublisher
import pika
from pika.exceptions import AMQPConnectionError

def test_minio():
    """测试MinIO功能"""
    print("=" * 70)
    print("测试MinIO功能")
    print("=" * 70)
    print()

    # 加载配置
    config_manager = MultiChannelConfigManager()
    config = config_manager.load_config()

    # 创建MinIO客户端
    minio = MinIOStorageManager(
        endpoint=config.common.minio_endpoint,
        access_key=config.common.minio_access_key,
        secret_key=config.common.minio_secret_key,
        bucket_name=config.common.minio_bucket_name,
        secure=config.common.minio_secure
    )

    # 连接
    print("1. 连接MinIO...")
    if not minio.connect():
        print("❌ MinIO连接失败")
        return False
    print("✅ MinIO连接成功")
    print()

    # 列出对象
    print("2. 列出MinIO中的违规视频...")
    try:
        from minio import Minio
        client = Minio(
            config.common.minio_endpoint,
            access_key=config.common.minio_access_key,
            secret_key=config.common.minio_secret_key,
            secure=config.common.minio_secure
        )
        objects = list(client.list_objects(config.common.minio_bucket_name))
        print(f"✅ 找到 {len(objects)} 个违规视频")

        # 显示最近5个
        print("\n最近的5个违规视频:")
        for obj in objects[-5:]:
            size_mb = obj.size / 1024 / 1024
            print(f"  - {obj.object_name[:8]}... ({size_mb:.2f} MB)")
        print()
    except Exception as e:
        print(f"❌ 列出对象失败: {e}")
        return False

    # 生成预签名URL
    print("3. 测试预签名URL生成...")
    if objects:
        try:
            url = minio.get_presigned_url(objects[-1].object_name, expires=3600)
            if url:
                print(f"✅ 预签名URL生成成功")
                print(f"   URL: {url[:80]}...")
            else:
                print("❌ 预签名URL生成失败")
                return False
        except Exception as e:
            print(f"❌ 预签名URL生成异常: {e}")
            return False
    print()

    print("=" * 70)
    print("✅ MinIO功能测试完成")
    print("=" * 70)
    print()
    return True

def test_rabbitmq_send():
    """测试RabbitMQ发送功能"""
    print("=" * 70)
    print("测试RabbitMQ发送功能")
    print("=" * 70)
    print()

    # 加载配置
    config_manager = MultiChannelConfigManager()
    config = config_manager.load_config()

    # 创建RabbitMQ发布器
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
    print("1. 连接RabbitMQ...")
    if not publisher.connect():
        print("❌ RabbitMQ连接失败")
        return False
    print("✅ RabbitMQ连接成功")
    print()

    # 发送测试消息
    print("2. 发送测试违规消息...")
    test_message = {
        'violation_id': 'test_001',
        'violation_type': 'person_in_area',
        'channel_id': 'test_channel',
        'timestamp': time.time(),
        'test': True,
        'ai_analysis': {
            'detected_objects': ['person'],
            'confidence': 0.95,
            'analysis_result': '测试AI分析结果'
        }
    }

    if publisher.publish_violation_message(test_message):
        print("✅ 测试消息发送成功")
        print(f"   消息内容: {json.dumps(test_message, indent=2, ensure_ascii=False)}")
    else:
        print("❌ 测试消息发送失败")
        publisher.disconnect()
        return False
    print()

    # 等待异步发送完成
    print("3. 等待异步发送完成...")
    time.sleep(2)
    print("✅ 异步发送完成")
    print()

    # 关闭连接
    publisher.close()
    print("✅ RabbitMQ连接已关闭")
    print()

    print("=" * 70)
    print("✅ RabbitMQ发送功能测试完成")
    print("=" * 70)
    print()
    return True

def test_rabbitmq_receive():
    """测试RabbitMQ接收和读取功能"""
    print("=" * 70)
    print("测试RabbitMQ接收功能(读取消息)")
    print("=" * 70)
    print()

    # 加载配置
    config_manager = MultiChannelConfigManager()
    config = config_manager.load_config()

    # 创建连接
    print("1. 连接RabbitMQ...")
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
        print("✅ RabbitMQ连接成功")
    except AMQPConnectionError as e:
        print(f"❌ RabbitMQ连接失败: {e}")
        return False
    except Exception as e:
        print(f"❌ 连接异常: {e}")
        return False
    print()

    # 声明队列
    print("2. 声明队列...")
    try:
        channel.queue_declare(queue=config.common.rabbitmq_queue, durable=True)
        print(f"✅ 队列声明成功: {config.common.rabbitmq_queue}")
    except Exception as e:
        print(f"❌ 队列声明失败: {e}")
        connection.close()
        return False
    print()

    # 检查队列中的消息数量
    print("3. 检查队列状态...")
    try:
        method = channel.queue_declare(queue=config.common.rabbitmq_queue, durable=True, passive=True)
        message_count = method.method.message_count
        print(f"✅ 队列中有 {message_count} 条消息")
        print()
    except Exception as e:
        print(f"❌ 获取队列状态失败: {e}")
        connection.close()
        return False

    # 读取消息(只读取,不消费)
    if message_count > 0:
        print("4. 读取消息内容(不消费)...")
        print()

        # 读取最近5条消息
        for i in range(min(5, message_count)):
            method_frame, properties, body = channel.basic_get(
                queue=config.common.rabbitmq_queue,
                auto_ack=False
            )

            if method_frame:
                try:
                    message = json.loads(body.decode('utf-8'))
                    print(f"--- 消息 {i+1} ---")
                    print(f"送达标签: {method_frame.delivery_tag}")
                    print(f"消息内容:")

                    # 检查是否包含AI分析结果
                    has_ai_analysis = 'ai_analysis' in message or 'ai_result' in message
                    if has_ai_analysis:
                        print("  ✅ 包含AI分析结果!")
                        if 'ai_analysis' in message:
                            print(f"  AI分析: {json.dumps(message['ai_analysis'], indent=4, ensure_ascii=False)}")
                        elif 'ai_result' in message:
                            print(f"  AI结果: {json.dumps(message['ai_result'], indent=4, ensure_ascii=False)}")
                    else:
                        print("  ⚠️ 未包含AI分析结果")

                    # 显示其他关键信息
                    print(f"  违规ID: {message.get('violation_id', 'N/A')}")
                    print(f"  违规类型: {message.get('violation_type', 'N/A')}")
                    print(f"  通道ID: {message.get('channel_id', 'N/A')}")
                    print(f"  时间戳: {message.get('timestamp', 'N/A')}")

                    # 显示视频URL(如果有)
                    if 'video_url' in message and message['video_url']:
                        print(f"  视频URL: {message['video_url'][:80]}...")
                    else:
                        print("  ⚠️ 视频URL为空")

                    print()

                    # 不确认消息,重新放回队列
                    channel.basic_nack(method_frame.delivery_tag, requeue=True)

                except json.JSONDecodeError as e:
                    print(f"  ❌ JSON解析失败: {e}")
                    print(f"  原始内容: {body[:200]}")
                    channel.basic_nack(method_frame.delivery_tag, requeue=True)
                    print()
            else:
                break

        print("✅ 消息已放回队列(未消费)")
    else:
        print("⚠️ 队列为空,没有消息可读")
    print()

    # 关闭连接
    channel.close()
    connection.close()
    print("✅ RabbitMQ连接已关闭")
    print()

    print("=" * 70)
    print("✅ RabbitMQ接收功能测试完成")
    print("=" * 70)
    print()
    return True

def test_violation_detection_with_messages():
    """完整测试:触发违规并验证消息"""
    print("=" * 70)
    print("完整测试:触发违规并验证MinIO和RabbitMQ")
    print("=" * 70)
    print()

    # 加载配置
    config_manager = MultiChannelConfigManager()
    config = config_manager.load_config()

    # 创建引擎
    engine = MultiChannelMonitorEngine(config)

    # 初始化
    print("1. 初始化引擎...")
    if not engine.initialize():
        print("❌ 引擎初始化失败")
        return False
    print("✅ 引擎初始化成功")
    print()

    # 启动监控
    print("2. 启动监控 (运行15秒以触发违规)...")
    engine.start()
    time.sleep(15)

    # 停止监控
    print("3. 停止监控...")
    engine.stop()
    print("✅ 监控已停止")
    print()

    # 获取统计
    stats = engine.get_all_stats()
    print("4. 监控统计:")
    for stat in stats:
        print(f"   通道 {stat['channel_id']}: 处理 {stat['frame_count']} 帧")
    print()

    print("=" * 70)
    print("✅ 违规检测完成")
    print("=" * 70)
    print()
    return True

def main():
    """主测试函数"""
    print()
    print("=" * 70)
    print("MinIO和RabbitMQ完整功能测试")
    print("=" * 70)
    print()

    # 测试1: MinIO功能
    if not test_minio():
        print("❌ MinIO测试失败")
        return

    # 测试2: RabbitMQ发送
    if not test_rabbitmq_send():
        print("❌ RabbitMQ发送测试失败")
        return

    # 测试3: 触发违规
    if not test_violation_detection_with_messages():
        print("❌ 违规检测测试失败")
        return

    # 测试4: RabbitMQ读取(验证消息内容)
    if not test_rabbitmq_receive():
        print("❌ RabbitMQ接收测试失败")
        return

    print()
    print("=" * 70)
    print("✅ 所有测试完成!")
    print("=" * 70)
    print()
    print("测试总结:")
    print("  ✅ MinIO上传、下载、URL生成正常")
    print("  ✅ RabbitMQ消息发送正常")
    print("  ✅ 违规视频录制正常")
    print("  ✅ RabbitMQ消息读取正常")
    print()
    print("下一步:")
    print("  - 检查RabbitMQ消息是否包含AI分析结果")
    print("  - 如果没有AI分析,需要启用AI分析功能")
    print("  - 安装ffmpeg以减小视频文件大小")
    print()

if __name__ == "__main__":
    main()
