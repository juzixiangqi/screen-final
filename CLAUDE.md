# CLAUDE.md

下载任何项目都使用uv add进行下载
This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

**重要提示: 与用户交流始终使用中文。**

## Project Overview

这是一个基于YOLO的智能安防违规检测系统,能够实时监控多个门的通行情况、检测违规行为并自动录制视频。系统支持多种违规规则,包括区域入侵检测、违规动作识别(如蹲下)、警示灯状态监测、多人通行违规和逆向闯入检测等。

系统采用**多进程架构**,每个通道运行在独立的Python进程中,拥有独立的GIL和YOLO推理实例,实现真正的并行计算,充分利用GPU资源。

## Common Commands

### 环境配置
```bash
# 安装依赖(推荐使用uv)
uv sync

# 或使用pip
pip install -e .
```

### 运行系统

**多通道模式(生产环境):**
```bash
# 启动Web界面
uv run python -m web.app

# 或使用启动脚本
start_multi_channel.bat  # Windows
./start_multi_channel.sh # Linux/macOS
```

访问 Web 管理界面: `http://localhost:8080`

### 开发调试
```bash
# 检查GPU状态
python -c "import torch; print(f'CUDA available: {torch.cuda.is_available()}')"

# 查看当前配置
python -c "from config.multi_channel_config_manager import MultiChannelConfigManager; import json; print(json.dumps(MultiChannelConfigManager().load_config().model_dump(), indent=2, ensure_ascii=False))"
```

## Architecture

### 多进程架构设计

系统采用**多进程架构**解决Python GIL限制问题,实现真正的并行计算:

```
主进程 (协调者)
├── MultiProcessManager - 进程管理器
│   ├── Worker Process 1 (channel_1) - 独立Python解释器
│   ├── Worker Process 2 (channel_2) - 独立Python解释器
│   ├── ...
│   └── Worker Process 8 (channel_8) - 独立Python解释器
├── FastAPI Web Server - Web界面和API
└── IPC Handler - 进程间通信
```

**核心优势:**
- 每个Worker进程拥有独立的GIL,不与其他进程竞争
- 8路YOLO推理可真正并行进行,GPU利用率提升8倍
- 预期性能: 8路通道每路24-30fps(GPU模式)

### 分层模块设计

**每个Worker进程内部采用分层架构:**

```
Video Input Layer    → core/video_input.py (处理摄像头流和视频文件)
YOLO Detection Layer → core/detector.py (YOLO目标检测)
Object Tracking Layer→ core/tracker.py (DeepSORT多目标跟踪)
Violation Detection  → core/violation_detector.py (违规规则评估,策略模式)
Video Buffer Layer   → core/video_buffer.py (循环缓冲区,保存违规片段)
Recording Management → core/violation_recording_manager.py (录制任务管理)
Frame Rate Control   → core/frame_rate_controller.py (高精度帧率控制)
WebRTC Streaming     → core/webrtc_video_track.py (WebRTC视频流推流)
```

### 数据流

**每帧处理流程:**
1. **读取** (VideoInput): 从视频源读取帧 → 获取时间戳
2. **帧率控制** (FrameRateController): 根据视频源类型控制帧率
3. **检测** (YOLODetector): 在检测区域运行YOLO → 返回检测列表
4. **跟踪** (ObjectTracker): 更新跟踪器 → 为每个门统计通行人数
5. **违规判定** (ViolationDetector): 对每个门评估所有启用的规则 → 返回违规事件
6. **缓冲** (BufferManager): 添加帧到循环缓冲区
7. **录制** (ViolationRecordingManager): 如有违规,创建/延长录制任务
8. **推流** (WebRTCVideoStreamTrack): 将标注后的帧推送到WebRTC

### 进程间通信(IPC)

**IPC机制** ([core/ipc_handler.py](core/ipc_handler.py)):
- 使用 `multiprocessing.Queue` 和 `multiprocessing.Event` 实现进程间通信
- **主进程 → Worker**: 控制命令(启动、停止、更新配置)
- **Worker → 主进程**: 状态报告(FPS、帧数、违规计数、健康状态)
- **健康监控**: ProcessMonitor 监控Worker进程,崩溃自动重启(最多3次)

## Key Components

### MultiProcessManager

**核心进程管理器** ([core/multi_process_manager.py](core/multi_process_manager.py:65))

职责:
- 启动和管理所有Worker进程
- 监控Worker进程健康状态
- 进程崩溃自动重启
- 收集和聚合Worker状态
- 提供统一的控制接口

关键方法:
- `start_all_workers()` - 启动所有Worker进程
- `restart_worker(channel_id)` - 重启崩溃的Worker
- `stop_all_workers()` - 优雅关闭所有Worker
- `get_all_stats()` - 获取所有通道的统计信息

### ChannelWorker

**Worker进程** ([core/channel_worker.py](core/channel_worker.py:30))

每个Worker进程独立运行一路视频流的完整处理流程:

```python
class ChannelWorker(multiprocessing.Process):
    def run(self):
        # 1. 初始化所有组件(VideoInput, YOLODetector, Tracker...)
        # 2. 启动帧率控制器
        # 3. 主循环: 读取帧 → 检测 → 标注 → 推流 → 帧率控制
        # 4. 通过IPC报告状态到主进程
        # 5. 响应主进程的控制命令
```

特点:
- 每个Worker运行在独立的Python进程中
- 拥有独立的GIL,不与其他Worker竞争
- 独立的YOLO模型实例
- 独立的WebRTC VideoStreamTrack用于推流

### ViolationDetector

**违规检测器** ([core/violation_detector.py](core/violation_detector.py:21))

使用**策略模式**管理违规规则,每个规则独立实现:

- `person_in_area` - 区域有人规则 ([rules/person_in_area_rule.py](rules/person_in_area_rule.py))
- `multi_person` - 多人通行规则 ([rules/multi_person_rule.py](rules/multi_person_rule.py))
- `squat` - 违规动作规则 ([rules/squat_rule.py](rules/squat_rule.py))
- `warning_light` - 警示灯规则 ([rules/warning_light_rule.py](rules/warning_light_rule.py))
- `reverse_entry` - 逆向闯入规则 ([rules/reverse_entry_rule.py](rules/reverse_entry_rule.py))

**添加新规则步骤:**
1. 创建 `rules/<rule_name>_rule.py` 继承 `BaseViolationRule`
2. 实现 `get_rule_description()` 和 `check_violation(context)` 方法
3. 在 `ViolationDetector::_init_rules()` 中注册
4. 在 `config_multi.json` 中添加规则配置

**Context参数说明:**

`check_violation()` 接收的context字典包含:
- `door_id` - 门标识符
- `channel_id` - 通道标识符
- `detections` - `DetectionResult` 对象列表
- `tracked_objects` - 跟踪对象字典 {track_id: TrackedObject}
- `frame` - 当前帧数据 (np.ndarray)
- `door_is_open` - 门是否开启(来自door_open类别检测)
- `warning_light_detected` - 是否检测到警示灯开启
- `passing_count` - 门跟踪器统计的通行人数
- `entering_count` - 进入人数
- `leaving_count` - 离开人数

### YOLODetector

**YOLO检测器** ([core/detector.py](core/detector.py:57))

类别ID映射(固定):
```python
CLASS_NAMES = {
    0: "person",         # 人员
    1: "door_open",      # 门(开启状态)
    2: "warning_light",  # 警示灯(开启状态)
    3: "squat",          # 违规动作(深蹲)
    4: "door_out"        # 门出口标识(用于逆向闯入检测)
}
```

**重要:** 这些类别ID必须与您的自定义训练模型匹配!

### ObjectTracker

**对象跟踪器** ([core/tracker.py](core/tracker.py))

使用DeepSORT进行多目标跟踪,支持:
- 为每个门创建独立的 `DoorTracker`
- 统计进入/离开人数
- 判断移动方向(通过轨迹分析)

关键方法:
- `add_door_tracker(door_id, door_area)` - 为门添加跟踪器
- `update(detections, timestamp)` - 更新跟踪状态
- `get_door_stats(door_id)` - 获取门的通行统计

### VideoBuffer

**视频循环缓冲区** ([core/video_buffer.py](core/video_buffer.py:20))

维护循环缓冲区,保留最近N秒的帧:
- 使用 `collections.deque` 实现循环缓冲
- 批处理优化减少锁竞争(默认10帧批量)
- 支持按时间范围提取帧

关键方法:
- `add_frame(frame, timestamp)` - 添加帧到缓冲区
- `get_frames_by_time_range(start_time, end_time)` - 按时间范围提取帧
- `clear()` - 清空缓冲区

### ViolationRecordingManager

**违规录制管理器** ([core/violation_recording_manager.py](core/violation_recording_manager.py))

管理违规视频录制任务:
- 违规触发时创建录制任务
- 自动延长录制时长,避免频繁触发
- 连续违规合并到单个视频文件
- 上传到MinIO对象存储
- 发送RabbitMQ消息通知

关键机制:
- **持续时间延长**: 检测到违规时,延长录制状态duration秒
- **视频合并**: 连续的违规事件合并到单个视频文件
- **自动降采样**: 保存视频时自动降采样到25fps

### FrameRateController

**帧率控制器** ([core/frame_rate_controller.py](core/frame_rate_controller.py))

根据视频源类型提供不同的帧率控制策略:

1. **本地视频文件**: 高精度帧率控制,严格按照原始帧率播放
2. **摄像头/RTSP流**: 实时流处理,尽可能快处理

支持Windows系统计时器优化,设置1ms精度提升性能。

### WebRTC Video Track

**WebRTC视频流** ([core/webrtc_video_track.py](core/webrtc_video_track.py))

实现 `MediaStreamTrack` 接口,提供WebRTC视频流:
- 异步帧源管理
- 支持按需推流(通过 `stream_active` 标志)
- 低延迟实时传输

## Configuration

### 配置文件结构

**多通道配置** ([config_multi.json](config_multi.json)):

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

    // MinIO对象存储
    "minio_endpoint": "localhost:9000",
    "minio_access_key": "admin",
    "minio_secret_key": "adminpassword",
    "minio_bucket_name": "violations",

    // RabbitMQ消息队列
    "rabbitmq_host": "localhost",
    "rabbitmq_port": 5672,
    "rabbitmq_username": "admin",
    "rabbitmq_password": "adminpassword",
    "rabbitmq_queue": "violations",

    // Web服务
    "web_port": 8080
  },
  "channels": [
    {
      "channel_id": "channel_1",
      "channel_name": "前门监控",
      "enabled": true,
      "stream_active": true,  // Web显示开关
      "video_source": {
        "type": "file",  // 或 "camera"
        "path": "path/to/video.mp4"
      },
      "detection_area": {"x1": 0, "y1": 0, "x2": 640, "y2": 480},
      "doors": [
        {
          "door_id": "door_01",
          "door_area": {"x1": 0, "y1": 0, "x2": 320, "y2": 480},
          "warning_light_area": {"x1": 320, "y1": 0, "x2": 640, "y2": 240}
        }
      ],
      "violation_rules": []  // 为空则使用common规则
    }
  ]
}
```

### 环境变量配置

敏感信息通过环境变量注入,可创建 `.env` 文件:

```bash
# MinIO配置
SCREEN_MINIO_ACCESS_KEY=admin
SCREEN_MINIO_SECRET_KEY=your-password

# RabbitMQ配置
SCREEN_RABBITMQ_USERNAME=admin
SCREEN_RABBITMQ_PASSWORD=your-password

# GLM-4 AI分析
SCREEN_GLM_API_KEY=Bearer your-api-key
```

### 配置最佳实践

**通道规则继承:**
- 通道的 `violation_rules` 为空数组时,继承 `common` 中的规则
- 通道的 `violation_rules` 有内容时,覆盖 `common` 中的规则

**视频源配置示例:**
- USB摄像头: `{"type": "camera", "path": "0"}`
- RTSP流: `{"type": "camera", "path": "rtsp://admin:password@192.168.1.100:554/stream"}`
- 本地文件: `{"type": "file", "path": "E:\\videos\\test.mp4"}`

## Storage Integration

### MinIO对象存储

**MinIO存储管理器** ([storage/minio_storage.py](storage/minio_storage.py:26))

违规视频自动上传到MinIO对象存储:
- 生成预签名URL(24小时有效期)
- 自动创建存储桶
- 支持元数据标记
- 连接失败时系统降级运行(不阻止系统启动)

**配置示例:**
```json
{
  "common": {
    "minio_endpoint": "192.168.1.100:9000",
    "minio_bucket_name": "my-violations",
    "minio_secure": false
  }
}
```

**Docker启动MinIO:**
```bash
docker run -p 9000:9000 -p 9001:9001 \
  minio/minio server /data --console-address ":9001"
```

### RabbitMQ消息队列

**RabbitMQ发布器** ([storage/rabbitmq_publisher.py](storage/rabbitmq_publisher.py))

违规事件通过RabbitMQ发布:
- 支持消息持久化
- 自动重连机制
- 包含重试机制(max_retries, retry_delay)
- 连接失败时系统降级运行

**配置示例:**
```json
{
  "common": {
    "rabbitmq_host": "192.168.1.100",
    "rabbitmq_port": 5672,
    "rabbitmq_queue": "security-violations",
    "rabbitmq_exchange": ""  // 空字符串使用默认交换器
  }
}
```

**Docker启动RabbitMQ:**
```bash
docker run -p 5672:5672 -p 15672:15672 rabbitmq:3-management
```

## Web Interface

### Web API路由

**初始化相关:**
- `POST /api/init/get_first_frame` - 获取首帧用于标注
- `POST /api/init/save_multi_config` - 保存多通道配置
- `GET /api/system/gpu_status` - 检查CUDA可用性

**监控相关:**
- `POST /api/monitor/start` - 启动多进程监控
- `POST /api/monitor/stop` - 停止监控
- `GET /api/monitor/stats` - 获取所有通道统计信息
- `GET /api/channel/{channel_id}/webrtc` - WebRTC信令协商

**违规记录:**
- `GET /api/violations/list?limit=N` - 获取违规历史
- `GET /api/violations/video/{filename}` - 流式传输违规视频

### WebRTC视频流

系统使用WebRTC进行实时视频流传输:
- 低延迟(<100ms)
- 支持多路并发
- 自适应码率
- 端到端加密

## Performance Optimization

### 性能优化配置

**GPU加速:**
```json
{
  "common": {
    "force_cpu": false  // 自动使用CUDA
  }
}
```

**CPU模式优化:**
```json
{
  "common": {
    "force_cpu": true,
    "yolo_imgsz": 320,      // 降低输入尺寸
    "detection_fps": 15     // 限制检测帧率
  }
}
```

性能参考(Intel i7, CPU模式):
- yolo_imgsz=640: ~10 FPS
- yolo_imgsz=480: ~16 FPS
- yolo_imgsz=320: ~30 FPS

### 按需推流优化

通过 `stream_active` 标志控制是否在Web上显示通道:
- 关闭不需要查看的通道的 `stream_active`
- 避免不必要的绘制和推流开销
- 显著提升性能

### 批处理优化

VideoBuffer 使用批处理减少锁竞争:
- 默认批处理大小: 10帧
- 减少锁获取次数
- 提升并发性能

## Troubleshooting

### 常见问题

**Worker进程频繁崩溃:**
- 检查日志中的错误堆栈
- ProcessMonitor会自动重启(最多3次)
- 查看GPU内存是否充足

**GPU利用率不足:**
- 确认 `force_cpu=false`
- 检查CUDA是否可用: `torch.cuda.is_available()`
- 增加通道数量充分利用GPU

**WebRTC连接失败:**
- 检查浏览器是否支持WebRTC
- 确认WebSocket连接正常
- 查看IPC通信状态

**MinIO上传失败:**
- 检查MinIO服务是否启动
- 确认endpoint、access_key、secret_key配置正确
- 连接失败时系统会降级运行,不影响监控功能

**RabbitMQ消息发送失败:**
- 检查RabbitMQ服务是否启动
- 确认host、port、用户名密码配置正确
- 查看日志中的重试信息

### 性能调优建议

1. **GPU模式**: 推荐 yolo_imgsz=640, detection_fps=-1(全速)
2. **CPU模式**: 推荐 yolo_imgsz=320, detection_fps=15
3. **通道数量**: GPU模式支持8路,CPU模式建议不超过4路
4. **缓冲时长**: 多通道建议 buffer_duration=5-10秒
5. **按需推流**: 关闭不需要查看的通道的 stream_active

## Testing

详细的测试记录、问题追踪和解决方案请参考 [TESTING_RECORD.md](TESTING_RECORD.md)。

### 快速验证

1. **环境验证**
   ```bash
   uv sync
   python -c "import torch; print(f'CUDA: {torch.cuda.is_available()}')"
   ```

2. **启动系统**
   ```bash
   uv run python -m web.app
   ```

3. **访问Web界面**
   ```
   http://localhost:8080
   ```

4. **验证功能**
   - 检查通道是否正常启动
   - 验证YOLO检测是否工作
   - 确认MinIO上传成功
   - 查看违规检测记录

## Development Guidelines

### 修改违规规则
1. 继承 `BaseViolationRule` 基类
2. 实现 `get_rule_description()` 和 `check_violation()` 方法
3. 在 `ViolationDetector::_init_rules()` 中注册
4. 更新配置文件添加规则定义

### 修改配置
- 所有配置修改通过 `MultiChannelConfigManager` 进行
- 配置文件格式由Pydantic模型定义,确保类型安全
- 敏感信息通过环境变量注入

### 性能调优
- GPU模式: 充分利用GPU,增加通道数量
- CPU模式: 降低yolo_imgsz,限制detection_fps
- 按需推流: 关闭不需要查看的通道
- 批处理: 调整VideoBuffer批处理大小

### 添加新通道
1. 在 `config_multi.json` 的 `channels` 数组中添加通道配置
2. 配置 `video_source`、`detection_area`、`doors`
3. 设置 `enabled=true`
4. 重启系统

## Project Structure

```
screenFinal/
├── config/                      # 配置管理模块
│   ├── multi_channel_config.py      # 多通道Pydantic配置定义
│   ├── multi_channel_config_manager.py  # 配置管理器
│   └── settings.py                   # 环境变量配置
├── core/                        # 核心功能模块
│   ├── channel_worker.py            # Worker进程
│   ├── detector.py                  # YOLO检测器
│   ├── multi_process_manager.py     # 多进程管理器
│   ├── tracker.py                   # DeepSORT对象跟踪器
│   ├── video_buffer.py              # 视频循环缓冲区
│   ├── video_input.py               # 视频输入处理
│   ├── violation_detector.py        # 违规检测器(规则评估)
│   ├── violation_recording_manager.py  # 违规录制管理
│   ├── frame_rate_controller.py     # 帧率控制器
│   ├── webrtc_video_track.py        # WebRTC视频流
│   ├── ipc_handler.py               # 进程间通信
│   └── ai_video_analyzer.py         # AI视频分析(GLM-4)
├── rules/                       # 违规规则模块
│   ├── base_rule.py                 # 规则基类
│   ├── multi_person_rule.py         # 多人通行规则
│   ├── person_in_area_rule.py       # 区域入侵规则
│   ├── squat_rule.py                # 违规动作规则
│   ├── warning_light_rule.py        # 警示灯规则
│   └── reverse_entry_rule.py        # 逆向闯入规则
├── storage/                     # 存储和消息队列模块
│   ├── minio_storage.py             # MinIO对象存储管理器
│   └── rabbitmq_publisher.py        # RabbitMQ消息发布器
├── web/                         # Web界面模块(FastAPI)
│   ├── app.py                       # FastAPI应用
│   ├── init_handler.py              # 初始化处理器
│   ├── static/                      # 静态资源(CSS/JS)
│   └── templates/                   # HTML模板
├── data/                        # 数据目录
│   ├── video/                       # 测试视频
│   └── violations/                  # 违规视频存储(本地)
├── models/                      # 模型文件目录
├── config_multi.json          # 多通道配置文件
├── start_multi_channel.bat    # Windows启动脚本
├── start_multi_channel.sh     # Linux/macOS启动脚本
├── pyproject.toml             # 项目依赖配置
├── MULTIPROCESS_DESIGN.md     # 多进程架构设计文档
├── TESTING_RECORD.md          # 测试记录和问题追踪
└── CLAUDE.md                  # 本文档
```

## Important Notes

1. **多进程架构**: 每个通道运行在独立进程中,拥有独立的GIL和YOLO推理实例
2. **GPU加速**: 自动使用CUDA(如果可用);通过 `/api/system/gpu_status` 检查
3. **按需推流**: 通过 `stream_active` 控制是否在Web上显示通道,节省性能
4. **统一时间戳**: 所有通道使用 `time.time()` 作为统一时间戳,避免视频文件播放完毕后timestamp不增长
5. **非致命错误**: MinIO/RabbitMQ连接失败时系统继续运行,仅记录警告
6. **自动重启**: Worker进程崩溃时ProcessMonitor会自动重启(最多3次)
7. **视频保存**: 自动降采样到25fps,通过MinIO上传,成功后发送RabbitMQ消息
8. **违规录制**: 检测到违规会自动延长录制时长,避免频繁触发;连续违规会合并到单个视频文件
9. **批处理优化**: VideoBuffer使用批处理减少锁竞争,提升并发性能
10. **高精度帧率控制**: Windows系统设置1ms计时器精度,提升帧率控制精度

## MinIO视频上传成功经验

### 问题背景
之前生成的违规视频在本地可以正常播放,但上传到MinIO后无法正常播放。经过排查,发现是以下几个关键点没有处理好。

### 关键注意点

#### 1. 必须设置Content-Type (最重要)

上传视频到MinIO时,**必须显式设置 `content_type='video/mp4'`**,否则浏览器无法正确识别视频格式,导致无法播放。

```python
# storage/storage_manager.py:922-927
self.minio_manager._client.fput_object(
    bucket_name=self.minio_bucket_name,
    object_name=object_name,
    file_path=video_path,
    content_type="video/mp4",  # ✅ 关键:必须设置正确的Content-Type
)
```

#### 2. 等待文件完全写入

在低性能机器上,ffmpeg可能还在flush数据到磁盘,需要等待文件完全稳定后再上传。

```python
# storage/storage_manager.py:887-892
# 等待文件完全写入并稳定
wait_result = self._wait_for_file_ready(
    video_path, max_wait=30.0, stable_checks=3
)
```

等待策略包括:
- **文件大小稳定**: 连续多次检查文件大小不再变化
- **文件可访问**: 确保文件没有被其他进程独占锁定
- **MP4完整性**: 验证moov box是否存在

#### 3. 验证MP4文件完整性

上传前必须检查MP4文件的完整性,特别是 **moov box**(视频索引信息)是否存在。

```python
# storage/storage_manager.py:897-901
# 验证MP4完整性(moov box)
if not self._verify_mp4_integrity(video_path):
    logger.error(f"视频文件不完整(缺少moov box): {video_path}")
    return None
```

检查方法:
- 读取文件头确认是有效的MP4格式
- 搜索 `moov` box(通常在文件开头或末尾)
- 确认文件大小合理(不为0或过小)

#### 4. 视频编码参数设置

使用ffmpeg编码时,需要使用以下参数确保浏览器兼容性:

```python
# storage/minio_storage.py:120-153
cmd = [
    "ffmpeg",
    "-y",
    "-f", "rawvideo",
    "-vcodec", "rawvideo",
    "-s", f"{width}x{height}",
    "-pix_fmt", "bgr24",  # OpenCV默认BGR格式
    "-r", str(fps),
    "-i", "-",  # 从标准输入读取
    "-c:v", "libx264",
    "-profile:v", "baseline",  # 使用Baseline Profile确保最大兼容性
    "-level", "3.0",  # 兼容性级别
    "-crf", str(crf),
    "-preset", preset,
    "-pix_fmt", "yuv420p",  # ✅ 确保浏览器兼容
    "-movflags", "+faststart",  # ✅ 优化流媒体播放(moov box前置)
    "-maxrate", MAX_VIDEO_BITRATE,
    "-bufsize", "4M",
    output_path,
]
```

**关键参数说明:**
- `-pix_fmt yuv420p`: 使用YUV 4:2:0像素格式,这是浏览器兼容性最好的格式
- `-movflags +faststart`: 将moov box移到文件开头,支持边下载边播放
- `-profile:v baseline`: 使用H.264 Baseline Profile,兼容性最好

#### 5. Windows平台特殊处理

Windows上需要重定向stdout/stderr到DEVNULL,避免管道缓冲区满导致死锁:

```python
# storage/minio_storage.py:157-172
import platform

if platform.system() == "Windows":
    process = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
else:
    process = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
```

### 完整流程

```
违规视频生成流程:
1. Worker进程检测到违规 → 触发录制
2. 从BufferManager提取帧数据
3. 使用ffmpeg编码为MP4(H.264, yuv420p, faststart)
4. Worker进程等待编码完成,保存视频文件
5. Worker进程通过IPC发送violation_event_file消息(包含video_path)
6. 主进程StorageManager接收消息
7. 等待文件完全写入并稳定(检查大小、可访问性、MP4完整性)
8. 上传视频到MinIO(必须设置content_type='video/mp4')
9. 生成预签名URL
10. 发送RabbitMQ消息通知
```

### 验证方法

```python
# 下载并验证MinIO中的视频
from storage.minio_storage import MinIOStorageManager
import cv2

minio = MinIOStorageManager(...)
minio.connect()

# 下载视频
minio._client.fget_object(bucket, object_name, local_path)

# 验证视频
cap = cv2.VideoCapture(local_path)
if cap.isOpened():
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = cap.get(cv2.CAP_PROP_FPS)
    print(f"视频正常: {frame_count}帧, {fps}fps")
else:
    print("视频无法打开!")
```

### 常见问题排查

**Q: 视频上传到MinIO后无法播放**
- 检查是否设置了 `content_type='video/mp4'`
- 检查MP4文件是否完整(moov box是否存在)
- 检查视频编码参数是否正确(yuv420p, faststart)

**Q: 视频文件损坏或不完整**
- 确保上传前等待文件完全写入(`_wait_for_file_ready`)
- 检查ffmpeg编码是否成功完成
- 验证MP4完整性(`_verify_mp4_integrity`)

**Q: 浏览器无法播放视频**
- 确认使用 `yuv420p` 像素格式
- 确认启用 `faststart` 标志
- 确认设置正确的Content-Type

## Deprecated Code

项目经过多次架构演进，从单进程→多线程→多进程。为保持代码库清晰，所有旧架构代码已移动到 [deprecated/](deprecated/) 文件夹。

### Deprecated 文件夹结构

```
deprecated/
├── multi_channel_engine.py      # 旧的多线程架构引擎
├── video_writer_pool.py         # 旧的线程池视频写入器
├── video_analyzer.py            # 旧的独立视频分析脚本
├── video_analysis_service.py    # 旧的AI视频分析服务
├── main_multi.py                # 旧的主入口文件(使用多线程架构)
├── performance_test.py          # 旧架构性能测试
├── performance_simple_test.py   # 简化性能测试
├── test_*.py                    # 各种旧架构测试文件
├── check_ffmpeg.py              # FFmpeg检查脚本
├── clear_rabbitmq_queue.py      # RabbitMQ队列清理脚本
├── download_and_check_video.py  # 视频下载检查脚本
├── read_rabbitmq_messages.py    # RabbitMQ消息读取脚本
├── verify_minio_upload.py       # MinIO上传验证脚本
└── verify_video_stream.py       # 视频流验证脚本
```

### 旧架构说明

1. **单进程架构** (最早版本)
   - 所有通道在同一个进程中顺序执行
   - 性能瓶颈严重，已被完全废弃

2. **多线程架构** (deprecated/multi_channel_engine.py)
   - 使用 `ThreadPoolExecutor` 管理多个通道
   - 受Python GIL限制，无法充分利用多核CPU
   - 所有通道共享同一个YOLO模型实例
   - 已被多进程架构完全替代

3. **多进程架构** (当前使用的架构)
   - 每个通道运行在独立的Python进程中
   - 每个进程拥有独立的GIL和YOLO推理实例
   - 真正的并行计算，GPU利用率提升8倍
   - 详见 [MultiProcessManager](core/multi_process_manager.py)

### 旧代码用途参考

虽然这些代码已不再使用，但它们可能包含有价值的参考实现：
- **性能测试**: 可用于对比新旧架构的性能差异
- **测试用例**: 了解各种功能的测试方法
- **AI分析**: 旧的视频分析实现方式
- **脚本工具**: 验证和调试辅助工具

**重要提示**: 请勿在当前项目中使用deprecated文件夹中的代码。所有新功能开发和bug修复都应该基于当前的多进程架构。

## Additional Resources

- [多进程架构设计文档](MULTIPROCESS_DESIGN.md) - 详细的多进程架构设计方案
- [测试记录](TESTING_RECORD.md) - 测试过程中的问题和解决方案
- [README.md](README.md) - 项目概述和快速开始指南
- [Deprecated代码说明](deprecated/README.md) - 旧架构代码的详细说明
