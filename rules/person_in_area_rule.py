"""
识别区域有人违规规则
检测识别区域内是否有人员存在
"""

import logging
from typing import Dict, Any, Optional, Set
from .base_rule import BaseViolationRule, ViolationEvent


logger = logging.getLogger(__name__)


class PersonInAreaRule(BaseViolationRule):
    """识别区域有人违规规则"""

    def __init__(self, enabled: bool = True, parameters: Optional[Dict[str, Any]] = None):
        """
        初始化识别区域有人规则

        Args:
            enabled: 是否启用
            parameters: 规则参数
        """
        super().__init__("person_in_area", enabled, parameters)

        # 记录已触发违规的人员(使用检测框中心位置作为ID)
        self._triggered_persons: Set[int] = set()

    def get_rule_description(self) -> str:
        """获取规则描述"""
        return "识别区域有人规则：检测到识别区域内有人员时触发违规（每人仅触发一次）"

    def _get_person_id(self, detection) -> int:
        """
        根据检测框中心位置生成简单ID

        Args:
            detection: 检测结果

        Returns:
            人员ID (基于中心位置的hash)
        """
        x1, y1, x2, y2 = detection.bbox
        center_x = (x1 + x2) // 2
        center_y = (y1 + y2) // 2
        # 使用中心点坐标和框大小生成hash
        return hash((center_x, center_y, x2 - x1, y2 - y1))

    def check_violation(self, context: Dict[str, Any]) -> Optional[ViolationEvent]:
        """
        检查是否违规 - 检测到新人就触发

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

        logger.info(f"门{door_id}: person_in_area规则检查,共有{len(detections)}个检测结果,时间戳={current_timestamp}")

        # 统计当前帧中的人员并生成ID
        current_person_ids = set()
        for detection in detections:
            # 使用不区分大小写的匹配，兼容 "person" 和 "Person"
            if detection.class_name.lower() == 'person':
                person_id = self._get_person_id(detection)
                current_person_ids.add(person_id)
                logger.debug(f"  - 检测到person, id={person_id}, bbox={detection.bbox}")

        logger.info(f"门{door_id}: 检测到{len(current_person_ids)}人,已触发{len(self._triggered_persons)}人")

        # 检查新出现的人员
        new_persons = current_person_ids - self._triggered_persons

        logger.info(f"门{door_id}: 新人数量={len(new_persons)}, 时间戳有效={current_timestamp is not None}")

        if new_persons and current_timestamp is not None:
            # 有新的人员,记录并触发违规
            self._triggered_persons.update(new_persons)

            details = {
                'new_persons_count': len(new_persons),
                'total_persons': len(current_person_ids),
                'description': f'识别区域检测到{len(new_persons)}个新人,共{len(current_person_ids)}人'
            }

            violation_event = self.create_violation_event(
                door_id=door_id,
                violation_type=self.rule_name,
                details=details,
                severity="warning"
            )

            # 设置事件时间戳
            violation_event.event_timestamp = current_timestamp

            logger.warning(f"门{door_id}识别区域有人违规: 检测到{len(new_persons)}个新人")
            return violation_event

        logger.info(f"门{door_id}: 未触发违规 (new_persons={len(new_persons)}, timestamp={current_timestamp})")
        return None
