"""
违规动作（squat）违规规则
检测识别区域内是否有违规动作（squat）存在
采用持续时间延长机制，避免重复触发
"""

import logging
from typing import Dict, Any, Optional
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
    - 全局单一状态（不区分门区域）
    """

    def __init__(
        self, enabled: bool = True, parameters: Optional[Dict[str, Any]] = None
    ):
        """
        初始化违规动作规则

        Args:
            enabled: 是否启用
            parameters: 规则参数，可包含:
                - duration_seconds: 违规状态持续时间（秒），默认3秒
        """
        super().__init__("squat", enabled, parameters)

        # 违规状态持续时间（秒）
        self.duration_seconds = self.parameters.get("duration_seconds", 3.0)

        # 全局违规动作状态（单一状态，不区分门区域）
        self._violation_status = {
            "active": False,
            "expire_timestamp": 0.0,
            "first_detected_timestamp": None,
            "event_triggered": False,
        }

    def requires_door_area(self) -> bool:
        """
        Squat规则不需要门区域，是全局规则
        """
        return False

    def get_rule_description(self) -> str:
        """获取规则描述"""
        return f"违规动作规则：检测到squat动作时触发违规，状态持续{self.duration_seconds}秒"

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
            logger.debug("Squat规则未启用，跳过检测")
            return None

        detections = context.get("detections", [])

        # 获取当前帧时间戳（优先使用context中的，避免时间戳跳变）
        current_timestamp = context.get("frame_timestamp")
        if current_timestamp is None and detections:
            current_timestamp = detections[0].frame_timestamp

        if current_timestamp is None:
            logger.warning("Squat规则: 无法获取frame_timestamp，跳过检测")
            return None

        # 检测当前帧中是否有squat动作
        squat_detected = any(
            detection.class_name == "squat" for detection in detections
        )

        # 🔍 调试日志: 打印所有检测到的类别名称
        if detections:
            detected_classes = [d.class_name for d in detections]
            logger.info(f"[Squat规则] 当前帧检测到的类别: {detected_classes}")
            logger.info(
                f"[Squat规则] squat_detected={squat_detected}, active={self._violation_status['active']}, event_triggered={self._violation_status['event_triggered']}"
            )

        if squat_detected:
            # 检测到squat动作，延长或激活违规状态
            new_expire_time = current_timestamp + self.duration_seconds

            if not self._violation_status["active"]:
                # 首次激活违规状态
                self._violation_status["active"] = True
                self._violation_status["first_detected_timestamp"] = current_timestamp
                self._violation_status["expire_timestamp"] = new_expire_time
                self._violation_status["event_triggered"] = False
                logger.info(
                    f"✅ [Squat规则] 违规动作状态首次激活 (将于{current_timestamp:.2f}+{self.duration_seconds}s后过期)"
                )
            else:
                # 已有违规状态，延长到期时间
                if new_expire_time > self._violation_status["expire_timestamp"]:
                    self._violation_status["expire_timestamp"] = new_expire_time
                logger.info(
                    f"⏱️ [Squat规则] 违规动作状态延长 (event_triggered={self._violation_status['event_triggered']})"
                )

            # 检查是否需要触发违规事件（仅首次激活时触发）
            if (
                self._violation_status["active"]
                and not self._violation_status["event_triggered"]
            ):
                self._violation_status["event_triggered"] = True
                logger.info(f"🚨 [Squat规则] 准备触发违规事件...")

                # 统计当前检测到的squat数量
                squat_count = sum(1 for d in detections if d.class_name == "squat")

                details = {
                    "duration_seconds": self.duration_seconds,
                    "squat_count": squat_count,
                    "description": f"识别区域检测到{squat_count}个违规动作，状态持续{self.duration_seconds}秒",
                }

                violation_event = self.create_violation_event(
                    violation_type=self.rule_name, details=details, severity="warning"
                )

                # 设置事件时间戳为首次检测到的时间
                violation_event.event_timestamp = self._violation_status[
                    "first_detected_timestamp"
                ]

                logger.warning(
                    f"🚨🚨🚨 [Squat规则] 触发违规事件! squat_count={squat_count}, details={details}"
                )
                return violation_event
            else:
                logger.info(
                    f"⚠️ [Squat规则] squat已检测到，但违规事件已触发过(event_triggered=True)，不再重复触发"
                )
        else:
            # 未检测到squat动作，检查状态是否过期
            if (
                self._violation_status["active"]
                and current_timestamp > self._violation_status["expire_timestamp"]
            ):
                # 状态已过期，重置
                logger.info(
                    f"♻️ [Squat规则] 违规状态已过期，重置 (active: True -> False)"
                )
                self._violation_status["active"] = False
                self._violation_status["event_triggered"] = False
                self._violation_status["first_detected_timestamp"] = None
            elif self._violation_status["active"]:
                logger.debug(
                    f"⏳ [Squat规则] 违规状态仍活跃，剩余{self._violation_status['expire_timestamp'] - current_timestamp:.2f}秒"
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
        }
        logger.debug("重置违规动作状态")
