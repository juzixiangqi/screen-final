"""
多人通行违规规则
基于门状态机的人员跟踪和通行人数统计
"""

import logging
from typing import Dict, Any, Optional, List, Set
from enum import Enum
from .base_rule import BaseViolationRule, ViolationEvent


logger = logging.getLogger(__name__)


class DoorState(Enum):
    """门状态枚举"""

    CLOSED = "closed"
    OPEN = "open"


class MultiPersonRule(BaseViolationRule):
    """多人通行违规规则"""

    def __init__(
        self, enabled: bool = True, parameters: Optional[Dict[str, Any]] = None
    ):
        """
        初始化多人通行规则

        Args:
            enabled: 是否启用
            parameters: 规则参数，应包含threshold（人数阈值）
        """
        super().__init__("multi_person", enabled, parameters)
        self.threshold = self.parameters.get("threshold", 1)

        # 门状态管理
        self.door_states: Dict[str, DoorState] = {}  # door_id -> DoorState

        # 人员ID管理
        self.person_door_mapping: Dict[int, str] = {}  # person_id -> door_id
        self.door_persons: Dict[str, Set[int]] = {}  # door_id -> set of person_ids

        # 门开启时的人员快照
        self.door_open_persons: Dict[
            str, Set[int]
        ] = {}  # door_id -> 人员ID集合(门开启时)

        # 上一次通行记录(用于违规判定)
        self.last_passing_counts: Dict[str, int] = {}  # door_id -> passing_count

        # 人员首次出现的位置标记
        self.person_first_seen_in_door: Dict[int, str] = {}  # person_id -> door_id

        # ============ 新增数据结构 ============
        # 人员类型标记(special:特殊情况从对面出来, normal:一般情况从外面进来)
        self._person_type: Dict[int, str] = {}

        # 特殊情况记录(本次门开期间出去的人)
        self._special_passed_persons: Dict[str, Set[int]] = {}

        # 一般情况记录(保留最近2次门关闭时的人员ID)
        self._door_close_persons_history: Dict[str, List[Set[int]]] = {}

        # 一般情况进入人数缓存
        self._normal_entered_counts: Dict[str, int] = {}

        # 门开启时间戳记录(用于违规视频保存)
        self._door_open_timestamps: Dict[str, float] = {}  # door_id -> timestamp

        # ============ 重新设计的进入判断数据结构 ============
        # 固定的门关闭时人员ID集合(在门开启时固定)
        self._fixed_close_persons: Dict[
            str, Set[int]
        ] = {}  # door_id -> 固定的人员ID集合
        # 队列: 保存最近2次固定的ID集合 [上一次固定, 本次固定]
        self._fixed_close_persons_queue: Dict[str, List[Set[int]]] = {}

    def get_rule_description(self) -> str:
        """获取规则描述"""
        return f"多人通行规则：当门开启时，同时通过人数超过{self.threshold}人触发违规"

    def check_violation(self, context: Dict[str, Any]) -> Optional[ViolationEvent]:
        """
        检查是否违规

        Args:
            context: 检查上下文，应包含:
                - door_id: 门编号
                - door_is_open: 门是否开启
                - detections: 检测结果列表
                - door_area: 门区域坐标

        Returns:
            违规事件或None
        """
        if not self.enabled:
            return None

        door_id = context.get("door_id")
        door_is_open = context.get("door_is_open", False)
        detections = context.get("detections", [])
        door_area = context.get("door_area")  # 获取门区域

        # 初始化门状态
        if door_id not in self.door_states:
            self.door_states[door_id] = DoorState.CLOSED
            self.door_persons[door_id] = set()

        current_state = self.door_states[door_id]
        new_state = DoorState.OPEN if door_is_open else DoorState.CLOSED

        # 检测门状态变化
        state_changed = current_state != new_state

        # 更新人员与门的映射关系
        self._update_person_door_mapping(detections, door_id, door_area)

        # 处理门状态变化
        if state_changed:
            if new_state == DoorState.OPEN:
                # 门从关闭变为开启
                return self._handle_door_open(door_id, context)
            else:
                # 门从开启变为关闭
                violation = self._handle_door_close(door_id, context)
                # 门关闭时清除临时违规记录
                if (
                    hasattr(self, "_pending_violations")
                    and door_id in self._pending_violations
                ):
                    del self._pending_violations[door_id]
                return violation

        # 门开启状态下的持续处理: 检查是否有人员通过门
        if new_state == DoorState.OPEN:
            self._check_persons_passing(door_id, detections, door_area)
            # 检查是否有待返回的违规事件
            if (
                hasattr(self, "_pending_violations")
                and door_id in self._pending_violations
            ):
                violation = self._pending_violations[door_id]
                # 返回后清除，避免重复返回
                del self._pending_violations[door_id]
                return violation

        # 门关闭状态下的持续处理
        if new_state == DoorState.CLOSED:
            # 检查是否有人员离开检测区域(用于处理特殊情况的出口判定)
            self._check_persons_leaving(door_id, detections)

        return None

    def _update_person_door_mapping(
        self, detections: List[Any], door_id: str, door_area: tuple = None
    ) -> None:
        """
        更新人员与门的映射关系

        Args:
            detections: 检测结果列表
            door_id: 门编号
            door_area: 门区域坐标(x1, y1, x2, y2)
        """
        current_persons = set()

        if not hasattr(self, "_person_first_seen_in_door_area"):
            self._person_first_seen_in_door_area = {}

        for detection in detections:
            if detection.class_name == "person":
                # 获取人员跟踪ID
                track_id = getattr(detection, "track_id", None)
                if track_id is None:
                    # 如果没有track_id,跳过
                    continue

                # 如果提供了门区域,检查人员是否与门区域重叠
                if door_area is not None:
                    if not self._is_person_in_door_area(detection, door_area):
                        # 人员不在当前门区域,跳过
                        continue

                current_persons.add(track_id)

                # 记录人员首次出现的位置和类型
                if track_id not in self.person_first_seen_in_door:
                    self.person_first_seen_in_door[track_id] = door_id

                    # 根据重叠度判断人员类型
                    overlap_ratio = self._calculate_person_overlap_ratio(
                        detection.bbox, door_area
                    )
                    if overlap_ratio >= 0.9:
                        self._person_type[track_id] = "special"  # 特殊情况: 从对面出来
                        logger.debug(
                            f"人员{track_id}判断为特殊情况(重叠度{overlap_ratio:.2f})"
                        )
                    else:
                        self._person_type[track_id] = "normal"  # 一般情况: 从外面进来
                        logger.debug(
                            f"人员{track_id}判断为一般情况(重叠度{overlap_ratio:.2f})"
                        )

                # 更新人员与门的映射关系(始终更新最后一次重叠的门)
                self.person_door_mapping[track_id] = door_id

        # 更新当前门的人员集合
        self.door_persons[door_id] = current_persons

    def _is_person_in_door_area(self, detection, door_area: tuple) -> bool:
        """
        判断人员检测框是否与门区域重叠

        Args:
            detection: 人员检测结果
            door_area: 门区域坐标(x1, y1, x2, y2)

        Returns:
            是否重叠
        """
        person_bbox = detection.bbox
        x1_p, y1_p, x2_p, y2_p = person_bbox
        x1_d, y1_d, x2_d, y2_d = door_area

        # 计算重叠区域
        x1_inter = max(x1_p, x1_d)
        y1_inter = max(y1_p, y1_d)
        x2_inter = min(x2_p, x2_d)
        y2_inter = min(y2_p, y2_d)

        # 如果有交集,则认为人员在门区域内
        return not (x2_inter < x1_inter or y2_inter < y1_inter)

    def _calculate_person_overlap_ratio(
        self, person_bbox: tuple, door_area: tuple
    ) -> float:
        """
        计算人员检测框与门区域的重叠率

        重叠率 = 交集面积 / 人员检测框面积

        Args:
            person_bbox: 人员检测框坐标(x1, y1, x2, y2)
            door_area: 门区域坐标(x1, y1, x2, y2)

        Returns:
            重叠率 (0-1之间)
        """
        x1_p, y1_p, x2_p, y2_p = person_bbox
        x1_d, y1_d, x2_d, y2_d = door_area

        # 计算交集区域
        x1_inter = max(x1_p, x1_d)
        y1_inter = max(y1_p, y1_d)
        x2_inter = min(x2_p, x2_d)
        y2_inter = min(y2_p, y2_d)

        # 如果没有交集,返回0
        if x2_inter < x1_inter or y2_inter < y1_inter:
            return 0.0

        # 计算交集面积
        inter_area = (x2_inter - x1_inter) * (y2_inter - y1_inter)

        # 计算人员检测框面积
        person_area = (x2_p - x1_p) * (y2_p - y1_p)

        # 计算重叠率
        if person_area > 0:
            overlap_ratio = inter_area / person_area
            return overlap_ratio

        return 0.0

    def _handle_door_open(
        self, door_id: str, context: Dict[str, Any]
    ) -> Optional[ViolationEvent]:
        """
        处理门开启事件

        1. 固定当前门关闭时统计的人员ID集合
        2. 如果有上一轮固定的ID，计算进入人数
        3. 统计特殊情况+一般情况的总人数，判定违规

        Args:
            door_id: 门编号
            context: 上下文信息

        Returns:
            违规事件或None
        """
        self.door_states[door_id] = DoorState.OPEN

        # 1. 固定当前门关闭时的人员ID集合
        current_close_persons = self.door_persons[door_id].copy()
        self._fixed_close_persons[door_id] = current_close_persons

        # 初始化队列
        if door_id not in self._fixed_close_persons_queue:
            self._fixed_close_persons_queue[door_id] = []

        # 2. 添加到队列(保留最近2次)
        self._fixed_close_persons_queue[door_id].append(current_close_persons)
        if len(self._fixed_close_persons_queue[door_id]) > 2:
            self._fixed_close_persons_queue[door_id].pop(0)

        # 3. 初始化特殊情况通过记录(本次门开期间出去的人)
        self._special_passed_persons[door_id] = set()

        # 4. 记录门开启时间戳
        detections = context.get("detections", [])
        if detections:
            self._door_open_timestamps[door_id] = detections[0].frame_timestamp

        logger.debug(f"门{door_id}开启,固定人员ID: {list(current_close_persons)}")

        return None

    def _handle_door_close(
        self, door_id: str, context: Dict[str, Any]
    ) -> Optional[ViolationEvent]:
        """
        处理门关闭事件

        门关闭时不做任何判定，仅记录状态

        Args:
            door_id: 门编号
            context: 上下文信息

        Returns:
            违规事件或None
        """
        self.door_states[door_id] = DoorState.CLOSED
        logger.debug(f"门{door_id}关闭")
        return None

    def _check_person_passed(
        self, door_id: str, track_id: int, detection, door_area: tuple
    ) -> bool:
        """
        检查人员是否已经通过门(检测框底部在门区域底部以下)
        只用于特殊情况(从对面出来要出去的人)

        Args:
            door_id: 门编号
            track_id: 人员跟踪ID
            detection: 人员检测结果
            door_area: 门区域坐标

        Returns:
            是否已通过门
        """
        x1_d, y1_d, x2_d, y2_d = door_area
        door_bottom = y2_d

        # 获取人员检测框的底部y坐标
        x1_p, y1_p, x2_p, y2_p = detection.bbox
        person_bottom = y2_p

        # 判断: 人员检测框底部在门区域底部以下
        if person_bottom > door_bottom:
            # 人员已经通过门
            # 记录到特殊情况通过集合(避免重复计数)
            if door_id not in self._special_passed_persons:
                self._special_passed_persons[door_id] = set()

            if track_id not in self._special_passed_persons[door_id]:
                self._special_passed_persons[door_id].add(track_id)
                logger.debug(
                    f"门{door_id}: 特殊情况-人员{track_id}已通过门 (检测框底部{person_bottom} > 门底部{door_bottom})"
                )
                return True

        return False

    def _check_persons_passing(
        self, door_id: str, detections: List[Any], door_area: tuple
    ) -> None:
        """
        在门开启期间检查是否有人员通过门

        1. 特殊情况(special): 检测框底部连续多帧低于门底部 → 出去
        2. 一般情况(normal): 通过固定ID队列计算进入人数 → 判定违规

        Args:
            door_id: 门编号
            detections: 检测结果列表
            door_area: 门区域坐标
        """
        if door_area is None:
            return

        # ========== 1. 特殊情况判断：检测框底部低于门底部 ==========
        for detection in detections:
            if detection.class_name == "person":
                track_id = getattr(detection, "track_id", None)
                if track_id is None:
                    continue

                # 只检查特殊情况(special)
                if (
                    track_id in self._person_type
                    and self._person_type[track_id] == "special"
                ):
                    # 特殊情况: 检查是否出去(检测框底部 > 门底部)
                    self._check_person_passed(door_id, track_id, detection, door_area)

        # ========== 2. 一般情况判断：通过固定ID队列计算进入人数 ==========
        # 只有队列中有2次固定的ID集合才能计算
        queue = self._fixed_close_persons_queue.get(door_id, [])
        if len(queue) == 2:
            prev_fixed = queue[0]  # 上一次门开启时固定的ID集合
            curr_fixed = queue[1]  # 本次门开启时固定的ID集合

            # 计算进入的人数 = 上次固定的ID - 本次固定的ID
            # (那些上次在但本次不在的人,就是在上次门开时进入并离开检测区域的人)
            entered_persons = prev_fixed - curr_fixed
            normal_count = len(entered_persons)

            # 获取特殊情况出去的人数
            special_count = len(self._special_passed_persons.get(door_id, set()))

            # 合并统计
            total_count = special_count + normal_count

            logger.debug(
                f"门{door_id}开启期间: 特殊{special_count}人 + 一般{normal_count}人 = {total_count}人"
            )

            # ========== 违规判定 ==========
            if total_count > self.threshold:
                door_open_timestamp = self._door_open_timestamps.get(door_id)

                details = {
                    "special_count": special_count,
                    "normal_count": normal_count,
                    "total_count": total_count,
                    "prev_fixed_ids": list(prev_fixed),
                    "curr_fixed_ids": list(curr_fixed),
                    "entered_ids": list(entered_persons),
                    "threshold": self.threshold,
                    "description": f"多人通行: 特殊情况{special_count}人 + 一般情况{normal_count}人 = {total_count}人,超过阈值{self.threshold}人",
                }

                violation_event = self.create_violation_event(
                    violation_type=self.rule_name,
                    details=details,
                    severity="warning",
                    door_id=door_id,
                )

                # 设置事件时间戳为上一次门开启时间
                if door_open_timestamp is not None:
                    violation_event.event_timestamp = door_open_timestamp

                # 记录到违规历史
                logger.warning(f"门{door_id}多人通行违规: {details['description']}")

                # 注意：这里不能直接返回ViolationEvent，因为check_violation需要返回到上层
                # 我们需要将违规事件保存到某个地方，在check_violation中返回
                # 由于这是在门开启期间的持续检测，我们使用一个临时存储
                if not hasattr(self, "_pending_violations"):
                    self._pending_violations = {}
                self._pending_violations[door_id] = violation_event

    def _check_persons_leaving(self, door_id: str, detections: List[Any]) -> None:
        """
        检查是否有人员离开检测区域并清理记录

        Args:
            door_id: 门编号
            detections: 检测结果列表
        """
        # 获取当前检测到的人员ID集合
        current_persons = set()
        for detection in detections:
            if detection.class_name == "person":
                track_id = getattr(detection, "track_id", None)
                if track_id is not None:
                    current_persons.add(track_id)

        # 检查之前记录的人员是否还在
        all_persons = set(self.person_door_mapping.keys())

        # 找出离开的人员
        left_persons = all_persons - current_persons

        # 清理已离开人员的记录
        for person_id in left_persons:
            if person_id in self.person_door_mapping:
                del self.person_door_mapping[person_id]
            if person_id in self.person_first_seen_in_door:
                del self.person_first_seen_in_door[person_id]
            if person_id in self._person_type:
                del self._person_type[person_id]

        if left_persons:
            logger.debug(f"门{door_id}: {len(left_persons)}人离开检测区域")

    def reset_door_state(self, door_id: str) -> None:
        """
        重置指定门的状态(用于测试或重新初始化)

        Args:
            door_id: 门编号
        """
        if door_id in self.door_states:
            self.door_states[door_id] = DoorState.CLOSED

        if door_id in self.door_persons:
            self.door_persons[door_id].clear()

        if door_id in self.door_open_persons:
            self.door_open_persons[door_id].clear()

        if door_id in self.last_passing_counts:
            del self.last_passing_counts[door_id]

    def get_door_status(self, door_id: str) -> Dict[str, Any]:
        """
        获取门的状态信息(用于调试)

        Args:
            door_id: 门编号

        Returns:
            门状态信息字典
        """
        return {
            "door_id": door_id,
            "state": self.door_states.get(door_id, DoorState.CLOSED).value,
            "current_persons": len(self.door_persons.get(door_id, set())),
            "open_persons": len(self.door_open_persons.get(door_id, set())),
            "last_passing_count": self.last_passing_counts.get(door_id, 0),
            "person_ids": list(self.door_persons.get(door_id, set())),
        }
