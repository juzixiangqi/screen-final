# 多通道Web界面

<cite>
**本文引用的文件**
- [README.md](file://README.md)
- [main_multi.py](file://main_multi.py)
- [web/app.py](file://web/app.py)
- [web/templates/monitor_multi.html](file://web/templates/monitor_multi.html)
- [web/templates/init_multi.html](file://web/templates/init_multi.html)
- [web/static/js/init_multi.js](file://web/static/js/init_multi.js)
- [config/multi_channel_config.py](file://config/multi_channel_config.py)
- [config/multi_channel_config_manager.py](file://config/multi_channel_config_manager.py)
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py)
- [core/detector.py](file://core/detector.py)
- [core/tracker.py](file://core/tracker.py)
- [core/violation_detector.py](file://core/violation_detector.py)
- [rules/base_rule.py](file://rules/base_rule.py)
- [storage/minio_storage.py](file://storage/minio_storage.py)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖分析](#依赖分析)
7. [性能考量](#性能考量)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录](#附录)

## 简介
本项目是一个基于YOLOv8的多通道安防违规监控平台，提供Web可视化配置与监控界面，支持多路视频源并发处理、多种违规规则检测、违规视频云端存储与回放、以及可选的AI二次分析能力。Web界面包含“初始化配置”“多通道监控”“违规记录”三大页面，配合FastAPI后端提供REST API，实现从配置到实时监控、历史回放的完整闭环。

## 项目结构
项目采用模块化分层设计：
- web：Web应用与模板，提供FastAPI后端与前端页面
- config：多通道配置模型与管理器
- core：核心业务逻辑（检测、跟踪、违规检测、引擎、缓冲、录制、视频写入池等）
- rules：违规规则抽象与具体规则实现
- storage：存储与消息队列集成（MinIO、RabbitMQ）
- utils：性能测试工具
- data/models：数据与模型目录

```mermaid
graph TB
subgraph "Web层"
WApp["web/app.py<br/>FastAPI后端"]
TInit["web/templates/init_multi.html"]
TMon["web/templates/monitor_multi.html"]
JSInit["web/static/js/init_multi.js"]
end
subgraph "配置层"
CfgMgr["config/multi_channel_config_manager.py"]
CfgModel["config/multi_channel_config.py"]
end
subgraph "核心引擎"
Engine["core/multi_channel_engine.py"]
Detector["core/detector.py"]
Tracker["core/tracker.py"]
VDet["core/violation_detector.py"]
end
subgraph "存储与消息"
MinIO["storage/minio_storage.py"]
end
subgraph "规则层"
RuleBase["rules/base_rule.py"]
end
WApp --> CfgMgr
WApp --> Engine
WApp --> MinIO
Engine --> Detector
Engine --> Tracker
Engine --> VDet
VDet --> RuleBase
CfgMgr --> CfgModel
TInit --> JSInit
TMon --> WApp
```

图表来源
- [web/app.py](file://web/app.py#L1-L120)
- [config/multi_channel_config_manager.py](file://config/multi_channel_config_manager.py#L1-L117)
- [config/multi_channel_config.py](file://config/multi_channel_config.py#L1-L203)
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L1-L120)
- [core/detector.py](file://core/detector.py#L100-L299)
- [core/tracker.py](file://core/tracker.py#L196-L299)
- [core/violation_detector.py](file://core/violation_detector.py#L100-L218)
- [rules/base_rule.py](file://rules/base_rule.py#L1-L127)
- [storage/minio_storage.py](file://storage/minio_storage.py#L100-L214)
- [web/templates/init_multi.html](file://web/templates/init_multi.html#L1-L120)
- [web/templates/monitor_multi.html](file://web/templates/monitor_multi.html#L1-L120)
- [web/static/js/init_multi.js](file://web/static/js/init_multi.js#L1-L120)

章节来源
- [README.md](file://README.md#L186-L223)

## 核心组件
- 多通道监控引擎：负责多路视频流的初始化、检测、跟踪、违规检测、缓冲、录制与异步上传。
- 配置系统：基于Pydantic的配置模型，支持公共配置与通道独立配置；提供配置管理器进行加载/保存/校验。
- Web后端：FastAPI应用，提供初始化、监控、违规记录、视频流等API。
- 规则系统：规则基类与具体规则（多人通行、区域入侵、警示灯、违规动作等）。
- 存储与消息：MinIO对象存储与RabbitMQ消息队列集成，支持违规视频上传、预签名URL生成与消息推送。

章节来源
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L1-L120)
- [config/multi_channel_config.py](file://config/multi_channel_config.py#L1-L203)
- [config/multi_channel_config_manager.py](file://config/multi_channel_config_manager.py#L1-L117)
- [web/app.py](file://web/app.py#L1-L120)
- [rules/base_rule.py](file://rules/base_rule.py#L1-L127)
- [storage/minio_storage.py](file://storage/minio_storage.py#L100-L214)

## 架构总览
系统采用“Web前端 + FastAPI后端 + 多通道引擎 + 规则与存储”的分层架构。Web前端通过AJAX调用后端API，后端协调引擎完成视频处理与违规检测，并将违规视频上传至MinIO，同时通过RabbitMQ推送消息。

```mermaid
sequenceDiagram
participant Browser as "浏览器"
participant Web as "FastAPI后端(web/app.py)"
participant Engine as "多通道引擎(core/multi_channel_engine.py)"
participant Store as "MinIO(storage/minio_storage.py)"
Browser->>Web : GET / (首页)
Web-->>Browser : 返回初始化/监控页面
Browser->>Web : POST /api/init/save_multi_config (保存配置)
Web->>Engine : 初始化引擎(加载配置)
Engine-->>Web : 初始化成功
Browser->>Web : POST /api/monitor/start (启动监控)
Web->>Engine : start()
Engine-->>Web : 运行中
Browser->>Web : GET /api/channel/{id}/video_feed (视频流)
Web->>Engine : get_channel_frame(id)
Engine-->>Web : 返回帧
Web-->>Browser : MJPEG流
Engine->>Store : 异步上传违规视频
Store-->>Engine : 返回对象名/URL
```

图表来源
- [web/app.py](file://web/app.py#L120-L220)
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L707-L806)
- [storage/minio_storage.py](file://storage/minio_storage.py#L100-L214)

## 详细组件分析

### Web后端与API
- 页面路由：首页根据配置是否存在决定跳转到初始化页或监控页；监控页与违规记录页提供统计与视频回放。
- 初始化API：GPU状态检测、获取视频首帧、保存多通道配置。
- 监控API：启动/停止监控、获取状态/统计、通道视频流激活/停用、MJPEG视频流端点。
- 违规记录API：聚合各通道违规历史、按Range请求播放违规视频。

```mermaid
sequenceDiagram
participant UI as "监控页(web/templates/monitor_multi.html)"
participant API as "FastAPI(web/app.py)"
participant Eng as "多通道引擎"
UI->>API : POST /api/monitor/start
API->>Eng : 初始化并启动
Eng-->>API : 成功
API-->>UI : 返回成功
UI->>API : GET /api/monitor/stats
API->>Eng : get_all_stats()
Eng-->>API : 统计数据
API-->>UI : 返回统计数据
UI->>API : POST /api/channel/{id}/activate
API->>Eng : activate_channel_stream(id)
Eng-->>API : 成功
API-->>UI : 返回成功
UI->>API : GET /api/channel/{id}/video_feed
API->>Eng : get_channel_frame(id)
Eng-->>API : 帧
API-->>UI : MJPEG流
```

图表来源
- [web/templates/monitor_multi.html](file://web/templates/monitor_multi.html#L368-L471)
- [web/app.py](file://web/app.py#L169-L251)
- [web/app.py](file://web/app.py#L331-L354)
- [web/app.py](file://web/app.py#L356-L388)

章节来源
- [web/app.py](file://web/app.py#L75-L116)
- [web/app.py](file://web/app.py#L148-L201)
- [web/app.py](file://web/app.py#L220-L251)
- [web/app.py](file://web/app.py#L331-L354)
- [web/app.py](file://web/app.py#L356-L388)
- [web/app.py](file://web/app.py#L390-L414)
- [web/app.py](file://web/app.py#L416-L513)

### 初始化页面与前端交互
- 初始化页面包含四步：公共配置、通道配置、区域标注、确认保存。
- 前端脚本负责通道增删、视频源类型切换、加载首帧、画布标注检测区域、汇总配置并保存。
- 区域标注通过Canvas拖拽绘制矩形，后端返回base64帧用于标注。

```mermaid
flowchart TD
Start(["进入初始化页面"]) --> Step1["步骤1: 公共配置<br/>填写MinIO/RabbitMQ/模型/规则"]
Step1 --> Step2["步骤2: 通道配置<br/>启用/禁用通道, 设置视频源"]
Step2 --> Step3["步骤3: 区域标注<br/>加载首帧, Canvas框选检测区域"]
Step3 --> Step4["步骤4: 确认保存<br/>生成摘要并POST保存配置"]
Step4 --> Done(["完成"])
```

图表来源
- [web/templates/init_multi.html](file://web/templates/init_multi.html#L287-L548)
- [web/static/js/init_multi.js](file://web/static/js/init_multi.js#L1-L120)
- [web/static/js/init_multi.js](file://web/static/js/init_multi.js#L259-L322)
- [web/static/js/init_multi.js](file://web/static/js/init_multi.js#L324-L466)
- [web/static/js/init_multi.js](file://web/static/js/init_multi.js#L506-L607)

章节来源
- [web/templates/init_multi.html](file://web/templates/init_multi.html#L1-L120)
- [web/static/js/init_multi.js](file://web/static/js/init_multi.js#L1-L120)
- [web/static/js/init_multi.js](file://web/static/js/init_multi.js#L259-L322)
- [web/static/js/init_multi.js](file://web/static/js/init_multi.js#L324-L466)
- [web/static/js/init_multi.js](file://web/static/js/init_multi.js#L506-L607)

### 多通道监控引擎
- 单通道监控器：负责单路视频输入、YOLO检测、对象跟踪、违规检测、缓冲管理、录制与异步上传。
- 引擎：管理多通道实例，聚合统计信息，提供视频帧获取、通道激活/停用、启动/停止等接口。
- 关键流程：读取帧 -> YOLO检测 -> 跟踪 -> 绘制标注（按需）-> 违规检测 -> 录制任务 -> 异步保存与上传 -> RabbitMQ消息。

```mermaid
classDiagram
class MultiChannelMonitor {
+initialize()
+start()
+stop()
+get_all_stats()
+get_channel_frame(channel_id)
+activate_channel_stream(channel_id)
+deactivate_channel_stream(channel_id)
}
class SingleChannelMonitor {
+initialize()
+process_frame() bool
+_save_recording_task(task)
+_save_violation_video(frames,start,end,info,fps)
+_draw_detections_and_areas(frame,detections)
}
class YOLODetector {
+load_model() bool
+detect(frame,area,timestamp) List
}
class ObjectTracker {
+add_door_tracker(door_id,area)
+update(detections,frame) List
}
class ViolationDetector {
+check_violations(context) List
+get_violation_history(limit) List
}
MultiChannelMonitor --> SingleChannelMonitor : "管理多个通道"
SingleChannelMonitor --> YOLODetector : "使用"
SingleChannelMonitor --> ObjectTracker : "使用"
SingleChannelMonitor --> ViolationDetector : "使用"
```

图表来源
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L1-L120)
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L707-L806)
- [core/detector.py](file://core/detector.py#L100-L299)
- [core/tracker.py](file://core/tracker.py#L196-L299)
- [core/violation_detector.py](file://core/violation_detector.py#L100-L218)

章节来源
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L1-L120)
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L707-L806)
- [core/detector.py](file://core/detector.py#L100-L299)
- [core/tracker.py](file://core/tracker.py#L196-L299)
- [core/violation_detector.py](file://core/violation_detector.py#L100-L218)

### 配置系统
- 配置模型：公共配置（模型路径、检测参数、跟踪参数、缓冲参数、存储参数、Web参数、AI分析参数、MinIO/RabbitMQ配置等）与通道配置（通道ID/名称/视频源/检测区域/门区域/违规规则等）。
- 配置管理器：负责配置文件存在性检查、加载、保存、校验。

```mermaid
classDiagram
class MultiChannelSystemConfig {
+common : CommonConfig
+channels : List[ChannelConfig]
+get_enabled_channels() List
+get_channel(id) ChannelConfig
+get_active_channels() List
}
class CommonConfig {
+model_path : str
+force_cpu : bool
+detection_confidence : float
+detection_fps : int
+yolo_imgsz : int
+tracking_max_age : int
+tracking_min_hits : int
+buffer_duration : int
+max_buffer_size_mb : int
+violation_video_path : str
+violation_rules : List[ViolationRuleConfig]
+minio_endpoint : str
+rabbitmq_host : str
+enable_ai_analysis : bool
+ai_analysis_frames : int
}
class ChannelConfig {
+channel_id : str
+channel_name : str
+video_source : VideoSourceConfig
+detection_area : DetectionArea
+doors : List[DoorConfig]
+violation_rules : List[ViolationRuleConfig]
+stream_active : bool
}
MultiChannelSystemConfig --> CommonConfig
MultiChannelSystemConfig --> ChannelConfig
```

图表来源
- [config/multi_channel_config.py](file://config/multi_channel_config.py#L1-L203)
- [config/multi_channel_config_manager.py](file://config/multi_channel_config_manager.py#L1-L117)

章节来源
- [config/multi_channel_config.py](file://config/multi_channel_config.py#L1-L203)
- [config/multi_channel_config_manager.py](file://config/multi_channel_config_manager.py#L1-L117)

### 规则系统
- 规则基类：定义违规事件数据类与规则接口，提供启用开关、参数更新、事件创建等通用能力。
- 违规检测器：遍历启用规则，传入上下文（检测结果、跟踪结果、门区域、警示灯区域等）进行检查，收集违规事件并维护历史。

```mermaid
classDiagram
class BaseViolationRule {
+rule_name : str
+enabled : bool
+parameters : Dict
+get_rule_description() str
+check_violation(context) ViolationEvent?
+is_enabled() bool
+set_enabled(enabled) void
+update_parameters(params) void
+create_violation_event(...) ViolationEvent
}
class ViolationDetector {
+rules : List[BaseViolationRule]
+check_violations(context) List[ViolationEvent]
+get_violation_history(limit) List
}
ViolationDetector --> BaseViolationRule : "组合"
```

图表来源
- [rules/base_rule.py](file://rules/base_rule.py#L1-L127)
- [core/violation_detector.py](file://core/violation_detector.py#L100-L218)

章节来源
- [rules/base_rule.py](file://rules/base_rule.py#L1-L127)
- [core/violation_detector.py](file://core/violation_detector.py#L100-L218)

### 存储与消息
- MinIO存储：支持ffmpeg优先编码（高质量压缩）与OpenCV回退编码，上传后生成预签名URL，便于前端播放。
- RabbitMQ：在违规视频上传后发送消息，AI分析完成后异步更新消息内容。

章节来源
- [storage/minio_storage.py](file://storage/minio_storage.py#L100-L214)
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L256-L377)

## 依赖分析
- 组件耦合：Web后端依赖配置管理器与多通道引擎；引擎内部依赖检测器、跟踪器、违规检测器、缓冲与存储；规则系统与引擎解耦，通过上下文驱动。
- 外部依赖：YOLO模型、OpenCV、DeepSORT跟踪、MinIO SDK、RabbitMQ客户端、FastAPI/Jinja2/NumPy等。
- 潜在循环依赖：未发现直接循环导入；引擎与规则通过接口解耦，避免循环依赖风险。

```mermaid
graph LR
Web["web/app.py"] --> CfgMgr["config/multi_channel_config_manager.py"]
Web --> Engine["core/multi_channel_engine.py"]
Engine --> Detector["core/detector.py"]
Engine --> Tracker["core/tracker.py"]
Engine --> VDet["core/violation_detector.py"]
VDet --> RuleBase["rules/base_rule.py"]
Engine --> MinIO["storage/minio_storage.py"]
```

图表来源
- [web/app.py](file://web/app.py#L1-L120)
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L1-L120)
- [core/detector.py](file://core/detector.py#L100-L299)
- [core/tracker.py](file://core/tracker.py#L196-L299)
- [core/violation_detector.py](file://core/violation_detector.py#L100-L218)
- [rules/base_rule.py](file://rules/base_rule.py#L1-L127)
- [storage/minio_storage.py](file://storage/minio_storage.py#L100-L214)

章节来源
- [web/app.py](file://web/app.py#L1-L120)
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L1-L120)

## 性能考量
- 条件绘制与条件缓冲：仅当Web激活通道流时才绘制检测框与写入缓冲，避免不必要的计算与IO。
- 智能降采样：保存视频时使用原始视频帧率，保证播放速度一致；编码器优先使用ffmpeg以获得更高质量压缩。
- 线程池与异步：视频保存与AI分析通过线程池异步执行，避免阻塞主处理流程。
- GPU/CPU切换：自动检测CUDA可用性，支持强制CPU模式优化；可调整YOLO输入尺寸与检测FPS以平衡性能与精度。

章节来源
- [README.md](file://README.md#L225-L267)
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L707-L806)
- [storage/minio_storage.py](file://storage/minio_storage.py#L100-L214)
- [core/detector.py](file://core/detector.py#L100-L299)

## 故障排查指南
- 摄像头无法打开：检查视频源类型与路径是否正确，RTSP URL格式是否标准。
- YOLO检测失败：确认模型文件存在、类别ID映射正确。
- 违规视频未保存：检查违规视频存储路径权限与MinIO连接配置。
- 性能过低：降低YOLO输入尺寸、限制检测FPS、启用GPU加速。

章节来源
- [README.md](file://README.md#L268-L324)

## 结论
本项目通过清晰的分层架构与模块化设计，实现了多通道视频监控与Web可视化管理。前端通过AJAX与后端API协作，后端协调引擎完成检测、跟踪与违规判定，并将违规视频上传至云端，最终形成从配置到监控再到回放的完整闭环。系统具备良好的扩展性与可维护性，适合在多场景下部署与使用。

## 附录
- 快速启动：提供启动脚本与命令行入口，支持Web界面与命令行模式。
- API一览：包含系统状态、初始化、监控、违规记录、视频流等接口。

章节来源
- [README.md](file://README.md#L81-L184)
- [main_multi.py](file://main_multi.py#L1-L137)
- [web/app.py](file://web/app.py#L172-L251)
- [web/app.py](file://web/app.py#L331-L354)
- [web/app.py](file://web/app.py#L390-L414)
- [web/app.py](file://web/app.py#L416-L513)