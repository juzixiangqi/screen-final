"""
违规类型统一配置管理模块
集中管理所有违规类型的信息，包括类型代码、前缀、描述等
避免在多个文件中重复定义违规类型映射
"""

from typing import Dict, List, Optional
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)


@dataclass
class ViolationTypeConfig:
    """违规类型配置数据类"""
    violation_type: str           # 违规类型代码 (如 'squat', 'multi_person')
    code_prefix: str              # 文件名前缀 (如 'SQ', 'MP')
    display_name: str             # 显示名称 (如 '违规动作', '多人通行')
    description: str              # 详细描述
    severity: str = "warning"     # 默认严重级别: warning, serious, critical

    def __post_init__(self):
        """初始化后验证"""
        if self.severity not in ["warning", "serious", "critical"]:
            logger.warning(f"违规类型 {self.violation_type} 的严重级别无效: {self.severity}，使用默认值 'warning'")
            self.severity = "warning"


class ViolationTypeManager:
    """
    违规类型管理器

    职责:
    - 集中管理所有违规类型的配置
    - 提供统一的查询接口
    - 自动生成文件名前缀映射
    - 支持动态添加新的违规类型
    """

    def __init__(self):
        """初始化违规类型管理器"""
        # 违规类型配置字典
        self._violation_types: Dict[str, ViolationTypeConfig] = {}

        # 初始化内置违规类型
        self._init_builtin_types()

        logger.info(f"违规类型管理器初始化完成，已加载 {len(self._violation_types)} 种违规类型")

    def _init_builtin_types(self):
        """初始化内置违规类型"""
        builtin_types = [
            ViolationTypeConfig(
                violation_type="multi_person",
                code_prefix="MP",
                display_name="多人通行",
                description="检测到多人同时通过门区域",
                severity="warning"
            ),
            ViolationTypeConfig(
                violation_type="warning_light",
                code_prefix="WL",
                display_name="警示灯",
                description="检测到警示灯开启",
                severity="serious"
            ),
            ViolationTypeConfig(
                violation_type="squat",
                code_prefix="SQ",
                display_name="违规动作",
                description="检测到违规动作（深蹲等）",
                severity="warning"
            ),
            ViolationTypeConfig(
                violation_type="person_in_area",
                code_prefix="PA",
                display_name="区域有人",
                description="检测到区域内有人存在",
                severity="warning"
            ),
            ViolationTypeConfig(
                violation_type="reverse_entry",
                code_prefix="RE",
                display_name="逆向闯入",
                description="检测到逆向进入行为",
                severity="serious"
            ),
            ViolationTypeConfig(
                violation_type="prohibited_label",
                code_prefix="PL",
                display_name="禁止出现标签",
                description="检测到禁止出现的YOLO标签",
                severity="warning"
            ),
            ViolationTypeConfig(
                violation_type="mixed",
                code_prefix="MX",
                display_name="混合违规",
                description="同时触发多种违规类型",
                severity="serious"
            ),
        ]

        for config in builtin_types:
            self._violation_types[config.violation_type] = config

    def register_violation_type(self, config: ViolationTypeConfig) -> bool:
        """
        注册新的违规类型

        Args:
            config: 违规类型配置

        Returns:
            是否注册成功
        """
        if config.violation_type in self._violation_types:
            logger.warning(f"违规类型 {config.violation_type} 已存在，将被覆盖")

        self._violation_types[config.violation_type] = config
        logger.info(f"✅ 注册违规类型: {config.violation_type} - {config.display_name}")
        return True

    def get_violation_type(self, violation_type: str) -> Optional[ViolationTypeConfig]:
        """
        获取违规类型配置

        Args:
            violation_type: 违规类型代码

        Returns:
            违规类型配置，不存在返回None
        """
        return self._violation_types.get(violation_type)

    def get_code_prefix(self, violation_type: str) -> str:
        """
        获取违规类型的文件名前缀

        Args:
            violation_type: 违规类型代码

        Returns:
            文件名前缀，不存在返回默认值 'VI'
        """
        config = self.get_violation_type(violation_type)
        return config.code_prefix if config else "VI"

    def get_display_name(self, violation_type: str) -> str:
        """
        获取违规类型的显示名称

        Args:
            violation_type: 违规类型代码

        Returns:
            显示名称，不存在返回违规类型代码本身
        """
        config = self.get_violation_type(violation_type)
        return config.display_name if config else violation_type

    def get_description(self, violation_type: str) -> str:
        """
        获取违规类型的描述

        Args:
            violation_type: 违规类型代码

        Returns:
            描述文本，不存在返回空字符串
        """
        config = self.get_violation_type(violation_type)
        return config.description if config else ""

    def get_severity(self, violation_type: str) -> str:
        """
        获取违规类型的严重级别

        Args:
            violation_type: 违规类型代码

        Returns:
            严重级别，不存在返回 'warning'
        """
        config = self.get_violation_type(violation_type)
        return config.severity if config else "warning"

    def get_all_violation_types(self) -> List[str]:
        """
        获取所有违规类型代码列表

        Returns:
            违规类型代码列表
        """
        return list(self._violation_types.keys())

    def get_all_configs(self) -> List[ViolationTypeConfig]:
        """
        获取所有违规类型配置列表

        Returns:
            违规类型配置列表
        """
        return list(self._violation_types.values())

    def build_prefix_map(self) -> Dict[str, str]:
        """
        构建违规类型到前缀的映射字典（用于兼容旧代码）

        Returns:
            映射字典 {violation_type: code_prefix}
        """
        return {
            config.violation_type: config.code_prefix
            for config in self._violation_types.values()
        }

    def is_valid_violation_type(self, violation_type: str) -> bool:
        """
        检查是否为有效的违规类型

        Args:
            violation_type: 违规类型代码

        Returns:
            是否有效
        """
        return violation_type in self._violation_types

    def print_all_types(self):
        """打印所有违规类型（用于调试）"""
        logger.info("=" * 60)
        logger.info("所有已注册的违规类型:")
        logger.info("=" * 60)
        for config in self._violation_types.values():
            logger.info(f"  • {config.violation_type:20s} | {config.code_prefix:5s} | {config.display_name:10s} | {config.severity:8s}")
        logger.info("=" * 60)


# 全局单例
_violation_type_manager: Optional[ViolationTypeManager] = None


def get_violation_type_manager() -> ViolationTypeManager:
    """
    获取全局违规类型管理器单例

    Returns:
        违规类型管理器实例
    """
    global _violation_type_manager
    if _violation_type_manager is None:
        _violation_type_manager = ViolationTypeManager()
    return _violation_type_manager


def get_code_prefix(violation_type: str) -> str:
    """
    快捷方法：获取违规类型的文件名前缀

    Args:
        violation_type: 违规类型代码

    Returns:
        文件名前缀
    """
    return get_violation_type_manager().get_code_prefix(violation_type)


def get_display_name(violation_type: str) -> str:
    """
    快捷方法：获取违规类型的显示名称

    Args:
        violation_type: 违规类型代码

    Returns:
        显示名称
    """
    return get_violation_type_manager().get_display_name(violation_type)
