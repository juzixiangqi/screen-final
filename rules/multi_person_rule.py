"""
多人通行违规规则
当门开启时，同时通过的人数超过阈值则触发违规
"""

from typing import Dict, Any, Optional
from .base_rule import BaseViolationRule, ViolationEvent


class MultiPersonRule(BaseViolationRule):
    """多人通行违规规则"""
    
    def __init__(self, enabled: bool = True, parameters: Optional[Dict[str, Any]] = None):
        """
        初始化多人通行规则
        
        Args:
            enabled: 是否启用
            parameters: 规则参数，应包含threshold（人数阈值）
        """
        super().__init__("multi_person", enabled, parameters)
        self.threshold = self.parameters.get('threshold', 1)
    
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
                - passing_count: 正在通过的人数
                - entering_count: 正在进入的人数
                - leaving_count: 正在离开的人数
                
        Returns:
            违规事件或None
        """
        if not self.enabled:
            return None
        
        door_id = context.get('door_id')
        door_is_open = context.get('door_is_open', False)
        passing_count = context.get('passing_count', 0)
        entering_count = context.get('entering_count', 0)
        leaving_count = context.get('leaving_count', 0)
        
        # 如果门开启且通过人数超过阈值，则违规
        if door_is_open and passing_count > self.threshold:
            details = {
                'passing_count': passing_count,
                'entering_count': entering_count,
                'leaving_count': leaving_count,
                'threshold': self.threshold,
                'description': f'检测到{passing_count}人同时通过门（进入{entering_count}人，离开{leaving_count}人），超过阈值{self.threshold}人'
            }
            
            return self.create_violation_event(
                door_id=door_id,
                violation_type=self.rule_name,
                details=details,
                severity="warning"
            )
        
        return None
