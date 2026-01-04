"""
配置管理模块
负责管理系统的持久化配置信息，包括配置文件的加载、保存和验证
"""

import json
import os
from pathlib import Path
from typing import Dict, List, Optional, Any
from pydantic import BaseModel, Field, field_validator


class DetectionArea(BaseModel):
    """检测区域配置"""
    x1: int = Field(..., description="左上角X坐标")
    y1: int = Field(..., description="左上角Y坐标")
    x2: int = Field(..., description="右下角X坐标")
    y2: int = Field(..., description="右下角Y坐标")


class DoorConfig(BaseModel):
    """门区域配置"""
    door_id: str = Field(..., description="门编号")
    door_name: str = Field(default="", description="门名称")
    door_area: DetectionArea = Field(..., description="门区域坐标")
    warning_light_area: DetectionArea = Field(..., description="警示灯区域坐标")


class VideoSourceConfig(BaseModel):
    """视频源配置"""
    type: str = Field(..., description="视频源类型: camera或file")
    path: str = Field(..., description="视频源路径或URL")
    
    @field_validator('type')
    @classmethod
    def validate_type(cls, v: str) -> str:
        if v not in ['camera', 'file']:
            raise ValueError('视频源类型必须是camera或file')
        return v


class ViolationRuleConfig(BaseModel):
    """违规规则配置"""
    rule_name: str = Field(..., description="规则名称")
    enabled: bool = Field(default=True, description="是否启用")
    parameters: Dict[str, Any] = Field(default_factory=dict, description="规则参数")


class SystemConfig(BaseModel):
    """系统完整配置"""
    detection_area: DetectionArea = Field(..., description="识别区域")
    doors: List[DoorConfig] = Field(..., description="门区域列表")
    video_source: VideoSourceConfig = Field(..., description="视频源配置")
    violation_video_path: str = Field(..., description="违规视频存储路径")
    model_path: str = Field(default="models/yolo_model.pt", description="YOLO模型路径")
    
    # 设备配置
    force_cpu: bool = Field(default=False, description="强制使用CPU计算（禁用GPU）")
    
    # 检测参数
    detection_confidence: float = Field(default=0.5, description="YOLO检测置信度阈值")
    detection_fps: int = Field(default=-1, description="检测帧率（-1表示全速运行，0表示不限制，>0表示指定fps）")
    
    # CPU优化参数
    yolo_imgsz: int = Field(default=640, description="YOLO输入图像尺寸（降低可提高速度）")
    enable_performance_logging: bool = Field(default=False, description="启用性能日志记录")
    
    # 跟踪参数
    tracking_max_age: int = Field(default=30, description="跟踪对象最大丢失帧数")
    tracking_min_hits: int = Field(default=3, description="最小连续检测次数")
    
    # 缓冲参数
    buffer_duration: int = Field(default=10, description="缓冲时长（秒）")
    max_buffer_size_mb: int = Field(default=500, description="缓冲区最大内存占用（MB）")
    
    # 存储参数
    violation_retention_days: int = Field(default=30, description="违规视频保留天数")
    video_codec: str = Field(default="H264", description="视频编码格式")
    video_quality: int = Field(default=23, description="视频质量CRF值")
    
    # 规则参数
    multi_person_threshold: int = Field(default=1, description="多人通行阈值")
    warning_light_min_frames: int = Field(default=3, description="警示灯连续检测帧数")
    
    # Web参数
    web_port: int = Field(default=8080, description="Web服务端口")
    web_host: str = Field(default="127.0.0.1", description="Web服务主机地址")
    
    # AI分析参数
    enable_ai_analysis: bool = Field(default=True, description="启用违规视频AI二次分析")
    ai_analysis_frames: int = Field(default=5, description="AI分析提取帧数")
    
    # 违规规则配置
    violation_rules: List[ViolationRuleConfig] = Field(
        default_factory=lambda: [
            ViolationRuleConfig(
                rule_name="multi_person",
                enabled=True,
                parameters={"threshold": 1}
            ),
            ViolationRuleConfig(
                rule_name="warning_light",
                enabled=True,
                parameters={"min_frames": 3}
            )
        ],
        description="违规规则配置列表"
    )


class ConfigManager:
    """配置管理器"""
    
    DEFAULT_CONFIG_PATH = "config.json"
    
    def __init__(self, config_path: Optional[str] = None):
        """
        初始化配置管理器
        
        Args:
            config_path: 配置文件路径，默认为config.json
        """
        self.config_path = config_path or self.DEFAULT_CONFIG_PATH
        self.config: Optional[SystemConfig] = None
    
    def config_exists(self) -> bool:
        """
        检查配置文件是否存在
        
        Returns:
            配置文件是否存在
        """
        return os.path.exists(self.config_path)
    
    def load_config(self) -> SystemConfig:
        """
        加载配置文件
        
        Returns:
            系统配置对象
            
        Raises:
            FileNotFoundError: 配置文件不存在
            ValueError: 配置文件格式错误
        """
        if not self.config_exists():
            raise FileNotFoundError(f"配置文件不存在: {self.config_path}")
        
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                config_data = json.load(f)
            
            self.config = SystemConfig(**config_data)
            return self.config
        except json.JSONDecodeError as e:
            raise ValueError(f"配置文件格式错误: {e}")
        except Exception as e:
            raise ValueError(f"配置文件加载失败: {e}")
    
    def save_config(self, config: SystemConfig) -> None:
        """
        保存配置文件
        
        Args:
            config: 系统配置对象
        """
        self.config = config
        
        # 确保存储路径存在
        if not os.path.exists(config.violation_video_path):
            os.makedirs(config.violation_video_path, exist_ok=True)
        
        # 保存配置文件
        config_data = config.model_dump()
        with open(self.config_path, 'w', encoding='utf-8') as f:
            json.dump(config_data, f, ensure_ascii=False, indent=2)
    
    def get_config(self) -> SystemConfig:
        """
        获取当前配置
        
        Returns:
            系统配置对象
            
        Raises:
            RuntimeError: 配置未加载
        """
        if self.config is None:
            raise RuntimeError("配置未加载，请先调用load_config()或save_config()")
        return self.config
    
    def update_config(self, updates: Dict[str, Any]) -> None:
        """
        更新配置参数
        
        Args:
            updates: 要更新的配置参数字典
        """
        if self.config is None:
            raise RuntimeError("配置未加载")
        
        config_data = self.config.model_dump()
        config_data.update(updates)
        self.config = SystemConfig(**config_data)
        self.save_config(self.config)
    
    def get_door_config(self, door_id: str) -> Optional[DoorConfig]:
        """
        获取指定门的配置
        
        Args:
            door_id: 门编号
            
        Returns:
            门配置对象，如果不存在则返回None
        """
        if self.config is None:
            raise RuntimeError("配置未加载")
        
        for door in self.config.doors:
            if door.door_id == door_id:
                return door
        return None
    
    def validate_config(self) -> List[str]:
        """
        验证配置的有效性
        
        Returns:
            错误信息列表，如果为空则表示配置有效
        """
        if self.config is None:
            return ["配置未加载"]
        
        errors = []
        
        # 验证模型文件是否存在
        if not os.path.exists(self.config.model_path):
            errors.append(f"YOLO模型文件不存在: {self.config.model_path}")
        
        # 验证视频源
        if self.config.video_source.type == 'file':
            if not os.path.exists(self.config.video_source.path):
                errors.append(f"视频文件不存在: {self.config.video_source.path}")
        
        # 验证门区域数量
        if len(self.config.doors) == 0:
            errors.append("至少需要配置一个门区域")
        
        # 验证存储路径
        try:
            os.makedirs(self.config.violation_video_path, exist_ok=True)
        except Exception as e:
            errors.append(f"无法创建违规视频存储路径: {e}")
        
        return errors
