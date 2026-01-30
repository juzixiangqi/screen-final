"""
违规规则基类
定义违规规则的统一接口
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional
from dataclasses import dataclass
from datetime import datetime
import uuid


@dataclass
class ViolationEvent:
    """违规事件数据类"""

    violation_id: str
    violation_type: str
    timestamp: datetime
    details: Dict[str, Any]
    severity: str = "warning"  # warning, serious, critical
    video_path: Optional[str] = None  # 违规视频文件路径
    event_timestamp: Optional[float] = None  # 事件发生时的视频时间戳(用于保存违规视频)
    # 可选属性，只有特定规则使用（如逆向闯入、多人通行）
    door_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        result = {
            "violation_id": self.violation_id,
            "violation_type": self.violation_type,
            "timestamp": self.timestamp.isoformat(),
            "details": self.details,
            "severity": self.severity,
            "video_path": self.video_path,
            "event_timestamp": self.event_timestamp,
        }
        # 只有存在door_id时才添加到字典
        if self.door_id is not None:
            result["door_id"] = self.door_id
        return result


class BaseViolationRule(ABC):
    """违规规则基类"""

    def __init__(
        self,
        rule_name: str,
        enabled: bool = True,
        parameters: Optional[Dict[str, Any]] = None,
    ):
        """
        初始化违规规则

        Args:
            rule_name: 规则名称
            enabled: 是否启用
            parameters: 规则参数
        """
        self.rule_name = rule_name
        self.enabled = enabled
        self.parameters = parameters or {}

    @abstractmethod
    def get_rule_description(self) -> str:
        """
        获取规则描述

        Returns:
            规则描述文本
        """
        pass

    @abstractmethod
    def check_violation(self, context: Dict[str, Any]) -> Optional[ViolationEvent]:
        """
        检查是否违规

        Args:
            context: 检查上下文，包含检测结果、跟踪结果等信息

        Returns:
            违规事件，如果不违规则返回None
        """
        pass

    def is_enabled(self) -> bool:
        """
        判断规则是否启用

        Returns:
            True表示启用，False表示禁用
        """
        return self.enabled

    def requires_door_area(self) -> bool:
        """
        判断规则是否需要门区域

        Returns:
            True表示需要门区域(如multi_person规则)
            False表示不需要门区域(如squat规则)
        """
        # 默认返回True，子类可以覆盖
        return True

    def set_enabled(self, enabled: bool) -> None:
        """
        设置规则启用状态

        Args:
            enabled: 是否启用
        """
        self.enabled = enabled

    def update_parameters(self, parameters: Dict[str, Any]) -> None:
        """
        更新规则参数

        Args:
            parameters: 新的参数字典
        """
        self.parameters.update(parameters)

    def create_violation_event(
        self,
        violation_type: str,
        details: Dict[str, Any],
        severity: str = "warning",
        door_id: Optional[str] = None,
    ) -> ViolationEvent:
        """
        创建违规事件

        Args:
            violation_type: 违规类型
            details: 违规详情
            severity: 违规级别
            door_id: 门编号（可选，只有特定规则如逆向闯入、多人通行才使用）

        Returns:
            违规事件对象
        """
        return ViolationEvent(
            violation_id=str(uuid.uuid4()),
            violation_type=violation_type,
            timestamp=datetime.now(),
            details=details,
            severity=severity,
            door_id=door_id,
        )
