# Web界面

<cite>
**本文引用的文件**
- [web/app.py](file://web/app.py)
- [web/init_handler.py](file://web/init_handler.py)
- [web/static/js/init_multi.js](file://web/static/js/init_multi.js)
- [web/templates/init_multi.html](file://web/templates/init_multi.html)
- [web/templates/monitor_multi.html](file://web/templates/monitor_multi.html)
- [web/templates/violations.html](file://web/templates/violations.html)
- [config/multi_channel_config.py](file://config/multi_channel_config.py)
- [config/multi_channel_config_manager.py](file://config/multi_channel_config_manager.py)
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py)
</cite>

## 更新摘要
**变更内容**
- 将Web界面从单通道版本重构为多通道版本，原`init.html`、`monitor.html`和`init.js`被删除，替换为`init_multi.html`、`monitor_multi.html`和`init_multi.js`
- 后端框架从Flask升级为FastAPI
- 配置系统从单通道`SystemConfig`升级为多通道`MultiChannelSystemConfig`，支持公共配置与通道独立配置
- 监控引擎从`MonitorEngine`升级为`MultiChannelMonitorEngine`，支持同时处理多个视频通道
- API端点更新以支持多通道配置和按需视频流激活

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能考量](#性能考量)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录](#附录)

## 简介
本文档全面文档化Web服务模块的功能与实现，涵盖FastAPI应用提供的API端点、Web界面三大页面（多通道初始化向导、多通道实时监控视图、违规记录列表），以及Web模式下与多通道监控引擎的集成方式。重点解析初始化流程中前端（init_multi.js）与后端（init_handler.py）的交互：用户在画布上标注检测区域，前端发送坐标数据，后端解析并构建MultiChannelSystemConfig保存至`config_multi.json`文件。同时说明Web模式如何通过配置管理器与多通道监控引擎协作，提供实时状态反馈与违规记录查询。

## 项目结构
Web服务模块位于web目录，包含FastAPI应用、初始化处理器、模板与静态资源；配置与核心业务逻辑由config与core模块提供，main_multi.py作为入口协调Web模式与命令行模式。

```mermaid
graph TB
subgraph "Web层"
A["web/app.py<br/>FastAPI应用与API"]
B["web/init_handler.py<br/>初始化处理器"]
C["web/templates/*.html<br/>页面模板"]
D["web/static/js/*.js<br/>前端脚本"]
E["web/static/css/*.css<br/>样式"]
end
subgraph "配置与核心"
F["config/multi_channel_config.py<br/>多通道配置模型"]
G["config/multi_channel_config_manager.py<br/>多通道配置管理器"]
H["core/multi_channel_engine.py<br/>多通道监控引擎"]
end
subgraph "入口"
I["main_multi.py<br/>多通道命令行入口"]
end
A --> B
A --> G
A --> F
A --> H
I --> A
I --> G
I --> F
I --> H
```

图表来源
- [web/app.py](file://web/app.py#L1-L637)
- [web/init_handler.py](file://web/init_handler.py#L1-L109)
- [config/multi_channel_config.py](file://config/multi_channel_config.py#L1-L203)
- [config/multi_channel_config_manager.py](file://config/multi_channel_config_manager.py#L1-L117)
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L1-L1095)
- [main_multi.py](file://main_multi.py#L1-L137)

章节来源
- [web/app.py](file://web/app.py#L1-L637)
- [main_multi.py](file://main_multi.py#L1-L137)

## 核心组件
- FastAPI应用（web/app.py）：提供主页跳转、多通道初始化页面、多通道监控页面、违规记录页面；以及多通道初始化、监控控制、状态查询、配置管理、违规记录查询与下载等API。
- 初始化处理器（web/init_handler.py）：负责从视频源读取首帧并Base64编码返回；接收前端提交的配置数据，构建MultiChannelSystemConfig并保存至文件。
- 多通道配置管理器（config/multi_channel_config_manager.py）：定义MultiChannelSystemConfig及其子模型（DetectionArea、DoorConfig、VideoSourceConfig、ViolationRuleConfig、CommonConfig、ChannelConfig），提供配置的加载、保存、校验与更新。
- 多通道监控引擎（core/multi_channel_engine.py）：整合视频输入、目标检测、对象跟踪、违规检测与视频缓冲，支持多通道并行处理，提供运行状态查询与停止控制。
- 前端页面与脚本：init_multi.html（多通道初始化向导）、monitor_multi.html（多通道实时监控）、violations.html（违规记录），以及init_multi.js（多通道初始化流程与画布标注交互）。

章节来源
- [web/app.py](file://web/app.py#L1-L637)
- [web/init_handler.py](file://web/init_handler.py#L1-L109)
- [config/multi_channel_config.py](file://config/multi_channel_config.py#L1-L203)
- [config/multi_channel_config_manager.py](file://config/multi_channel_config_manager.py#L1-L117)
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L1-L1095)
- [web/static/js/init_multi.js](file://web/static/js/init_multi.js#L1-L613)
- [web/templates/init_multi.html](file://web/templates/init_multi.html#L1-L548)
- [web/templates/monitor_multi.html](file://web/templates/monitor_multi.html#L1-L474)
- [web/templates/violations.html](file://web/templates/violations.html#L1-L104)

## 架构总览
Web模式通过FastAPI应用统一调度：前端页面渲染与用户交互由模板与脚本完成，后端API负责业务逻辑与数据持久化。初始化阶段，前端通过API获取首帧图像并在画布上标注区域，后端解析坐标并保存配置；监控阶段，前端轮询监控状态并展示违规历史。

```mermaid
sequenceDiagram
participant U as "用户浏览器"
participant T as "模板(init_multi.html/monitor_multi.html/violations.html)"
participant JS as "前端脚本(init_multi.js)"
participant API as "FastAPI应用(web/app.py)"
participant IH as "初始化处理器(web/init_handler.py)"
participant CM as "多通道配置管理器(config/multi_channel_config_manager.py)"
participant ME as "多通道监控引擎(core/multi_channel_engine.py)"
U->>T : 打开页面
T->>JS : 加载脚本
JS->>API : POST /api/init/get_channel_frame
API->>IH : get_first_frame_from_source(type,path)
IH-->>API : Base64图像
API-->>JS : 返回首帧
JS->>U : 渲染画布并允许标注
U->>JS : 提交标注数据
JS->>API : POST /api/init/save_multi_config
API->>IH : save_initialization_config(data)
IH->>CM : save_config(MultiChannelSystemConfig)
CM-->>IH : 保存成功
IH-->>API : 返回结果
API-->>JS : 返回成功
U->>T : 进入监控页
T->>JS : 加载监控脚本
JS->>API : POST /api/monitor/start
API->>ME : 创建并启动线程运行
API-->>JS : 返回成功
JS->>API : GET /api/monitor/status
API->>ME : get_all_stats()
ME-->>API : 状态数据
API-->>JS : 返回状态
JS->>API : GET /api/violations/list?limit=10
API->>ME : 获取违规历史
API-->>JS : 返回违规列表
```

图表来源
- [web/app.py](file://web/app.py#L547-L614)
- [web/init_handler.py](file://web/init_handler.py#L24-L76)
- [config/multi_channel_config_manager.py](file://config/multi_channel_config_manager.py#L66-L86)
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L1068-L1070)
- [web/static/js/init_multi.js](file://web/static/js/init_multi.js#L260-L288)

## 详细组件分析

### FastAPI应用（web/app.py）
- 路由与页面
  - 主页与页面跳转：根据多通道配置是否存在决定重定向至初始化或监控页面。
  - 多通道初始化页面、多通道监控页面、违规记录页面模板渲染。
- 多通道初始化API
  - 获取通道首帧：接收通道ID与视频源信息，调用初始化处理器读取首帧并Base64编码返回。
  - 保存多通道配置：接收前端提交的配置数据，调用初始化处理器保存为MultiChannelSystemConfig并写入`config_multi.json`文件。
  - 获取多通道配置：返回当前MultiChannelSystemConfig的序列化结果，用于初始化页面预填充。
- 监控API
  - 启动监控：检查多通道配置存在性，加载配置，创建多通道监控引擎并在新线程中运行。
  - 停止监控：若监控运行中则调用停止方法。
  - 获取状态：返回多通道监控引擎的状态信息（运行状态、各通道帧计数、当前FPS、违规计数等）。
- 违规记录API
  - 列表查询：按限制条数返回所有通道的违规历史。
  - 下载违规视频：根据配置中的违规视频路径拼接文件名并返回文件。
- 配置API
  - 获取配置：返回当前MultiChannelSystemConfig的序列化结果。
  - 更新配置：不支持部分更新，需通过初始化页面重新配置。
- 服务器运行：提供run_web_server(host, port)使用uvicorn启动FastAPI服务。

章节来源
- [web/app.py](file://web/app.py#L75-L637)

### 初始化处理器（web/init_handler.py）
- 首帧获取
  - 打开视频源（支持文件与摄像头），读取第一帧，编码为JPEG并Base64返回，同时缓存帧用于后续绘制。
- 配置保存
  - 接收前端配置数据，构建VideoSourceConfig、DetectionArea、DoorConfig列表与MultiChannelSystemConfig，调用多通道配置管理器保存。
  - 返回保存结果（成功/失败与消息）。
- 区域校验
  - 提供validate_area方法用于验证区域坐标在帧尺寸范围内且面积有效。

章节来源
- [web/init_handler.py](file://web/init_handler.py#L24-L109)
- [config/multi_channel_config_manager.py](file://config/multi_channel_config_manager.py#L1-L117)

### 多通道配置管理器（config/multi_channel_config_manager.py）
- 数据模型
  - DetectionArea：检测区域坐标(x1,y1,x2,y2)。
  - DoorConfig：门编号、名称、门区域与警示灯区域。
  - VideoSourceConfig：视频源类型(camera/file)与路径。
  - CommonConfig：公共配置，包含模型路径、检测参数、存储、消息队列等字段。
  - ChannelConfig：单通道配置，包含通道ID、名称、视频源、检测区域、门列表等字段。
  - MultiChannelSystemConfig：多通道系统配置，包含公共配置与通道配置列表。
- 方法
  - 配置存在性检查、加载、保存、获取、验证。

章节来源
- [config/multi_channel_config_manager.py](file://config/multi_channel_config_manager.py#L1-L117)
- [config/multi_channel_config.py](file://config/multi_channel_config.py#L1-L203)

### 多通道监控引擎（core/multi_channel_engine.py）
- 初始化
  - MinIO存储管理器、RabbitMQ发布器、视频写入线程池、单通道监控器按顺序初始化。
- 运行循环
  - 读取帧、YOLO检测、对象跟踪、逐门违规检测、异步保存违规视频到MinIO。
- 状态与控制
  - 提供运行状态、各通道帧计数、当前FPS、违规计数；停止方法释放资源。
- 状态查询
  - get_all_stats返回聚合后的状态字典，供Web端轮询展示。
- 按需视频流
  - 支持通过activate_channel_stream/deactivate_channel_stream控制特定通道的视频流绘制与传输，节省性能。

章节来源
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L897-L1093)

### 前端多通道初始化流程（web/static/js/init_multi.js）
- 步骤1：填写MinIO、RabbitMQ、模型路径、检测参数等公共配置，点击“下一步”。
- 步骤2：配置视频通道，启用/禁用通道，设置通道名称、视频源类型与路径，可添加最多8个通道。
- 步骤3：在通道选择器中选择启用的通道，点击“加载视频帧”获取首帧，在画布上拖拽框选“检测区域”，前端计算缩放后的实际坐标并保存至配置数据。
- 步骤4：展示配置摘要，点击“保存配置”调用保存API。
- 步骤5：保存成功后显示完成提示并跳转监控页面。
- 进度条与交互：goToStep动态更新步骤指示器。

章节来源
- [web/static/js/init_multi.js](file://web/static/js/init_multi.js#L1-L613)
- [web/templates/init_multi.html](file://web/templates/init_multi.html#L1-L548)

### Web页面
- 多通道初始化页面（init_multi.html）
  - 分四步引导用户完成配置：公共配置、通道配置、区域标注、确认保存。
  - 支持配置MinIO和RabbitMQ连接、模型路径、检测参数。
  - 支持配置最多8个视频通道，可启用/禁用。
  - 内嵌样式与脚本，使用Canvas进行标注。
- 多通道实时监控页面（monitor_multi.html）
  - 控制按钮：启动监控、停止监控、刷新状态、跳转违规记录。
  - 通道网格：显示所有通道的实时画面（需点击“激活视频”）、状态、统计信息。
  - 系统统计：运行通道数、总违规次数、运行时间。
- 违规记录页面（violations.html）
  - 列表展示最近100条违规记录，支持手动刷新。

章节来源
- [web/templates/init_multi.html](file://web/templates/init_multi.html#L1-L548)
- [web/templates/monitor_multi.html](file://web/templates/monitor_multi.html#L1-L474)
- [web/templates/violations.html](file://web/templates/violations.html#L1-L104)

## 依赖关系分析
- web/app.py依赖
  - config/multi_channel_config.py：多通道配置模型定义。
  - config/multi_channel_config_manager.py：多通道配置加载、保存与校验。
  - web/init_handler.py：多通道初始化流程处理。
  - core/multi_channel_engine.py：多通道监控引擎实例与状态查询。
- web/init_handler.py依赖
  - config/multi_channel_config_manager.py：MultiChannelSystemConfig构建与保存。
  - OpenCV：读取视频首帧并编码。
- core/multi_channel_engine.py依赖
  - config/multi_channel_config.py：MultiChannelSystemConfig读取。
  - 多个核心模块：视频输入、检测、跟踪、违规检测、缓冲管理、MinIO存储、RabbitMQ发布。
- main_multi.py依赖
  - web/app.py：Web模式启动。
  - config/multi_channel_config_manager.py、core/multi_channel_engine.py：命令行模式运行。

```mermaid
graph LR
APP["web/app.py"] --> IH["web/init_handler.py"]
APP --> CM["config/multi_channel_config_manager.py"]
APP --> ME["core/multi_channel_engine.py"]
IH --> CM
ME --> CM
MAIN["main_multi.py"] --> APP
MAIN --> CM
MAIN --> ME
```

图表来源
- [web/app.py](file://web/app.py#L1-L637)
- [web/init_handler.py](file://web/init_handler.py#L1-L109)
- [config/multi_channel_config_manager.py](file://config/multi_channel_config_manager.py#L1-L117)
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L1-L1095)
- [main_multi.py](file://main_multi.py#L1-L137)

章节来源
- [web/app.py](file://web/app.py#L1-L637)
- [web/init_handler.py](file://web/init_handler.py#L1-L109)
- [config/multi_channel_config_manager.py](file://config/multi_channel_config_manager.py#L1-L117)
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L1-L1095)
- [main_multi.py](file://main_multi.py#L1-L137)

## 性能考量
- 帧率控制：多通道监控引擎按配置的目标FPS进行sleep控制，避免CPU占用过高。
- 缓冲策略：缓冲管理器限制缓冲时长与内存占用，违规视频异步保存到MinIO，降低主线程阻塞。
- 前端渲染：首帧仅一次获取并缓存，标注绘制采用Canvas重绘与局部刷新，减少DOM操作。
- 并发与线程：使用ThreadPoolExecutor并行处理多个通道，避免阻塞Web请求处理。
- 按需视频流：支持通过activate/deactivate控制特定通道的视频流绘制，未激活的通道不绘制检测框，节省GPU/CPU资源。

章节来源
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L1022-L1024)
- [web/app.py](file://web/app.py#L342-L353)

## 故障排查指南
- 配置文件缺失
  - 现象：启动监控时报错或页面重定向至初始化。
  - 排查：确认`config_multi.json`文件存在，或通过Web初始化页面完成配置。
- 视频源不可用
  - 现象：获取首帧失败或无法读取视频帧。
  - 排查：检查视频源类型与路径，确保文件存在或摄像头可用。
- 监控未运行
  - 现象：状态面板显示未运行或无法停止。
  - 排查：确认已成功启动监控，检查日志输出；若异常退出，需重新启动。
- 违规视频下载失败
  - 现象：下载接口返回不存在或权限问题。
  - 排查：确认配置中的违规视频存储路径存在且可访问。
- MinIO连接失败
  - 现象：违规视频无法上传到MinIO。
  - 排查：检查MinIO服务是否启动，配置中的端点、密钥、存储桶名称是否正确。
- RabbitMQ连接失败
  - 现象：违规通知无法发送。
  - 排查：检查RabbitMQ服务是否启动，配置中的主机、端口、用户名、密码是否正确。

章节来源
- [web/app.py](file://web/app.py#L179-L180)
- [config/multi_channel_config_manager.py](file://config/multi_channel_config_manager.py#L49-L50)
- [core/multi_channel_engine.py](file://core/multi_channel_engine.py#L950-L957)

## 结论
Web服务模块通过清晰的前后端分工与模块化设计，实现了从多通道初始化配置到实时监控与违规记录查询的完整闭环。前端以直观的画布标注简化了配置过程，后端以严格的多通道配置模型与监控引擎保障了稳定性与可扩展性。Web模式与命令行模式并存，满足不同部署场景的需求。通过升级到FastAPI和多通道架构，系统性能和功能得到了显著提升。

## 附录

### API一览（HTTP方法、路径、用途）
- 多通道初始化
  - POST /api/init/get_channel_frame：获取指定通道的首帧图像（Base64）。
  - POST /api/init/save_multi_config：保存多通道初始化配置（MultiChannelSystemConfig）。
  - GET /api/init/multi_config：获取多通道配置（用于初始化页面预填充）。
- 监控
  - POST /api/monitor/start：启动多通道监控。
  - POST /api/monitor/stop：停止多通道监控。
  - GET /api/monitor/status：获取多通道监控状态。
  - GET /api/monitor/stats：获取所有通道的统计信息。
- 违规记录
  - GET /api/violations/list?limit=N：获取违规记录列表。
  - GET /api/violations/video/<filename>：下载违规视频。
- 配置
  - GET /api/config：获取系统配置。
  - PUT /api/config：不支持部分更新，需通过初始化页面重新配置。
- 视频流控制
  - POST /api/channel/{channel_id}/activate：激活指定通道的视频流（启用检测框绘制）。
  - POST /api/channel/{channel_id}/deactivate：停用指定通道的视频流（禁用检测框绘制）。
  - GET /api/channel/{channel_id}/video_feed：获取指定通道的MJPEG视频流。

章节来源
- [web/app.py](file://web/app.py#L547-L614)

### 多通道初始化流程类图（代码级）
```mermaid
classDiagram
class InitHandler {
+get_first_frame_from_source(video_source_type, video_source_path) str?
+save_initialization_config(config_data) dict
+validate_area(area, frame_size) bool
-config_manager MultiChannelConfigManager
-first_frame ndarray?
-temp_config dict
}
class MultiChannelConfigManager {
+config_exists() bool
+load_config() MultiChannelSystemConfig
+save_config(config) void
+get_config() MultiChannelSystemConfig
+validate_config(config_data) tuple
}
class MultiChannelSystemConfig {
+common CommonConfig
+channels ChannelConfig[]
+get_enabled_channels() ChannelConfig[]
+get_channel(channel_id) ChannelConfig?
+get_active_channels() ChannelConfig[]
}
class CommonConfig {
+model_path str
+force_cpu bool
+detection_confidence float
+detection_fps int
+yolo_imgsz int
+tracking_max_age int
+tracking_min_hits int
+buffer_duration int
+max_buffer_size_mb int
+violation_video_path str
+video_codec str
+video_quality int
+multi_person_threshold int
+warning_light_min_frames int
+web_port int
+web_host str
+violation_rules ViolationRuleConfig[]
+minio_endpoint str
+minio_access_key str
+minio_secret_key str
+minio_bucket_name str
+rabbitmq_host str
+rabbitmq_port int
+rabbitmq_username str
+rabbitmq_password str
}
class ChannelConfig {
+channel_id str
+channel_name str
+video_source VideoSourceConfig
+detection_area DetectionArea
+doors DoorConfig[]
+enabled bool
+stream_active bool
+violation_rules ViolationRuleConfig[]
}
class DetectionArea {
+x1 int
+y1 int
+x2 int
+y2 int
}
class DoorConfig {
+door_id str
+door_name str
+door_area DetectionArea
+warning_light_area DetectionArea
}
class VideoSourceConfig {
+type str
+path str
}
class ViolationRuleConfig {
+rule_name str
+enabled bool
+parameters Dict~str, Any~
}
InitHandler --> MultiChannelConfigManager : "保存配置"
MultiChannelConfigManager --> MultiChannelSystemConfig : "加载/保存"
MultiChannelSystemConfig --> CommonConfig : "包含"
MultiChannelSystemConfig --> ChannelConfig : "包含"
ChannelConfig --> DetectionArea : "包含"
ChannelConfig --> DoorConfig : "包含"
DoorConfig --> DetectionArea : "包含"
```

图表来源
- [web/init_handler.py](file://web/init_handler.py#L24-L76)
- [config/multi_channel_config_manager.py](file://config/multi_channel_config_manager.py#L1-L117)
- [config/multi_channel_config.py](file://config/multi_channel_config.py#L1-L203)