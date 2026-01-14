"""
统一日志配置模块
提供项目全局的日志配置，避免多处logging.basicConfig覆盖问题
"""

import logging
import sys
from typing import Optional
from config.settings import get_settings


# 日志格式
DEFAULT_FORMAT = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
DETAILED_FORMAT = '%(asctime)s - %(process)d - %(name)s - %(levelname)s - %(message)s'

# 是否已初始化
_initialized = False


def setup_logging(
    level: Optional[str] = None,
    format_string: Optional[str] = None,
    include_process_id: bool = False
) -> None:
    """
    设置全局日志配置
    
    应在应用启动时调用一次，避免多次调用覆盖配置
    
    Args:
        level: 日志级别，如 'DEBUG', 'INFO', 'WARNING', 'ERROR'
               如果为None，从环境变量SCREEN_LOG_LEVEL读取
        format_string: 日志格式字符串，为None使用默认格式
        include_process_id: 是否在日志中包含进程ID（多进程场景推荐）
    """
    global _initialized
    
    if _initialized:
        logging.getLogger(__name__).debug("日志已初始化，跳过重复配置")
        return
    
    # 从环境变量获取日志级别
    if level is None:
        env_settings = get_settings()
        level = env_settings.log_level
    
    # 转换日志级别字符串为常量
    log_level = getattr(logging, level.upper(), logging.INFO)
    
    # 选择格式
    if format_string is None:
        format_string = DETAILED_FORMAT if include_process_id else DEFAULT_FORMAT
    
    # 配置根日志记录器
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    
    # 清除现有处理器
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)
    
    # 创建控制台处理器
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(log_level)
    console_handler.setFormatter(logging.Formatter(format_string))
    
    root_logger.addHandler(console_handler)
    
    # 设置第三方库的日志级别（避免过多输出）
    logging.getLogger('urllib3').setLevel(logging.WARNING)
    logging.getLogger('PIL').setLevel(logging.WARNING)
    logging.getLogger('matplotlib').setLevel(logging.WARNING)
    
    _initialized = True
    
    logger = logging.getLogger(__name__)
    logger.info(f"日志系统已初始化，级别: {level}")


def get_logger(name: str) -> logging.Logger:
    """
    获取指定名称的日志记录器
    
    Args:
        name: 日志记录器名称，通常使用 __name__
        
    Returns:
        日志记录器实例
    """
    return logging.getLogger(name)


def setup_worker_logging(channel_id: str, level: str = 'INFO') -> None:
    """
    设置Worker进程的日志配置
    
    在Worker进程中调用，配置包含通道ID的日志格式
    
    Args:
        channel_id: 通道ID
        level: 日志级别
    """
    log_level = getattr(logging, level.upper(), logging.INFO)
    
    # Worker进程使用包含通道ID的格式
    format_string = f'%(asctime)s - {channel_id} - %(name)s - %(levelname)s - %(message)s'
    
    logging.basicConfig(
        level=log_level,
        format=format_string,
        handlers=[logging.StreamHandler(sys.stdout)],
        force=True  # 强制重新配置
    )
