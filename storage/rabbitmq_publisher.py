"""
RabbitMQ消息发布器
负责发送违规通知消息到RabbitMQ队列
支持异步发送,避免阻塞主监控线程
"""

import logging
import json
import time
import threading
import queue as queue_module
from typing import Dict, Any, Optional
from datetime import datetime


logger = logging.getLogger(__name__)


class RabbitMQPublisher:
    """RabbitMQ消息发布器 - 支持同步和异步发送"""

    def __init__(
        self,
        host: str,
        port: int,
        username: str,
        password: str,
        virtual_host: str = "/",
        exchange: str = "vision.test",
        max_retries: int = 3,
        retry_delay: int = 2,
        enable_async: bool = True,
    ):
        """
        初始化RabbitMQ发布器

        Args:
            host: RabbitMQ主机地址
            port: RabbitMQ端口
            username: 用户名
            password: 密钥
            virtual_host: 虚拟主机
            exchange: 交换器名称(默认为vision.test,使用fanout广播模式)
            max_retries: 最大重试次数
            retry_delay: 重试延迟(秒)
            enable_async: 是否启用异步发送(默认True)
        """
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.virtual_host = virtual_host
        self.exchange = exchange
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.enable_async = enable_async

        self._connection = None
        self._channel = None
        self._connected = False

        # 异步发送相关
        if self.enable_async:
            self._message_queue = queue_module.Queue(maxsize=1000)
            self._worker_thread = None
            self._stop_event = threading.Event()
            logger.info("RabbitMQ异步发送模式已启用")

    def connect(self) -> bool:
        """
        连接到RabbitMQ服务器

        Returns:
            是否连接成功
        """
        try:
            import pika

            credentials = pika.PlainCredentials(self.username, self.password)
            parameters = pika.ConnectionParameters(
                host=self.host,
                port=self.port,
                virtual_host=self.virtual_host,
                credentials=credentials,
                heartbeat=600,
                blocked_connection_timeout=300,
            )

            self._connection = pika.BlockingConnection(parameters)
            self._channel = self._connection.channel()

            # 声明交换机(fanout广播模式)
            self._channel.exchange_declare(
                exchange=self.exchange, exchange_type="fanout", durable=True
            )

            self._connected = True
            logger.info(f"成功连接到RabbitMQ服务器: {self.host}:{self.port}")
            logger.info(f"虚拟主机: {self.virtual_host}")
            logger.info(f"交换机名称: {self.exchange} (fanout广播模式)")

            # 如果启用异步,启动后台工作线程
            if self.enable_async and self._worker_thread is None:
                self._stop_event.clear()
                self._worker_thread = threading.Thread(
                    target=self._async_send_worker,
                    name="RabbitMQAsyncSender",
                    daemon=True,
                )
                self._worker_thread.start()
                logger.info("RabbitMQ异步发送工作线程已启动")

            return True

        except ImportError:
            logger.error("未安装pika库,请运行: pip install pika")
            return False
        except Exception as e:
            logger.error(f"连接RabbitMQ服务器失败: {e}")
            return False

    def publish_violation_message(self, violation_data: Dict[str, Any]) -> bool:
        """
        发布违规消息到队列 (同步模式,兼容旧代码)

        Args:
            violation_data: 违规数据字典

        Returns:
            是否发布成功
        """
        if self.enable_async:
            # 异步模式:使用异步发送
            return self.publish_violation_message_async(violation_data)
        else:
            # 同步模式:直接发送
            return self._send_sync(violation_data)

    def publish_violation_message_async(self, violation_data: Dict[str, Any]) -> bool:
        """
        异步发布违规消息到队列 (非阻塞)

        将消息放入队列,由后台线程处理发送和重试

        Args:
            violation_data: 违规数据字典

        Returns:
            是否成功放入队列
        """
        if not self.enable_async:
            logger.warning("异步模式未启用,回退到同步发送")
            return self._send_sync(violation_data)

        try:
            self._message_queue.put_nowait(violation_data)
            logger.debug(
                f"违规消息已加入异步发送队列: {violation_data.get('violation_id')}"
            )
            return True
        except queue_module.Full:
            logger.error(
                f"RabbitMQ消息队列已满(容量1000),丢弃消息: {violation_data.get('violation_id')}"
            )
            return False

    def _send_sync(self, violation_data: Dict[str, Any]) -> bool:
        """
        同步发送违规消息到交换机 (带重试)

        Args:
            violation_data: 违规数据字典,包含:
                - violation_id: 违规ID
                - channel_id: 通道ID
                - violation_type: 违规类型
                - timestamp: 时间戳
                - video_url: MinIO视频URL
                - 其他违规详情

        Returns:
            是否发布成功
        """
        if not self._connected:
            logger.error("RabbitMQ未连接,无法发送消息")
            return False

        # 序列化消息
        message = json.dumps(violation_data, ensure_ascii=False)

        # 带重试的发送
        try:
            import pika
        except ImportError:
            logger.error("未安装pika库")
            return False

        for attempt in range(self.max_retries):
            try:
                properties = pika.BasicProperties(
                    delivery_mode=2,  # 持久化消息
                    content_type="application/json",
                )

                # fanout交换机不需要routing_key
                self._channel.basic_publish(
                    exchange=self.exchange,
                    routing_key="",  # fanout交换机忽略routing_key
                    body=message,
                    properties=properties,
                )

                logger.info(
                    f"成功发送违规消息到RabbitMQ交换机: {violation_data.get('violation_id')}"
                )
                return True

            except Exception as e:
                logger.warning(
                    f"发送消息失败 (尝试 {attempt + 1}/{self.max_retries}): {e}"
                )

                if attempt < self.max_retries - 1:
                    # 尝试重连
                    logger.info(f"等待 {self.retry_delay} 秒后重试...")
                    time.sleep(self.retry_delay)

                    if not self._reconnect():
                        logger.error("重连失败")
                        continue
                else:
                    logger.error(
                        f"发送消息最终失败,已达到最大重试次数: {self.max_retries}"
                    )
                    return False

        return False

    def _async_send_worker(self):
        """
        异步发送工作线程
        从队列中获取消息并异步发送,处理重试逻辑
        """
        logger.info("RabbitMQ异步发送工作线程开始运行")
        dropped_messages = 0

        while not self._stop_event.is_set():
            try:
                # 从队列获取消息(超时1秒)
                violation_data = self._message_queue.get(timeout=1)

                # 发送消息(带重试)
                success = self._send_sync(violation_data)

                if success:
                    dropped_messages = 0  # 重置丢弃计数
                else:
                    dropped_messages += 1
                    if dropped_messages > 10:
                        logger.error(
                            f"连续{dropped_messages}条消息发送失败,可能存在连接问题"
                        )

                # 标记任务完成
                self._message_queue.task_done()

            except queue_module.Empty:
                # 队列为空,继续等待
                continue
            except Exception as e:
                logger.error(f"异步发送工作线程异常: {e}", exc_info=True)
                # 继续运行,不退出

        logger.info("RabbitMQ异步发送工作线程已停止")

    def _reconnect(self) -> bool:
        """
        重新连接到RabbitMQ

        Returns:
            是否重连成功
        """
        try:
            if self._connection:
                self._connection.close()

            return self.connect()
        except Exception as e:
            logger.error(f"重连RabbitMQ失败: {e}")
            return False

    def is_connected(self) -> bool:
        """检查是否已连接"""
        return self._connected and self._connection is not None

    def health_check(self) -> bool:
        """
        执行健康检查，验证连接是否正常

        Returns:
            连接是否健康
        """
        if not self._connected or not self._connection:
            return False

        try:
            # 检查连接是否开放
            if self._connection.is_closed:
                logger.warning("RabbitMQ连接已关闭")
                self._connected = False
                return False
            return True
        except Exception as e:
            logger.warning(f"RabbitMQ健康检查失败: {e}")
            self._connected = False
            return False

    def ensure_connected(self) -> bool:
        """
        确保连接可用，如果断开则尝试重连

        Returns:
            连接是否可用
        """
        if self.health_check():
            return True

        logger.info("尝试重新连接RabbitMQ...")
        return self._reconnect()

    def close(self) -> None:
        """关闭连接"""
        # 停止异步工作线程
        if self.enable_async and self._worker_thread:
            logger.info("正在停止RabbitMQ异步发送工作线程...")
            self._stop_event.set()

            # 等待队列清空(最多等待5秒)
            if self._message_queue.unfinished_tasks > 0:
                logger.info(
                    f"等待{self._message_queue.unfinished_tasks}条消息发送完成..."
                )
                # Queue.join() 不支持 timeout 参数，使用循环检查
                wait_start = time.time()
                while (
                    self._message_queue.unfinished_tasks > 0
                    and time.time() - wait_start < 5
                ):
                    time.sleep(0.1)

            # 等待线程结束(最多等待3秒)
            if self._worker_thread.is_alive():
                self._worker_thread.join(timeout=3)
                if self._worker_thread.is_alive():
                    logger.warning("RabbitMQ异步发送工作线程未能及时停止")

            logger.info("RabbitMQ异步发送工作线程已停止")

        # 关闭连接
        try:
            if self._connection and not self._connection.is_closed:
                self._connection.close()
                logger.info("RabbitMQ连接已关闭")
        except Exception as e:
            logger.error(f"关闭RabbitMQ连接失败: {e}")
        finally:
            self._connected = False

    def get_queue_size(self) -> int:
        """获取当前异步队列中的消息数量(用于监控)"""
        if self.enable_async:
            return self._message_queue.qsize()
        return 0
