# YOLO安防违规监控平台

基于YOLOv8的智能安防违规检测系统，支持多种违规类型检测、实时视频监控和违规视频录制。

## 功能特点

- **多种违规检测规则**
  - 识别区域有人违规：检测到人员进入指定区域触发
  - 违规动作检测：识别特定违规动作（如squat）
  - 警示灯违规：检测警示灯开启状态
  - 多人通行违规：监控门区域通过人数超过阈值

- **智能违规状态管理**
  - 持续时间延长机制：检测到违规自动延长状态持续时间，避免重复触发
  - 违规视频合并：连续多次违规自动合并到单个视频文件
  - 可配置的状态持续时间（默认3秒）

- **灵活的视频源支持**
  - 本地视频文件
  - RTSP网络摄像头
  - USB摄像头

- **Web管理界面**
  - 可视化初始化配置
  - 实时视频监控预览
  - 违规记录查看与视频回放

- **性能优化**
  - 支持GPU/CPU切换
  - 可配置的YOLO输入尺寸
  - 可选的性能日志记录

## 系统要求

- Python 3.11+
- CUDA（可选，用于GPU加速）
- 支持的操作系统：Windows / Linux / macOS

## 安装

### 1. 克隆项目

```bash
git clone <repository_url>
cd screenFinal
```

### 2. 安装依赖

推荐使用 uv 包管理器：

```bash
# 安装 uv
pip install uv

# 安装项目依赖
uv sync
```

或使用 pip：

```bash
pip install -r requirements.txt
```

### 3. 准备YOLO模型

将YOLOv8模型文件放置到 `models/` 目录：

```
models/
└── yolov8s.pt    # 或您的自定义训练模型
```

模型类别映射：
- 0: person（人员）
- 1: door_open（门开启状态）
- 2: warning_light（警示灯）
- 3: squat（违规动作）

## 快速开始

### 1. 启动Web界面模式（推荐）

```bash
uv run python main.py run --web
```

访问 `http://localhost:8080` 进行配置和监控。

### 2. 命令行模式

```bash
# 显示帮助
uv run python main.py --help

# 启动监控（需要先完成初始化配置）
uv run python main.py run

# 重新初始化配置
uv run python main.py init

# 显示当前配置
uv run python main.py config --show

# 使用本地视频测试
uv run python main.py test --video path/to/video.mp4
```

## 配置说明

### 配置文件

配置文件 `config.json` 包含以下主要配置项：

```json
{
  "detection_area": {
    "x1": 0, "y1": 0, "x2": 640, "y2": 480
  },
  "video_source": {
    "type": "file",
    "path": "path/to/video.mp4"
  },
  "model_path": "models/yolov8s.pt",
  "violation_rules": [
    {
      "rule_name": "person_in_area",
      "enabled": true,
      "parameters": {
        "duration_seconds": 3
      }
    }
  ],
  "force_cpu": false,
  "yolo_imgsz": 640,
  "enable_performance_logging": false
}
```

### 配置项说明

| 配置项 | 类型 | 说明 |
|--------|------|------|
| detection_area | object | YOLO检测区域坐标 |
| video_source | object | 视频源配置（type: file/camera/rtsp） |
| model_path | string | YOLO模型文件路径 |
| detection_confidence | float | 检测置信度阈值（默认0.5） |
| detection_fps | int | 检测帧率（-1表示不限制） |
| violation_rules | array | 启用的违规规则列表 |
| force_cpu | bool | 强制使用CPU运行 |
| yolo_imgsz | int | YOLO输入图像尺寸（降低可提高速度） |
| enable_performance_logging | bool | 启用性能日志 |

### 违规规则配置

#### 1. 识别区域有人违规 (person_in_area)

检测到人员进入指定区域时触发。

```json
{
  "rule_name": "person_in_area",
  "enabled": true,
  "parameters": {
    "duration_seconds": 3
  }
}
```

#### 2. 违规动作检测 (squat)

检测到特定违规动作时触发。

```json
{
  "rule_name": "squat",
  "enabled": true,
  "parameters": {
    "duration_seconds": 3
  }
}
```

#### 3. 警示灯违规 (warning_light)

检测到警示灯开启时触发。

```json
{
  "rule_name": "warning_light",
  "enabled": true,
  "parameters": {
    "duration_seconds": 3
  }
}
```

#### 4. 多人通行违规 (multi_person)

门区域通过人数超过阈值时触发（需要配置门区域）。

```json
{
  "rule_name": "multi_person",
  "enabled": true,
  "parameters": {
    "threshold": 1
  }
}
```

## 目录结构

```
screenFinal/
├── config/                 # 配置管理模块
│   ├── __init__.py
│   └── config_manager.py   # 配置管理器
├── core/                   # 核心功能模块
│   ├── detector.py         # YOLO检测器
│   ├── monitor_engine.py   # 监控引擎主流程
│   ├── tracker.py          # 对象跟踪器
│   ├── video_buffer.py     # 视频缓冲管理
│   ├── video_input.py      # 视频输入处理
│   ├── violation_detector.py           # 违规检测器
│   └── violation_recording_manager.py  # 违规录制管理
├── rules/                  # 违规规则模块
│   ├── base_rule.py        # 规则基类
│   ├── multi_person_rule.py     # 多人通行规则
│   ├── person_in_area_rule.py   # 区域有人规则
│   ├── squat_rule.py            # 违规动作规则
│   └── warning_light_rule.py    # 警示灯规则
├── web/                    # Web界面模块
│   ├── static/             # 静态资源
│   ├── templates/          # HTML模板
│   ├── app.py              # Flask应用
│   └── init_handler.py     # 初始化处理器
├── data/                   # 数据目录
│   ├── video/              # 测试视频
│   └── violations/         # 违规视频存储
├── models/                 # 模型文件目录
├── config.json             # 系统配置文件
├── main.py                 # 程序入口
├── pyproject.toml          # 项目依赖配置
└── README.md               # 项目说明文档
```

## 性能优化

### CPU模式优化

在仅有CPU的环境下，可通过以下配置优化性能：

```json
{
  "force_cpu": true,
  "yolo_imgsz": 320
}
```

性能参考（CPU模式）：
- yolo_imgsz=640: ~100ms/帧，约10 FPS
- yolo_imgsz=480: ~60ms/帧，约16 FPS
- yolo_imgsz=320: ~30ms/帧，约30 FPS

注意：降低图像尺寸会影响检测精度，请根据实际场景调整。

### 启用性能日志

设置 `enable_performance_logging: true` 可输出详细的各步骤耗时统计，便于性能分析。

## Web界面

### 初始化页面 (/init)

1. 选择视频源（本地视频/摄像头/RTSP）
2. 绘制YOLO检测区域
3. 选择启用的违规规则并配置参数
4. 如选择多人通行规则，需额外绘制门区域
5. 确认配置并保存

### 监控页面 (/monitor)

- 实时视频预览（带检测框标注）
- 系统状态显示（FPS、帧计数等）
- 违规统计信息

### 违规记录页面 (/violations)

- 查看历史违规记录
- 播放违规视频
- 按时间筛选记录

## API接口

| 接口 | 方法 | 说明 |
|------|------|------|
| /api/status | GET | 获取系统状态 |
| /api/violations | GET | 获取违规历史 |
| /api/video_feed | GET | 实时视频流 |
| /api/violation_video/<filename> | GET | 获取违规视频 |
| /api/init/save_config | POST | 保存初始化配置 |

## 许可证

MIT License

## 更新日志

### v1.0.0

- 基础违规检测功能
- Web管理界面
- 多种违规规则支持

### v1.1.0

- 新增持续时间延长机制
- 违规视频合并功能
- CPU性能优化
- 简化初始化流程
