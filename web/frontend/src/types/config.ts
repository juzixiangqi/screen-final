// 类别配置
export interface ClassConfig {
  class_id: number
  name: string
  confidence: number
  enabled: boolean
}

// 检测区域 (x1, y1, x2, y2)
export interface Area {
  x1: number
  y1: number
  x2: number
  y2: number
}

// 门配置
export interface DoorConfig {
  door_id: string
  door_name: string
  door_area: Area
  warning_light_area?: Area
}

// 视频源
export interface VideoSource {
  type: 'camera' | 'file'
  path: string
}

// 通道配置
export interface ChannelConfig {
  channel_id: string
  channel_name: string
  video_source: VideoSource
  detection_area: Area | null
  doors: DoorConfig[]
  enabled: boolean
  stream_active: boolean
}

// 违规规则
export interface ViolationRule {
  rule_name: string
  enabled: boolean
  parameters: Record<string, any>
}

// 公共配置
export interface CommonConfig {
  model_path: string
  force_cpu: boolean
  class_configs: ClassConfig[]
  detection_fps: number
  yolo_imgsz: number
  enable_performance_logging: boolean
  tracking_max_age: number
  tracking_min_hits: number
  buffer_duration: number
  max_buffer_size_mb: number
  violation_retention_days: number
  video_codec: string
  video_quality: number
  multi_person_threshold: number
  warning_light_min_frames: number
  web_port: number
  web_host: string
  enable_ai_analysis: boolean
  ai_analysis_frames: number
  violation_rules: ViolationRule[]
}

// 完整系统配置
export interface SystemConfig {
  common: CommonConfig
  channels: ChannelConfig[]
}

// 画布标注数据
export interface AnnotationData {
  detection_area: Area | null
  doors: DoorConfig[]
}
