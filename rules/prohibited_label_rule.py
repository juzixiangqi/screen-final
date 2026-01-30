"""
禁止出现标签违规规则（通用规则）
检测到指定的YOLO标签时触发违规，采用持续时间延长机制
类似于squat_rule和warning_light_rule，但更加通用，可配置要检测的标签
"""

from typing import Dict, Any, Optional, List
from .base_rule import BaseViolationRule, ViolationEvent
import logging

logger = logging.getLogger(__name__)


class ProhibitedLabelRule(BaseViolationRule):
    """
    禁止出现标签违规规则（通用规则）

    特点：
    - 可配置要检测的YOLO类别列表
    - 支持同时检测多个类别（任一出现即触发）
    - 采用持续时间延长机制，避免重复触发
    - 全局单一状态（不区分门区域）

    使用示例：
    1. 检测单一类别（类似squat_rule）：
       parameters = {
           'prohibited_labels': ['squat'],
           'duration_seconds': 3.0
       }

    2. 检测多个类别（如同时检测squat和某个新标签）：
       parameters = {
           'prohibited_labels': ['squat', 'dangerous_item'],
           'duration_seconds': 5.0
       }

    3. 自定义违规类型名称（用于区分不同实例）：
       parameters = {
           'prohibited_labels': ['weapon'],
           'violation_type_name': 'weapon_detected',  # 自定义类型名
           'duration_seconds': 10.0
       }
    """

    def __init__(
        self, enabled: bool = True, parameters: Optional[Dict[str, Any]] = None
    ):
        """
        初始化禁止出现标签规则

        Args:
            enabled: 是否启用
            parameters: 规则参数，可包含:
                - prohibited_labels: 禁止出现的YOLO类别列表（必需）
                - duration_seconds: 违规状态持续时间（秒），默认3秒
                - violation_type_name: 自定义违规类型名称（可选，默认'prohibited_label'）
                - severity: 违规严重级别（可选，默认'warning'）
        """
        super().__init__("prohibited_label", enabled, parameters)

        # 获取禁止出现的标签列表
        self.prohibited_labels: List[str] = self.parameters.get("prohibited_labels", [])
        if not self.prohibited_labels:
            logger.warning(
                "ProhibitedLabelRule: 未配置prohibited_labels参数，规则将不会触发任何违规"
            )
            self.prohibited_labels = []

        # 违规状态持续时间（秒）
        self.duration_seconds = self.parameters.get("duration_seconds", 3.0)

        # 自定义违规类型名称（用于区分不同实例）
        self.custom_violation_type = self.parameters.get(
            "violation_type_name", "prohibited_label"
        )

        # 严重级别
        self.severity = self.parameters.get("severity", "warning")

        # 全局违规状态（单一状态，不区分门区域）
        self._violation_status = {
            "active": False,
            "expire_timestamp": 0.0,
            "first_detected_timestamp": None,
            "event_triggered": False,
            "detected_labels": [],  # 记录检测到的标签
        }

        logger.info(
            f"ProhibitedLabelRule初始化完成: prohibited_labels={self.prohibited_labels}, "
            f"duration={self.duration_seconds}s, custom_type={self.custom_violation_type}"
        )

    def requires_door_area(self) -> bool:
        """
        ProhibitedLabel规则不需要门区域，是全局规则
        """
        return False

    def get_rule_description(self) -> str:
        """获取规则描述"""
        labels_str = ", ".join(self.prohibited_labels)
        return (
            f"禁止出现标签规则：检测到 [{labels_str}] 时触发违规，"
            f"状态持续{self.duration_seconds}秒，严重级别：{self.severity}"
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
            logger.debug("ProhibitedLabelRule未启用，跳过检测")
            return None

        if not self.prohibited_labels:
            logger.debug("ProhibitedLabelRule未配置prohibited_labels，跳过检测")
            return None

        detections = context.get("detections", [])

        # 获取当前帧时间戳（优先使用context中的，避免时间戳跳变）
        current_timestamp = context.get("frame_timestamp")
        if current_timestamp is None and detections:
            current_timestamp = detections[0].frame_timestamp

        if current_timestamp is None:
            logger.warning("ProhibitedLabelRule: 无法获取frame_timestamp，跳过检测")
            return None

        # 检测当前帧中是否有禁止出现的标签
        detected_labels = []
        detected_counts = {}

        for detection in detections:
            if detection.class_name in self.prohibited_labels:
                detected_labels.append(detection.class_name)
                detected_counts[detection.class_name] = (
                    detected_counts.get(detection.class_name, 0) + 1
                )

        # 是否检测到禁止标签
        prohibited_detected = len(detected_labels) > 0

        # 🔍 调试日志
        if detections:
            all_classes = [d.class_name for d in detections]
            logger.info(f"[ProhibitedLabelRule] 当前帧检测到的类别: {all_classes}")
            logger.info(
                f"[ProhibitedLabelRule] 禁止标签: {self.prohibited_labels}, "
                f"detected={prohibited_detected}, detected_labels={detected_labels}, "
                f"active={self._violation_status['active']}, event_triggered={self._violation_status['event_triggered']}"
            )

        if prohibited_detected:
            # 检测到禁止标签，延长或激活违规状态
            new_expire_time = current_timestamp + self.duration_seconds

            if not self._violation_status["active"]:
                # 首次激活违规状态
                self._violation_status["active"] = True
                self._violation_status["first_detected_timestamp"] = current_timestamp
                self._violation_status["expire_timestamp"] = new_expire_time
                self._violation_status["event_triggered"] = False
                self._violation_status["detected_labels"] = list(
                    set(detected_labels)
                )  # 去重
                logger.info(
                    f"✅ [ProhibitedLabelRule] 违规状态首次激活，检测到标签: {self._violation_status['detected_labels']}, "
                    f"将于{current_timestamp:.2f}+{self.duration_seconds}s后过期"
                )
            else:
                # 已有违规状态，延长到期时间
                if new_expire_time > self._violation_status["expire_timestamp"]:
                    self._violation_status["expire_timestamp"] = new_expire_time
                # 更新检测到的标签列表（合并）
                self._violation_status["detected_labels"] = list(
                    set(self._violation_status["detected_labels"] + detected_labels)
                )
                logger.info(
                    f"⏱️ [ProhibitedLabelRule] 违规状态延长，当前检测到的标签: {detected_labels}, "
                    f"event_triggered={self._violation_status['event_triggered']}"
                )

            # 检查是否需要触发违规事件（仅首次激活时触发）
            if (
                self._violation_status["active"]
                and not self._violation_status["event_triggered"]
            ):
                self._violation_status["event_triggered"] = True
                logger.info(f"🚨 [ProhibitedLabelRule] 准备触发违规事件...")

                # 构建违规详情
                details = {
                    "duration_seconds": self.duration_seconds,
                    "prohibited_labels": self.prohibited_labels,
                    "detected_labels": self._violation_status["detected_labels"],
                    "detected_counts": detected_counts,
                    "description": f"检测到禁止出现的标签: {', '.join(self._violation_status['detected_labels'])}，"
                    f"违规状态持续{self.duration_seconds}秒",
                }

                # 使用自定义违规类型名称（如果配置了）
                violation_type_to_use = self.custom_violation_type

                violation_event = self.create_violation_event(
                    violation_type=violation_type_to_use,
                    details=details,
                    severity=self.severity,
                )

                # 设置事件时间戳为首次检测到的时间
                violation_event.event_timestamp = self._violation_status[
                    "first_detected_timestamp"
                ]

                logger.warning(
                    f"🚨🚨🚨 [ProhibitedLabelRule] 触发违规事件! "
                    f"type={violation_type_to_use}, labels={self._violation_status['detected_labels']}, "
                    f"details={details}"
                )
                return violation_event
            else:
                logger.info(
                    f"⚠️ [ProhibitedLabelRule] 禁止标签已检测到，但违规事件已触发过(event_triggered=True)，不再重复触发"
                )
        else:
            # 未检测到禁止标签，检查状态是否过期
            if (
                self._violation_status["active"]
                and current_timestamp > self._violation_status["expire_timestamp"]
            ):
                # 状态已过期，重置
                logger.info(
                    f"♻️ [ProhibitedLabelRule] 违规状态已过期，重置 (active: True -> False)"
                )
                self._violation_status["active"] = False
                self._violation_status["event_triggered"] = False
                self._violation_status["first_detected_timestamp"] = None
                self._violation_status["detected_labels"] = []
            elif self._violation_status["active"]:
                logger.debug(
                    f"⏳ [ProhibitedLabelRule] 违规状态仍活跃，"
                    f"剩余{self._violation_status['expire_timestamp'] - current_timestamp:.2f}秒"
                )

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
            "detected_labels": [],
        }
        logger.debug("重置禁止出现标签违规状态")

    def get_prohibited_labels(self) -> List[str]:
        """
        获取当前配置的禁止标签列表

        Returns:
            禁止标签列表
        """
        return self.prohibited_labels.copy()
