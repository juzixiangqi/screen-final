"""
违规动作（squat）违规规则
检测识别区域内是否有违规动作（squat）存在
采用持续时间延长机制，避免重复触发
"""

import logging
from typing import Dict, Any, Optional
from collections import defaultdict
from .base_rule import BaseViolationRule, ViolationEvent


logger = logging.getLogger(__name__)


class SquatRule(BaseViolationRule):
    """
    违规动作（squat）违规规则
    
    新逻辑：
    - 每次检测到squat动作就记录违规状态
    - 违规状态持续时间可配置（默认3秒）
    - 只要检测到就延长时间，避免重复触发
    - 违规事件仅在状态首次激活时触发一次
    """

    def __init__(self, enabled: bool = True, parameters: Optional[Dict[str, Any]] = None):
        """
        初始化违规动作规则

        Args:
            enabled: 是否启用
            parameters: 规则参数，可包含:
                - duration_seconds: 违规状态持续时间（秒），默认3秒
        """
        super().__init__("squat", enabled, parameters)
        
        # 违规状态持续时间（秒）
        self.duration_seconds = self.parameters.get('duration_seconds', 3.0)
        
        # 每个门/区域的违规状态
        # 结构: {door_id: {'active': bool, 'expire_timestamp': float, 'first_detected_timestamp': float, 'event_triggered': bool}}
        self._violation_status: Dict[str, Dict[str, Any]] = defaultdict(lambda: {
            'active': False,
            'expire_timestamp': 0.0,
            'first_detected_timestamp': None,
            'event_triggered': False
        })

    def get_rule_description(self) -> str:
        """获取规则描述"""
        return f"违规动作规则：检测到squat动作时触发违规，状态持续{self.duration_seconds}秒"

    def check_violation(self, context: Dict[str, Any]) -> Optional[ViolationEvent]:
        """
        检查是否违规

        Args:
            context: 检查上下文，应包含:
                - door_id: 门编号/区域ID
                - detections: 检测结果列表

        Returns:
            违规事件或None
        """
        if not self.enabled:
            return None

        door_id = context.get('door_id', 'global')
        detections = context.get('detections', [])

        # 获取当前帧时间戳
        current_timestamp = None
        if detections:
            current_timestamp = detections[0].frame_timestamp
        
        if current_timestamp is None:
            return None

        # 检测当前帧中是否有squat动作
        squat_detected = any(
            detection.class_name == 'squat' 
            for detection in detections
        )

        # 获取该区域的违规状态
        status = self._violation_status[door_id]
        
        if squat_detected:
            # 检测到squat动作，延长或激活违规状态
            new_expire_time = current_timestamp + self.duration_seconds
            
            if not status['active']:
                # 首次激活违规状态
                status['active'] = True
                status['first_detected_timestamp'] = current_timestamp
                status['expire_timestamp'] = new_expire_time
                status['event_triggered'] = False
                logger.debug(f"区域{door_id}: 违规动作状态激活")
            else:
                # 已有违规状态，延长到期时间
                if new_expire_time > status['expire_timestamp']:
                    status['expire_timestamp'] = new_expire_time
                    logger.debug(f"区域{door_id}: 违规动作状态延长")
            
            # 检查是否需要触发违规事件（仅首次激活时触发）
            if status['active'] and not status['event_triggered']:
                status['event_triggered'] = True
                
                # 统计当前检测到的squat数量
                squat_count = sum(1 for d in detections if d.class_name == 'squat')
                
                details = {
                    'duration_seconds': self.duration_seconds,
                    'squat_count': squat_count,
                    'description': f'识别区域检测到{squat_count}个违规动作，状态持续{self.duration_seconds}秒'
                }

                violation_event = self.create_violation_event(
                    door_id=door_id,
                    violation_type=self.rule_name,
                    details=details,
                    severity="warning"
                )

                # 设置事件时间戳为首次检测到的时间
                violation_event.event_timestamp = status['first_detected_timestamp']
                
                logger.info(f"触发违规动作违规")
                return violation_event
        else:
            # 未检测到squat动作，检查状态是否过期
            if status['active'] and current_timestamp > status['expire_timestamp']:
                # 状态已过期，重置
                status['active'] = False
                status['event_triggered'] = False
                status['first_detected_timestamp'] = None
                logger.debug(f"区域{door_id}: 违规动作状态已过期，重置")

        return None

    def is_violation_active(self, door_id: str, current_timestamp: float) -> bool:
        """
        检查指定区域的违规状态是否活跃
        
        Args:
            door_id: 门编号/区域ID
            current_timestamp: 当前时间戳
            
        Returns:
            是否处于违规状态
        """
        status = self._violation_status.get(door_id)
        if status and status['active']:
            return current_timestamp <= status['expire_timestamp']
        return False

    def get_violation_expire_time(self, door_id: str) -> Optional[float]:
        """
        获取违规状态到期时间
        
        Args:
            door_id: 门编号/区域ID
            
        Returns:
            到期时间戳，如果没有活跃状态则返回None
        """
        status = self._violation_status.get(door_id)
        if status and status['active']:
            return status['expire_timestamp']
        return None

    def reset_status(self, door_id: Optional[str] = None) -> None:
        """
        重置违规状态
        
        Args:
            door_id: 门编号/区域ID，None则重置所有
        """
        if door_id is None:
            self._violation_status.clear()
            logger.debug("重置所有区域的违规动作状态")
        else:
            if door_id in self._violation_status:
                self._violation_status[door_id] = {
                    'active': False,
                    'expire_timestamp': 0.0,
                    'first_detected_timestamp': None,
                    'event_triggered': False
                }
                logger.debug(f"重置区域{door_id}的违规动作状态")
