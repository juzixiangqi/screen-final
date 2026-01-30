"""
违规录制任务管理器
实现违规视频合并和动态延长机制，消除重复片段
"""

import logging
import time
import threading
from typing import Optional, Dict, List, Any, TYPE_CHECKING
from dataclasses import dataclass, field
from datetime import datetime

if TYPE_CHECKING:
    from core.video_buffer import BufferManager

logger = logging.getLogger(__name__)


@dataclass
class RecordingTask:
    """录制任务数据类"""

    task_id: str  # 任务ID
    door_id: str  # 门编号
    start_timestamp: float  # 开始时间戳（视频时间）
    end_timestamp: float  # 结束时间戳（视频时间）
    violation_types: List[str] = field(default_factory=list)  # 包含的违规类型
    violation_count: int = 0  # 违规次数
    created_time: datetime = field(default_factory=datetime.now)  # 创建时间
    is_active: bool = True  # 是否活跃（录制中）
    output_path: Optional[str] = None  # 保存的视频文件路径（任务完成后设置）

    def extend_end_time(self, new_end_timestamp: float) -> None:
        """
        延长结束时间

        Args:
            new_end_timestamp: 新的结束时间戳
        """
        if new_end_timestamp > self.end_timestamp:
            self.end_timestamp = new_end_timestamp
            logger.debug(f"任务{self.task_id}: 延长结束时间至 {new_end_timestamp:.2f}")

    def add_violation_type(self, violation_type: str) -> None:
        """
        添加违规类型

        Args:
            violation_type: 违规类型
        """
        if violation_type not in self.violation_types:
            self.violation_types.append(violation_type)
        self.violation_count += 1

    def get_time_range(self) -> tuple:
        """
        获取时间范围

        Returns:
            (开始时间戳, 结束时间戳)
        """
        return (self.start_timestamp, self.end_timestamp)

    def get_primary_violation_type(self) -> str:
        """
        获取主要违规类型（用于视频命名）

        Returns:
            主要违规类型，多个类型时返回"mixed"
        """
        if len(self.violation_types) == 1:
            return self.violation_types[0]
        elif len(self.violation_types) > 1:
            return "mixed"
        else:
            return "unknown"


class ViolationRecordingManager:
    """
    违规录制任务管理器

    核心逻辑：
    1. 在同一时间窗口内，多个违规只维护一个录制任务
    2. 新违规触发时延长当前任务的结束时间
    3. 只有当前任务完成后，才创建新任务
    """

    # 默认录制配置(增加时长以捕获更多视频内容)
    DEFAULT_PRE_SECONDS = 5.0  # 违规发生前的秒数(从2秒增加到5秒)
    DEFAULT_POST_SECONDS = 5.0  # 违规发生后的秒数(从2秒增加到5秒)

    # 各违规类型的录制配置
    VIOLATION_RECORD_CONFIG = {
        "multi_person": {"pre_seconds": 5.0, "post_seconds": 5.0},
        "warning_light": {"pre_seconds": 5.0, "post_seconds": 5.0},
        "squat": {"pre_seconds": 5.0, "post_seconds": 5.0},
        "person_in_area": {"pre_seconds": 5.0, "post_seconds": 5.0},
    }

    def __init__(self, buffer_manager: Optional["BufferManager"] = None):
        """
        初始化违规录制管理器

        Args:
            buffer_manager: 视频缓冲管理器(用于保存视频)
        """
        # 当前活跃的录制任务（按门ID索引）
        self._active_tasks: Dict[str, RecordingTask] = {}

        # 已完成的录制任务（等待保存）
        self._pending_save_tasks: List[RecordingTask] = []

        # 线程锁
        self._lock = threading.Lock()

        # 任务ID计数器
        self._task_counter = 0

        # 视频缓冲管理器引用
        self.buffer_manager = buffer_manager

        logger.info("违规录制管理器初始化完成")

    def _generate_task_id(self) -> str:
        """生成唯一任务ID"""
        self._task_counter += 1
        return (
            f"VRT_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{self._task_counter:04d}"
        )

    def on_violation_detected(
        self,
        door_id: str,
        violation_type: str,
        event_timestamp: float,
        current_timestamp: float,
    ) -> Optional[RecordingTask]:
        """
        违规检测触发时调用

        实现合并逻辑：
        - 如果当前有活跃任务且时间窗口未关闭，则延长任务
        - 否则创建新任务

        Args:
            door_id: 门编号
            violation_type: 违规类型
            event_timestamp: 违规事件发生的时间戳
            current_timestamp: 当前帧时间戳

        Returns:
            如果有任务需要保存，返回该任务；否则返回None
        """
        with self._lock:
            # 获取该违规类型的录制配置
            config = self.VIOLATION_RECORD_CONFIG.get(
                violation_type,
                {
                    "pre_seconds": self.DEFAULT_PRE_SECONDS,
                    "post_seconds": self.DEFAULT_POST_SECONDS,
                },
            )
            pre_seconds = config["pre_seconds"]
            post_seconds = config["post_seconds"]

            # 计算新违规的时间窗口
            new_start = event_timestamp - pre_seconds
            new_end = event_timestamp + post_seconds

            # 检查是否有当前活跃任务
            active_task = self._active_tasks.get(door_id)

            if active_task and active_task.is_active:
                # 检查当前任务是否已结束（当前时间超过任务结束时间）
                if current_timestamp <= active_task.end_timestamp:
                    # 任务仍活跃，延长结束时间
                    active_task.extend_end_time(new_end)
                    active_task.add_violation_type(violation_type)
                    logger.info(
                        f"门{door_id}: 违规{violation_type}合并到现有任务，"
                        f"延长至{new_end:.2f}，累计{active_task.violation_count}次违规"
                    )
                    return None
                else:
                    # 任务已结束，标记为完成并准备保存
                    active_task.is_active = False
                    completed_task = active_task

                    # 保存视频文件
                    if self.buffer_manager:
                        output_path = self._save_task_video(completed_task)
                        completed_task.output_path = output_path

                    self._pending_save_tasks.append(completed_task)
                    logger.info(
                        f"门{door_id}: 任务{completed_task.task_id}完成，"
                        f"包含{completed_task.violation_count}次违规"
                    )

                    # 创建新任务
                    new_task = self._create_new_task(
                        door_id, violation_type, new_start, new_end
                    )
                    self._active_tasks[door_id] = new_task
                    return completed_task
            else:
                # 没有活跃任务，创建新任务
                new_task = self._create_new_task(
                    door_id, violation_type, new_start, new_end
                )
                self._active_tasks[door_id] = new_task
                logger.info(
                    f"门{door_id}: 创建新录制任务{new_task.task_id}，"
                    f"时间窗口[{new_start:.2f}, {new_end:.2f}]"
                )
                return None

    def _create_new_task(
        self,
        door_id: str,
        violation_type: str,
        start_timestamp: float,
        end_timestamp: float,
    ) -> RecordingTask:
        """创建新的录制任务"""
        task = RecordingTask(
            task_id=self._generate_task_id(),
            door_id=door_id,
            start_timestamp=start_timestamp,
            end_timestamp=end_timestamp,
            violation_types=[violation_type],
            violation_count=1,
        )
        return task

    def check_and_complete_tasks(self, current_timestamp: float) -> List[RecordingTask]:
        """
        检查并完成已超时的任务

        应在每帧处理后调用,用于检测哪些任务已到达结束时间
        任务完成时会自动保存视频文件到本地

        Args:
            current_timestamp: 当前帧时间戳

        Returns:
            已完成需要保存的任务列表(已包含output_path)
        """
        completed_tasks = []

        with self._lock:
            for door_id, task in list(self._active_tasks.items()):
                if task.is_active and current_timestamp > task.end_timestamp:
                    # 任务已结束
                    task.is_active = False

                    # 保存视频文件
                    if self.buffer_manager:
                        output_path = self._save_task_video(task)
                        task.output_path = output_path

                    completed_tasks.append(task)
                    logger.info(
                        f"门{door_id}: 任务{task.task_id}时间窗口结束，"
                        f"包含{len(task.violation_types)}种类型，{task.violation_count}次违规"
                    )
                    # 从活跃任务中移除
                    del self._active_tasks[door_id]

            # 同时取出待保存队列中的任务
            if self._pending_save_tasks:
                for task in self._pending_save_tasks:
                    # 保存视频文件
                    if self.buffer_manager and not task.output_path:
                        output_path = self._save_task_video(task)
                        task.output_path = output_path

                completed_tasks.extend(self._pending_save_tasks)
                self._pending_save_tasks.clear()

        return completed_tasks

    def _save_task_video(self, task: RecordingTask) -> Optional[str]:
        """
        保存任务对应的视频文件

        Args:
            task: 录制任务

        Returns:
            保存的视频文件路径,失败返回None
        """
        if not self.buffer_manager:
            logger.warning(f"任务{task.task_id}: 无BufferManager,无法保存视频")
            return None

        try:
            # 从缓冲区获取时间范围内的帧
            # 添加一点缓冲时间确保捕获所有相关帧
            pre_buffer = 1.0
            post_buffer = 1.0

            frames = self.buffer_manager.get_frames_around_timestamp(
                task.start_timestamp,
                pre_seconds=pre_buffer,
                post_seconds=(task.end_timestamp - task.start_timestamp + post_buffer),
            )

            if not frames:
                logger.warning(f"任务{task.task_id}: 缓冲区中没有找到相关帧")
                return None

            logger.info(f"任务{task.task_id}: 从缓冲区获取到{len(frames)}帧")

            # 保存视频文件
            violation_type = task.get_primary_violation_type()
            output_path = self.buffer_manager.save_violation_with_timestamp_async(
                violation_type=violation_type,
                target_timestamp=task.start_timestamp,
                pre_seconds=pre_buffer,
                post_seconds=(task.end_timestamp - task.start_timestamp + post_buffer),
                door_id=task.door_id,
            )

            if output_path:
                logger.info(f"✅ 任务{task.task_id}: 视频保存成功: {output_path}")
            else:
                logger.warning(f"任务{task.task_id}: 视频保存失败")

            return output_path

        except Exception as e:
            logger.error(f"❌ 任务{task.task_id}: 保存视频时出错: {e}", exc_info=True)
            return None

    def get_active_task(self, door_id: str) -> Optional[RecordingTask]:
        """
        获取指定门的活跃任务

        Args:
            door_id: 门编号

        Returns:
            活跃的录制任务，如果没有则返回None
        """
        with self._lock:
            return self._active_tasks.get(door_id)

    def has_active_task(self, door_id: str) -> bool:
        """
        检查指定门是否有活跃任务

        Args:
            door_id: 门编号

        Returns:
            是否有活跃任务
        """
        with self._lock:
            task = self._active_tasks.get(door_id)
            return task is not None and task.is_active

    def get_all_active_tasks(self) -> Dict[str, RecordingTask]:
        """获取所有活跃任务"""
        with self._lock:
            return {k: v for k, v in self._active_tasks.items() if v.is_active}

    def get_status(self) -> Dict[str, Any]:
        """
        获取管理器状态

        Returns:
            状态信息字典
        """
        with self._lock:
            active_count = sum(1 for t in self._active_tasks.values() if t.is_active)
            return {
                "active_tasks": active_count,
                "pending_save_tasks": len(self._pending_save_tasks),
                "total_tasks_created": self._task_counter,
                "active_doors": list(self._active_tasks.keys()),
            }

    def reset(self) -> None:
        """重置管理器状态"""
        with self._lock:
            self._active_tasks.clear()
            self._pending_save_tasks.clear()
            logger.info("违规录制管理器已重置")
