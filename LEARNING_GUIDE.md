# YOLO安防违规监控平台 - 学习指南

> 本文档专为新人学习设计，通过通俗易懂的方式介绍项目架构、代码逻辑和关键实现，帮助快速理解并上手开发。

---

## 目录

1. [项目概述](#一项目概述)
2. [快速入门](#二快速入门)
3. [系统架构详解](#三系统架构详解)
4. [核心模块深入解析](#四核心模块深入解析)
5. [数据流程图解](#五数据流程图解)
6. [配置系统详解](#六配置系统详解)
7. [Web界面与API](#七web界面与api)
8. [扩展开发指南](#八扩展开发指南)
9. [常见问题FAQ](#九常见问题faq)
10. [学习路径建议](#十学习路径建议)

---

## 一、项目概述

### 1.1 项目是做什么的？

这是一个**基于YOLO的智能安防监控系统**，简单来说：

```
摄像头/视频 → YOLO检测人员和物体 → 判断是否违规 → 录制违规视频 → AI二次分析 → Web展示
```

### 1.2 核心功能

| 功能 | 说明 |
|------|------|
| 🎥 视频输入 | 支持摄像头、RTSP流、本地视频文件 |
| 🔍 YOLO检测 | 检测人员、门、警示灯、违规动作等 |
| 🚶 对象跟踪 | 使用DeepSORT跟踪人员移动轨迹 |
| ⚠️ 违规判定 | 4种内置违规规则，支持扩展 |
| 📹 视频录制 | 自动录制违规前后的视频片段 |
| 🤖 AI分析 | 调用视觉大模型进行二次确认 |
| 🌐 Web界面 | 可视化配置、实时监控、历史回放 |

### 1.3 技术栈

```
Python 3.12+
├── 深度学习
│   ├── ultralytics (YOLOv8)
│   ├── pytorch (GPU加速)
│   └── deep-sort-realtime (对象跟踪)
├── Web框架
│   ├── FastAPI (后端API)
│   ├── uvicorn (ASGI服务器)
│   └── Jinja2 (模板引擎)
├── 视频处理
│   ├── opencv-python
│   └── imageio[pyav] (H.264编码)
└── 数据验证
    └── pydantic (配置管理)
```

---

## 二、快速入门

### 2.1 环境准备

```bash
# 1. 克隆项目
git clone <repository_url>
cd screenFinal

# 2. 安装 uv 包管理器（推荐）
pip install uv

# 3. 安装依赖
uv sync

# 4. 准备YOLO模型
# 将 yolov8s.pt 放到 models/ 目录
```

### 2.2 启动系统

```bash
# 启动Web界面（推荐）
uv run python main.py run --web


```

### 2.3 使用流程

```
1. 首次访问 → 进入初始化页面 (/init)
   ↓
2. 选择视频源 → 获取第一帧
   ↓
3. 绘制检测区域 → 配置违规规则
   ↓
4. 保存配置 → 跳转监控页面 (/monitor)
   ↓
5. 点击"开始监控" → 系统开始工作
   ↓
6. 检测到违规 → 自动录制视频 → AI分析
   ↓
7. 查看违规记录 (/violations)
```

---

## 三、系统架构详解

### 3.1 目录结构

```
screenFinal/
├── config/                 # 📁 配置管理模块
│   └── config_manager.py   #    配置加载、保存、验证
│
├── core/                   # 📁 核心处理模块（最重要！）
│   ├── video_input.py      #    视频输入层
│   ├── detector.py         #    YOLO检测层
│   ├── tracker.py          #    对象跟踪层
│   ├── violation_detector.py    #    违规判定层
│   ├── video_buffer.py     #    视频缓冲与存储
│   ├── monitor_engine.py   #    监控引擎（核心控制器）
│   ├── video_analysis_service.py  #  AI二次分析服务
│   └── violation_recording_manager.py  # 违规录制管理
│
├── rules/                  # 📁 违规规则模块
│   ├── base_rule.py        #    规则基类（抽象类）
│   ├── multi_person_rule.py     #    多人通行规则
│   ├── person_in_area_rule.py   #    区域有人规则
│   ├── squat_rule.py            #    违规动作规则
│   └── warning_light_rule.py    #    警示灯规则
│
├── utils/                  # 📁 工具模块
│   └── video_analyzer.py   #    AI视频分析脚本
│
├── web/                    # 📁 Web界面模块
│   ├── app.py              #    FastAPI后端
│   ├── init_handler.py     #    初始化处理器
│   ├── static/             #    静态资源 (CSS/JS)
│   └── templates/          #    HTML模板
│
├── data/                   # 📁 数据目录
│   ├── violations/         #    违规视频存储
│   ├── violations_confirmed/    #    AI确认的违规
│   └── violations_false_positive/   #  AI判定的误报
│
├── models/                 # 📁 模型文件目录
│   └── yolov8s.pt          #    YOLO模型文件
│
├── config.json             # ⚙️ 系统配置文件
├── main.py                 # 🚀 程序入口
└── pyproject.toml          # 📦 项目依赖配置
```

### 3.2 模块关系图

```
                    ┌─────────────┐
                    │   main.py   │  程序入口
                    └──────┬──────┘
                           │
            ┌──────────────┴──────────────┐
            │                              │
    ┌───────┴───────┐              ┌───────┴───────┐
    │ ConfigManager │              │  Web Server   │
    │  (配置管理)    │              │  (FastAPI)    │
    └───────┬───────┘              └───────┬───────┘
            │                              │
            └──────────────┬───────────────┘
                           │
                    ┌──────┴──────┐
                    │MonitorEngine│  监控引擎（核心）
                    └──────┬──────┘
                           │
    ┌──────────────────────┼──────────────────────┐
    │          │           │           │          │
┌───┴───┐ ┌───┴───┐ ┌─────┴─────┐ ┌───┴───┐ ┌────┴────┐
│Video  │ │ YOLO  │ │ Object    │ │Buffer │ │Violation│
│Input  │ │Detect │ │ Tracker   │ │Manager│ │Detector │
└───────┘ └───────┘ └───────────┘ └───────┘ └────┬────┘
                                                  │
                                           ┌──────┴──────┐
                                           │   Rules     │
                                           │ (违规规则)   │
                                           └─────────────┘
```

### 3.3 核心处理流程

```
┌─────────────────────────────────────────────────────────────────┐
│                      MonitorEngine 主循环                        │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│   1. 读取视频帧                                                  │
│      │                                                           │
│      ▼                                                           │
│   2. YOLO检测 (检测人员、门、警示灯等)                            │
│      │                                                           │
│      ▼                                                           │
│   3. 对象跟踪 (跟踪人员移动轨迹)                                  │
│      │                                                           │
│      ▼                                                           │
│   4. 违规判定 (执行所有启用的规则)                                │
│      │                                                           │
│      ├─── 无违规 ──────────────────────────────────┐            │
│      │                                              │            │
│      ▼                                              │            │
│   5. 有违规 → 保存违规视频（异步）                   │            │
│      │                                              │            │
│      ▼                                              │            │
│   6. 提交AI二次分析（异步）                          │            │
│      │                                              │            │
│      ▼                                              ▼            │
│   7. 帧标注 (绘制检测框、区域等)  ←──────────────────┘            │
│      │                                                           │
│      ▼                                                           │
│   8. 更新当前帧 → Web视频流输出                                  │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

---

## 四、核心模块深入解析

### 4.1 视频输入层 (video_input.py)

**作用**：统一处理不同类型的视频源，提供标准化的帧读取接口。

```python
# 类继承结构
VideoSource (基类)
├── CameraSource  # 网络摄像头/RTSP流
└── FileSource    # 本地视频文件

VideoInput  # 对外统一接口
```

**使用示例**：
```python
# 创建视频输入
video_input = VideoInput(source_type='file', source_path='video.mp4')

# 启动
video_input.start()

# 读取帧
success, frame, timestamp = video_input.read()

# 停止
video_input.stop()
```

**关键方法**：

| 方法 | 作用 |
|------|------|
| `start()` | 启动视频输入 |
| `read()` | 读取一帧，返回 (成功标志, 帧数据, 时间戳) |
| `stop()` | 停止并释放资源 |
| `get_fps()` | 获取帧率 |
| `get_resolution()` | 获取分辨率 |

---

### 4.2 YOLO检测层 (detector.py)

**作用**：加载YOLO模型，对视频帧进行目标检测。

**类别映射**：
```python
CLASS_NAMES = {
    0: 'person',         # 人员
    1: 'door_open',      # 门（开启状态）
    2: 'warning_light',  # 警示灯
    3: 'squat'           # 违规动作
}
```

**检测结果数据类**：
```python
@dataclass
class DetectionResult:
    class_id: int          # 类别ID
    class_name: str        # 类别名称
    bbox: tuple            # 边界框 (x1, y1, x2, y2)
    confidence: float      # 置信度
    frame_timestamp: float # 时间戳
    track_id: int = -1     # 跟踪ID（由跟踪器分配）
```

**使用示例**：
```python
# 创建检测器
detector = YOLODetector(
    model_path='models/yolov8s.pt',
    confidence_threshold=0.5,
    device='cuda',  # 或 'cpu'
    imgsz=640
)

# 加载模型
detector.load_model()

# 检测
detections = detector.detect(frame, detection_area, timestamp)

# 按类别过滤
persons = detector.filter_by_class(detections, 'person')
```

---

### 4.3 对象跟踪层 (tracker.py)

**作用**：使用DeepSORT算法跟踪检测到的对象，维护对象ID的连续性。

**为什么需要跟踪？**
- YOLO只能检测，无法判断"这一帧的人"和"上一帧的人"是否是同一个
- 跟踪器解决了这个问题，为每个对象分配唯一ID
- 还能判断人员的移动方向（进入/离开）

**核心类**：

```python
class TrackedObject:
    """被跟踪的对象"""
    track_id: int           # 唯一跟踪ID
    class_name: str         # 类别
    bbox: tuple             # 当前位置
    trajectory: list        # 轨迹点列表
    direction: str          # 移动方向 ('in'/'out')

class DoorTracker:
    """门区域跟踪器，统计通过人数"""
    def get_passing_count() -> int  # 获取正在通过的人数

class ObjectTracker:
    """主跟踪器，整合所有功能"""
    def update(detections, frame) -> List[TrackedObject]
```

---

### 4.4 违规判定层 (violation_detector.py)

**作用**：整合检测和跟踪结果，执行配置的违规规则。

**检查上下文 (context)**：
```python
context = {
    'door_id': str,               # 门编号
    'door_is_open': bool,         # 门是否开启
    'warning_light_detected': bool,  # 警示灯是否亮
    'passing_count': int,         # 通过人数
    'entering_count': int,        # 进入人数
    'leaving_count': int,         # 离开人数
    'detections': List,           # 检测结果
    'door_area': tuple            # 门区域坐标
}
```

**使用示例**：
```python
# 创建违规检测器
violation_detector = ViolationDetector(config)

# 检测违规（门相关）
violations = violation_detector.detect_violations(
    door_id='door_1',
    detections=detections,
    door_tracker=tracker,
    door_area=(100, 100, 400, 400),
    warning_light_area=(50, 50, 100, 100)
)

# 检测违规（全局，不依赖门配置）
global_violations = violation_detector.detect_violations_global(detections)
```

---

### 4.5 视频缓冲层 (video_buffer.py)

**作用**：维护一个循环缓冲区，保存最近N秒的视频帧，用于违规录制。

**为什么需要缓冲？**
- 违规发生时，我们需要保存违规发生**前几秒**的画面
- 缓冲区让我们可以"回到过去"获取这些帧

**核心类**：

```python
class VideoBuffer:
    """循环缓冲区"""
    def add_frame(frame, timestamp)  # 添加帧
    def get_frames_around_timestamp(target, pre, post)  # 获取某时刻前后的帧

class VideoSaver:
    """视频保存器"""
    def save_violation_video(frames, door_id, violation_type)  # 同步保存
    def save_violation_video_async(...)  # 异步保存（不阻塞主循环）

class BufferManager:
    """缓冲管理器（对外接口）"""
    def save_violation(door_id, violation_type)  # 保存整个缓冲区
    def save_violation_with_timestamp(...)  # 按时间范围保存
```

**视频编码**：
- 使用 H.264 编码（`libx264`），确保浏览器兼容
- 通过 `imageio[pyav]` 库实现

---

### 4.6 监控引擎 (monitor_engine.py)

**作用**：整合所有模块的核心控制器，是整个系统的"大脑"。

**初始化流程**：
```python
def initialize(self):
    # 1. 初始化视频输入
    self.video_input = VideoInput(...)
    
    # 2. 初始化YOLO检测器
    self.detector = YOLODetector(...)
    
    # 3. 初始化对象跟踪器
    self.tracker = ObjectTracker(...)
    
    # 4. 初始化违规检测器
    self.violation_detector = ViolationDetector(...)
    
    # 5. 初始化缓冲管理器
    self.buffer_manager = BufferManager(...)
    
    # 6. 初始化违规录制管理器
    self.recording_manager = ViolationRecordingManager(...)
```

**主循环**：
```python
def run(self):
    self.initialize()
    
    while self.is_running:
        # 1. 读取帧
        success, frame, timestamp = self.video_input.read()
        
        # 2. YOLO检测
        detections = self.detector.detect(frame, detection_area, timestamp)
        
        # 3. 对象跟踪
        tracked_objects = self.tracker.update(detections, frame)
        
        # 4. 违规判定
        violations = self.violation_detector.detect_violations(...)
        
        # 5. 处理违规（保存视频，异步）
        for violation in violations:
            self._save_violation_video(violation)
        
        # 6. 帧标注
        annotated_frame = self._annotate_frame(frame, detections, ...)
        
        # 7. 更新当前帧（供Web流使用）
        self._current_frame = annotated_frame
```

---

### 4.7 AI分析服务 (video_analysis_service.py)

**作用**：对违规视频进行AI二次分析，区分真实违规和误报。

**工作流程**：
```
1. 违规视频保存到 violations/ 目录
           ↓
2. 提交到分析队列
           ↓
3. 后台线程提取关键帧
           ↓
4. 调用视觉大模型分析
           ↓
5. 根据结果移动视频：
   - 真实违规 → violations_confirmed/
   - 误报     → violations_false_positive/
```

**使用示例**：
```python
from core.video_analysis_service import submit_video_for_analysis

# 提交视频进行分析
submit_video_for_analysis('path/to/video.mp4', 'person_in_area')
```

---

## 五、数据流程图解

### 5.1 完整数据流

```
┌─────────────┐
│ 视频源       │  摄像头 / RTSP / 本地文件
└──────┬──────┘
       │ 视频帧
       ▼
┌──────────────┐
│ VideoInput   │  读取、预处理
└──────┬───────┘
       │ (frame, timestamp)
       ▼
┌──────────────┐
│ YOLODetector │  目标检测
└──────┬───────┘
       │ List[DetectionResult]
       ▼
┌──────────────┐
│ ObjectTracker│  对象跟踪、轨迹分析
└──────┬───────┘
       │ List[TrackedObject]
       ▼
┌──────────────────┐
│ ViolationDetector│  违规判定
└──────┬───────────┘
       │ List[ViolationEvent]
       │
       ├─────────────────────┐
       │                     │
       ▼                     ▼
┌──────────────┐      ┌──────────────┐
│ BufferManager│      │ 帧标注       │
│ (保存视频)    │      │ (绘制检测框)  │
└──────┬───────┘      └──────┬───────┘
       │                     │
       ▼                     ▼
┌──────────────┐      ┌──────────────┐
│ AI分析服务    │      │ Web视频流    │
│ (二次确认)    │      │ (MJPEG)      │
└──────────────┘      └──────────────┘
```

### 5.2 违规处理时序

```
时间 ─────────────────────────────────────────────────────────────►

主线程(MonitorEngine):
  │
  ├─ 检测到违规
  │      │
  │      ├─ 创建ViolationEvent
  │      │
  │      ├─ 调用 save_violation_video_async()
  │      │         │
  │      │         └─ 预生成文件名 → 返回filename
  │      │
  │      ├─ 设置 violation.video_path = filename
  │      │
  │      └─ 继续处理下一帧 (不阻塞!)
  │
  ▼

保存线程:
  │
  ├─ 获取缓冲区帧
  │
  ├─ H.264编码
  │
  ├─ 保存到 violations/
  │
  └─ 提交到AI分析队列

AI分析线程:
  │
  ├─ 从队列获取视频
  │
  ├─ 提取关键帧
  │
  ├─ 调用视觉大模型
  │
  └─ 移动到对应目录
```

---

## 六、配置系统详解

### 6.1 配置文件结构 (config.json)

```json
{
  // ===== 区域配置 =====
  "detection_area": {
    "x1": 0, "y1": 0,
    "x2": 1920, "y2": 1080
  },
  
  // ===== 门区域配置（可多个）=====
  "doors": [
    {
      "door_id": "door_1",
      "door_name": "大门",
      "door_area": {"x1": 100, "y1": 200, "x2": 400, "y2": 600},
      "warning_light_area": {"x1": 50, "y1": 100, "x2": 100, "y2": 150}
    }
  ],
  
  // ===== 视频源配置 =====
  "video_source": {
    "type": "file",           // "file" 或 "camera"
    "path": "data/video/test.mp4"
  },
  
  // ===== 存储配置 =====
  "violation_video_path": "data/violations",
  "model_path": "models/yolov8s.pt",
  
  // ===== 设备配置 =====
  "force_cpu": false,         // true: 强制使用CPU
  "yolo_imgsz": 640,          // YOLO输入尺寸 (320/480/640)
  
  // ===== 检测参数 =====
  "detection_confidence": 0.5,
  "detection_fps": -1,        // -1: 不限制
  
  // ===== 跟踪参数 =====
  "tracking_max_age": 30,     // 最大丢失帧数
  "tracking_min_hits": 3,     // 最小连续检测次数
  
  // ===== 缓冲参数 =====
  "buffer_duration": 10,      // 缓冲时长（秒）
  "max_buffer_size_mb": 500,
  
  // ===== AI分析 =====
  "enable_ai_analysis": true,
  "ai_analysis_frames": 5,
  
  // ===== Web服务 =====
  "web_host": "127.0.0.1",
  "web_port": 8080,
  
  // ===== 违规规则 =====
  "violation_rules": [
    {
      "rule_name": "person_in_area",
      "enabled": true,
      "parameters": {"duration_seconds": 3}
    },
    {
      "rule_name": "multi_person",
      "enabled": true,
      "parameters": {"threshold": 1}
    }
  ]
}
```

### 6.2 配置项说明

| 配置项 | 类型 | 默认值 | 说明 |
|--------|------|--------|------|
| `force_cpu` | bool | false | 强制CPU模式（无GPU时自动使用） |
| `yolo_imgsz` | int | 640 | YOLO输入尺寸，越小越快但精度降低 |
| `detection_confidence` | float | 0.5 | 检测置信度阈值 |
| `buffer_duration` | int | 10 | 缓冲区时长（秒） |
| `enable_ai_analysis` | bool | true | 是否启用AI二次分析 |

### 6.3 性能调优建议

**CPU模式优化**：
```json
{
  "force_cpu": true,
  "yolo_imgsz": 320,      // 降低尺寸
  "detection_fps": 10     // 限制检测帧率
}
```

**GPU模式（推荐）**：
```json
{
  "force_cpu": false,
  "yolo_imgsz": 640
}
```

---

## 七、Web界面与API

### 7.1 页面路由

| 路由 | 说明 |
|------|------|
| `/` | 主页（自动跳转） |
| `/init` | 初始化配置页面 |
| `/monitor` | 实时监控页面 |
| `/violations` | 违规记录页面 |

### 7.2 API接口列表

**系统API**：
| API | 方法 | 说明 |
|-----|------|------|
| `/api/system/gpu_status` | GET | 获取GPU状态 |
| `/api/config` | GET | 获取配置 |
| `/api/config` | PUT | 更新配置 |

**初始化API**：
| API | 方法 | 说明 |
|-----|------|------|
| `/api/init/get_first_frame` | POST | 获取视频第一帧 |
| `/api/init/save_config` | POST | 保存初始化配置 |

**监控API**：
| API | 方法 | 说明 |
|-----|------|------|
| `/api/monitor/start` | POST | 启动监控 |
| `/api/monitor/stop` | POST | 停止监控 |
| `/api/monitor/status` | GET | 获取监控状态 |
| `/api/monitor/video_feed` | GET | MJPEG视频流 |

**违规记录API**：
| API | 方法 | 说明 |
|-----|------|------|
| `/api/violations/list` | GET | 获取违规列表 |
| `/api/violations/video/{filename}` | GET | 播放违规视频 |

### 7.3 视频流技术

系统使用 **MJPEG** (Motion JPEG) 作为实时视频流格式：

```python
# 服务端生成
def generate_video_frames():
    while True:
        frame = monitor_engine.get_current_frame()
        _, jpeg = cv2.imencode('.jpg', frame)
        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + jpeg.tobytes() + b'\r\n')
```

```html
<!-- 前端显示 -->
<img src="/api/monitor/video_feed" />
```

---

## 八、扩展开发指南

### 8.1 添加新的违规规则

**步骤 1**：创建规则文件

```python
# rules/my_new_rule.py
from .base_rule import BaseViolationRule, ViolationEvent
from typing import Dict, Any, Optional

class MyNewRule(BaseViolationRule):
    """我的新规则"""
    
    def __init__(self, enabled=True, parameters=None):
        super().__init__("my_new_rule", enabled, parameters)
        self.some_param = self.parameters.get('some_param', 10)
    
    def get_rule_description(self) -> str:
        return "这是我的新规则的描述"
    
    def check_violation(self, context: Dict[str, Any]) -> Optional[ViolationEvent]:
        """
        检查是否违规
        
        Args:
            context: 包含 detections, door_id, door_area 等信息
        """
        detections = context.get('detections', [])
        door_id = context.get('door_id', 'global')
        
        # 你的违规判断逻辑
        if self._is_violation(detections):
            return self.create_violation_event(
                door_id=door_id,
                violation_type=self.rule_name,
                details={'description': '检测到违规'},
                severity="warning"
            )
        
        return None
    
    def _is_violation(self, detections) -> bool:
        # 实现你的判断逻辑
        return False
```

**步骤 2**：注册规则

```python
# violation_detector.py 的 _init_rules 方法中添加
from rules.my_new_rule import MyNewRule

def _init_rules(self):
    # ... 其他规则
    
    if rule_name == 'my_new_rule':
        self.rules.append(MyNewRule(enabled=enabled, parameters=params))
```

**步骤 3**：配置前端

```javascript
// web/static/js/init.js
const availableRules = [
    // ... 其他规则
    {
        id: 'my_new_rule',
        name: '我的新规则',
        description: '这是规则描述',
        parameters: [
            { name: 'some_param', label: '参数名', type: 'number', default: 10 }
        ]
    }
];
```

### 8.2 添加新的检测类别

**步骤 1**：训练包含新类别的YOLO模型

**步骤 2**：更新类别映射

```python
# core/detector.py
CLASS_NAMES = {
    0: 'person',
    1: 'door_open',
    2: 'warning_light',
    3: 'squat',
    4: 'door_out'       # 门出口标识（用于逆向闯入检测）
}
```

### 8.3 自定义AI分析提示词

```python
# core/video_analysis_service.py
def _get_analysis_prompt(self, violation_type: str) -> str:
    """获取分析提示词"""
    prompts = {
        'person_in_area': "分析这些图片，判断是否有人员进入禁止区域...",
        'multi_person': "分析这些图片，判断是否有多人同时通过...",
        # 添加你的自定义提示词
    }
    return prompts.get(violation_type, "默认提示词...")
```

---

## 九、常见问题FAQ

### Q1: 如何选择合适的YOLO模型尺寸？

| 场景 | 推荐尺寸 | FPS参考 |
|------|----------|---------|
| GPU (高端) | 640 | 30+ |
| GPU (入门) | 480 | 20+ |
| CPU (仅CPU) | 320 | 10+ |

### Q2: 视频无法播放怎么办？

确保视频使用 H.264 编码。系统已配置使用 `imageio[pyav]` + `libx264`，新生成的视频应该可以正常播放。

### Q3: 如何关闭AI二次分析？

在初始化页面取消勾选"启用AI违规视频二次分析"，或在配置中设置：
```json
{
  "enable_ai_analysis": false
}
```

### Q4: 如何查看性能日志？

配置中启用：
```json
{
  "enable_performance_logging": true
}
```

### Q5: 检测到违规时前端卡顿？

系统已优化为异步保存视频，不应该出现卡顿。如果仍有问题，检查：
1. CPU/内存是否充足
2. 磁盘写入速度是否足够

---

## 十、学习路径建议

### 初学者路线（1-2天）

```
Day 1:
├── 阅读本文档概述部分
├── 运行项目，熟悉Web界面
├── 阅读 main.py 入口文件
└── 阅读 monitor_engine.py 理解主流程

Day 2:
├── 阅读各核心模块代码
├── 理解数据流转过程
└── 尝试修改配置，观察效果
```

### 进阶路线（3-5天）

```
Day 3-4:
├── 深入阅读 detector.py, tracker.py
├── 理解YOLO检测和DeepSORT跟踪
└── 阅读 violation_detector.py 和规则实现

Day 5:
├── 阅读 video_buffer.py 理解缓冲机制
├── 阅读 video_analysis_service.py
└── 尝试添加一个简单的新规则
```

### 高级路线（1周+）

```
├── 训练自定义YOLO模型
├── 实现复杂的违规规则
├── 优化系统性能
├── 扩展Web界面功能
└── 集成其他AI模型
```

---

## 结语

本文档涵盖了项目的核心架构和关键实现。建议按照学习路径，边阅读代码边实践。

如有疑问，可参考：
- `README.md` - 基础使用说明
- `DEVELOPER_GUIDE.md` - 详细API参考
- `CLAUDE.md` - 开发规范

祝学习顺利！ 🎉
