# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

**重要提示: 与用户交流始终使用中文。**

## Project Overview

这是一个基于YOLO的智能安防违规检测系统,能够实时监控多个门的通行情况、检测违规行为并自动录制视频。系统支持多种违规规则,包括区域入侵检测、违规动作识别(如蹲下)、警示灯状态监测和多人通行违规等。

## Common Commands

### Development Setup
```bash
# Install dependencies (recommended: use uv)
uv sync

# Alternative: use pip
pip install -e .
```

### Running the System

```bash
# Initialize configuration (first time or re-configure)
python main.py init

# Run with web interface
python main.py run --web

# Run in command-line mode only
python main.py run

# Test with a local video file
python main.py test --video <path_to_video>

# Display current configuration
python main.py config --show
```

### Web Interface

Access at `http://localhost:8080` (or configured port). Routes:
- `/` - Auto-redirects to init or monitor page
- `/init` - Initial configuration page (annotate detection areas)
- `/monitor` - Real-time monitoring dashboard
- `/violations` - Violation history list

## Architecture

### Layered Module Design

系统采用分层架构设计,各层职责清晰:

```
Video Input Layer    → core/video_input.py (处理摄像头流和视频文件)
YOLO Detection Layer → core/detector.py (目标检测)
Object Tracking Layer→ core/tracker.py (DeepSORT多目标跟踪,支持门级跟踪器)
Violation Detection  → core/violation_detector.py (违规规则评估,策略模式)
Video Buffer Layer   → core/video_buffer.py (循环缓冲区,保存违规片段)
Recording Management → core/violation_recording_manager.py (录制任务管理,自动延长和合并)
Monitor Engine       → core/monitor_engine.py (编排所有层的主控制器)
```

### Data Flow

每帧处理流程:
1. **读取** (`VideoInput`): 从视频源读取帧 → 获取时间戳
2. **检测** (`YOLODetector`): 在检测区域运行YOLO → 返回检测列表
3. **跟踪** (`ObjectTracker`): 更新跟踪器 → 为每个门统计通行人数
4. **违规判定** (`ViolationDetector`): 对每个门评估所有启用的规则 → 返回违规事件
5. **缓冲** (`BufferManager`): 添加帧到循环缓冲区
6. **录制** (`ViolationRecordingManager`): 如有违规,创建/延长录制任务
7. **标注** (`MonitorEngine`): 在帧上绘制检测框和统计信息 → 更新current_frame供Web流传输

### Key Components

**MonitorEngine** (`core/monitor_engine.py`)
- Main orchestrator that coordinates all components
- Runs detection loop with FPS control
- Maintains current frame for web streaming
- Thread-safe frame access for web video feed

**ViolationDetector** (`core/violation_detector.py`)
- Manages violation rules using strategy pattern
- Each rule is a `BaseViolationRule` subclass in `rules/`
- Evaluates all enabled rules per door per frame
- Returns `ViolationEvent` objects when violations detected

**ConfigManager** (`config/config_manager.py`)
- Pydantic-based configuration management
- All configuration stored in `config.json`
- Validates on load, ensures paths exist on save

**Video Buffer** (`core/video_buffer.py`)
- 维护循环缓冲区存储最近N秒的视频(默认10秒)
- 违规触发时同步保存违规片段
- 通过`max_buffer_size_mb`限制内存使用
- 支持异步保存和AI二次分析触发

**ViolationRecordingManager** (`core/violation_recording_manager.py`)
- 管理违规视频录制任务的生命周期
- 实现违规持续时间自动延长机制,避免重复录制
- 合并同一时间段内的多次违规事件到单个视频文件
- 线程安全的任务管理

### Adding New Violation Rules

The system uses a strategy pattern for extensibility. To add a new rule:

1. Create `rules/<rule_name>_rule.py` inheriting from `BaseViolationRule`
2. Implement required methods:
   - `get_rule_description()` - Human-readable description
   - `check_violation(context)` - Return `ViolationEvent` or None

3. 在`core/violation_detector.py::_init_rules()`中注册:
```python
elif rule_name == 'your_rule':
    from rules.your_rule import YourRule
    rule = YourRule(enabled=enabled, parameters=parameters)
    self.rules.append(rule)
```

4. 在`config.json`的`violation_rules`数组中添加规则配置

### Context Passed to Rules

规则检查函数`check_violation()`接收的context字典包含:
- `door_id` - 门标识符
- `door_is_open` - 门是否开启(来自door_open类别检测)
- `warning_light_detected` - 是否检测到警示灯开启(来自warning_light类别检测)
- `passing_count` - 门跟踪器统计的通行人数
- `entering_count` - 进入人数
- `leaving_count` - 离开人数
- `detections` - `DetectionResult`对象列表
- `frame` - 当前帧数据(np.ndarray)

### YOLO Model Requirements

模型必须检测以下类别(类别ID映射在`core/detector.py`的`CLASS_NAMES`中):
- `0: person` - 人员
- `1: door_open` - 门开启状态
- `2: warning_light` - 警示灯(开启状态)
- `3: squat` - 违规动作(蹲下)

将模型文件放置在`models/yolo_model.pt`路径(或在config.json中配置model_path)

### Door-Specific Tracking

Each door gets its own tracker via `tracker.add_door_tracker(door_id, door_area)`. The tracker:
- Counts people entering/leaving through specific doors
- Uses line-crossing detection (centroid crosses door region boundary)
- Maintains directionality for counting

### FPS Control

系统有两个独立的FPS控制:
- `detection_fps`(配置): 限制检测处理频率。设置为-1表示全速运行,0表示不限制,>0表示指定fps
- 视频流传输(Web): 通过`generate_video_frames()`尽可能快地传输,最小1ms休眠防止100% CPU占用

### Performance Optimization

性能优化相关配置:
- `force_cpu`: 强制使用CPU计算(禁用GPU)
- `yolo_imgsz`: YOLO输入图像尺寸,降低可提高速度(默认640,可选320/480/640)
- `enable_performance_logging`: 启用性能日志记录,输出各阶段耗时统计
- `tracking_max_age`: 跟踪对象最大丢失帧数(默认30)
- `tracking_min_hits`: 最小连续检测次数(默认3)

### Configuration Structure

主要配置项(详见`config/config_manager.py`中的`SystemConfig`类):
- `detection_area` - YOLO检测区域ROI(x1,y1,x2,y2)
- `doors[]` - 门配置数组,每项包含`door_area`和`warning_light_area`
- `video_source` - 视频源配置,包含type('file'/'camera')和path/URL
- `violation_rules[]` - 违规规则配置数组,每项包含enabled标志和parameters
- `detection_confidence` - YOLO检测置信度阈值(默认0.5)
- `buffer_duration` - 违规前缓冲视频时长(秒,默认10)
- `model_path` - YOLO模型文件路径
- `violation_video_path` - 违规视频存储路径
- `web_host`/`web_port` - Web服务器地址和端口
- `video_codec`/`video_quality` - 视频编码格式和CRF质量值

### Web API Endpoints

初始化相关:
- `POST /api/init/get_first_frame` - 获取首帧用于标注
- `POST /api/init/save_config` - 保存初始配置
- `GET /api/system/gpu_status` - 检查CUDA可用性

监控相关:
- `POST /api/monitor/start` - 在后台线程启动监控
- `POST /api/monitor/stop` - 停止监控
- `GET /api/monitor/status` - 获取运行状态统计
- `GET /api/monitor/video_feed` - MJPEG视频流

违规记录:
- `GET /api/violations/list?limit=N` - 获取违规历史
- `GET /api/violations/video/<filename>` - 流式传输违规视频

配置管理:
- `GET /api/config` - 获取当前配置
- `PUT /api/config` - 更新配置

## Important Notes

- **视频源处理**: `VideoInput`抽象了RTSP/HTTP摄像头流和本地视频文件
- **线程安全**: MonitorEngine使用锁保护从web线程访问的当前帧
- **GPU加速**: 自动使用CUDA(如果可用);通过`/api/system/gpu_status`检查
- **违规视频**: 历史记录仅存储文件名,完整路径在服务时构建
- **检测区域优化**: 更小的detection_area = 更快的YOLO推理速度
- **默认FPS**: 检测默认10fps(可配置),Web流传输不限制
- **违规录制延长**: 检测到违规会自动延长录制时长,避免频繁触发
- **视频合并**: 连续的违规事件会合并到单个视频文件中

## Project Structure

```
screenFinal/
├── config/                    # 配置管理模块
│   ├── config_manager.py     # Pydantic配置管理器
├── core/                      # 核心功能模块
│   ├── detector.py           # YOLO检测器
│   ├── monitor_engine.py     # 监控引擎(主流程)
│   ├── tracker.py            # DeepSORT对象跟踪器
│   ├── video_buffer.py       # 视频循环缓冲区
│   ├── video_input.py        # 视频输入处理
│   ├── violation_detector.py # 违规检测器(规则评估)
│   └── violation_recording_manager.py # 违规录制管理
├── rules/                     # 违规规则模块
│   ├── base_rule.py          # 规则基类
│   ├── multi_person_rule.py  # 多人通行规则
│   ├── person_in_area_rule.py# 区域入侵规则
│   ├── squat_rule.py         # 违规动作规则
│   └── warning_light_rule.py # 警示灯规则
├── web/                       # Web界面模块(FastAPI)
│   ├── app.py                # FastAPI应用和API路由
│   ├── init_handler.py       # 初始化处理器
│   ├── static/               # 静态资源(CSS/JS)
│   └── templates/            # HTML模板
├── utils/                     # 工具模块
│   └── video_analyzer.py     # 视频分析工具
├── data/                      # 数据目录
│   ├── video/                # 测试视频
│   └── violations/           # 违规视频存储
├── models/                    # 模型文件目录
├── config.json                # 系统配置文件
├── main.py                    # 程序入口
├── pyproject.toml             # 项目依赖配置
└── CLAUDE.md                  # 本文档
```

## Development Guidelines

### 修改违规规则时
1. 继承`BaseViolationRule`基类
2. 实现`get_rule_description()`和`check_violation()`方法
3. 在`ViolationDetector::_init_rules()`中注册新规则
4. 更新配置文件添加规则定义

### 修改配置时
- 所有配置修改通过`ConfigManager`进行,自动验证和序列化
- 配置文件格式由Pydantic模型定义,确保类型安全
- 保存配置时会自动创建必要的目录路径

### 性能调优建议
1. **CPU模式优化**: 设置`yolo_imgsz=320`可显著提高检测速度(~30fps)
2. **检测区域优化**: 限制`detection_area`到最小必要区域可减少计算量
3. **帧率控制**: 使用`detection_fps`限制处理频率,降低CPU占用
4. **GPU利用**: 如有CUDA,自动启用GPU加速,设置`force_cpu=false`

### 线程模型
- **主监控循环**: 在`MonitorEngine::run()`中运行,执行所有检测和违规判定
- **Web服务器**: FastAPI运行在独立线程,提供API和视频流
- **线程安全**: 使用`threading.Lock()`保护共享资源(如current_frame)

### 调试技巧
- 启用`enable_performance_logging`查看各阶段耗时
- 使用`python main.py test --video <path>`快速测试特定视频
- 通过`/api/monitor/status`检查实时运行状态
- 查看日志输出了解系统运行情况

### 常见问题排查
1. **摄像头无法打开**: 检查`video_source.path`是否正确,RTSP URL格式是否标准
2. **YOLO检测失败**: 确认模型文件存在且类别ID映射正确(0:person, 1:door_open, 2:warning_light, 3:squat)
3. **违规视频未保存**: 检查`violation_video_path`目录权限,确保路径存在
4. **性能过低**: 尝试降低`yolo_imgsz`或限制`detection_fps`
5. **内存占用过高**: 减少`buffer_duration`或`max_buffer_size_mb`

