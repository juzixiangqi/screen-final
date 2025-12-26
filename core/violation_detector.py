"""
违规判定层
整合检测和跟踪结果，执行违规规则判定
"""

import logging
from typing import List, Dict, Any, Optional
from rules.base_rule import BaseViolationRule, ViolationEvent
from rules.multi_person_rule import MultiPersonRule
from rules.warning_light_rule import WarningLightRule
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
    
    def detect_violations(self, door_id: str, detections: List[DetectionResult],
                         door_tracker, door_area: tuple, warning_light_area: tuple) -> List[ViolationEvent]:
        """
        检测违规行为
        
        Args:
            door_id: 门编号
            detections: 检测结果列表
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
            'detections': detections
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
        for detection in detections:
            if detection.class_name == 'door_open':
                # 检查检测框是否与门区域有交集
                if self._boxes_intersect(detection.bbox, door_area):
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
    
    def _boxes_intersect(self, box1: tuple, box2: tuple) -> bool:
        """
        判断两个矩形框是否相交
        
        Args:
            box1: 矩形框1 (x1, y1, x2, y2)
            box2: 矩形框2 (x1, y1, x2, y2)
            
        Returns:
            是否相交
        """
        x1_1, y1_1, x2_1, y2_1 = box1
        x1_2, y1_2, x2_2, y2_2 = box2
        
        return not (x2_1 < x1_2 or x1_1 > x2_2 or y2_1 < y1_2 or y1_1 > y2_2)
    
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
