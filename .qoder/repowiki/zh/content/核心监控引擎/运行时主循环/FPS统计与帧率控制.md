# FPS统计与帧率控制

<cite>
**本文引用的文件**
- [core/monitor_engine.py](file://core/monitor_engine.py)
- [config/config_manager.py](file://config/config_manager.py)
- [core/video_input.py](file://core/video_input.py)
- [core/video_buffer.py](file://core/video_buffer.py)
- [core/detector.py](file://core/detector.py)
- [web/app.py](file://web/app.py)
- [web/templates/monitor.html](file://web/templates/monitor.html)
- [main.py](file://main.py)
</cite>

## 目录
1. [引言](#引言)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能考量](#性能考量)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录](#附录)

## 引言
本文件围绕监控引擎中的两个关键方法展开：_monitor_fps()（注：实际实现为_update_fps()）与_frame_rate_control()，系统性阐述其工作原理、时间窗口计数法的FPS计算方式、日志输出策略，以及基于配置项 detection_fps 的帧率控制机制与 sleep_time 的计算逻辑。同时讨论高帧率与低延迟之间的权衡、目标FPS对检测精度与系统负载的影响，并给出不同硬件环境下的参数调整建议。

## 项目结构
- 核心运行流程由监控引擎驱动，负责视频读取、检测、跟踪、违规检测与缓冲管理。
- 配置管理器提供系统参数，其中 detection_fps 决定检测帧率上限。
- Web界面通过API暴露状态与控制能力，前端定时拉取状态并在页面展示FPS等指标。

```mermaid
graph TB
subgraph "监控引擎"
ME["MonitorEngine<br/>运行循环/统计/FPS控制"]
end
subgraph "输入层"
VI["VideoInput<br/>统一视频源接口"]
VS["VideoSource<br/>Camera/File"]
end
subgraph "检测层"
DET["YOLODetector<br/>目标检测"]
end
subgraph "缓冲层"
BM["BufferManager<br/>循环缓冲+异步保存"]
VB["VideoBuffer"]
VSa["VideoSaver"]
end
subgraph "配置与Web"
CM["ConfigManager<br/>SystemConfig.detection_fps"]
WEB["Web API<br/>状态/控制"]
UI["前端监控页<br/>定时刷新FPS"]
end
VI --> ME
DET --> ME
BM --> ME
CM --> ME
WEB --> ME
UI --> WEB
VI --> VS
BM --> VB
BM --> VSa
```

图表来源
- [core/monitor_engine.py](file://core/monitor_engine.py#L128-L161)
- [core/video_input.py](file://core/video_input.py#L256-L333)
- [core/detector.py](file://core/detector.py#L107-L169)
- [core/video_buffer.py](file://core/video_buffer.py#L179-L249)
- [config/config_manager.py](file://config/config_manager.py#L49-L98)
- [web/app.py](file://web/app.py#L147-L160)
- [web/templates/monitor.html](file://web/templates/monitor.html#L118-L205)

章节来源
- [core/monitor_engine.py](file://core/monitor_engine.py#L128-L161)
- [config/config_manager.py](file://config/config_manager.py#L49-L98)
- [web/app.py](file://web/app.py#L147-L160)
- [web/templates/monitor.html](file://web/templates/monitor.html#L118-L205)

## 核心组件
- 监控引擎：负责整体运行循环、帧处理、FPS统计与帧率控制。
- 配置管理器：定义 SystemConfig，包含 detection_fps 等关键参数。
- 视频输入：抽象统一的视频源接口，提供帧读取与时间戳。
- 缓冲管理：循环缓冲与异步视频保存，支撑违规事件回放。
- Web接口：提供状态查询与控制，前端页面定时刷新FPS。

章节来源
- [core/monitor_engine.py](file://core/monitor_engine.py#L128-L161)
- [config/config_manager.py](file://config/config_manager.py#L49-L98)
- [core/video_input.py](file://core/video_input.py#L256-L333)
- [core/video_buffer.py](file://core/video_buffer.py#L179-L249)
- [web/app.py](file://web/app.py#L147-L160)

## 架构总览
监控引擎在每轮循环中执行以下步骤：
1) 从视频输入读取一帧并附带时间戳；
2) 处理帧（添加到缓冲、YOLO检测、跟踪、违规检测）；
3) 统计当前FPS并按需输出日志；
4) 根据配置的 detection_fps 控制帧率（sleep）。

```mermaid
sequenceDiagram
participant Loop as "监控循环"
participant VI as "VideoInput"
participant DET as "YOLODetector"
participant TRK as "ObjectTracker"
participant VIO as "ViolationDetector"
participant BUF as "BufferManager"
participant CFG as "ConfigManager/SystemConfig"
Loop->>VI : 读取一帧(含时间戳)
VI-->>Loop : 返回(成功, 帧, 时间戳)
Loop->>BUF : add_frame(帧, 时间戳)
Loop->>DET : detect(帧, 检测区域, 时间戳)
DET-->>Loop : 检测结果
Loop->>TRK : update(检测结果, 帧)
TRK-->>Loop : 跟踪结果
Loop->>VIO : detect_violations(...)
VIO-->>Loop : 违规列表
Loop->>Loop : _update_fps()
Loop->>CFG : 读取detection_fps
Loop->>Loop : _frame_rate_control()
Note over Loop : 循环直到停止
```

图表来源
- [core/monitor_engine.py](file://core/monitor_engine.py#L138-L154)
- [core/monitor_engine.py](file://core/monitor_engine.py#L162-L222)
- [core/monitor_engine.py](file://core/monitor_engine.py#L223-L240)
- [config/config_manager.py](file://config/config_manager.py#L49-L98)

## 详细组件分析

### FPS统计：_update_fps() 工作原理
_update_fps() 使用“时间窗口计数法”实时计算当前FPS：
- 维护帧计数器与起始时间；
- 每次调用累加计数；
- 当时间窗口达到或超过1秒时，计算当前FPS = 帧数/窗口时长，并输出日志；
- 重置计数器与窗口起始时间为当前时间，继续累计下一个窗口。

该方法在每次循环末尾被调用，确保日志输出频率与窗口一致，便于观察系统实时性能。

```mermaid
flowchart TD
Start(["进入_update_fps()"]) --> Inc["帧计数+1"]
Inc --> Elapsed["计算elapsed = 当前时间 - 窗口起始时间"]
Elapsed --> Window{"elapsed >= 1.0秒?"}
Window --> |否| End(["退出"])
Window --> |是| Calc["current_fps = fps_counter / elapsed"]
Calc --> Log["记录日志: 当前FPS"]
Log --> Reset["fps_counter=0, 窗口起始时间=当前时间"]
Reset --> End
```

图表来源
- [core/monitor_engine.py](file://core/monitor_engine.py#L223-L233)

章节来源
- [core/monitor_engine.py](file://core/monitor_engine.py#L223-L233)

### 帧率控制：_frame_rate_control() 与 sleep_time
_frame_rate_control() 基于配置项 detection_fps 实现恒定检测帧率控制：
- 读取目标FPS（detection_fps）；
- 若目标FPS大于0，则计算 sleep_time = 1.0 / detection_fps；
- 在循环末尾调用 time.sleep(sleep_time) 实现节流。

该机制确保检测环节不会超过设定的检测频率，避免过度消耗CPU/GPU资源，同时保持稳定的检测节奏。

```mermaid
flowchart TD
S(["进入_frame_rate_control()"]) --> GetCfg["读取配置: detection_fps"]
GetCfg --> Check{"detection_fps > 0 ?"}
Check --> |否| Exit["不sleep，直接返回"]
Check --> |是| CalcSleep["sleep_time = 1.0 / detection_fps"]
CalcSleep --> Sleep["time.sleep(sleep_time)"]
Sleep --> Exit
```

图表来源
- [core/monitor_engine.py](file://core/monitor_engine.py#L234-L239)
- [config/config_manager.py](file://config/config_manager.py#L57-L60)

章节来源
- [core/monitor_engine.py](file://core/monitor_engine.py#L234-L239)
- [config/config_manager.py](file://config/config_manager.py#L57-L60)

### 日志输出与前端展示
- 后台日志：每次窗口结束会输出当前FPS，便于运维观察。
- Web前端：监控页面通过定时请求 /api/monitor/status 获取状态，其中包含 current_fps 字段，前端将其渲染到页面上，形成可视化反馈。

```mermaid
sequenceDiagram
participant UI as "前端监控页"
participant API as "Web API"
participant ME as "MonitorEngine"
UI->>API : GET /api/monitor/status
API->>ME : get_status()
ME-->>API : {is_running, frame_count, current_fps, ...}
API-->>UI : JSON状态
UI->>UI : 更新DOM显示current_fps
```

图表来源
- [web/app.py](file://web/app.py#L147-L160)
- [web/templates/monitor.html](file://web/templates/monitor.html#L118-L205)
- [core/monitor_engine.py](file://core/monitor_engine.py#L252-L266)

章节来源
- [web/app.py](file://web/app.py#L147-L160)
- [web/templates/monitor.html](file://web/templates/monitor.html#L118-L205)
- [core/monitor_engine.py](file://core/monitor_engine.py#L252-L266)

### 数据流与处理链路
- 视频输入层提供帧与时间戳，供后续检测与缓冲使用；
- YOLO检测器在指定区域内进行推理，返回检测结果；
- 跟踪器对检测结果进行关联与轨迹维护；
- 违规检测器根据门区域与跟踪器状态判断违规；
- 缓冲管理器将帧缓存并支持异步保存违规视频。

```mermaid
graph LR
VI["VideoInput"] --> DET["YOLODetector"]
DET --> TRK["ObjectTracker"]
TRK --> VIO["ViolationDetector"]
VI --> BUF["BufferManager.add_frame(...)"]
VIO --> BUF
```

图表来源
- [core/monitor_engine.py](file://core/monitor_engine.py#L162-L222)
- [core/video_input.py](file://core/video_input.py#L256-L333)
- [core/detector.py](file://core/detector.py#L107-L169)
- [core/video_buffer.py](file://core/video_buffer.py#L179-L249)

章节来源
- [core/monitor_engine.py](file://core/monitor_engine.py#L162-L222)
- [core/video_input.py](file://core/video_input.py#L256-L333)
- [core/detector.py](file://core/detector.py#L107-L169)
- [core/video_buffer.py](file://core/video_buffer.py#L179-L249)

## 依赖关系分析
- MonitorEngine 依赖 ConfigManager 获取 SystemConfig，其中包含 detection_fps；
- MonitorEngine 依赖 VideoInput 提供帧与时间戳；
- MonitorEngine 依赖 YOLODetector、ObjectTracker、ViolationDetector 完成检测与跟踪；
- MonitorEngine 依赖 BufferManager 进行帧缓存与违规视频保存；
- Web API 依赖 MonitorEngine 提供状态查询；
- 前端监控页通过 /api/monitor/status 获取 current_fps 并展示。

```mermaid
graph TB
CM["ConfigManager(SystemConfig)"] --> ME["MonitorEngine"]
VI["VideoInput"] --> ME
DET["YOLODetector"] --> ME
TRK["ObjectTracker"] --> ME
VIO["ViolationDetector"] --> ME
BM["BufferManager"] --> ME
ME --> API["Web API"]
API --> UI["前端监控页"]
```

图表来源
- [core/monitor_engine.py](file://core/monitor_engine.py#L128-L161)
- [config/config_manager.py](file://config/config_manager.py#L49-L98)
- [web/app.py](file://web/app.py#L147-L160)
- [web/templates/monitor.html](file://web/templates/monitor.html#L118-L205)

章节来源
- [core/monitor_engine.py](file://core/monitor_engine.py#L128-L161)
- [config/config_manager.py](file://config/config_manager.py#L49-L98)
- [web/app.py](file://web/app.py#L147-L160)
- [web/templates/monitor.html](file://web/templates/monitor.html#L118-L205)

## 性能考量
- 高帧率 vs 低延迟
  - 更高的 detection_fps 可以降低检测到违规的时间延迟，提升响应速度；
  - 但会增加模型推理、跟踪与缓冲压力，导致CPU/GPU占用上升，系统负载增大。
- 检测精度与系统负载
  - 在目标移动较快或场景复杂时，适当提高检测频率有助于更准确地捕捉违规瞬间；
  - 但在资源受限环境下，过高的检测频率可能导致丢帧、卡顿或模型推理超时。
- 资源消耗影响
  - 每次循环中，YOLO检测、跟踪与违规检测都会产生计算开销；
  - 帧率控制通过 sleep_time 限制检测频率，从而平滑系统负载；
  - 缓冲区大小与视频编码参数也会影响内存与磁盘IO压力。
- 不同硬件环境建议
  - 高端GPU/CPU：可将 detection_fps 设为较高值（如15~25），以获得更低延迟；
  - 中端设备：建议从10开始逐步调优，兼顾精度与稳定性；
  - 低端设备（仅CPU）：优先保证稳定运行，建议从5~10起步，避免过载；
  - 网络摄像头：受网络抖动影响较大，建议结合实际采集帧率设置 detection_fps，避免频繁丢帧。

[本节为通用性能指导，不直接分析具体文件]

## 故障排查指南
- FPS长时间为0或异常波动
  - 检查视频源是否正常打开与读取；
  - 确认循环中是否正确调用 _update_fps() 与 _frame_rate_control()；
  - 查看日志中“当前FPS”输出是否出现。
- 检测频率过高导致系统卡顿
  - 适当降低 detection_fps；
  - 检查模型推理设备（CUDA/ CPU）与显存占用；
  - 评估缓冲区大小与视频编码参数。
- 违规视频保存失败
  - 检查输出路径是否存在且可写；
  - 确认视频编码格式与质量参数合理；
  - 关注异步保存线程是否正常运行。
- Web页面FPS不更新
  - 确认 /api/monitor/status 接口可用；
  - 检查前端定时刷新逻辑与网络请求状态。

章节来源
- [core/monitor_engine.py](file://core/monitor_engine.py#L223-L239)
- [core/monitor_engine.py](file://core/monitor_engine.py#L252-L266)
- [core/video_input.py](file://core/video_input.py#L256-L333)
- [core/video_buffer.py](file://core/video_buffer.py#L179-L249)
- [web/app.py](file://web/app.py#L147-L160)
- [web/templates/monitor.html](file://web/templates/monitor.html#L118-L205)

## 结论
- _update_fps() 采用时间窗口计数法，每秒输出一次当前FPS，便于实时观测系统性能；
- _frame_rate_control() 基于 detection_fps 计算 sleep_time，实现检测频率的节流控制，平衡系统负载与检测延迟；
- 通过合理设置 detection_fps，可在不同硬件条件下取得检测精度与系统资源的最佳折中；
- 建议在生产环境中结合日志与Web状态面板持续监控，动态调整参数以适应实际业务需求。

[本节为总结性内容，不直接分析具体文件]

## 附录
- 关键实现位置参考
  - FPS统计：[core/monitor_engine.py](file://core/monitor_engine.py#L223-L233)
  - 帧率控制：[core/monitor_engine.py](file://core/monitor_engine.py#L234-L239)
  - 配置项 detection_fps：[config/config_manager.py](file://config/config_manager.py#L57-L60)
  - 状态查询接口：[web/app.py](file://web/app.py#L147-L160)
  - 前端展示逻辑：[web/templates/monitor.html](file://web/templates/monitor.html#L118-L205)
  - 运行入口与命令行模式：[main.py](file://main.py#L1-L177)