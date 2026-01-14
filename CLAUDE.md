# CLAUDE.md
下载任何项目都使用uv add进行下载
This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

**重要提示: 与用户交流始终使用中文。**

## Project Overview

这是一个基于YOLO的智能安防违规检测系统,能够实时监控多个门的通行情况、检测违规行为并自动录制视频。系统支持多种违规规则,包括区域入侵检测、违规动作识别(如蹲下)、警示灯状态监测和多人通行违规等。

系统提供**两种运行模式**:
- **单通道模式** (`main.py`) - 监控单路视频流,配置文件为 `config.json`
- **多通道模式** (`main_multi.py`) - 同时监控最多8路视频流,配置文件为 `config_multi.json`

## Common Commands

### Development Setup
```bash
# Install dependencies (recommended: use uv)
uv sync

# Alternative: use pip
pip install -e .
```

### Running the System

**单通道模式:**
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

**多通道模式:**
```bash
# Run with web interface (recommended)
python main_multi.py run --web

# Run in command-line mode only
python main_multi.py run

# Display multi-channel configuration
python main_multi.py config --show

# Use startup scripts (Windows)
start_multi_channel.bat

# Use startup scripts (Linux/macOS)
./start_multi_channel.sh
```

### Web Interface

Access at `http://localhost:8080` (or configured port). Routes:

**单通道模式:**
- `/` - Auto-redirects to init or monitor page
- `/init` - Initial configuration page (annotate detection areas)
- `/monitor` - Real-time monitoring dashboard
- `/violations` - Violation history list

**多通道模式:**
- `/` - Multi-channel initialization/monitoring dashboard
- `/init_multi` - Multi-channel configuration (add channels, setup detection areas)
- `/monitor_multi` - Real-time multi-channel monitoring grid
- `/violations` - Unified violation history from all channels

## Architecture

### Layered Module Design

系统采用分层架构设计,各层职责清晰:

**单通道架构:**
```
Video Input Layer    → core/video_input.py (处理摄像头流和视频文件)
YOLO Detection Layer → core/detector.py (目标检测)
Object Tracking Layer→ core/tracker.py (DeepSORT多目标跟踪,支持门级跟踪器)
Violation Detection  → core/violation_detector.py (违规规则评估,策略模式)
Video Buffer Layer   → core/video_buffer.py (循环缓冲区,保存违规片段)
Recording Management → core/violation_recording_manager.py (录制任务管理,自动延长和合并)
Monitor Engine       → core/monitor_engine.py (编排所有层的主控制器)
```

**多通道架构:**
```
Multi-Channel Engine → core/multi_channel_engine.py (8路并发监控编排)
  ├─ SingleChannelMonitor (单通道封装)
  │   ├─ VideoInput → YOLODetector → ObjectTracker → ViolationDetector
  │   ├─ BufferManager (循环缓冲)
  │   └─ ViolationRecordingManager (录制管理)
  ├─ VideoWriterPool → core/video_writer_pool.py (线程池预热,避免首次保存卡顿)
  ├─ MinIOStorageManager → storage/minio_storage.py (对象存储)
  └─ RabbitMQPublisher → storage/rabbitmq_publisher.py (消息队列通知)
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

**单通道系统:**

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

**多通道系统:**

**MultiChannelMonitorEngine** (`core/multi_channel_engine.py`)
- 管理最多8路视频流的并发监控
- 使用ThreadPoolExecutor并行处理各通道
- 每个通道封装为SingleChannelMonitor独立运行
- 线程安全的统计信息和帧访问

**SingleChannelMonitor** (`core/multi_channel_engine.py`)
- 单通道监控器封装,复用单通道系统的核心组件
- 独立的video_input、detector、tracker、violation_detector、buffer_manager、recording_manager
- 支持按需激活/停用视频流(stream_active标志)
- 统一使用系统时间戳(time.time())避免视频文件播放完毕后timestamp不增长的问题

**VideoWriterPool** (`core/video_writer_pool.py`)
- 线程池管理器,负责异步保存视频
- 实现预热机制(warm_up),提前触发OpenCV/FFmpeg初始化
- 避免首次保存视频时的卡顿问题

**MinIOStorageManager** (`storage/minio_storage.py`)
- 对象存储管理器,将违规视频上传到MinIO
- 生成预签名URL(24小时有效期)
- 自动创建存储桶,支持元数据标记

**RabbitMQPublisher** (`storage/rabbitmq_publisher.py`)
- 消息队列发布器,发送违规通知到RabbitMQ
- 支持消息持久化和自动重连
- 包含重试机制(max_retries, retry_delay)

**MultiChannelSystemConfig** (`config/multi_channel_config.py`)
- 多通道配置系统,采用"公共配置 + 通道独立配置"结构
- `common`: 所有通道共享的配置(模型、检测参数、存储、消息队列)
- `channels`: 通道配置数组,每个通道可覆盖违规规则
- 如果通道的`violation_rules`为空,则使用`common`中的规则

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

**多通道系统额外优化:**
- `stream_active`: 按需控制视频流绘制,不显示时不绘制检测框以节省性能
- `buffer_duration`: 缓冲时长,多通道建议减少到5-10秒
- `video_writer_pool`: 线程池预热机制,避免首次保存卡顿
- 视频保存时自动降采样到25fps,确保播放速度正常

### Configuration Structure

**单通道配置** (`config.json`, 详见`config/config_manager.py`中的`SystemConfig`类):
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

**多通道配置** (`config_multi.json`, 详见`config/multi_channel_config.py`中的`MultiChannelSystemConfig`类):

```json
{
  "common": {
    // 公共配置 - 所有通道共享
    "model_path": "models/yolov8s.pt",
    "force_cpu": false,
    "detection_confidence": 0.5,
    "detection_fps": -1,
    "yolo_imgsz": 640,
    "violation_rules": [],  // 公共违规规则
    "web_port": 8080,
    "minio_endpoint": "localhost:9000",
    "minio_access_key": "admin",
    "minio_secret_key": "adminpassword",
    "minio_bucket_name": "violations",
    "rabbitmq_host": "localhost",
    "rabbitmq_port": 5672,
    "rabbitmq_username": "admin",
    "rabbitmq_password": "adminpassword",
    "rabbitmq_queue": "violations"
  },
  "channels": [
    {
      "channel_id": "channel_1",
      "channel_name": "前门监控",
      "video_source": {
        "type": "file",  // 或 "camera"
        "path": "path/to/video.mp4"  // 或RTSP URL
      },
      "detection_area": {"x1": 0, "y1": 0, "x2": 640, "y2": 480},
      "doors": [],  // 门区域配置(可选)
      "enabled": true,
      "stream_active": true,
      "violation_rules": []  // 为空则使用common的规则
    }
  ]
}
```

**多通道配置注意事项:**
- 每个通道可以有独立的`violation_rules`,如果为空则使用`common`中的规则
- `stream_active`控制是否在Web上显示该通道的视频流(按需推流优化)
- MinIO和RabbitMQ配置为非致命错误,连接失败时系统仍可运行但不保存视频/发送消息
- 支持的视频源类型: 本地文件(`type: "file"`)、USB摄像头(`type: "camera"`, `path: "0"`)、RTSP流(`type: "camera"`, `path: "rtsp://..."`)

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

**通用注意事项:**
- **视频源处理**: `VideoInput`抽象了RTSP/HTTP摄像头流和本地视频文件
- **线程安全**: MonitorEngine使用锁保护从web线程访问的当前帧
- **GPU加速**: 自动使用CUDA(如果可用);通过`/api/system/gpu_status`检查
- **检测区域优化**: 更小的detection_area = 更快的YOLO推理速度
- **默认FPS**: 检测默认10fps(可配置),Web流传输不限制
- **违规录制延长**: 检测到违规会自动延长录制时长,避免频繁触发
- **视频合并**: 连续的违规事件会合并到单个视频文件中

**单通道系统:**
- **违规视频**: 历史记录仅存储文件名,完整路径在服务时构建
- 本地文件系统存储违规视频到`data/violations/`

**多通道系统:**
- **对象存储**: 违规视频上传到MinIO对象存储,生成预签名URL
- **消息队列**: 违规事件通过RabbitMQ发布,供其他系统消费
- **按需推流**: 通过`stream_active`标志控制是否在Web上显示通道,节省性能
- **时间戳统一**: 所有通道使用`time.time()`作为统一时间戳,避免视频文件播放完毕后timestamp问题
- **非致命错误**: MinIO/RabbitMQ连接失败时系统继续运行,仅记录警告
- **视频保存**: 自动降采样到25fps,通过MinIO上传,成功后发送RabbitMQ消息

## Project Structure

```
screenFinal/
├── config/                    # 配置管理模块
│   ├── config_manager.py         # 单通道Pydantic配置管理器
│   ├── multi_channel_config.py   # 多通道配置管理器
│   └── multi_channel_config_manager.py  # 多通道配置管理
├── core/                      # 核心功能模块
│   ├── detector.py               # YOLO检测器
│   ├── monitor_engine.py         # 单通道监控引擎(主流程)
│   ├── multi_channel_engine.py   # 多通道监控引擎(8路并发)
│   ├── tracker.py                # DeepSORT对象跟踪器
│   ├── video_buffer.py           # 视频循环缓冲区
│   ├── video_input.py            # 视频输入处理
│   ├── violation_detector.py     # 违规检测器(规则评估)
│   ├── violation_recording_manager.py  # 违规录制管理
│   └── video_writer_pool.py      # 视频写入线程池(多通道用)
├── storage/                   # 存储和消息队列模块
│   ├── minio_storage.py          # MinIO对象存储管理器
│   └── rabbitmq_publisher.py     # RabbitMQ消息发布器
├── rules/                     # 违规规则模块
│   ├── base_rule.py              # 规则基类
│   ├── multi_person_rule.py      # 多人通行规则
│   ├── person_in_area_rule.py    # 区域入侵规则
│   ├── squat_rule.py             # 违规动作规则
│   └── warning_light_rule.py     # 警示灯规则
├── web/                       # Web界面模块(FastAPI)
│   ├── app.py                    # 单通道FastAPI应用
│   ├── app_multi.py              # 多通道FastAPI应用
│   ├── init_handler.py           # 初始化处理器
│   ├── static/                   # 静态资源(CSS/JS)
│   └── templates/                # HTML模板
├── utils/                     # 工具模块
│   └── video_analyzer.py         # 视频分析工具
├── data/                      # 数据目录
│   ├── video/                    # 测试视频
│   └── violations/               # 违规视频存储(单通道)
├── models/                    # 模型文件目录
├── config.json                # 单通道系统配置文件
├── config_multi.json          # 多通道系统配置文件
├── main.py                    # 单通道程序入口
├── main_multi.py              # 多通道程序入口
├── start_multi_channel.bat    # Windows多通道启动脚本
├── start_multi_channel.sh     # Linux/macOS多通道启动脚本
├── pyproject.toml             # 项目依赖配置
├── MULTI_CHANNEL_GUIDE.md     # 多通道系统使用指南
├── TESTING_RECORD.md          # 测试记录和问题追踪
└── CLAUDE.md                  # 本文档
```

## 测试指南

详细的测试记录、问题追踪和解决方案请参考 [TESTING_RECORD.md](TESTING_RECORD.md)。

### 快速测试流程

1. **环境准备**
   ```bash
   # 安装依赖
   uv sync

   # 确认MinIO和RabbitMQ服务已启动
   # MinIO: localhost:9000
   # RabbitMQ: localhost:5672
   ```

2. **启动系统**
   ```bash
   # 多通道模式(推荐)
   uv run python main_multi.py run --web

   # 访问Web界面
   # http://localhost:8080
   ```

3. **验证功能**
   - 检查通道是否正常启动
   - 验证YOLO检测是否工作
   - 确认MinIO上传成功
   - 查看违规检测记录

### 常见测试问题

详见 [TESTING_RECORD.md](TESTING_RECORD.md) 中的"已知问题和待办事项"部分。

**关键测试检查点**:
- ✅ MinIO连接和视频上传
- ⚠️ RabbitMQ消息发送(待修复)
- ⚠️ YOLO检测person对象(待验证)
- ⚠️ 实际帧率达到24fps(待验证)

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

**多通道性能调优:**
1. **按需推流**: 关闭不需要显示的通道的`stream_active`,避免不必要的绘制开销
2. **通道数量**: CPU模式下建议不超过4路通道,GPU模式可支持8路
3. **缓冲优化**: 多通道系统建议`buffer_duration=5`,减少内存占用
4. **检测区域**: 每个通道使用最小的必要检测区域,显著提升性能
5. **预热线程池**: 使用VideoWriterPool预热机制避免首次保存卡顿

### 线程模型

**单通道系统:**
- **主监控循环**: 在`MonitorEngine::run()`中运行,执行所有检测和违规判定
- **Web服务器**: FastAPI运行在独立线程,提供API和视频流
- **线程安全**: 使用`threading.Lock()`保护共享资源(如current_frame)

**多通道系统:**
- **线程池并行**: 使用ThreadPoolExecutor(max_workers=8)并行处理多个通道
- **每通道独立循环**: 每个SingleChannelMonitor在独立线程中运行`process_frame()`
- **视频写入池**: VideoWriterPool使用独立线程池异步保存视频
- **线程安全统计**: 违规计数器使用锁保护,避免竞态条件
- **优雅关闭**: 停止时使用`shutdown(wait=False)`避免阻塞HTTP响应

### 调试技巧
- 启用`enable_performance_logging`查看各阶段耗时
- 使用`python main.py test --video <path>`快速测试特定视频
- 通过`/api/monitor/status`检查实时运行状态
- 查看日志输出了解系统运行情况

### 常见问题排查

**通用问题:**
1. **摄像头无法打开**: 检查`video_source.path`是否正确,RTSP URL格式是否标准
2. **YOLO检测失败**: 确认模型文件存在且类别ID映射正确(0:person, 1:door_open, 2:warning_light, 3:squat, 4:door_out)
3. **性能过低**: 尝试降低`yolo_imgsz`或限制`detection_fps`
4. **内存占用过高**: 减少`buffer_duration`或`max_buffer_size_mb`

**单通道系统:**
1. **违规视频未保存**: 检查`violation_video_path`目录权限,确保路径存在

**多通道系统:**
1. **MinIO连接失败**: 检查`minio_endpoint`、`minio_access_key`、`minio_secret_key`配置,确认MinIO服务已启动
2. **RabbitMQ连接失败**: 检查`rabbitmq_host`、`rabbitmq_port`、用户名密码配置,确认RabbitMQ服务已启动
3. **视频未上传到MinIO**: 查看日志中的MinIO相关错误,连接失败时系统仍会运行但不会保存视频
4. **通道无法启动**: 确认通道的`enabled=true`,视频源路径正确
5. **Web界面显示卡顿**: 关闭不需要查看的通道的`stream_active`,减少绘制开销
6. **停止监控无响应**: 检查是否有线程卡死,查看日志中的"线程池关闭"警告信息

## Multi-Channel System Deep Dive

多通道系统是在单通道系统基础上的重构,设计上考虑了企业级部署需求:

### 架构设计原则

1. **复用单通道核心**: SingleChannelMonitor完全复用单通道系统的组件(dector, tracker, violation_detector等)
2. **独立隔离**: 每个通道有独立的组件实例,一个通道的故障不影响其他通道
3. **性能优化**: 通过`stream_active`实现按需推流,避免不必要的计算开销
4. **存储分离**: 违规视频通过MinIO对象存储,支持分布式部署和水平扩展
5. **异步通知**: RabbitMQ消息队列解耦违规检测和后续处理

### 多通道关键特性

**统一时间戳管理:**
所有通道使用`time.time()`作为统一时间戳,而不使用视频文件的时间戳。这解决了以下问题:
- 视频文件播放完毕后timestamp不再增长
- 不同视频源有不同的时间基准
- 便于跨通道的事件关联和时间排序

**按需推流优化:**
```python
# 在SingleChannelMonitor.process_frame()中
if self.channel_config.stream_active:
    # 需要Web显示时才进行绘制
    annotated_frame = self._draw_detections_and_areas(frame, detections)
    with self._frame_lock:
        self._current_frame = annotated_frame
else:
    # 不需要Web显示时,直接保存原始帧
    with self._frame_lock:
        self._current_frame = frame
```

**视频保存流程:**
1. 违规触发 → ViolationRecordingManager创建录制任务
2. 从BufferManager获取时间范围内的帧
3. 自动降采样到25fps(如果帧数过多)
4. 通过MinIOStorageManager上传到对象存储
5. 生成预签名URL(24小时有效期)
6. 通过RabbitMQPublisher发送违规通知消息

**错误容忍设计:**
- MinIO/RabbitMQ连接失败仅记录警告,不阻止系统启动
- 视频上传失败不影响违规计数
- 消息发送失败会自动重试(max_retries次)
- 线程池关闭使用`wait=False`避免阻塞

### 配置最佳实践

**通道规则继承:**
```json
{
  "common": {
    "violation_rules": [
      {"rule_name": "person_in_area", "enabled": true, "parameters": {"duration_seconds": 3}}
    ]
  },
  "channels": [
    {
      "channel_id": "channel_1",
      "violation_rules": []  // 空数组 = 继承common规则
    },
    {
      "channel_id": "channel_2",
      "violation_rules": [  // 覆盖common规则
        {"rule_name": "warning_light", "enabled": true, "parameters": {"min_frames": 3}}
      ]
    }
  ]
}
```

**视频源配置示例:**
- USB摄像头: `{"type": "camera", "path": "0"}`
- RTSP流: `{"type": "camera", "path": "rtsp://admin:password@192.168.1.100:554/stream"}`
- 本地文件: `{"type": "file", "path": "E:\\videos\\test.mp4"}`

### 性能基准参考

基于CPU模式的性能测试(Intel i7, yolo_imgsz=320):
- **2路通道**: detection_fps=15, 每路~15fps
- **4路通道**: detection_fps=10, 每路~10fps
- **8路通道**: detection_fps=5, 每路~5fps (建议使用GPU)

GPU模式可支持全速运行8路通道。

### 依赖服务

多通道系统需要以下可选服务(推荐安装):
- **MinIO**: 对象存储,用于保存违规视频
  - Docker启动: `docker run -p 9000:9000 -p 9001:9001 minio/minio server /data --console-address ":9001"`
  - 默认配置: localhost:9000, admin/adminpassword
- **RabbitMQ**: 消息队列,用于违规通知
  - Docker启动: `docker run -p 5672:5672 -p 15672:15672 rabbitmq:3-management`
  - 默认配置: localhost:5672, admin/adminpassword

如果服务不可用,系统会降级运行(不保存视频/不发送消息)。

### 从单通道迁移

将单通道配置迁移到多通道:
```json
// 单通道 config.json
{
  "video_source": {"type": "file", "path": "test.mp4"},
  "detection_area": {"x1": 0, "y1": 0, "x2": 640, "y2": 480},
  "violation_rules": [...]
}

// 多通道 config_multi.json
{
  "common": {
    "violation_rules": [...]  // 移到common
  },
  "channels": [
    {
      "channel_id": "channel_1",
      "video_source": {"type": "file", "path": "test.mp4"},
      "detection_area": {"x1": 0, "y1": 0, "x2": 640, "y2": 480},
      "violation_rules": []  // 使用common规则
    }
  ]
}
```

