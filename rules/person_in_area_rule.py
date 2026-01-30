"""
识别区域有人违规规则
检测识别区域内是否有人员存在
采用持续时间延长机制，避免重复触发
"""

import logging
from typing import Dict, Any, Optional
from .base_rule import BaseViolationRule, ViolationEvent


logger = logging.getLogger(__name__)


class PersonInAreaRule(BaseViolationRule):
    """
    识别区域有人违规规则

    逻辑说明：
    - 每次检测到人员就记录违规状态
    - 违规状态持续时间可配置（默认3秒）
    - 只要检测到就延长时间，避免重复触发
    - 违规事件仅在状态首次激活时触发一次
    - 注意：每个通道必须创建独立的规则实例，避免状态共享
    """

    def __init__(
        self, enabled: bool = True, parameters: Optional[Dict[str, Any]] = None
    ):
        """
        初始化识别区域有人规则

        Args:
            enabled: 是否启用
            parameters: 规则参数，可包含:
                - duration_seconds: 违规状态持续时间（秒），默认3秒
        """
        super().__init__("person_in_area", enabled, parameters)

        # 违规状态持续时间（秒）
        self.duration_seconds = self.parameters.get("duration_seconds", 3.0)

        # 实例级违规状态（每个实例独立，避免多通道状态共享）
        self._violation_status = {
            "active": False,
            "expire_timestamp": 0.0,
            "first_detected_timestamp": None,
            "event_triggered": False,
        }

    def get_rule_description(self) -> str:
        """获取规则描述"""
        return (
            f"识别区域有人规则：检测到人员时触发违规，状态持续{self.duration_seconds}秒"
        )

    def check_violation(self, context: Dict[str, Any]) -> Optional[ViolationEvent]:
        """
        检查是否违规

        Args:
            context: 检查上下文，应包含:
                - detections: 检测结果列表
                - frame_timestamp: 帧时间戳（优先使用）

        Returns:
            违规事件或None
        """
        if not self.enabled:
            return None

        detections = context.get("detections", [])

        # 获取当前帧时间戳（优先使用context中的，避免时间戳跳变）
        current_timestamp = context.get("frame_timestamp")
        if current_timestamp is None and detections:
            current_timestamp = detections[0].frame_timestamp

        if current_timestamp is None:
            return None

        # 检测当前帧中是否有人员（不区分大小写匹配）
        person_detected = any(
            detection.class_name.lower() == "person" for detection in detections
        )

        if person_detected:
            # 检测到人员，延长或激活违规状态
            new_expire_time = current_timestamp + self.duration_seconds

            if not self._violation_status["active"]:
                # 首次激活违规状态
                self._violation_status["active"] = True
                self._violation_status["first_detected_timestamp"] = current_timestamp
                self._violation_status["expire_timestamp"] = new_expire_time
                self._violation_status["event_triggered"] = False
                logger.debug(f"识别区域有人违规状态激活")
            else:
                # 已有违规状态，延长到期时间
                if new_expire_time > self._violation_status["expire_timestamp"]:
                    self._violation_status["expire_timestamp"] = new_expire_time
                logger.debug(f"识别区域有人违规状态延长")

            # 检查是否需要触发违规事件（仅首次激活时触发）
            if (
                self._violation_status["active"]
                and not self._violation_status["event_triggered"]
            ):
                self._violation_status["event_triggered"] = True

                # 统计当前检测到的人员数量
                person_count = sum(
                    1 for d in detections if d.class_name.lower() == "person"
                )

                details = {
                    "duration_seconds": self.duration_seconds,
                    "person_count": person_count,
                    "description": f"识别区域检测到{person_count}人，状态持续{self.duration_seconds}秒",
                }

                violation_event = self.create_violation_event(
                    violation_type=self.rule_name, details=details, severity="warning"
                )

                # 设置事件时间戳为首次检测到的时间
                violation_event.event_timestamp = self._violation_status[
                    "first_detected_timestamp"
                ]

                logger.info(f"触发识别区域有人违规，检测到{person_count}人")
                return violation_event
        else:
            # 未检测到人员，检查状态是否过期
            if (
                self._violation_status["active"]
                and current_timestamp > self._violation_status["expire_timestamp"]
            ):
                # 状态已过期，重置
                self._violation_status["active"] = False
                self._violation_status["event_triggered"] = False
                self._violation_status["first_detected_timestamp"] = None
                logger.debug(f"识别区域有人违规状态已过期，重置")

        return None

    def is_violation_active(self, current_timestamp: float) -> bool:
        """
        检查违规状态是否活跃

        Args:
            current_timestamp: 当前时间戳

        Returns:
            是否处于违规状态
        """
        if self._violation_status["active"]:
            return current_timestamp <= self._violation_status["expire_timestamp"]
        return False

    def get_violation_expire_time(self) -> Optional[float]:
        """
        获取违规状态到期时间

        Returns:
            到期时间戳，如果没有活跃状态则返回None
        """
        if self._violation_status["active"]:
            return self._violation_status["expire_timestamp"]
        return None

    def reset_status(self) -> None:
        """
        重置违规状态
        """
        self._violation_status = {
            "active": False,
            "expire_timestamp": 0.0,
            "first_detected_timestamp": None,
            "event_triggered": False,
        }
        logger.debug("重置识别区域有人违规状态")
