"""
多通道配置管理器
负责配置的加载、保存和验证
"""

import json
import logging
from pathlib import Path
from typing import Optional
from config.multi_channel_config import MultiChannelSystemConfig


logger = logging.getLogger(__name__)


class MultiChannelConfigManager:
    """多通道系统配置管理器"""

    def __init__(self, config_path: str = "config_multi.json"):
        """
        初始化配置管理器

        Args:
            config_path: 配置文件路径
        """
        self.config_path = Path(config_path)
        self._config: Optional[MultiChannelSystemConfig] = None

    def config_exists(self) -> bool:
        """
        检查配置文件是否存在

        Returns:
            配置文件是否存在
        """
        return self.config_path.exists() and self.config_path.is_file()

    def load_config(self) -> MultiChannelSystemConfig:
        """
        从文件加载配置

        Returns:
            多通道系统配置对象

        Raises:
            FileNotFoundError: 配置文件不存在
            ValueError: 配置格式错误
        """
        if not self.config_exists():
            raise FileNotFoundError(f"配置文件不存在: {self.config_path}")

        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                config_data = json.load(f)

            # 使用Pydantic验证并创建配置对象
            self._config = MultiChannelSystemConfig(**config_data)
            logger.info(f"成功加载配置文件: {self.config_path}")
            return self._config

        except json.JSONDecodeError as e:
            raise ValueError(f"配置文件JSON格式错误: {e}")
        except Exception as e:
            raise ValueError(f"配置文件加载失败: {e}")

    def save_config(self, config: MultiChannelSystemConfig) -> None:
        """
        保存配置到文件

        Args:
            config: 多通道系统配置对象
        """
        try:
            # 确保配置文件目录存在
            self.config_path.parent.mkdir(parents=True, exist_ok=True)

            # 转换为字典并保存
            config_dict = config.model_dump()

            with open(self.config_path, 'w', encoding='utf-8') as f:
                json.dump(config_dict, f, indent=2, ensure_ascii=False)

            # 更新缓存
            self._config = config

            logger.info(f"成功保存配置文件: {self.config_path}")

        except Exception as e:
            logger.error(f"保存配置文件失败: {e}")
            raise

    def get_config(self) -> Optional[MultiChannelSystemConfig]:
        """
        获取当前加载的配置

        Returns:
            配置对象，如果未加载则返回None
        """
        return self._config

    def validate_config(self, config_data: dict) -> tuple:
        """
        验证配置数据

        Args:
            config_data: 配置字典

        Returns:
            (is_valid, error_message)
        """
        try:
            # 尝试创建配置对象来验证
            MultiChannelSystemConfig(**config_data)
            return True, None
        except Exception as e:
            return False, str(e)
