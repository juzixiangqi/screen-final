"""违规规则模块

包含所有违规检测规则的实现
"""

from .base_rule import BaseViolationRule, ViolationEvent
from .multi_person_rule import MultiPersonRule
from .warning_light_rule import WarningLightRule
from .person_in_area_rule import PersonInAreaRule
from .squat_rule import SquatRule
from .reverse_entry_rule import ReverseEntryRule

__all__ = [
    'BaseViolationRule',
    'ViolationEvent',
    'MultiPersonRule',
    'WarningLightRule',
    'PersonInAreaRule',
    'SquatRule',
    'ReverseEntryRule',
]
