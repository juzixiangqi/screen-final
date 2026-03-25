"""多通道配置系统
支持公共配置 + 通道独立配置的结构
敏感配置优先从环境变量读取
"""

from pydantic import BaseModel, Field, field_validator, model_validator
from typing import Dict, List, Optional, Any


class ClassConfig(BaseModel):
    """单个类别的配置"""

    class_id: int = Field(description="类别ID")
    name: str = Field(description="类别名称")
    confidence: float = Field(default=0.5, description="该类别的置信度阈值")
    enabled: bool = Field(default=True, description="是否启用该类别")


class DetectionArea(BaseModel):
    """检测区域配置"""

    x1: int = Field(..., description="左上角X坐标")
    y1: int = Field(..., description="左上角Y坐标")
    x2: int = Field(..., description="右下角X坐标")
    y2: int = Field(..., description="右下角Y坐标")

    @field_validator("x1", "y1", "x2", "y2")
    @classmethod
    def validate_coordinates(cls, v: int) -> int:
        """验证坐标非负"""
        if v < 0:
            raise ValueError("坐标不能为负数")
        return v

    @model_validator(mode="after")
    def validate_area(self) -> "DetectionArea":
        """验证区域坐标的合理性"""
        if self.x2 <= self.x1:
            raise ValueError(f"x2({self.x2})必须大于x1({self.x1})")
        if self.y2 <= self.y1:
            raise ValueError(f"y2({self.y2})必须大于y1({self.y1})")
        return self


class DoorConfig(BaseModel):
    """门区域配置"""

    door_id: str = Field(..., description="门编号")
    door_name: str = Field(default="", description="门名称")
    door_area: DetectionArea = Field(..., description="门区域坐标")
    warning_light_area: Optional[DetectionArea] = Field(
        None, description="警示灯区域坐标（可选）"
    )


class VideoSourceConfig(BaseModel):
    """视频源配置"""

    type: str = Field(..., description="视频源类型: camera或file")
    path: str = Field(..., description="视频源路径或URL")

    @field_validator("type")
    @classmethod
    def validate_type(cls, v: str) -> str:
        if v not in ["camera", "file"]:
            raise ValueError("视频源类型必须是camera或file")
        return v


class ViolationRuleConfig(BaseModel):
    """违规规则配置"""

    rule_name: str = Field(..., description="规则名称")
    enabled: bool = Field(default=True, description="是否启用")
    parameters: Dict[str, Any] = Field(default_factory=dict, description="规则参数")


class ChannelConfig(BaseModel):
    """单通道配置 - 仅包含通道特定的参数"""

    channel_id: str = Field(..., description="通道ID (例如: channel_1)")
    channel_name: str = Field(default="", description="通道名称")
    video_source: VideoSourceConfig = Field(..., description="视频源配置")
    detection_area: DetectionArea = Field(..., description="YOLO检测区域")
    doors: List[DoorConfig] = Field(default_factory=list, description="门区域列表")
    enabled: bool = Field(default=True, description="是否启用该通道")
    violation_rules: List[ViolationRuleConfig] = Field(
        default_factory=list, description="通道专属违规规则(为空则使用common规则)"
    )

    # 如果通道禁用或视频源不可用,这些字段可以为None
    stream_active: bool = Field(
        default=False, description="视频流是否激活(用于Web按需推流)"
    )


class CommonConfig(BaseModel):
    """公共配置 - 所有通道共享的参数"""

    # 模型配置
    model_path: str = Field(default="models/yolo_model.pt", description="YOLO模型路径")

    # 设备配置
    force_cpu: bool = Field(default=False, description="强制使用CPU计算(禁用GPU)")

    # 检测参数 - 向后兼容：如果未提供class_configs则使用此值
    detection_confidence: float = Field(
        default=0.5, description="YOLO检测全局置信度阈值(向后兼容)"
    )

    # 新增：默认类别置信度（当自动识别类别时使用）
    default_class_confidence: float = Field(
        default=0.2,
        description="默认类别置信度阈值(自动识别类别时使用)",
        ge=0.0,
        le=1.0,
    )

    # 按类别配置（现在为可选，为空时自动从模型读取）
    class_configs: List[ClassConfig] = Field(
        default_factory=list,
        description="各类别详细配置(可选，为空时自动从模型读取)",
    )

    detection_fps: int = Field(
        default=-1, description="检测帧率(-1全速,0不限制,>0指定fps)"
    )

    @field_validator("class_configs")
    @classmethod
    def validate_class_configs(cls, v: List[ClassConfig]) -> List[ClassConfig]:
        """验证类别配置"""
        if v:
            # 检查类别ID是否重复
            class_ids = [c.class_id for c in v]
            if len(class_ids) != len(set(class_ids)):
                raise ValueError("类别ID不能重复")
        return v

    def get_class_confidence(self, class_id: int) -> float:
        """获取指定类别的置信度阈值"""
        for config in self.class_configs:
            if config.class_id == class_id:
                return config.confidence
        # 如果没有找到特定配置，返回全局置信度
        return self.detection_confidence

    def get_class_name(self, class_id: int) -> str:
        """获取指定类别的名称"""
        for config in self.class_configs:
            if config.class_id == class_id:
                return config.name
        return f"class_{class_id}"

    def get_enabled_classes(self) -> List[int]:
        """获取启用的类别ID列表"""
        if not self.class_configs:
            return []
        return [c.class_id for c in self.class_configs if c.enabled]

    def get_class_names_dict(self) -> Dict[int, str]:
        """获取类别名称字典(兼容旧代码)"""
        if not self.class_configs:
            return {}
        return {c.class_id: c.name for c in self.class_configs if c.enabled}

    # CPU优化参数
    yolo_imgsz: int = Field(default=640, description="YOLO输入图像尺寸")
    enable_performance_logging: bool = Field(default=False, description="启用性能日志")

    # 跟踪参数
    tracking_max_age: int = Field(default=30, description="跟踪对象最大丢失帧数")
    tracking_min_hits: int = Field(default=3, description="最小连续检测次数")

    # 缓冲参数
    buffer_duration: int = Field(default=10, description="缓冲时长(秒)")
    max_buffer_size_mb: int = Field(default=500, description="缓冲区最大内存(MB)")

    # 存储参数
    violation_video_path: str = Field(
        default="data/violations", description="违规视频存储路径"
    )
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

    # GLM-4 API配置 (敏感信息优先从环境变量读取)
    glm_api_key: str = Field(
        default="", description="GLM-4 API密钥(从环境变量SCREEN_GLM_API_KEY读取)"
    )
    glm_model: str = Field(
        default="glm-4v-plus", description="GLM-4模型名称(glm-4v-plus或glm-4v)"
    )
    glm_api_url: str = Field(
        default="https://open.bigmodel.cn/api/paas/v4/chat/completions",
        description="GLM-4 API地址",
    )
    glm_timeout: float = Field(default=120.0, description="GLM-4 API超时时间(秒)")
    glm_max_retries: int = Field(default=3, description="GLM-4 API最大重试次数")

    # 违规规则配置 - 所有通道共享
    violation_rules: List[ViolationRuleConfig] = Field(
        default_factory=lambda: [
            ViolationRuleConfig(
                rule_name="multi_person", enabled=True, parameters={"threshold": 1}
            ),
            ViolationRuleConfig(
                rule_name="warning_light", enabled=True, parameters={"min_frames": 3}
            ),
        ],
        description="违规规则配置列表",
    )

    # MinIO配置 (从环境变量读取,不再在配置文件中显示)
    minio_endpoint: str = Field(default="", description="MinIO服务地址(从环境变量读取)")
    minio_access_key: str = Field(
        default="", description="MinIO访问密钥(从环境变量读取)"
    )
    minio_secret_key: str = Field(default="", description="MinIO密钥(从环境变量读取)")
    minio_bucket_name: str = Field(default="violations", description="MinIO存储桶名称")
    minio_secure: bool = Field(default=False, description="是否使用HTTPS")

    # RabbitMQ配置 (从环境变量读取,不再在配置文件中显示)
    rabbitmq_host: str = Field(default="", description="RabbitMQ主机(从环境变量读取)")
    rabbitmq_port: int = Field(default=5672, description="RabbitMQ端口")
    rabbitmq_username: str = Field(
        default="", description="RabbitMQ用户名(从环境变量读取)"
    )
    rabbitmq_password: str = Field(
        default="", description="RabbitMQ密码(从环境变量读取)"
    )
    rabbitmq_exchange: str = Field(
        default="vision.test", description="RabbitMQ交换机名称"
    )
    rabbitmq_virtual_host: str = Field(default="test", description="RabbitMQ虚拟主机")

    # 性能优化配置
    enable_central_inference: bool = Field(
        default=False, description="启用中央推理服务(所有通道共享一个YOLO实例)"
    )
    inference_batch_size: int = Field(default=4, description="中央推理服务批处理大小")
    inference_max_queue: int = Field(
        default=100, description="中央推理服务请求队列大小"
    )
    enable_async_storage: bool = Field(
        default=True, description="启用异步存储队列(避免MinIO/RabbitMQ阻塞检测)"
    )
    storage_queue_size: int = Field(default=1000, description="存储队列最大长度")
    storage_worker_count: int = Field(default=3, description="存储工作线程数")


class MultiChannelSystemConfig(BaseModel):
    """多通道系统配置 - 公共配置 + 通道配置列表"""

    common: CommonConfig = Field(default_factory=CommonConfig, description="公共配置")
    channels: List[ChannelConfig] = Field(
        default_factory=list, description="通道配置列表"
    )

    # 兼容性: 从旧配置迁移时使用
    class Config:
        # 允许从旧格式配置转换
        extra = "allow"

    def get_enabled_channels(self) -> List[ChannelConfig]:
        """获取所有启用的通道"""
        return [ch for ch in self.channels if ch.enabled]

    def get_channel(self, channel_id: str) -> Optional[ChannelConfig]:
        """根据ID获取通道配置"""
        for ch in self.channels:
            if ch.channel_id == channel_id:
                return ch
        return None

    def get_active_channels(self) -> List[ChannelConfig]:
        """获取所有激活流传输的通道(Web按需推流用)"""
        return [ch for ch in self.channels if ch.stream_active]
