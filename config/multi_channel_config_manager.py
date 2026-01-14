"""
多通道配置管理器
负责配置的加载、保存和验证
敏感配置优先从环境变量读取
"""

import json
import logging
from pathlib import Path
from typing import Optional
from config.multi_channel_config import MultiChannelSystemConfig
from config.settings import get_settings, EnvironmentSettings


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
        从文件加载配置，并合并环境变量中的敏感配置

        环境变量优先级高于配置文件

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

            # 合并环境变量配置
            config_data = self._merge_env_config(config_data)

            # 使用Pydantic验证并创建配置对象
            self._config = MultiChannelSystemConfig(**config_data)
            
            # 检查环境变量配置状态
            self._log_config_status()
            
            logger.info(f"成功加载配置文件: {self.config_path}")
            return self._config

        except json.JSONDecodeError as e:
            raise ValueError(f"配置文件JSON格式错误: {e}")
        except Exception as e:
            logger.error(f"配置文件加载失败: {e}", exc_info=True)
            raise ValueError(f"配置文件加载失败: {e}")

    def _merge_env_config(self, config_data: dict) -> dict:
        """
        合并环境变量配置到配置数据中

        环境变量优先级高于配置文件，只有当环境变量存在且非空时才覆盖

        Args:
            config_data: 原始配置数据

        Returns:
            合并后的配置数据
        """
        env_settings = get_settings()
        
        # 确保 common 字段存在
        if 'common' not in config_data:
            config_data['common'] = {}
        
        common = config_data['common']
        
        # GLM-4 API配置
        if env_settings.glm_api_key:
            common['glm_api_key'] = env_settings.glm_api_key
            logger.debug("使用环境变量 GLM_API_KEY")
        
        # MinIO配置
        if env_settings.minio_endpoint:
            common['minio_endpoint'] = env_settings.minio_endpoint
        if env_settings.minio_access_key:
            common['minio_access_key'] = env_settings.minio_access_key
            logger.debug("使用环境变量 MINIO_ACCESS_KEY")
        if env_settings.minio_secret_key:
            common['minio_secret_key'] = env_settings.minio_secret_key
            logger.debug("使用环境变量 MINIO_SECRET_KEY")
        if env_settings.minio_bucket_name:
            common['minio_bucket_name'] = env_settings.minio_bucket_name
        
        # RabbitMQ配置
        if env_settings.rabbitmq_host:
            common['rabbitmq_host'] = env_settings.rabbitmq_host
        if env_settings.rabbitmq_port:
            common['rabbitmq_port'] = env_settings.rabbitmq_port
        if env_settings.rabbitmq_username:
            common['rabbitmq_username'] = env_settings.rabbitmq_username
            logger.debug("使用环境变量 RABBITMQ_USERNAME")
        if env_settings.rabbitmq_password:
            common['rabbitmq_password'] = env_settings.rabbitmq_password
            logger.debug("使用环境变量 RABBITMQ_PASSWORD")
        if env_settings.rabbitmq_queue:
            common['rabbitmq_queue'] = env_settings.rabbitmq_queue
        if env_settings.rabbitmq_virtual_host:
            common['rabbitmq_virtual_host'] = env_settings.rabbitmq_virtual_host
        
        # Web服务配置
        if env_settings.web_host:
            common['web_host'] = env_settings.web_host
        if env_settings.web_port:
            common['web_port'] = env_settings.web_port
        
        return config_data

    def _log_config_status(self) -> None:
        """记录配置状态日志"""
        env_settings = get_settings()
        all_configured, warnings = env_settings.validate_required_config()
        
        if warnings:
            logger.warning("以下环境变量未配置，部分功能可能不可用:")
            for warning in warnings:
                logger.warning(f"  - {warning}")
        else:
            logger.info("所有环境变量配置已就绪")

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
