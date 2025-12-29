# Web API接口

<cite>
**本文引用的文件**
- [web/app.py](file://web/app.py)
- [web/init_handler.py](file://web/init_handler.py)
- [core/monitor_engine.py](file://core/monitor_engine.py)
- [config/config_manager.py](file://config/config_manager.py)
- [core/violation_detector.py](file://core/violation_detector.py)
- [core/video_buffer.py](file://core/video_buffer.py)
- [web/templates/monitor.html](file://web/templates/monitor.html)
- [web/templates/violations.html](file://web/templates/violations.html)
</cite>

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
本文件为 screenFinal 项目的 Web API 接口文档，聚焦于 web/app.py 中定义的 RESTful API，涵盖初始化相关、监控控制、违规记录、配置管理四大类接口。文档详细说明各接口的 HTTP 方法、URL 路径、请求参数、请求体结构、响应格式、状态码及错误处理机制；并结合前端模板中的 JavaScript 调用示例，解释与核心模块（MonitorEngine、ConfigManager）的集成方式、线程安全与异常处理策略，最后提供关键调用序列图帮助理解前后端交互流程。

## 项目结构
- Web 层：Flask 应用与初始化处理器，提供 API 与页面模板
- 核心层：监控引擎、违规检测器、视频缓冲与存储
- 配置层：配置管理器，负责配置的加载、保存与校验
- 前端模板：监控页与违规页，演示 fetch 调用

```mermaid
graph TB
subgraph "Web层"
A["web/app.py<br/>Flask应用与路由"]
B["web/init_handler.py<br/>初始化处理器"]
T1["web/templates/monitor.html<br/>监控页JS"]
T2["web/templates/violations.html<br/>违规页JS"]
end
subgraph "核心层"
C["core/monitor_engine.py<br/>监控引擎"]
D["core/violation_detector.py<br/>违规检测器"]
E["core/video_buffer.py<br/>视频缓冲与存储"]
end
subgraph "配置层"
F["config/config_manager.py<br/>配置管理器"]
end
A --> B
A --> C
C --> D
C --> E
A --> F
T1 --> A
T2 --> A
```

图表来源
- [web/app.py](file://web/app.py#L61-L228)
- [web/init_handler.py](file://web/init_handler.py#L1-L167)
- [core/monitor_engine.py](file://core/monitor_engine.py#L27-L266)
- [core/violation_detector.py](file://core/violation_detector.py#L1-L191)
- [core/video_buffer.py](file://core/video_buffer.py#L1-L200)
- [config/config_manager.py](file://config/config_manager.py#L100-L246)
- [web/templates/monitor.html](file://web/templates/monitor.html#L118-L236)
- [web/templates/violations.html](file://web/templates/violations.html#L57-L103)

章节来源
- [web/app.py](file://web/app.py#L61-L228)
- [core/monitor_engine.py](file://core/monitor_engine.py#L27-L266)
- [config/config_manager.py](file://config/config_manager.py#L100-L246)

## 核心组件
- Flask 应用与路由：集中定义所有 API，统一异常处理与日志记录
- 初始化处理器：负责从视频源提取首帧、构建并保存系统配置
- 监控引擎：整合视频输入、检测、跟踪、违规判定与视频缓冲，提供运行状态查询
- 配置管理器：提供配置文件的加载、保存、更新与校验
- 违规检测器：基于规则的违规判定，维护违规历史
- 视频缓冲与存储：循环缓冲与异步保存违规视频

章节来源
- [web/app.py](file://web/app.py#L61-L228)
- [web/init_handler.py](file://web/init_handler.py#L1-L167)
- [core/monitor_engine.py](file://core/monitor_engine.py#L27-L266)
- [config/config_manager.py](file://config/config_manager.py#L100-L246)
- [core/violation_detector.py](file://core/violation_detector.py#L1-L191)
- [core/video_buffer.py](file://core/video_buffer.py#L1-L200)

## 架构总览
Web API 的调用链路如下：
- 前端通过 fetch 调用后端 API
- 后端路由解析请求，调用初始化处理器或监控引擎
- 监控引擎内部协调各子模块（视频输入、检测、跟踪、违规判定、缓冲）
- 配置管理器提供配置加载与更新
- 违规记录通过违规检测器的历史列表返回，违规视频通过缓冲管理器异步保存

```mermaid
sequenceDiagram
participant FE as "前端模板(JS)"
participant API as "Flask路由(web/app.py)"
participant IH as "初始化处理器(web/init_handler.py)"
participant ME as "监控引擎(core/monitor_engine.py)"
participant CM as "配置管理器(config/config_manager.py)"
participant VD as "违规检测器(core/violation_detector.py)"
participant VB as "视频缓冲与存储(core/video_buffer.py)"
FE->>API : "POST /api/monitor/start"
API->>CM : "检查配置是否存在并加载"
API->>ME : "创建监控引擎并启动线程"
ME->>ME : "initialize() 初始化各模块"
ME->>VD : "detect_violations() 违规判定"
VD->>VB : "save_violation_async() 异步保存视频"
API-->>FE : "{success,message}"
FE->>API : "GET /api/violations/list?limit=N"
API->>ME : "获取违规检测器"
ME->>VD : "get_violation_history(N)"
VD-->>API : "违规历史列表"
API-->>FE : "{violations}"
```

图表来源
- [web/app.py](file://web/app.py#L101-L179)
- [core/monitor_engine.py](file://core/monitor_engine.py#L128-L266)
- [core/violation_detector.py](file://core/violation_detector.py#L160-L191)
- [core/video_buffer.py](file://core/video_buffer.py#L161-L177)
- [config/config_manager.py](file://config/config_manager.py#L124-L170)

## 详细组件分析

### 初始化相关API
- /api/init/get_first_frame
  - 方法与路径：POST /api/init/get_first_frame
  - 请求参数：JSON
    - type：视频源类型，camera 或 file
    - path：视频源路径或 URL
  - 成功响应：{success:true, frame: "base64图像"}
  - 失败响应：{success:false, message:"错误信息"}
  - 状态码：200（成功），400（参数缺失），500（异常）
  - 错误处理：参数校验失败、视频源不可用、读取失败均返回错误消息
  - 与核心模块集成：调用初始化处理器从指定视频源读取首帧并返回 base64

- /api/init/save_config
  - 方法与路径：POST /api/init/save_config
  - 请求参数：JSON，包含 video_source、detection_area、doors、violation_video_path、model_path 等字段
  - 成功响应：{success:true, message:"配置保存成功"}
  - 失败响应：{success:false, message:"错误信息"}
  - 状态码：200（成功），500（异常）
  - 错误处理：构建系统配置对象、保存配置文件失败时返回错误消息
  - 与核心模块集成：通过初始化处理器保存配置至 config.json

章节来源
- [web/app.py](file://web/app.py#L63-L97)
- [web/init_handler.py](file://web/init_handler.py#L29-L139)

### 监控控制API
- /api/monitor/start
  - 方法与路径：POST /api/monitor/start
  - 请求参数：无
  - 成功响应：{success:true, message:"监控启动成功"}
  - 失败响应：{success:false, message:"错误信息"}
  - 状态码：200（成功），400（配置不存在或已在运行），500（异常）
  - 错误处理：若配置不存在或监控已在运行，返回相应错误；异常捕获并记录日志
  - 与核心模块集成：加载配置，创建监控引擎并在新线程中运行

- /api/monitor/stop
  - 方法与路径：POST /api/monitor/stop
  - 请求参数：无
  - 成功响应：{success:true, message:"监控停止成功"}
  - 失败响应：{success:false, message:"错误信息"}
  - 状态码：200（成功），400（未运行），500（异常）
  - 错误处理：若监控未运行，返回相应错误；异常捕获并记录日志
  - 与核心模块集成：调用监控引擎 stop() 停止运行

- /api/monitor/status
  - 方法与路径：GET /api/monitor/status
  - 请求参数：无
  - 成功响应：{is_running, frame_count, current_fps, buffer_status, violation_count}
  - 失败响应：{success:false, message:"错误信息"}
  - 状态码：200（成功），500（异常）
  - 错误处理：异常捕获并记录日志
  - 与核心模块集成：调用监控引擎 get_status() 返回运行状态与统计信息

章节来源
- [web/app.py](file://web/app.py#L101-L159)
- [core/monitor_engine.py](file://core/monitor_engine.py#L241-L266)

### 违规记录API
- /api/violations/list
  - 方法与路径：GET /api/violations/list
  - 查询参数：limit（默认100）
  - 成功响应：{violations:[{timestamp, door_id, violation_type, details:{...}, severity}, ...]}
  - 失败响应：{success:false, message:"错误信息"}
  - 状态码：200（成功），500（异常）
  - 错误处理：若监控引擎或违规检测器未就绪，返回空列表；异常捕获并记录日志
  - 与核心模块集成：调用违规检测器 get_violation_history(limit) 获取历史记录

- /api/violations/video/<filename>
  - 方法与路径：GET /api/violations/video/<filename>
  - 路径参数：filename（违规视频文件名）
  - 成功响应：文件下载（作为附件）
  - 失败响应：{success:false, message:"错误信息"}
  - 状态码：200（成功），404（文件不存在），500（异常）
  - 错误处理：配置未加载或文件不存在时返回错误；异常捕获并记录日志
  - 与核心模块集成：拼接存储路径并返回文件

章节来源
- [web/app.py](file://web/app.py#L164-L198)
- [core/violation_detector.py](file://core/violation_detector.py#L176-L191)
- [config/config_manager.py](file://config/config_manager.py#L149-L170)

### 配置管理API
- /api/config GET
  - 方法与路径：GET /api/config
  - 请求参数：无
  - 成功响应：{success:true, config: {...}}
  - 失败响应：{success:false, message:"配置文件不存在"}
  - 状态码：200（成功），404（配置不存在），500（异常）
  - 错误处理：配置不存在或加载失败时返回错误；异常捕获并记录日志
  - 与核心模块集成：通过配置管理器加载并返回模型字典

- /api/config PUT
  - 方法与路径：PUT /api/config
  - 请求参数：JSON（要更新的配置键值对）
  - 成功响应：{success:true, message:"配置更新成功"}
  - 失败响应：{success:false, message:"错误信息"}
  - 状态码：200（成功），500（异常）
  - 错误处理：更新失败时返回错误；异常捕获并记录日志
  - 与核心模块集成：通过配置管理器 update_config() 更新并持久化

章节来源
- [web/app.py](file://web/app.py#L202-L228)
- [config/config_manager.py](file://config/config_manager.py#L181-L195)

## 依赖关系分析
- web/app.py 依赖：
  - web/init_handler.py：初始化相关 API
  - core/monitor_engine.py：监控控制与状态查询
  - config/config_manager.py：配置加载、保存与更新
- core/monitor_engine.py 依赖：
  - config/config_manager.py：SystemConfig
  - core/violation_detector.py：违规检测
  - core/video_buffer.py：视频缓冲与异步保存
- web/templates/*.html：前端 JS 通过 fetch 调用上述 API

```mermaid
graph LR
APP["web/app.py"] --> INIT["web/init_handler.py"]
APP --> MON["core/monitor_engine.py"]
APP --> CFG["config/config_manager.py"]
MON --> VDET["core/violation_detector.py"]
MON --> BUF["core/video_buffer.py"]
T1["web/templates/monitor.html"] --> APP
T2["web/templates/violations.html"] --> APP
```

图表来源
- [web/app.py](file://web/app.py#L61-L228)
- [web/init_handler.py](file://web/init_handler.py#L1-L167)
- [core/monitor_engine.py](file://core/monitor_engine.py#L27-L266)
- [core/violation_detector.py](file://core/violation_detector.py#L1-L191)
- [core/video_buffer.py](file://core/video_buffer.py#L1-L200)
- [config/config_manager.py](file://config/config_manager.py#L100-L246)
- [web/templates/monitor.html](file://web/templates/monitor.html#L118-L236)
- [web/templates/violations.html](file://web/templates/violations.html#L57-L103)

## 性能考量
- 监控引擎帧率控制：通过目标检测帧率（detection_fps）限制处理频率，避免过载
- 视频缓冲：循环缓冲区限制帧数与内存占用，防止内存膨胀
- 异步保存：违规视频保存在独立线程中进行，避免阻塞主处理流程
- 并发与线程：监控在守护线程中运行，API 层使用 Flask 线程模式，需注意共享状态的并发安全

章节来源
- [core/monitor_engine.py](file://core/monitor_engine.py#L234-L240)
- [core/video_buffer.py](file://core/video_buffer.py#L161-L177)
- [config/config_manager.py](file://config/config_manager.py#L56-L81)

## 故障排查指南
- 启动监控失败
  - 检查配置文件是否存在且可加载
  - 确认监控未在运行中
  - 查看日志输出定位异常
- 停止监控失败
  - 确认监控确实在运行
  - 查看异常日志
- 获取监控状态失败
  - 确认监控引擎已创建
  - 查看异常日志
- 获取违规记录失败
  - 确认监控引擎与违规检测器已初始化
  - 检查 limit 参数是否合理
- 下载违规视频失败
  - 确认配置已加载
  - 检查文件是否存在
- 配置获取/更新失败
  - 检查配置文件格式与路径
  - 确认配置管理器未抛出异常

章节来源
- [web/app.py](file://web/app.py#L101-L198)
- [core/monitor_engine.py](file://core/monitor_engine.py#L128-L266)
- [config/config_manager.py](file://config/config_manager.py#L124-L195)

## 结论
本接口文档梳理了 screenFinal 项目 Web API 的完整能力边界，明确了初始化、监控控制、违规记录与配置管理四类接口的规范与实现要点。通过与监控引擎、配置管理器、违规检测器、视频缓冲模块的紧密耦合，实现了从配置到运行再到结果回传的闭环。建议在生产环境中关注并发安全、异常日志与资源限制，确保系统稳定运行。

## 附录

### API 使用示例（curl）
- 初始化相关
  - 获取首帧
    - curl -X POST http://localhost:8080/api/init/get_first_frame -H "Content-Type: application/json" -d '{"type":"camera","path":"rtsp://..."}'
  - 保存配置
    - curl -X POST http://localhost:8080/api/init/save_config -H "Content-Type: application/json" -d '{"video_source":{"type":"file","path":"/path/test.mp4"},"detection_area":{"x1":0,"y1":0,"x2":640,"y2":480},"doors":[{"door_id":"D01","door_name":"门1","door_area":{"x1":...},"warning_light_area":{"x1":...}}],"violation_video_path":"data/violations","model_path":"models/yolo_model.pt"}'

- 监控控制
  - 启动监控
    - curl -X POST http://localhost:8080/api/monitor/start
  - 停止监控
    - curl -X POST http://localhost:8080/api/monitor/stop
  - 获取状态
    - curl http://localhost:8080/api/monitor/status

- 违规记录
  - 获取违规列表
    - curl "http://localhost:8080/api/violations/list?limit=100"
  - 下载违规视频
    - curl -OJ http://localhost:8080/api/violations/video/violation_D01_multi_person_20250101_123456.mp4

- 配置管理
  - 获取配置
    - curl http://localhost:8080/api/config
  - 更新配置
    - curl -X PUT http://localhost:8080/api/config -H "Content-Type: application/json" -d '{"detection_fps":5}'

### API 使用示例（JavaScript fetch）
- 监控页（启动/停止/刷新状态）
  - 参考路径：web/templates/monitor.html
  - 启动监控：await fetch('/api/monitor/start', {method:'POST'})
  - 停止监控：await fetch('/api/monitor/stop', {method:'POST'})
  - 刷新状态：await fetch('/api/monitor/status')

- 违规页（加载违规列表）
  - 参考路径：web/templates/violations.html
  - 加载列表：await fetch('/api/violations/list?limit=100')

章节来源
- [web/templates/monitor.html](file://web/templates/monitor.html#L158-L236)
- [web/templates/violations.html](file://web/templates/violations.html#L57-L103)

### 线程安全与异常处理策略
- 线程安全
  - 监控在守护线程中运行，API 层通过全局变量持有监控引擎与线程对象
  - 视频缓冲使用锁保护，避免并发读写冲突
  - 建议在需要共享状态的场景引入更细粒度的锁或队列
- 异常处理
  - 所有 API 均使用 try-except 捕获异常并返回统一的错误响应
  - 日志记录错误堆栈，便于定位问题
  - 配置管理器在未加载配置时抛出运行时错误，API 层捕获并返回友好消息

章节来源
- [web/app.py](file://web/app.py#L63-L228)
- [core/video_buffer.py](file://core/video_buffer.py#L46-L88)