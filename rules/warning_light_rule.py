"""
警示灯闪烁违规规则
当检测到警示灯开启状态达到连续帧数阈值时触发违规
"""

from typing import Dict, Any, Optional
from collections import defaultdict
from .base_rule import BaseViolationRule, ViolationEvent


class WarningLightRule(BaseViolationRule):
    """警示灯闪烁违规规则"""
    
    def __init__(self, enabled: bool = True, parameters: Optional[Dict[str, Any]] = None):
        """
        初始化警示灯规则

        Args:
            enabled: 是否启用
            parameters: 规则参数，应包含min_frames（最小连续检测帧数）
        """
        super().__init__("warning_light", enabled, parameters)
        self.min_frames = self.parameters.get('min_frames', 3)

        # 记录每个门的警示灯状态历史
        self.light_status_history: Dict[str, list] = defaultdict(list)
        self.max_history_length = 10

        # 记录首次检测到警示灯开启的时间戳(用于违规视频保存)
        self._first_light_on_timestamps: Dict[str, float] = {}
    
    def get_rule_description(self) -> str:
        """获取规则描述"""
        return f"警示灯违规规则：连续{self.min_frames}帧检测到警示灯开启时触发违规"
    
    def check_violation(self, context: Dict[str, Any]) -> Optional[ViolationEvent]:
        """
        检查是否违规

        Args:
            context: 检查上下文，应包含:
                - door_id: 门编号
                - warning_light_detected: 是否检测到警示灯开启
                - detections: 检测结果列表(用于获取时间戳)

        Returns:
            违规事件或None
        """
        if not self.enabled:
            return None

        door_id = context.get('door_id')
        warning_light_detected = context.get('warning_light_detected', False)
        detections = context.get('detections', [])

        # 获取当前帧时间戳
        current_timestamp = None
        if detections:
            current_timestamp = detections[0].frame_timestamp

        # 更新状态历史
        history = self.light_status_history[door_id]
        history.append(warning_light_detected)

        # 保持历史长度
        if len(history) > self.max_history_length:
            history.pop(0)

        # 记录首次检测到警示灯开启的时间戳
        if warning_light_detected and door_id not in self._first_light_on_timestamps and current_timestamp is not None:
            self._first_light_on_timestamps[door_id] = current_timestamp

        # 如果警示灯关闭，清除记录
        if not warning_light_detected and door_id in self._first_light_on_timestamps:
            del self._first_light_on_timestamps[door_id]

        # 检查最近的帧是否连续检测到警示灯
        if len(history) >= self.min_frames:
            recent_frames = history[-self.min_frames:]
            if all(recent_frames):
                # 连续检测到警示灯开启，触发违规
                details = {
                    'consecutive_frames': self.min_frames,
                    'description': f'连续{self.min_frames}帧检测到警示灯开启'
                }

                violation_event = self.create_violation_event(
                    door_id=door_id,
                    violation_type=self.rule_name,
                    details=details,
                    severity="serious"
                )

                # 设置事件时间戳为首次亮起时间
                first_light_timestamp = self._first_light_on_timestamps.get(door_id)
                if first_light_timestamp is not None:
                    violation_event.event_timestamp = first_light_timestamp

                # 清空历史，避免重复触发
                self.light_status_history[door_id] = []
                if door_id in self._first_light_on_timestamps:
                    del self._first_light_on_timestamps[door_id]

                return violation_event

        return None
    
    def reset_history(self, door_id: Optional[str] = None) -> None:
        """
        重置状态历史
        
        Args:
            door_id: 门编号，None则重置所有
        """
        if door_id is None:
            self.light_status_history.clear()
        else:
            self.light_status_history[door_id] = []
