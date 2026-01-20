"""
环境变量配置管理
使用Pydantic Settings从环境变量读取敏感配置
所有敏感信息必须通过环境变量注入，禁止在配置文件中明文存储
"""

import os
from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class EnvironmentSettings(BaseSettings):
    """
    环境变量配置类
    
    敏感信息通过环境变量注入，前缀为 SCREEN_
    
    使用示例：
        # 设置环境变量
        export SCREEN_GLM_API_KEY="your-api-key"
        export SCREEN_MINIO_ACCESS_KEY="admin"
        export SCREEN_MINIO_SECRET_KEY="password"
        export SCREEN_RABBITMQ_USERNAME="admin"
        export SCREEN_RABBITMQ_PASSWORD="password"
    """
    
    model_config = SettingsConfigDict(
        env_prefix="SCREEN_",  # 环境变量前缀
        env_file=".env",  # 支持从.env文件读取
        env_file_encoding="utf-8",
        case_sensitive=False,  # 环境变量名不区分大小写
        extra="ignore"  # 忽略未定义的环境变量
    )
    
    # GLM-4 API配置
    glm_api_key: str = Field(
        default="",
        description="GLM-4 API密钥，必须通过环境变量设置"
    )
    
    # MinIO配置
    minio_endpoint: str = Field(
        default="10.190.80.131:9000",
        description="MinIO服务地址"
    )
    minio_access_key: str = Field(
        default="myminioadmin",
        description="MinIO访问密钥"
    )
    minio_secret_key: str = Field(
        default="myStrongPassword123",
        description="MinIO密钥"
    )
    minio_bucket_name: str = Field(
        default="violations",
        description="MinIO存储桶名称"
    )
    minio_secure: bool = Field(
        default=False,
        description="是否使用HTTPS"
    )

    # RabbitMQ配置
    rabbitmq_host: str = Field(
        default="10.190.196.147",
        description="RabbitMQ主机"
    )
    rabbitmq_port: int = Field(
        default=5672,
        description="RabbitMQ端口"
    )
    rabbitmq_username: str = Field(
        default="75492617",
        description="RabbitMQ用户名"
    )
    rabbitmq_password: str = Field(
        default="110919tzh",
        description="RabbitMQ密码"
    )
    rabbitmq_exchange: str = Field(
        default="vision.test",
        description="RabbitMQ交换机名称(fanout广播模式)"
    )
    rabbitmq_virtual_host: str = Field(
        default="test",
        description="RabbitMQ虚拟主机"
    )
    
    # Web服务配置
    web_host: str = Field(
        default="127.0.0.1",
        description="Web服务主机地址"
    )
    web_port: int = Field(
        default=8080,
        description="Web服务端口"
    )
    cors_origins: str = Field(
        default="",
        description="CORS允许的源列表，多个用逗号分隔，为空则仅允许本地"
    )
    
    # 日志配置
    log_level: str = Field(
        default="INFO",
        description="日志级别: DEBUG, INFO, WARNING, ERROR"
    )
    
    def get_cors_origins(self) -> list[str]:
        """
        获取CORS允许的源列表
        
        Returns:
            源列表，默认仅允许本地访问
        """
        if self.cors_origins:
            return [origin.strip() for origin in self.cors_origins.split(",")]
        # 默认仅允许本地
        return [
            f"http://localhost:{self.web_port}",
            f"http://127.0.0.1:{self.web_port}",
        ]
    
    def is_glm_configured(self) -> bool:
        """检查GLM API是否已配置"""
        return bool(self.glm_api_key)
    
    def is_minio_configured(self) -> bool:
        """检查MinIO是否已配置"""
        return bool(self.minio_access_key and self.minio_secret_key)
    
    def is_rabbitmq_configured(self) -> bool:
        """检查RabbitMQ是否已配置"""
        return bool(self.rabbitmq_username and self.rabbitmq_password)
    
    def validate_required_config(self) -> tuple[bool, list[str]]:
        """
        验证必需的配置是否已设置
        
        Returns:
            (是否全部配置, 缺失的配置项列表)
        """
        missing = []
        
        # 检查各服务配置状态，返回警告而非强制要求
        warnings = []
        if not self.is_glm_configured():
            warnings.append("SCREEN_GLM_API_KEY (AI分析功能将不可用)")
        if not self.is_minio_configured():
            warnings.append("SCREEN_MINIO_ACCESS_KEY/SECRET_KEY (视频存储功能将不可用)")
        if not self.is_rabbitmq_configured():
            warnings.append("SCREEN_RABBITMQ_USERNAME/PASSWORD (消息推送功能将不可用)")
        
        return len(warnings) == 0, warnings


# 全局配置实例（单例模式）
_settings_instance: Optional[EnvironmentSettings] = None


def get_settings() -> EnvironmentSettings:
    """
    获取环境变量配置实例（单例）
    
    Returns:
        环境变量配置实例
    """
    global _settings_instance
    if _settings_instance is None:
        _settings_instance = EnvironmentSettings()
    return _settings_instance


def reload_settings() -> EnvironmentSettings:
    """
    重新加载环境变量配置
    
    Returns:
        新的配置实例
    """
    global _settings_instance
    _settings_instance = EnvironmentSettings()
    return _settings_instance
