"""
逆向闯入违规规则 (Reverse Entry Violation)

检测人员是否通过与门状态相反的方向进出:
- 门状态为"入口门"时，有人从里面出去 → 违规
- 门状态为"出口门"时，有人从外面进入 → 违规

门状态通过YOLO检测的door_out类别动态切换:
- 检测到door_out → 该门变为"出口门"
- 未检测到door_out → 该门恢复为"入口门"
"""

import logging
from typing import Dict, Any, Optional, List, Set
from enum import Enum
from .base_rule import BaseViolationRule, ViolationEvent


logger = logging.getLogger(__name__)


class DoorMode(Enum):
    """门模式枚举"""

    ENTRY = "entry"  # 入口门（默认）
    EXIT = "exit"  # 出口门（检测到door_out时）


class PersonState(Enum):
    """人员状态枚举"""

    INCOMING = "incoming"  # 入（从外面进来）
    OUTGOING = "outgoing"  # 出（从里面出去）


class ReverseEntryRule(BaseViolationRule):
    """逆向闯入违规规则"""

    def __init__(
        self, enabled: bool = True, parameters: Optional[Dict[str, Any]] = None
    ):
        """
        初始化逆向闯入规则

        Args:
            enabled: 是否启用
            parameters: 规则参数，可包含:
                - door_out_debounce_frames: 门状态切换防抖帧数（默认3）
                - overlap_threshold: 人员初始状态判定的重叠阈值（默认0.9）
        """
        super().__init__("reverse_entry", enabled, parameters)

        # 配置参数
        self.door_out_debounce_frames = self.parameters.get(
            "door_out_debounce_frames", 3
        )
        self.overlap_threshold = self.parameters.get("overlap_threshold", 0.9)

        # 门状态管理
        self._door_modes: Dict[str, DoorMode] = {}  # door_id -> DoorMode
        self._door_out_frame_counts: Dict[
            str, int
        ] = {}  # door_id -> 连续检测到door_out的帧数
        self._door_no_out_frame_counts: Dict[
            str, int
        ] = {}  # door_id -> 连续未检测到door_out的帧数

        # 人员状态管理
        self._person_states: Dict[int, PersonState] = {}  # track_id -> PersonState
        self._person_door_mapping: Dict[
            int, str
        ] = {}  # track_id -> door_id (与哪个门交集最大)
        self._person_first_seen: Set[int] = set()  # 已经初始化状态的人员ID

        # 已经触发违规的人员（避免重复）
        self._violated_persons: Set[int] = set()

        # 事件时间戳
        self._event_timestamps: Dict[str, float] = {}  # door_id -> timestamp

    def get_rule_description(self) -> str:
        """获取规则描述"""
        return (
            f"逆向闯入规则：检测人员是否通过与门状态相反的方向进出。"
            f"门状态切换防抖={self.door_out_debounce_frames}帧, "
            f"重叠阈值={self.overlap_threshold}"
        )

    def check_violation(self, context: Dict[str, Any]) -> Optional[ViolationEvent]:
        """
        检查是否违规

        Args:
            context: 检查上下文，应包含:
                - door_id: 门编号
                - detections: 检测结果列表
                - door_area: 门区域坐标 (x1, y1, x2, y2)
                - frame_timestamp: 帧时间戳

        Returns:
            违规事件或None
        """
        if not self.enabled:
            return None

        door_id = context.get("door_id")
        detections = context.get("detections", [])
        door_area = context.get("door_area")
        frame_timestamp = context.get("frame_timestamp", 0.0)

        if not door_id or not door_area:
            return None

        # 1. 更新门状态（根据door_out检测）
        self._update_door_mode(door_id, detections, door_area)

        # 2. 更新人员状态
        self._update_person_states(door_id, detections, door_area)

        # 3. 检测逆向闯入违规
        violation = self._check_reverse_entry(
            door_id, detections, door_area, frame_timestamp
        )

        # 4. 清理已离开的人员记录
        self._cleanup_left_persons(detections)

        return violation

    def _update_door_mode(
        self, door_id: str, detections: List[Any], door_area: tuple
    ) -> None:
        """
        更新门状态（入口门/出口门）

        根据是否检测到door_out类别来切换门状态，带防抖处理

        Args:
            door_id: 门编号
            detections: 检测结果列表
            door_area: 门区域坐标
        """
        # 初始化
        if door_id not in self._door_modes:
            self._door_modes[door_id] = DoorMode.ENTRY
            self._door_out_frame_counts[door_id] = 0
            self._door_no_out_frame_counts[door_id] = 0

        # 检查是否有door_out检测框中心点在门区域内
        door_out_detected = False
        for detection in detections:
            if detection.class_name == "door_out":
                # 计算检测框中心点
                x1, y1, x2, y2 = detection.bbox
                center_x = (x1 + x2) / 2
                center_y = (y1 + y2) / 2

                # 判断中心点是否在门区域内
                dx1, dy1, dx2, dy2 = door_area
                if dx1 <= center_x <= dx2 and dy1 <= center_y <= dy2:
                    door_out_detected = True
                    break

        current_mode = self._door_modes[door_id]

        if door_out_detected:
            # 检测到door_out
            self._door_out_frame_counts[door_id] += 1
            self._door_no_out_frame_counts[door_id] = 0

            # 连续检测到足够帧数，切换为出口门
            if (
                current_mode == DoorMode.ENTRY
                and self._door_out_frame_counts[door_id]
                >= self.door_out_debounce_frames
            ):
                self._door_modes[door_id] = DoorMode.EXIT
                logger.info(
                    f"门{door_id}状态切换: 入口门 → 出口门 (连续{self._door_out_frame_counts[door_id]}帧检测到door_out)"
                )
        else:
            # 未检测到door_out
            self._door_no_out_frame_counts[door_id] += 1
            self._door_out_frame_counts[door_id] = 0

            # 连续未检测到足够帧数，恢复为入口门
            if (
                current_mode == DoorMode.EXIT
                and self._door_no_out_frame_counts[door_id]
                >= self.door_out_debounce_frames
            ):
                self._door_modes[door_id] = DoorMode.ENTRY
                logger.info(
                    f"门{door_id}状态切换: 出口门 → 入口门 (连续{self._door_no_out_frame_counts[door_id]}帧未检测到door_out)"
                )

    def _update_person_states(
        self, door_id: str, detections: List[Any], door_area: tuple
    ) -> None:
        """
        更新人员状态

        当人员第一次出现时，根据其与门区域的重叠度判定初始状态

        Args:
            door_id: 门编号
            detections: 检测结果列表
            door_area: 门区域坐标
        """
        for detection in detections:
            if detection.class_name != "person":
                continue

            track_id = getattr(detection, "track_id", None)
            if track_id is None:
                continue

            # 计算与门区域的交集面积比例
            overlap_ratio = self._calculate_overlap_ratio(detection.bbox, door_area)

            # 第一次出现的人员：初始化状态
            if track_id not in self._person_first_seen:
                self._person_first_seen.add(track_id)

                if overlap_ratio >= self.overlap_threshold:
                    # 重叠度≥90%，状态为"出"
                    self._person_states[track_id] = PersonState.OUTGOING
                    logger.debug(
                        f"人员{track_id}初始状态: OUTGOING (重叠度{overlap_ratio:.2f}≥{self.overlap_threshold})"
                    )
                else:
                    # 重叠度<90%，状态为"入"
                    self._person_states[track_id] = PersonState.INCOMING
                    logger.debug(
                        f"人员{track_id}初始状态: INCOMING (重叠度{overlap_ratio:.2f}<{self.overlap_threshold})"
                    )

            # 更新人员与门的映射（记录交集面积最大的门）
            if track_id not in self._person_door_mapping or overlap_ratio > 0:
                # 检查是否有交集
                if overlap_ratio > 0:
                    self._person_door_mapping[track_id] = door_id

    def _calculate_overlap_ratio(self, person_bbox: tuple, door_area: tuple) -> float:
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

        # 如果没有交集，返回0
        if x2_inter < x1_inter or y2_inter < y1_inter:
            return 0.0

        # 计算交集面积
        inter_area = (x2_inter - x1_inter) * (y2_inter - y1_inter)

        # 计算人员检测框面积
        person_area = (x2_p - x1_p) * (y2_p - y1_p)

        # 计算重叠率
        if person_area > 0:
            return inter_area / person_area

        return 0.0

    def _check_reverse_entry(
        self,
        door_id: str,
        detections: List[Any],
        door_area: tuple,
        frame_timestamp: float,
    ) -> Optional[ViolationEvent]:
        """
        检测逆向闯入违规

        Args:
            door_id: 门编号
            detections: 检测结果列表
            door_area: 门区域坐标
            frame_timestamp: 帧时间戳

        Returns:
            违规事件或None
        """
        dx1, dy1, dx2, dy2 = door_area
        door_bottom = dy2

        current_door_mode = self._door_modes.get(door_id, DoorMode.ENTRY)

        for detection in detections:
            if detection.class_name != "person":
                continue

            track_id = getattr(detection, "track_id", None)
            if track_id is None:
                continue

            # 已经触发过违规的人员，跳过
            if track_id in self._violated_persons:
                continue

            # 获取人员状态
            person_state = self._person_states.get(track_id)
            if person_state is None:
                continue

            # 检查人员是否与此门关联
            mapped_door = self._person_door_mapping.get(track_id)
            if mapped_door != door_id:
                continue

            # 获取人员检测框底部Y坐标
            x1_p, y1_p, x2_p, y2_p = detection.bbox
            person_bottom = y2_p

            violation_detected = False
            violation_description = ""

            if person_state == PersonState.OUTGOING:
                # 人员状态为"出"，检查是否成功出门
                # 出门成功判定：人员检测框底部Y > 门底部Y (人员已经走到门外)
                # 或者：人员检测框底部Y < 门底部Y 但人员已经离开了门区域(重叠度<0.5)
                overlap_ratio = self._calculate_overlap_ratio(detection.bbox, door_area)

                if person_bottom > door_bottom:
                    # 人员已经走到门外(底部超过门底部)
                    if current_door_mode == DoorMode.ENTRY:
                        # 门是入口门，但人员从里面出去 → 违规
                        violation_detected = True
                        violation_description = (
                            f"人员{track_id}从入口门逆向出门(已出门外)"
                        )
                        logger.warning(
                            f"逆向闯入违规: {violation_description} (门{door_id}状态=入口门, person_bottom={person_bottom}, door_bottom={door_bottom})"
                        )
                    else:
                        # 门是出口门，符合预期
                        logger.debug(f"人员{track_id}正常从出口门出门")
                        # 标记此人员已处理完毕
                        self._violated_persons.add(track_id)
                elif overlap_ratio < 0.3:
                    # 人员几乎完全离开门区域(重叠度<30%),也判定为出门成功
                    if current_door_mode == DoorMode.ENTRY:
                        # 门是入口门，但人员从里面出去 → 违规
                        violation_detected = True
                        violation_description = (
                            f"人员{track_id}从入口门逆向出门(已离门区域)"
                        )
                        logger.warning(
                            f"逆向闯入违规: {violation_description} (门{door_id}状态=入口门, overlap_ratio={overlap_ratio:.2f})"
                        )
                    else:
                        # 门是出口门，符合预期
                        logger.debug(f"人员{track_id}正常从出口门出门")
                        # 标记此人员已处理完毕
                        self._violated_persons.add(track_id)

            elif person_state == PersonState.INCOMING:
                # 人员状态为"入"，检查是否成功入门
                # 入门成功判定：人员检测框底部Y < 门底部Y（即人员已经进入门内）
                # 注意：这里的逻辑是人员从外面进入门区域
                # 计算与门区域的重叠度来判断是否已经进入
                overlap_ratio = self._calculate_overlap_ratio(detection.bbox, door_area)

                if overlap_ratio >= 0.9:
                    # 人员几乎完全在门区域内，判定为入门成功
                    if current_door_mode == DoorMode.EXIT:
                        # 门是出口门，但人员从外面进来 → 违规
                        violation_detected = True
                        violation_description = f"人员{track_id}从出口门逆向入门"
                        logger.warning(
                            f"逆向闯入违规: {violation_description} (门{door_id}状态=出口门)"
                        )
                    else:
                        # 门是入口门，符合预期
                        logger.debug(f"人员{track_id}正常从入口门入门")
                        # 标记此人员已处理完毕
                        self._violated_persons.add(track_id)

            if violation_detected:
                # 标记此人员已触发违规
                self._violated_persons.add(track_id)

                # 创建违规事件
                details = {
                    "person_id": track_id,
                    "door_id": door_id,
                    "person_state": person_state.value,
                    "door_mode": current_door_mode.value,
                    "description": violation_description,
                    "person_bbox": list(detection.bbox),
                    "door_area": list(door_area),
                }

                violation_event = self.create_violation_event(
                    violation_type=self.rule_name,
                    details=details,
                    severity="serious",
                    door_id=door_id,
                )

                # 记录事件时间戳
                violation_event.event_timestamp = frame_timestamp

                return violation_event

        return None

    def _cleanup_left_persons(self, detections: List[Any]) -> None:
        """
        清理已离开检测区域的人员记录

        Args:
            detections: 检测结果列表
        """
        # 获取当前检测到的人员ID集合
        current_persons = set()
        for detection in detections:
            if detection.class_name == "person":
                track_id = getattr(detection, "track_id", None)
                if track_id is not None:
                    current_persons.add(track_id)

        # 找出已离开的人员
        all_tracked = set(self._person_states.keys())
        left_persons = all_tracked - current_persons

        # 清理离开人员的记录
        for person_id in left_persons:
            if person_id in self._person_states:
                del self._person_states[person_id]
            if person_id in self._person_door_mapping:
                del self._person_door_mapping[person_id]
            if person_id in self._person_first_seen:
                self._person_first_seen.remove(person_id)
            if person_id in self._violated_persons:
                self._violated_persons.remove(person_id)

        if left_persons:
            logger.debug(f"清理已离开人员: {list(left_persons)}")

    def get_door_mode(self, door_id: str) -> str:
        """
        获取门的当前模式（用于调试）

        Args:
            door_id: 门编号

        Returns:
            门模式字符串
        """
        mode = self._door_modes.get(door_id, DoorMode.ENTRY)
        return mode.value

    def get_person_state(self, track_id: int) -> Optional[str]:
        """
        获取人员的当前状态（用于调试）

        Args:
            track_id: 跟踪ID

        Returns:
            人员状态字符串或None
        """
        state = self._person_states.get(track_id)
        return state.value if state else None

    def reset(self) -> None:
        """重置规则状态（用于测试或重新初始化）"""
        self._door_modes.clear()
        self._door_out_frame_counts.clear()
        self._door_no_out_frame_counts.clear()
        self._person_states.clear()
        self._person_door_mapping.clear()
        self._person_first_seen.clear()
        self._violated_persons.clear()
        self._event_timestamps.clear()
        logger.info("逆向闯入规则状态已重置")

    def get_status(self, door_id: str = None) -> Dict[str, Any]:
        """
        获取规则状态信息（用于调试）

        Args:
            door_id: 门编号（可选，如果提供则只返回该门的状态）

        Returns:
            状态信息字典
        """
        if door_id:
            return {
                "door_id": door_id,
                "door_mode": self.get_door_mode(door_id),
                "door_out_frame_count": self._door_out_frame_counts.get(door_id, 0),
                "door_no_out_frame_count": self._door_no_out_frame_counts.get(
                    door_id, 0
                ),
            }
        else:
            return {
                "enabled": self.enabled,
                "door_modes": {k: v.value for k, v in self._door_modes.items()},
                "tracked_persons": len(self._person_states),
                "violated_persons": len(self._violated_persons),
                "parameters": {
                    "door_out_debounce_frames": self.door_out_debounce_frames,
                    "overlap_threshold": self.overlap_threshold,
                },
            }
