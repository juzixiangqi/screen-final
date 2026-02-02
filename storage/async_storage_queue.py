"""
异步存储队列
用于缓冲存储操作(RabbitMQ/MinIO),避免阻塞检测流程
"""

import logging
import threading
import queue
import time
from typing import Dict, Any, Optional, Callable, List
from dataclasses import dataclass, field
from enum import Enum
from collections import deque


logger = logging.getLogger(__name__)


class StorageTaskType(Enum):
    """存储任务类型"""

    MINIO_UPLOAD = "minio_upload"
    RABBITMQ_SEND = "rabbitmq_send"
    AI_ANALYSIS = "ai_analysis"


class StorageTaskPriority(Enum):
    """存储任务优先级"""

    HIGH = 0  # 立即处理
    NORMAL = 1  # 正常处理
    LOW = 2  # 低优先级(可延迟)


@dataclass
class StorageTask:
    """存储任务数据类"""

    task_type: StorageTaskType
    task_id: str
    data: Dict[str, Any]
    priority: StorageTaskPriority = StorageTaskPriority.NORMAL
    created_at: float = field(default_factory=time.time)
    retry_count: int = 0
    max_retries: int = 3
    callback: Optional[Callable] = None

    def __post_init__(self):
        if not self.task_id:
            import uuid

            self.task_id = str(uuid.uuid4())


class AsyncStorageQueue:
    """
    异步存储队列

    职责:
    - 缓冲存储任务(上传、发送消息、AI分析)
    - 异步处理任务,不阻塞主流程
    - 支持优先级和重试机制
    - 任务持久化(可选)

    优势:
    - 检测流程零阻塞
    - 批量处理提高效率
    - 自动重试保证可靠性
    """

    def __init__(
        self,
        max_queue_size: int = 1000,
        worker_count: int = 2,
        batch_size: int = 10,
        batch_timeout_ms: float = 100,
        enable_persistence: bool = False,
        persistence_path: Optional[str] = None,
    ):
        """
        初始化异步存储队列

        Args:
            max_queue_size: 队列最大长度
            worker_count: 工作线程数
            batch_size: 批处理大小
            batch_timeout_ms: 批处理超时(毫秒)
            enable_persistence: 是否启用持久化
            persistence_path: 持久化文件路径
        """
        self.max_queue_size = max_queue_size
        self.worker_count = worker_count
        self.batch_size = batch_size
        self.batch_timeout = batch_timeout_ms / 1000.0
        self.enable_persistence = enable_persistence
        self.persistence_path = persistence_path

        # 优先级队列(使用deque实现简单优先级)
        self.high_priority_queue: deque = deque(maxlen=max_queue_size)
        self.normal_priority_queue: deque = deque(maxlen=max_queue_size)
        self.low_priority_queue: deque = deque(maxlen=max_queue_size)

        # 线程锁
        self._lock = threading.Lock()
        self._task_available = threading.Event()

        # 工作线程
        self._workers: List[threading.Thread] = []
        self._stop_event = threading.Event()

        # 处理器注册
        self._handlers: Dict[StorageTaskType, Callable] = {}

        # 统计
        self.stats = {
            "submitted": 0,
            "completed": 0,
            "failed": 0,
            "retried": 0,
            "dropped": 0,
            "queued": 0,
        }

        logger.info(
            f"异步存储队列初始化: workers={worker_count}, "
            f"batch_size={batch_size}, max_queue={max_queue_size}"
        )

    def register_handler(self, task_type: StorageTaskType, handler: Callable):
        """
        注册任务处理器

        Args:
            task_type: 任务类型
            handler: 处理函数(task) -> bool
        """
        self._handlers[task_type] = handler
        logger.info(f"处理器已注册: {task_type.value}")

    def start(self):
        """启动工作线程"""
        logger.info(f"启动{self.worker_count}个存储工作线程...")

        self._stop_event.clear()

        for i in range(self.worker_count):
            worker = threading.Thread(
                target=self._worker_loop, name=f"StorageWorker-{i}", daemon=True
            )
            worker.start()
            self._workers.append(worker)
            logger.info(f"存储工作线程{i}已启动")

        # 加载持久化任务
        if self.enable_persistence:
            self._load_persisted_tasks()

        logger.info("✅ 异步存储队列已启动")

    def stop(self, wait_timeout: float = 30.0):
        """
        停止工作线程

        Args:
            wait_timeout: 等待超时时间(秒)
        """
        logger.info("停止异步存储队列...")

        self._stop_event.set()
        self._task_available.set()  # 唤醒所有等待的线程

        # 等待工作线程完成
        for i, worker in enumerate(self._workers):
            if worker.is_alive():
                logger.info(f"等待工作线程{i}完成...")
                worker.join(timeout=wait_timeout / len(self._workers))
                if worker.is_alive():
                    logger.warning(f"工作线程{i}未能在超时前停止")

        # 持久化未完成任务
        if self.enable_persistence:
            self._persist_tasks()

        logger.info("✅ 异步存储队列已停止")

    def submit(
        self,
        task_type: StorageTaskType,
        data: Dict[str, Any],
        priority: StorageTaskPriority = StorageTaskPriority.NORMAL,
        callback: Optional[Callable] = None,
        task_id: Optional[str] = None,
    ) -> bool:
        """
        提交存储任务

        Args:
            task_type: 任务类型
            data: 任务数据
            priority: 优先级
            callback: 完成回调
            task_id: 任务ID(可选)

        Returns:
            是否成功提交
        """
        task = StorageTask(
            task_type=task_type,
            task_id=task_id or "",
            data=data,
            priority=priority,
            callback=callback,
        )

        with self._lock:
            # 根据优先级选择队列
            if priority == StorageTaskPriority.HIGH:
                target_queue = self.high_priority_queue
            elif priority == StorageTaskPriority.NORMAL:
                target_queue = self.normal_priority_queue
            else:
                target_queue = self.low_priority_queue

            # 检查队列是否已满
            if len(target_queue) >= self.max_queue_size:
                # 丢弃最低优先级的任务
                if self.low_priority_queue and priority != StorageTaskPriority.LOW:
                    dropped_task = self.low_priority_queue.popleft()
                    self.stats["dropped"] += 1
                    logger.warning(f"队列已满,丢弃低优先级任务: {dropped_task.task_id}")
                else:
                    self.stats["dropped"] += 1
                    logger.error(f"队列已满,丢弃任务: {task.task_id}")
                    return False

            # 添加任务
            target_queue.append(task)
            self.stats["submitted"] += 1
            self.stats["queued"] = (
                len(self.high_priority_queue)
                + len(self.normal_priority_queue)
                + len(self.low_priority_queue)
            )

        # 通知工作线程
        self._task_available.set()

        logger.debug(f"任务已提交: {task.task_id} ({task_type.value})")
        return True

    def submit_minio_upload(
        self,
        video_path: str,
        object_name: str,
        metadata: Dict[str, Any],
        priority: StorageTaskPriority = StorageTaskPriority.NORMAL,
        callback: Optional[Callable] = None,
    ) -> bool:
        """提交MinIO上传任务"""
        return self.submit(
            task_type=StorageTaskType.MINIO_UPLOAD,
            data={
                "video_path": video_path,
                "object_name": object_name,
                "metadata": metadata,
            },
            priority=priority,
            callback=callback,
        )

    def submit_rabbitmq_message(
        self,
        message: Dict[str, Any],
        priority: StorageTaskPriority = StorageTaskPriority.NORMAL,
        callback: Optional[Callable] = None,
    ) -> bool:
        """提交RabbitMQ发送任务"""
        return self.submit(
            task_type=StorageTaskType.RABBITMQ_SEND,
            data={"message": message},
            priority=priority,
            callback=callback,
        )

    def submit_ai_analysis(
        self,
        video_path: str,
        violation_type: str,
        event_data: Dict[str, Any],
        priority: StorageTaskPriority = StorageTaskPriority.LOW,
        callback: Optional[Callable] = None,
    ) -> bool:
        """提交AI分析任务"""
        return self.submit(
            task_type=StorageTaskType.AI_ANALYSIS,
            data={
                "video_path": video_path,
                "violation_type": violation_type,
                "event_data": event_data,
            },
            priority=priority,
            callback=callback,
        )

    def _worker_loop(self):
        """工作线程主循环"""
        thread_name = threading.current_thread().name
        logger.info(f"{thread_name} 开始运行")

        batch_buffer: List[StorageTask] = []
        last_batch_time = time.time()

        while not self._stop_event.is_set():
            try:
                # 1. 收集任务
                task = self._get_next_task(timeout=0.01)

                if task:
                    batch_buffer.append(task)

                # 2. 检查是否需要处理批次
                should_process = len(batch_buffer) >= self.batch_size or (
                    batch_buffer and time.time() - last_batch_time >= self.batch_timeout
                )

                if should_process:
                    self._process_batch(batch_buffer)
                    batch_buffer = []
                    last_batch_time = time.time()

                # 3. 如果没有任务,短暂休眠
                if not task and not batch_buffer:
                    time.sleep(0.001)

            except Exception as e:
                logger.error(f"{thread_name} 异常: {e}", exc_info=True)

        # 处理剩余任务
        if batch_buffer:
            self._process_batch(batch_buffer)

        logger.info(f"{thread_name} 已停止")

    def _get_next_task(self, timeout: float = 0.1) -> Optional[StorageTask]:
        """获取下一个任务(按优先级)"""
        with self._lock:
            # 按优先级顺序获取
            if self.high_priority_queue:
                task = self.high_priority_queue.popleft()
                self.stats["queued"] -= 1
                return task

            if self.normal_priority_queue:
                task = self.normal_priority_queue.popleft()
                self.stats["queued"] -= 1
                return task

            if self.low_priority_queue:
                task = self.low_priority_queue.popleft()
                self.stats["queued"] -= 1
                return task

        # 没有任务,等待信号
        self._task_available.clear()
        if self._task_available.wait(timeout=timeout):
            # 有信号,再次尝试获取
            return self._get_next_task(timeout=0)

        return None

    def _process_batch(self, tasks: List[StorageTask]):
        """处理一批任务"""
        for task in tasks:
            if self._stop_event.is_set():
                break

            try:
                success = self._process_single_task(task)

                if success:
                    self.stats["completed"] += 1
                    if task.callback:
                        try:
                            task.callback(task, True, None)
                        except Exception as e:
                            logger.error(f"回调执行失败: {e}")
                else:
                    self._handle_task_failure(task)

            except Exception as e:
                logger.error(f"处理任务失败: {task.task_id}, 错误: {e}", exc_info=True)
                self._handle_task_failure(task, error=e)

    def _process_single_task(self, task: StorageTask) -> bool:
        """处理单个任务"""
        handler = self._handlers.get(task.task_type)

        if not handler:
            logger.error(f"未找到处理器: {task.task_type.value}")
            return False

        logger.debug(f"处理任务: {task.task_id} ({task.task_type.value})")
        return handler(task)

    def _handle_task_failure(
        self, task: StorageTask, error: Optional[Exception] = None
    ):
        """处理任务失败"""
        task.retry_count += 1

        if task.retry_count < task.max_retries:
            # 重新入队
            self.stats["retried"] += 1
            logger.warning(
                f"任务失败,准备重试({task.retry_count}/{task.max_retries}): {task.task_id}"
            )

            # 延迟后重试
            time.sleep(0.1 * task.retry_count)

            with self._lock:
                # 降级优先级
                if task.priority == StorageTaskPriority.HIGH:
                    task.priority = StorageTaskPriority.NORMAL
                    self.normal_priority_queue.append(task)
                else:
                    self.low_priority_queue.append(task)

            self._task_available.set()
        else:
            # 达到最大重试次数
            self.stats["failed"] += 1
            logger.error(f"任务最终失败: {task.task_id}")

            if task.callback:
                try:
                    task.callback(task, False, error)
                except Exception as e:
                    logger.error(f"失败回调执行失败: {e}")

    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        with self._lock:
            return {
                **self.stats,
                "high_priority_queue": len(self.high_priority_queue),
                "normal_priority_queue": len(self.normal_priority_queue),
                "low_priority_queue": len(self.low_priority_queue),
                "total_queued": (
                    len(self.high_priority_queue)
                    + len(self.normal_priority_queue)
                    + len(self.low_priority_queue)
                ),
            }

    def _persist_tasks(self):
        """持久化未完成任务(可选实现)"""
        if not self.persistence_path:
            return

        try:
            import json
            import pickle

            with self._lock:
                all_tasks = list(
                    self.high_priority_queue
                    + self.normal_priority_queue
                    + self.low_priority_queue
                )

            if all_tasks:
                with open(self.persistence_path, "wb") as f:
                    pickle.dump(all_tasks, f)
                logger.info(f"已持久化{len(all_tasks)}个任务")

        except Exception as e:
            logger.error(f"持久化任务失败: {e}")

    def _load_persisted_tasks(self):
        """加载持久化任务(可选实现)"""
        if not self.persistence_path:
            return

        try:
            import os
            import pickle

            if not os.path.exists(self.persistence_path):
                return

            with open(self.persistence_path, "rb") as f:
                tasks = pickle.load(f)

            with self._lock:
                for task in tasks:
                    if task.priority == StorageTaskPriority.HIGH:
                        self.high_priority_queue.append(task)
                    elif task.priority == StorageTaskPriority.NORMAL:
                        self.normal_priority_queue.append(task)
                    else:
                        self.low_priority_queue.append(task)

            logger.info(f"已加载{len(tasks)}个持久化任务")

            # 删除持久化文件
            os.remove(self.persistence_path)

        except Exception as e:
            logger.error(f"加载持久化任务失败: {e}")


# 测试代码
if __name__ == "__main__":
    import logging

    logging.basicConfig(level=logging.INFO)

    # 创建队列
    queue = AsyncStorageQueue(max_queue_size=100, worker_count=2, batch_size=5)

    # 注册测试处理器
    def test_handler(task: StorageTask) -> bool:
        logger.info(f"处理任务: {task.task_id}")
        time.sleep(0.1)
        return True

    queue.register_handler(StorageTaskType.MINIO_UPLOAD, test_handler)
    queue.register_handler(StorageTaskType.RABBITMQ_SEND, test_handler)

    # 启动
    queue.start()

    # 提交测试任务
    for i in range(20):
        queue.submit_minio_upload(
            video_path=f"/tmp/test_{i}.mp4",
            object_name=f"test_{i}.mp4",
            metadata={},
            priority=StorageTaskPriority.NORMAL
            if i % 2 == 0
            else StorageTaskPriority.LOW,
        )

    # 等待处理
    time.sleep(3)

    # 输出统计
    stats = queue.get_stats()
    logger.info(f"统计: {stats}")

    # 停止
    queue.stop()
    logger.info("测试完成")
