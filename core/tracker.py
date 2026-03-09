"""
对象跟踪层
使用DeepSORT跟踪人员轨迹并判断移动方向
"""

import logging
from typing import List, Dict, Tuple, Optional
from collections import deque
import numpy as np
from deep_sort_realtime.deepsort_tracker import DeepSort


logger = logging.getLogger(__name__)


class TrackedObject:
    """跟踪对象"""

    def __init__(self, track_id: int, class_name: str, bbox: Tuple[int, int, int, int]):
        """
        初始化跟踪对象

        Args:
            track_id: 跟踪ID
            class_name: 类别名称
            bbox: 边界框(x1, y1, x2, y2)
        """
        self.track_id = track_id
        self.class_name = class_name
        self.bbox = bbox
        self.trajectory: deque = deque(maxlen=30)  # 保留最近30个位置
        self.direction: Optional[str] = None  # 移动方向: 'in'或'out'

        # 添加当前中心点到轨迹
        center = self.get_center()
        self.trajectory.append(center)

    def update(self, bbox: Tuple[int, int, int, int]) -> None:
        """
        更新跟踪对象

        Args:
            bbox: 新的边界框
        """
        self.bbox = bbox
        center = self.get_center()
        self.trajectory.append(center)

    def get_center(self) -> Tuple[int, int]:
        """获取中心点"""
        x1, y1, x2, y2 = self.bbox
        return ((x1 + x2) // 2, (y1 + y2) // 2)

    def get_trajectory_points(self) -> List[Tuple[int, int]]:
        """获取轨迹点列表"""
        return list(self.trajectory)


class DoorTracker:
    """门区域跟踪器"""

    def __init__(self, door_id: str, door_area: Tuple[int, int, int, int]):
        """
        初始化门跟踪器

        Args:
            door_id: 门编号
            door_area: 门区域坐标(x1, y1, x2, y2)
        """
        self.door_id = door_id
        self.door_area = door_area
        self.tracked_objects: Dict[int, TrackedObject] = {}
        self.entering_count = 0  # 正在进入的人数
        self.leaving_count = 0  # 正在离开的人数
        self.processed_tracks: set = set()  # 已处理的跟踪ID

    def update_tracking(self, tracked_objects: List[TrackedObject]) -> None:
        """
        更新门区域的跟踪状态

        Args:
            tracked_objects: 当前帧的所有跟踪对象
        """
        # 重置计数
        self.entering_count = 0
        self.leaving_count = 0

        # 获取当前在门区域内的对象
        current_door_objects = []
        for obj in tracked_objects:
            if obj.class_name == "person" and self._is_in_door_area(obj):
                current_door_objects.append(obj)

                # 判断方向
                if obj.track_id not in self.processed_tracks:
                    direction = self._determine_direction(obj)
                    if direction == "entering":
                        self.entering_count += 1
                        obj.direction = "in"
                    elif direction == "leaving":
                        self.leaving_count += 1
                        obj.direction = "out"

        # 更新跟踪对象字典
        for obj in current_door_objects:
            self.tracked_objects[obj.track_id] = obj

        # 清理已离开门区域的对象
        to_remove = []
        for track_id, obj in self.tracked_objects.items():
            if not self._is_in_door_area(obj):
                to_remove.append(track_id)
                # 标记为已处理
                self.processed_tracks.add(track_id)

        for track_id in to_remove:
            del self.tracked_objects[track_id]

    def _is_in_door_area(self, obj: TrackedObject) -> bool:
        """
        判断对象是否在门区域内

        Args:
            obj: 跟踪对象

        Returns:
            是否在门区域内
        """
        cx, cy = obj.get_center()
        x1, y1, x2, y2 = self.door_area
        return x1 <= cx <= x2 and y1 <= cy <= y2

    def _determine_direction(self, obj: TrackedObject) -> Optional[str]:
        """
        判断对象的移动方向

        Args:
            obj: 跟踪对象

        Returns:
            方向: 'entering'(进入)、'leaving'(离开)或None
        """
        if len(obj.trajectory) < 5:
            return None

        # 获取轨迹点
        trajectory = obj.get_trajectory_points()

        # 计算移动向量（从最早的点到最新的点）
        start_point = trajectory[0]
        end_point = trajectory[-1]

        # 获取门区域的中心和边界
        dx1, dy1, dx2, dy2 = self.door_area
        door_center_x = (dx1 + dx2) // 2

        # 判断从门外到门内，还是从门内到门外
        # 这里简化处理：如果X方向移动明显，则根据X方向判断
        # 可以根据实际场景调整判断逻辑

        # 计算相对于门中心的位置变化
        start_offset = start_point[0] - door_center_x
        end_offset = end_point[0] - door_center_x

        # 如果从门外移动到门内（假设门外在左侧）
        if abs(start_offset) > abs(end_offset):
            if start_offset < 0:
                return "entering"  # 从左侧进入
            else:
                return "entering"  # 从右侧进入
        # 如果从门内移动到门外
        elif abs(start_offset) < abs(end_offset):
            if end_offset < 0:
                return "leaving"  # 离开到左侧
            else:
                return "leaving"  # 离开到右侧

        return None

    def get_passing_count(self) -> int:
        """
        获取正在通过门的人数

        Returns:
            正在通过的人数（进入+离开）
        """
        return self.entering_count + self.leaving_count

    def reset_processed_tracks(self) -> None:
        """重置已处理的跟踪ID集合（定期清理）"""
        # 保留最近的1000个ID
        if len(self.processed_tracks) > 1000:
            self.processed_tracks = set(list(self.processed_tracks)[-500:])


class ObjectTracker:
    """对象跟踪管理器"""

    def __init__(self, max_age: int = 30, min_hits: int = 3):
        """
        初始化对象跟踪器

        Args:
            max_age: 跟踪对象最大丢失帧数
            min_hits: 最小连续检测次数
        """
        self.max_age = max_age
        self.min_hits = min_hits

        # 初始化DeepSORT跟踪器
        self.tracker = DeepSort(
            max_age=max_age,
            n_init=min_hits,
            max_iou_distance=0.7,
            max_cosine_distance=0.3,
            nn_budget=100,
        )

        self.door_trackers: Dict[str, DoorTracker] = {}

        logger.info(f"初始化对象跟踪器 (max_age={max_age}, min_hits={min_hits})")

    def add_door_tracker(
        self, door_id: str, door_area: Tuple[int, int, int, int]
    ) -> None:
        """
        添加门跟踪器

        Args:
            door_id: 门编号
            door_area: 门区域坐标
        """
        self.door_trackers[door_id] = DoorTracker(door_id, door_area)
        logger.info(f"添加门跟踪器: {door_id}")

    def update(self, detections: List, frame: np.ndarray) -> List[TrackedObject]:
        """
        更新跟踪 (优化版: 缓存检测列表避免重复创建)

        Args:
            detections: 检测结果列表
            frame: 当前帧

        Returns:
            跟踪对象列表
        """
        # 快速检查: 如果没有检测或没有person，直接返回空
        has_person = any(det.class_name == "person" for det in detections)
        if not has_person:
            # 清空之前的跟踪状态
            if hasattr(self, "_last_detection_list"):
                delattr(self, "_last_detection_list")
                delattr(self, "_last_det_index_map")
            return []

        # 准备DeepSORT输入格式
        # DeepSORT期望格式: [([x1, y1, w, h], confidence, class_name), ...]
        detection_list = []
        det_index_map = []  # 记录detection的索引,用于回填track_id

        # 使用列表推导式提高性能
        person_dets = [
            (idx, det)
            for idx, det in enumerate(detections)
            if det.class_name == "person"
        ]
        for idx, det in person_dets:
            x1, y1, x2, y2 = det.bbox
            w = x2 - x1
            h = y2 - y1
            detection_list.append(([x1, y1, w, h], det.confidence, det.class_name))
            det_index_map.append(idx)

        # 执行跟踪
        tracks = self.tracker.update_tracks(detection_list, frame=frame)

        # 转换为TrackedObject并回填track_id到原始detections
        tracked_objects = []
        track_to_det_map = {}  # track_id -> detection index映射

        for i, track in enumerate(tracks):
            if not track.is_confirmed():
                continue

            track_id = track.track_id
            ltrb = track.to_ltrb()
            x1, y1, x2, y2 = int(ltrb[0]), int(ltrb[1]), int(ltrb[2]), int(ltrb[3])

            tracked_obj = TrackedObject(track_id, "person", (x1, y1, x2, y2))
            tracked_objects.append(tracked_obj)

            # 回填track_id到原始detection(如果有对应关系)
            if i < len(det_index_map):
                det_idx = det_index_map[i]
                detections[det_idx].track_id = track_id
                track_to_det_map[track_id] = det_idx

        # 更新各个门的跟踪状态
        for door_tracker in self.door_trackers.values():
            door_tracker.update_tracking(tracked_objects)

        return tracked_objects

    def get_door_tracker(self, door_id: str) -> Optional[DoorTracker]:
        """
        获取门跟踪器

        Args:
            door_id: 门编号

        Returns:
            门跟踪器对象
        """
        return self.door_trackers.get(door_id)
