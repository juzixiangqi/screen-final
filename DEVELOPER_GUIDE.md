# YOLO安防违规监控平台 - 开发者指南

本文档详细介绍项目各个文件的作用和核心方法，帮助开发人员快速理解项目架构。

---

## 目录结构概览

```
screenFinal/
├── config/                 # 配置管理模块
│   ├── __init__.py
│   └── config_manager.py   # 配置管理器
├── core/                   # 核心处理模块
│   ├── __init__.py
│   ├── detector.py         # YOLO检测器
│   ├── monitor_engine.py   # 监控引擎（主控制器）
│   ├── tracker.py          # 对象跟踪器
│   ├── video_buffer.py     # 视频缓冲与存储
│   ├── video_input.py      # 视频输入层
│   ├── violation_detector.py       # 违规检测器
│   └── video_analysis_service.py   # AI二次分析服务
├── rules/                  # 违规规则模块
│   ├── __init__.py
│   ├── base_rule.py        # 规则基类
│   ├── multi_person_rule.py    # 多人通行规则
│   ├── person_in_area_rule.py  # 区域有人规则
│   ├── squat_rule.py           # 违规动作规则
│   └── warning_light_rule.py   # 警示灯规则
├── utils/                  # 工具模块
│   └── video_analyzer.py   # AI视频分析脚本
├── web/                    # Web界面模块
│   ├── static/             # 静态资源
│   ├── templates/          # HTML模板
│   ├── __init__.py
│   ├── app.py              # Flask后端API
│   └── init_handler.py     # 初始化处理器
├── config.json             # 系统配置文件
└── main.py                 # 程序入口
```

---

## 一、配置管理模块 (config/)

### config_manager.py

**作用**：管理系统的持久化配置，包括配置文件的加载、保存和验证。

#### 数据类

| 类名 | 作用 |
|------|------|
| `DetectionArea` | 检测区域坐标配置 (x1, y1, x2, y2) |
| `DoorConfig` | 门区域配置，包含门ID、门区域、警示灯区域 |
| `VideoSourceConfig` | 视频源配置，包含类型(camera/file)和路径 |
| `ViolationRuleConfig` | 违规规则配置，包含规则名称、启用状态、参数 |
| `SystemConfig` | 系统完整配置，整合所有配置项 |

#### ConfigManager 类

| 方法 | 作用 |
|------|------|
| `config_exists()` | 检查配置文件是否存在 |
| `load_config()` | 加载配置文件，返回 SystemConfig 对象 |
| `save_config(config)` | 保存配置到文件 |
| `get_config()` | 获取当前已加载的配置 |
| `update_config(updates)` | 更新部分配置参数 |
| `validate_config()` | 验证配置有效性，返回错误列表 |

---

## 二、核心处理模块 (core/)

### 2.1 video_input.py - 视频输入层

**作用**：统一处理多种视频源（摄像头流、本地文件），提供标准化的视频帧读取接口。

#### 类结构

```
VideoSource (基类)
├── CameraSource  - 网络摄像头/RTSP流
└── FileSource    - 本地视频文件

VideoInput - 视频输入管理器（对外接口）
```

#### VideoInput 类（主要使用）

| 方法 | 作用 |
|------|------|
| `__init__(source_type, source_path)` | 初始化，source_type为'camera'或'file' |
| `start()` | 启动视频输入，返回是否成功 |
| `read()` | 读取一帧，返回 (成功标志, 帧数据, 时间戳) |
| `stop()` | 停止视频输入，释放资源 |
| `get_fps()` | 获取视频帧率 |
| `get_resolution()` | 获取视频分辨率 (宽, 高) |
| `get_first_frame()` | 获取第一帧（用于初始化标注） |

#### FileSource 特性
- 按原始帧率控制播放速度
- 支持 `seek(frame_number)` 跳转到指定帧

#### CameraSource 特性
- 支持自动重连（可配置重试次数和间隔）

---

### 2.2 detector.py - YOLO检测层

**作用**：加载YOLO模型并进行目标检测。

#### DetectionResult 数据类

| 属性 | 类型 | 说明 |
|------|------|------|
| `class_id` | int | 类别ID |
| `class_name` | str | 类别名称 (person/door_open/warning_light/squat) |
| `bbox` | tuple | 边界框 (x1, y1, x2, y2) |
| `confidence` | float | 置信度 |
| `frame_timestamp` | float | 帧时间戳 |
| `track_id` | int | 跟踪ID（由跟踪器分配） |

#### YOLODetector 类

| 方法 | 作用 |
|------|------|
| `__init__(model_path, confidence_threshold, device, imgsz)` | 初始化检测器 |
| `load_model()` | 加载YOLO模型 |
| `detect(frame, detection_area, timestamp)` | 对帧进行检测，返回检测结果列表 |
| `filter_by_class(detections, class_name)` | 按类别过滤检测结果 |
| `filter_by_area(detections, area)` | 按区域过滤检测结果 |

#### 类别映射 (CLASS_NAMES)

| class_id | class_name | 说明 |
|----------|------------|------|
| 0 | person | 人员 |
| 1 | door_open | 门（开启状态） |
| 2 | warning_light | 警示灯（开启状态） |
| 3 | squat | 违规动作（深蹲） |
| 4 | door_out | 门出口标识（逆向闯入检测） |

---

### 2.3 tracker.py - 对象跟踪层

**作用**：使用DeepSORT跟踪人员轨迹并判断移动方向。

#### TrackedObject 类

| 属性/方法 | 说明 |
|-----------|------|
| `track_id` | 跟踪ID |
| `class_name` | 类别名称 |
| `bbox` | 当前边界框 |
| `trajectory` | 轨迹点列表（最近30个位置） |
| `direction` | 移动方向 ('in' 或 'out') |
| `update(bbox)` | 更新位置 |
| `get_center()` | 获取中心点坐标 |

#### DoorTracker 类

| 方法 | 作用 |
|------|------|
| `update_tracking(tracked_objects)` | 更新门区域的跟踪状态 |
| `get_passing_count()` | 获取正在通过门的人数 |
| `_is_in_door_area(obj)` | 判断对象是否在门区域内 |
| `_determine_direction(obj)` | 判断对象移动方向 |

#### ObjectTracker 类（主要使用）

| 方法 | 作用 |
|------|------|
| `__init__(max_age, min_hits)` | 初始化跟踪器 |
| `add_door_tracker(door_id, door_area)` | 添加门跟踪器 |
| `update(detections, frame)` | 更新跟踪，返回跟踪对象列表 |
| `get_door_tracker(door_id)` | 获取指定门的跟踪器 |

---

### 2.4 violation_detector.py - 违规判定层

**作用**：整合检测和跟踪结果，执行违规规则判定。

#### ViolationDetector 类

| 方法 | 作用 |
|------|------|
| `__init__(config)` | 初始化，从配置加载规则 |
| `_init_rules()` | 根据配置初始化违规规则 |
| `add_rule(rule)` | 动态添加规则 |
| `detect_violations(door_id, detections, door_tracker, door_area, warning_light_area)` | 检测门相关违规 |
| `detect_violations_global(detections)` | 全局违规检测（不依赖门配置） |
| `_check_door_open(detections, door_area)` | 检查门是否开启 |
| `_check_warning_light(detections, warning_light_area)` | 检查警示灯是否开启 |
| `get_violation_history(limit)` | 获取违规历史记录 |

#### 检查上下文 (context)

```python
context = {
    'door_id': str,           # 门编号
    'door_is_open': bool,     # 门是否开启
    'warning_light_detected': bool,  # 警示灯是否检测到
    'passing_count': int,     # 通过人数
    'entering_count': int,    # 进入人数
    'leaving_count': int,     # 离开人数
    'detections': list,       # 检测结果列表
    'door_area': tuple        # 门区域坐标
}
```

---

### 2.5 video_buffer.py - 视频缓冲与存储层

**作用**：维护循环缓冲区并保存违规视频。

#### VideoBuffer 类

| 方法 | 作用 |
|------|------|
| `add_frame(frame, timestamp)` | 添加帧到缓冲区 |
| `get_buffer_frames()` | 获取所有缓冲帧 |
| `get_frames_around_timestamp(target, pre, post)` | 获取指定时间戳周围的帧 |
| `clear()` | 清空缓冲区 |
| `get_buffer_size()` | 获取缓冲区大小 (帧数, MB) |

#### VideoSaver 类

| 方法 | 作用 |
|------|------|
| `save_violation_video(frames, door_id, violation_type, fps)` | 同步保存违规视频 |
| `save_violation_video_async(...)` | 异步保存违规视频 |
| `_submit_for_analysis(video_path, violation_type)` | 提交到AI分析队列 |

#### BufferManager 类（主要使用）

| 方法 | 作用 |
|------|------|
| `add_frame(frame, timestamp)` | 添加帧 |
| `save_violation(door_id, violation_type)` | 保存整个缓冲区 |
| `save_violation_async(...)` | 异步保存 |
| `save_violation_with_timestamp(...)` | 按时间范围保存 |
| `get_buffer_status()` | 获取缓冲区状态 |

---

### 2.6 monitor_engine.py - 监控引擎

**作用**：整合所有模块的主流程控制器。

#### MonitorEngine 类

| 方法 | 作用 |
|------|------|
| `__init__(config_manager)` | 初始化监控引擎 |
| `initialize()` | 初始化所有模块 |
| `run()` | 运行监控（主循环） |
| `stop()` | 停止监控 |
| `get_status()` | 获取运行状态 |
| `get_current_frame()` | 获取当前帧（用于Web流） |

#### 初始化流程
```
1. 初始化视频输入 (VideoInput)
2. 初始化YOLO检测器 (YOLODetector)
3. 初始化对象跟踪器 (ObjectTracker)
4. 初始化违规检测器 (ViolationDetector)
5. 初始化缓冲管理器 (BufferManager)
6. 初始化违规录制管理器 (ViolationRecordingManager)
```

#### 主循环流程
```
1. 读取视频帧
2. YOLO检测
3. 对象跟踪
4. 违规判定
5. 处理违规事件（保存视频）
6. 帧标注（绘制检测框）
7. 更新当前帧（用于Web流）
```

---

### 2.7 video_analysis_service.py - AI二次分析服务

**作用**：对违规视频进行AI二次分析，区分真实违规和误报。

#### VideoAnalysisService 类

| 方法 | 作用 |
|------|------|
| `__init__(violations_dir, confirmed_dir, false_positive_dir, num_frames)` | 初始化服务 |
| `start()` | 启动后台分析线程 |
| `stop()` | 停止服务 |
| `submit_video(video_path, violation_type)` | 提交视频到分析队列 |
| `_worker_loop()` | 后台工作线程主循环 |
| `_analyze_video(video_path)` | 调用AI分析视频 |
| `_move_to_confirmed(video_path, result)` | 移动到确认违规目录 |
| `_move_to_false_positive(video_path, result)` | 移动到误报目录 |
| `analyze_existing_videos()` | 分析已存在的视频 |
| `get_stats()` | 获取分析统计 |

#### 便捷函数

```python
get_analysis_service()  # 获取全局分析服务实例
submit_video_for_analysis(video_path, violation_type)  # 提交视频分析
```

---

## 三、违规规则模块 (rules/)

### 3.1 base_rule.py - 规则基类

#### ViolationEvent 数据类

| 属性 | 说明 |
|------|------|
| `violation_id` | 违规事件唯一ID |
| `door_id` | 门编号 |
| `violation_type` | 违规类型 |
| `timestamp` | 发生时间 |
| `details` | 详细信息字典 |
| `severity` | 严重程度 (warning/serious/critical) |
| `video_path` | 违规视频路径 |
| `event_timestamp` | 事件发生的视频时间戳 |

#### BaseViolationRule 抽象类

| 方法 | 说明 |
|------|------|
| `get_rule_description()` | 【抽象】获取规则描述 |
| `check_violation(context)` | 【抽象】检查是否违规 |
| `is_enabled()` | 判断规则是否启用 |
| `set_enabled(enabled)` | 设置启用状态 |
| `update_parameters(parameters)` | 更新规则参数 |
| `create_violation_event(...)` | 创建违规事件对象 |

---

### 3.2 具体规则实现

#### multi_person_rule.py - 多人通行规则

**触发条件**：门开启时检测到多人同时通过

**参数**：
- `threshold`: 人数阈值（默认1，即>1人触发）

---

#### warning_light_rule.py - 警示灯规则

**触发条件**：检测到警示灯开启状态持续一定时间

**参数**：
- `duration_seconds`: 状态持续时间（秒）

---

#### squat_rule.py - 违规动作规则

**触发条件**：检测到squat类别持续一定时间

**参数**：
- `duration_seconds`: 状态持续时间（秒）

---

#### person_in_area_rule.py - 区域有人规则

**触发条件**：检测区域内有人员存在

**参数**：
- `duration_seconds`: 状态持续时间（秒）

**特性**：采用持续时间延长机制，避免重复触发

---

## 四、Web界面模块 (web/)

### 4.1 app.py - Flask后端API

#### 路由概览

| 路由 | 方法 | 作用 |
|------|------|------|
| `/` | GET | 主页（根据配置跳转） |
| `/init` | GET | 初始化页面 |
| `/monitor` | GET | 监控页面 |
| `/violations` | GET | 违规记录页面 |

#### API接口

| API路径 | 方法 | 作用 |
|---------|------|------|
| `/api/system/gpu_status` | GET | 获取GPU状态 |
| `/api/init/get_first_frame` | POST | 获取视频第一帧 |
| `/api/init/save_config` | POST | 保存初始化配置 |
| `/api/monitor/start` | POST | 启动监控 |
| `/api/monitor/stop` | POST | 停止监控 |
| `/api/monitor/status` | GET | 获取监控状态 |
| `/api/monitor/video_feed` | GET | MJPEG视频流 |
| `/api/violations/list` | GET | 获取违规记录 |
| `/api/violations/video/<filename>` | GET | 获取违规视频（支持Range请求） |
| `/api/config` | GET/PUT | 获取/更新配置 |

---

### 4.2 init_handler.py - 初始化处理器

#### InitHandler 类

| 方法 | 作用 |
|------|------|
| `get_first_frame_from_source(type, path)` | 从视频源获取第一帧 |
| `save_initialization_config(config_data)` | 保存初始化配置 |
| `validate_area(area, frame_size)` | 验证区域坐标有效性 |

---

## 五、工具模块 (utils/)

### video_analyzer.py - AI视频分析脚本

**作用**：从视频提取关键帧，调用Qwen-VL视觉模型进行分析。

#### 主要函数

| 函数 | 作用 |
|------|------|
| `extract_frames(video_path, num_frames)` | 从视频提取关键帧 |
| `frames_to_base64(frames)` | 将帧转换为Base64编码 |
| `analyze_with_ai(images_base64, prompt)` | 调用AI模型分析图像 |
| `analyze_video(video_path, num_frames, custom_prompt)` | 异步分析视频 |
| `analyze_video_sync(...)` | 同步分析视频 |

---

## 六、配置文件 (config.json)

```json
{
  "detection_area": { "x1": 0, "y1": 0, "x2": 0, "y2": 0 },
  "doors": [],
  "video_source": { "type": "file", "path": "..." },
  "violation_video_path": "data/violations",
  "model_path": "models/yolov8s.pt",
  
  "force_cpu": false,              // 强制使用CPU
  "yolo_imgsz": 640,               // YOLO输入图像尺寸
  "detection_confidence": 0.5,     // 检测置信度
  
  "tracking_max_age": 30,          // 跟踪最大丢失帧数
  "tracking_min_hits": 3,          // 最小连续检测次数
  
  "buffer_duration": 10,           // 缓冲时长（秒）
  "max_buffer_size_mb": 500,       // 最大缓冲内存
  "video_codec": "H264",           // 视频编码
  "video_quality": 23,             // 视频质量CRF
  
  "enable_ai_analysis": true,      // 启用AI分析
  "ai_analysis_frames": 5,         // AI分析帧数
  
  "violation_rules": [             // 违规规则配置
    { "rule_name": "person_in_area", "enabled": true, "parameters": {} }
  ]
}
```

---

## 七、数据流程图

```
┌─────────────────────────────────────────────────────────────────────┐
│                           主流程                                      │
├─────────────────────────────────────────────────────────────────────┤
│                                                                       │
│   ┌──────────┐     ┌──────────┐     ┌──────────┐     ┌──────────┐   │
│   │ VideoInput│ ──> │YOLODetector│ ──> │ObjectTracker│ ──> │ViolationDetector│
│   └──────────┘     └──────────┘     └──────────┘     └──────────┘   │
│        │                                                      │       │
│        │                                                      ▼       │
│        │                                              ┌──────────┐   │
│        └────────────────────────────────────────────> │BufferManager│  │
│                                                       └──────────┘   │
│                                                              │       │
│                                                              ▼       │
│                                                     ┌──────────────┐ │
│                                                     │VideoAnalysis │ │
│                                                     │   Service    │ │
│                                                     └──────────────┘ │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 八、扩展开发指南

### 添加新的违规规则

1. 在 `rules/` 目录创建新规则文件
2. 继承 `BaseViolationRule` 类
3. 实现 `get_rule_description()` 和 `check_violation()` 方法
4. 在 `violation_detector.py` 的 `_init_rules()` 中添加规则加载逻辑
5. 在 `init.js` 的 `availableRules` 中添加规则配置

### 示例：创建新规则

```python
# rules/my_new_rule.py
from .base_rule import BaseViolationRule, ViolationEvent

class MyNewRule(BaseViolationRule):
    def __init__(self, enabled=True, parameters=None):
        super().__init__("my_new_rule", enabled, parameters)
    
    def get_rule_description(self) -> str:
        return "我的新规则描述"
    
    def check_violation(self, context):
        # 实现违规检测逻辑
        detections = context.get('detections', [])
        door_id = context.get('door_id')
        
        # 检测逻辑...
        if violation_detected:
            return self.create_violation_event(
                door_id=door_id,
                violation_type=self.rule_name,
                details={'description': '违规详情'},
                severity="warning"
            )
        return None
```

---

## 九、常见问题

### Q: 如何修改AI分析的提示词？
A: 修改 `core/video_analysis_service.py` 中的 `_get_analysis_prompt()` 方法。

### Q: 如何添加新的YOLO检测类别？
A: 修改 `core/detector.py` 中的 `CLASS_NAMES` 字典。

### Q: 如何调整视频缓冲区大小？
A: 在初始化页面的高级配置中调整"视频缓冲时长"和"最大缓冲区内存"。

### Q: 如何关闭AI二次分析？
A: 在初始化页面取消勾选"启用AI违规视频二次分析"。

---

## 十、版本信息

- Python: 3.10+
- 主要依赖: Flask, OpenCV, Ultralytics, DeepSORT, PyTorch
