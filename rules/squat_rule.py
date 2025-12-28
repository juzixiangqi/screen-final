"""
违规动作（squat）违规规则
检测识别区域内是否有违规动作（squat）存在，每个动作只能触发一次违规
"""

import logging
from typing import Dict, Any, Optional, Set
from collections import defaultdict
from .base_rule import BaseViolationRule, ViolationEvent


logger = logging.getLogger(__name__)


class SquatRule(BaseViolationRule):
    """违规动作（squat）违规规则"""

    def __init__(self, enabled: bool = True, parameters: Optional[Dict[str, Any]] = None):
        """
        初始化违规动作规则

        Args:
            enabled: 是否启用
            parameters: 规则参数
        """
        super().__init__("squat", enabled, parameters)

        # 记录每个门的已触发违规的动作ID
        self._triggered_squats: Dict[str, Set[int]] = defaultdict(set)

        # 记录动作首次检测到的时间戳(用于违规视频保存)
        self._squat_first_detected_timestamps: Dict[str, Dict[int, float]] = defaultdict(dict)
        # 格式: {door_id: {squat_id: timestamp}}

    def get_rule_description(self) -> str:
        """获取规则描述"""
        return "违规动作规则：检测到识别区域内有违规动作（squat）时触发违规（每动作仅触发一次）"

    def check_violation(self, context: Dict[str, Any]) -> Optional[ViolationEvent]:
        """
        检查是否违规

        Args:
            context: 检查上下文，应包含:
                - door_id: 门编号
                - detections: 检测结果列表

        Returns:
            违规事件或None
        """
        if not self.enabled:
            return None

        door_id = context.get('door_id')
        detections = context.get('detections', [])

        # 获取当前帧时间戳
        current_timestamp = None
        if detections:
            current_timestamp = detections[0].frame_timestamp

        # 检测当前帧中的违规动作
        current_squats = set()
        for detection in detections:
            if detection.class_name == 'squat':
                track_id = getattr(detection, 'track_id', None)
                if track_id is not None:
                    current_squats.add(track_id)

        # 检查新出现的违规动作（未触发过违规的动作）
        new_squats = current_squats - self._triggered_squats.get(door_id, set())

        if new_squats and current_timestamp is not None:
            # 有新的违规动作出现
            for squat_id in new_squats:
                # 记录首次检测到的时间戳
                self._squat_first_detected_timestamps[door_id][squat_id] = current_timestamp
                logger.debug(f"门{door_id}: 检测到新违规动作{squat_id}，时间戳: {current_timestamp}")

            # 为每个新动作触发违规事件
            # 注意：这里只返回第一个违规事件，避免一次返回多个事件
            if new_squats:
                first_squat_id = list(new_squats)[0]
                first_timestamp = self._squat_first_detected_timestamps[door_id][first_squat_id]

                details = {
                    'new_squats_count': len(new_squats),
                    'squat_ids': list(new_squats),
                    'description': f'识别区域检测到{len(new_squats)}个违规动作'
                }

                violation_event = self.create_violation_event(
                    door_id=door_id,
                    violation_type=self.rule_name,
                    details=details,
                    severity="warning"
                )

                # 设置事件时间戳为首次检测到动作的时间
                violation_event.event_timestamp = first_timestamp

                # 标记这些动作已触发违规
                self._triggered_squats[door_id].update(new_squats)

                logger.warning(f"门{door_id}违规动作违规: {len(new_squats)}个动作")
                return violation_event

        return None

    def reset_squat_tracking(self, door_id: str, squat_ids: Optional[Set[int]] = None) -> None:
        """
        重置动作跟踪状态

        当动作离开识别区域时调用，清除该动作的违规记录，允许其再次触发违规

        Args:
            door_id: 门编号
            squat_ids: 要清除的动作ID集合，None表示清除所有
        """
        if squat_ids is None:
            # 清除所有动作
            if door_id in self._triggered_squats:
                for squat_id in self._triggered_squats[door_id]:
                    if squat_id in self._squat_first_detected_timestamps.get(door_id, {}):
                        del self._squat_first_detected_timestamps[door_id][squat_id]
                self._triggered_squats[door_id].clear()
                logger.debug(f"门{door_id}: 清除所有动作的违规记录")
        else:
            # 清除指定动作
            for squat_id in squat_ids:
                if squat_id in self._triggered_squats.get(door_id, set()):
                    self._triggered_squats[door_id].remove(squat_id)
                    logger.debug(f"门{door_id}: 动作{squat_id}离开识别区域，清除违规记录")

                if squat_id in self._squat_first_detected_timestamps.get(door_id, {}):
                    del self._squat_first_detected_timestamps[door_id][squat_id]

    def get_triggered_squats_count(self, door_id: str) -> int:
        """
        获取已触发违规的动作数量

        Args:
            door_id: 门编号

        Returns:
            已触发违规的动作数量
        """
        return len(self._triggered_squats.get(door_id, set()))

    def reset_all(self, door_id: Optional[str] = None) -> None:
        """
        重置所有状态

        Args:
            door_id: 门编号，None则重置所有门
        """
        if door_id is None:
            self._triggered_squats.clear()
            self._squat_first_detected_timestamps.clear()
            logger.debug("重置所有门的违规动作违规状态")
        else:
            if door_id in self._triggered_squats:
                del self._triggered_squats[door_id]
            if door_id in self._squat_first_detected_timestamps:
                del self._squat_first_detected_timestamps[door_id]
            logger.debug(f"重置门{door_id}的违规动作违规状态")
