"""
违规判定层
整合检测和跟踪结果，执行违规规则判定
"""

import logging
from typing import List, Dict, Any, Optional
from rules.base_rule import BaseViolationRule, ViolationEvent
from rules.multi_person_rule import MultiPersonRule
from rules.warning_light_rule import WarningLightRule
from rules.person_in_area_rule import PersonInAreaRule
from rules.squat_rule import SquatRule
from rules.reverse_entry_rule import ReverseEntryRule
from rules.prohibited_label_rule import ProhibitedLabelRule
from core.detector import DetectionResult
from core.tracker import ObjectTracker


logger = logging.getLogger(__name__)


class ViolationDetector:
    """违规检测器"""
    
    def __init__(self, config: Dict[str, Any]):
        """
        初始化违规检测器
        
        Args:
            config: 配置信息
        """
        self.config = config
        self.rules: List[BaseViolationRule] = []
        self.violation_history: List[ViolationEvent] = []
        
        # 初始化违规规则
        self._init_rules()
        
        logger.info(f"初始化违规检测器，加载{len(self.rules)}个规则")
    
    def _init_rules(self) -> None:
        """初始化违规规则"""
        # 从配置加载规则
        rule_configs = self.config.get('violation_rules', [])

        for rule_config in rule_configs:
            rule_name = rule_config.get('rule_name')
            enabled = rule_config.get('enabled', True)

            # 只加载启用的规则
            if not enabled:
                logger.debug(f"跳过已禁用的规则: {rule_name}")
                continue

            parameters = rule_config.get('parameters', {})

            # 根据规则名称创建规则实例
            if rule_name == 'multi_person':
                rule = MultiPersonRule(enabled=enabled, parameters=parameters)
                self.rules.append(rule)
                logger.info(f"加载规则: {rule.get_rule_description()}")

            elif rule_name == 'warning_light':
                rule = WarningLightRule(enabled=enabled, parameters=parameters)
                self.rules.append(rule)
                logger.info(f"加载规则: {rule.get_rule_description()}")

            elif rule_name == 'squat':
                rule = SquatRule(enabled=enabled, parameters=parameters)
                self.rules.append(rule)
                logger.info(f"加载规则: {rule.get_rule_description()}")

            elif rule_name == 'person_in_area':
                rule = PersonInAreaRule(enabled=enabled, parameters=parameters)
                self.rules.append(rule)
                logger.info(f"加载规则: {rule.get_rule_description()}")

            elif rule_name == 'reverse_entry':
                rule = ReverseEntryRule(enabled=enabled, parameters=parameters)
                self.rules.append(rule)
                logger.info(f"加载规则: {rule.get_rule_description()}")

            elif rule_name == 'prohibited_label':
                rule = ProhibitedLabelRule(enabled=enabled, parameters=parameters)
                self.rules.append(rule)
                logger.info(f"加载规则: {rule.get_rule_description()}")

            else:
                logger.warning(f"未知的规则类型: {rule_name}")
    
    def add_rule(self, rule: BaseViolationRule) -> None:
        """
        添加违规规则
        
        Args:
            rule: 违规规则对象
        """
        self.rules.append(rule)
        logger.info(f"添加规则: {rule.get_rule_description()}")
    
    def check_violations(self, context: Dict[str, Any]) -> List[ViolationEvent]:
        """
        检查违规（统一的违规检测接口）

        这是多通道引擎调用的主要方法，从 context 中提取所需信息进行违规检测。

        Args:
            context: 检查上下文，应包含:
                - door_id: 区域ID（门ID或通道ID）
                - detections: 检测结果列表
                - tracked_objects: 跟踪对象字典
                - frame: 当前帧（可选）
                - frame_timestamp: 帧时间戳（可选）

        Returns:
            违规事件列表
        """
        violations = []
        door_id = context.get('door_id', 'unknown')
        detections = context.get('detections', [])

        # 🔍 调试日志: 显示所有启用的规则
        enabled_rules = [r.rule_name for r in self.rules if r.is_enabled()]
        if enabled_rules and len(detections) > 0:
            # 只在有检测结果时打印，避免日志过多
            detected_classes = [d.class_name for d in detections]
            logger.info(f"[违规检测器] door_id={door_id}, 启用的规则={enabled_rules}, 检测到的类别={detected_classes}")

        # 遍历所有启用的规则进行检查
        for rule in self.rules:
            if rule.is_enabled():
                try:
                    logger.debug(f"[违规检测器] 调用规则: {rule.rule_name}")
                    violation = rule.check_violation(context)
                    if violation:
                        violations.append(violation)
                        self.violation_history.append(violation)
                        logger.warning(
                            f"✅ 检测到违规: {violation.violation_type} - "
                            f"{violation.details.get('description', '')}"
                        )
                except Exception as e:
                    logger.error(f"❌ 规则 {rule.rule_name} 检查异常: {e}", exc_info=True)

        return violations

    def check_global_violations(self, context: Dict[str, Any]) -> List[ViolationEvent]:
        """
        检测全局违规(不需要门区域的规则，如squat)

        Args:
            context: 检查上下文

        Returns:
            违规事件列表
        """
        violations = []
        door_id = context.get('door_id', 'unknown')
        detections = context.get('detections', [])

        # 只检测不需要门区域的规则
        global_rules = [r for r in self.rules if r.is_enabled() and not r.requires_door_area()]

        if global_rules:
            global_rule_names = [r.rule_name for r in global_rules]
            if len(detections) > 0:
                detected_classes = [d.class_name for d in detections]
                logger.info(f"[全局违规检测] door_id={door_id}, 全局规则={global_rule_names}, 检测类别={detected_classes}")

        for rule in global_rules:
            try:
                logger.debug(f"[全局违规检测] 调用规则: {rule.rule_name}")
                violation = rule.check_violation(context)
                if violation:
                    violations.append(violation)
                    self.violation_history.append(violation)
                    logger.warning(
                        f"✅ [全局违规] 检测到违规: {violation.violation_type} - "
                        f"{violation.details.get('description', '')}"
                    )
            except Exception as e:
                logger.error(f"❌ [全局违规] 规则 {rule.rule_name} 检查异常: {e}", exc_info=True)

        return violations

    def check_door_violations(self, context: Dict[str, Any]) -> List[ViolationEvent]:
        """
        检测门相关违规(需要门区域的规则，如multi_person)

        Args:
            context: 检查上下文，必须包含door_area

        Returns:
            违规事件列表
        """
        violations = []
        door_id = context.get('door_id', 'unknown')
        detections = context.get('detections', [])

        # 只检测需要门区域的规则
        door_rules = [r for r in self.rules if r.is_enabled() and r.requires_door_area()]

        if door_rules:
            door_rule_names = [r.rule_name for r in door_rules]
            if len(detections) > 0:
                detected_classes = [d.class_name for d in detections]
                logger.info(f"[门违规检测] door_id={door_id}, 门规则={door_rule_names}, 检测类别={detected_classes}")

        for rule in door_rules:
            try:
                logger.debug(f"[门违规检测] 调用规则: {rule.rule_name}")
                violation = rule.check_violation(context)
                if violation:
                    violations.append(violation)
                    self.violation_history.append(violation)
                    logger.warning(
                        f"✅ [门违规] 检测到违规: {violation.violation_type} - "
                        f"{violation.details.get('description', '')}"
                    )
            except Exception as e:
                logger.error(f"❌ [门违规] 规则 {rule.rule_name} 检查异常: {e}", exc_info=True)

        return violations

    def detect_violations(self, door_id: str, detections: List[DetectionResult],
                         door_tracker, door_area: tuple, warning_light_area: tuple) -> List[ViolationEvent]:
        """
        检测违规行为（旧方法，保留用于向后兼容）

        Args:
            door_id: 门编号
            detections: 检测结果列表(已包含track_id)
            door_tracker: 门跟踪器
            door_area: 门区域坐标
            warning_light_area: 警示灯区域坐标

        Returns:
            违规事件列表
        """
        violations = []

        # 检查门是否开启
        door_is_open = self._check_door_open(detections, door_area)

        # 检查警示灯是否开启
        warning_light_detected = self._check_warning_light(detections, warning_light_area)

        # 获取通过人数
        passing_count = door_tracker.get_passing_count() if door_tracker else 0
        entering_count = door_tracker.entering_count if door_tracker else 0
        leaving_count = door_tracker.leaving_count if door_tracker else 0

        # 构建检查上下文
        context = {
            'door_id': door_id,
            'door_is_open': door_is_open,
            'warning_light_detected': warning_light_detected,
            'passing_count': passing_count,
            'entering_count': entering_count,
            'leaving_count': leaving_count,
            'detections': detections,
            'door_area': door_area  # 添加门区域信息
        }

        # 遍历所有启用的规则进行检查
        for rule in self.rules:
            if rule.is_enabled():
                violation = rule.check_violation(context)
                if violation:
                    violations.append(violation)
                    self.violation_history.append(violation)
                    logger.warning(f"检测到违规: {violation.violation_type} - {violation.details.get('description', '')}")

        return violations

    def detect_violations_global(self, detections: List[DetectionResult], 
                                   detection_area: tuple = None) -> List[ViolationEvent]:
        """
        全局违规检测(不依赖门配置)

        用于仅检测识别区域内是否有人或警示灯的场景,不需要门和跟踪器

        Args:
            detections: 检测结果列表(已包含track_id)
            detection_area: 检测区域坐标 (x1, y1, x2, y2)，用于警示灯检测

        Returns:
            违规事件列表
        """
        violations = []
        
        # 检测识别区域内是否有警示灯
        warning_light_detected = False
        if detection_area:
            warning_light_detected = self._check_warning_light(detections, detection_area)
        else:
            # 如果没有指定区域，检查是否有任何警示灯被检测到
            for detection in detections:
                if detection.class_name == 'warning_light':
                    warning_light_detected = True
                    break

        # 构建检查上下文(使用全局ID)
        context = {
            'door_id': 'global',
            'door_is_open': False,
            'warning_light_detected': warning_light_detected,
            'passing_count': 0,
            'entering_count': 0,
            'leaving_count': 0,
            'detections': detections
        }

        # 遍历所有启用的规则进行检查
        for rule in self.rules:
            if rule.is_enabled():
                violation = rule.check_violation(context)
                if violation:
                    violations.append(violation)
                    self.violation_history.append(violation)
                    logger.warning(f"检测到违规: {violation.violation_type}")

        return violations

    def _check_door_open(self, detections: List[DetectionResult], door_area: tuple) -> bool:
        """
        检查门是否开启

        Args:
            detections: 检测结果列表
            door_area: 门区域坐标

        Returns:
            门是否开启
        """
        # 检查门区域内是否检测到"door_open"类别
        # 使用重叠率阈值来判断(至少20%的重叠)
        overlap_threshold = 0.2

        for detection in detections:
            if detection.class_name == 'door_open':
                # 计算检测框与门区域的重叠率
                overlap_ratio = self._calculate_overlap_ratio(detection.bbox, door_area)
                if overlap_ratio >= overlap_threshold:
                    logger.debug(f"检测到门开启 - 重叠率: {overlap_ratio:.2f}")
                    return True
        return False
    
    def _check_warning_light(self, detections: List[DetectionResult], 
                            warning_light_area: tuple) -> bool:
        """
        检查警示灯是否开启
        
        Args:
            detections: 检测结果列表
            warning_light_area: 警示灯区域坐标
            
        Returns:
            警示灯是否开启
        """
        # 检查警示灯区域内是否检测到"warning_light"类别
        for detection in detections:
            if detection.class_name == 'warning_light':
                # 检查检测框是否与警示灯区域有交集
                if self._boxes_intersect(detection.bbox, warning_light_area):
                    return True
        return False
    
    def _calculate_overlap_ratio(self, box1: tuple, box2: tuple) -> float:
        """
        计算两个矩形框的重叠率(IoU - Intersection over Union)

        Args:
            box1: 矩形框1 (x1, y1, x2, y2)
            box2: 矩形框2 (x1, y1, x2, y2)

        Returns:
            重叠率(0-1之间)
        """
        x1_1, y1_1, x2_1, y2_1 = box1
        x1_2, y1_2, x2_2, y2_2 = box2

        # 计算交集区域
        x1_inter = max(x1_1, x1_2)
        y1_inter = max(y1_1, y1_2)
        x2_inter = min(x2_1, x2_2)
        y2_inter = min(y2_1, y2_2)

        # 如果没有交集
        if x2_inter < x1_inter or y2_inter < y1_inter:
            return 0.0

        # 计算交集面积
        inter_area = (x2_inter - x1_inter) * (y2_inter - y1_inter)

        # 计算并集面积
        box1_area = (x2_1 - x1_1) * (y2_1 - y1_1)
        box2_area = (x2_2 - x1_2) * (y2_2 - y1_2)
        union_area = box1_area + box2_area - inter_area

        # 计算IoU
        iou = inter_area / union_area if union_area > 0 else 0.0
        return iou

    def _boxes_intersect(self, box1: tuple, box2: tuple) -> bool:
        """
        判断两个矩形框是否相交

        Args:
            box1: 矩形框1 (x1, y1, x2, y2)
            box2: 矩形框2 (x1, y1, x2, y2)

        Returns:
            是否相交
        """
        return self._calculate_overlap_ratio(box1, box2) > 0
    
    def get_violation_history(self, limit: int = 100) -> List[Dict[str, Any]]:
        """
        获取违规历史记录
        
        Args:
            limit: 返回记录数量限制
            
        Returns:
            违规记录列表
        """
        return [v.to_dict() for v in self.violation_history[-limit:]]
    
    def clear_history(self) -> None:
        """清空违规历史"""
        self.violation_history.clear()
