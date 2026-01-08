# YOLO安防违规监控平台

基于YOLOv8的智能安防违规检测系统，支持多通道实时监控、多种违规类型检测和违规视频录制。

## 功能特点

- **多通道并行监控**
  - 支持同时监控多个视频源（最多8路）
  - 每个通道独立配置检测区域和违规规则
  - 统一的Web管理界面

- **多种违规检测规则**
  - 识别区域有人违规：检测到人员进入指定区域触发
  - 违规动作检测：识别特定违规动作（如squat）
  - 警示灯违规：检测警示灯开启状态
  - 多人通行违规：监控门区域通过人数超过阈值

- **智能违规状态管理**
  - 持续时间延长机制：检测到违规自动延长状态持续时间，避免重复触发
  - 违规视频合并：连续多次违规自动合并到单个视频文件
  - 可配置的状态持续时间（默认5秒前+5秒后）

- **灵活的视频源支持**
  - 本地视频文件
  - RTSP网络摄像头
  - USB摄像头

- **Web管理界面**
  - 可视化初始化配置
  - 多通道实时视频监控预览
  - 违规记录查看与视频回放

- **性能优化**
  - 支持GPU/CPU切换
  - 可配置的YOLO输入尺寸
  - 智能降采样减少计算量
  - 条件绘制和缓冲优化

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

### 使用快速启动脚本（推荐）

**Windows:**
```bash
start_multi_channel.bat
```

**Linux/macOS:**
```bash
chmod +x start_multi_channel.sh
./start_multi_channel.sh
```

### 手动启动

```bash
# 直接启动Web界面
python -m web.app
```

Web界面将在 http://localhost:8080 启动。

## 配置说明

### 配置文件

多通道配置文件 `config_multi.json` 包含以下主要配置项：

```json
{
  "channels": [
    {
      "channel_id": "channel_01",
      "channel_name": "前门监控",
      "video_source": {
        "type": "rtsp",
        "path": "rtsp://..."
      },
      "doors": [
        {
          "door_id": "door_01",
          "door_name": "前门",
          "door_area": {"x1": 0, "y1": 0, "x2": 320, "y2": 480},
          "warning_light_area": {"x1": 320, "y1": 0, "x2": 640, "y2": 240}
        }
      ],
      "violation_rules": [
        {"rule_name": "person_in_area", "enabled": true},
        {"rule_name": "multi_person", "enabled": true}
      ]
    }
  ],
  "common": {
    "model_path": "models/yolov8s.pt",
    "violation_video_path": "data/violations",
    "web_host": "127.0.0.1",
    "web_port": 8080,
    "detection_fps": 15,
    "yolo_imgsz": 320
  }
}
```

详细配置说明请参考 [CLAUDE.md](CLAUDE.md)。

## Web界面

### 初始化页面 (/)

首次访问时自动跳转到初始化页面：
1. 配置多通道信息（通道ID、名称、视频源）
2. 绘制每个通道的YOLO检测区域
3. 配置门区域和警示灯区域（如需要）
4. 选择启用的违规规则并配置参数
5. 确认配置并保存

### 监控页面 (/monitor)

- 多通道实时视频预览（带检测框标注）
- 每个通道独立的状态显示（FPS、帧计数等）
- 违规统计信息

### 违规记录页面 (/violations)

- 查看所有通道的历史违规记录
- 播放违规视频
- 按时间筛选记录

## API接口

| 接口 | 方法 | 说明 |
|------|------|------|
| /api/system/gpu_status | GET | 获取GPU状态 |
| /api/init/get_first_frame | POST | 获取视频首帧 |
| /api/init/save_multi_config | POST | 保存多通道配置 |
| /api/monitor/start | POST | 启动监控 |
| /api/monitor/stop | POST | 停止监控 |
| /api/monitor/stats | GET | 获取统计信息 |
| /api/channel/{id}/video_feed | GET | 指定通道视频流 |
| /api/violations/list | GET | 获取违规历史 |
| /api/violations/video/{filename} | GET | 获取违规视频 |

## 目录结构

```
screenFinal/
├── config/                      # 配置管理模块
│   ├── multi_channel_config.py  # 多通道配置定义
│   └── multi_channel_config_manager.py  # 配置管理器
├── core/                        # 核心功能模块
│   ├── detector.py              # YOLO检测器
│   ├── multi_channel_engine.py  # 多通道监控引擎
│   ├── tracker.py               # 对象跟踪器
│   ├── video_buffer.py          # 视频缓冲管理
│   ├── video_input.py           # 视频输入处理
│   ├── violation_detector.py    # 违规检测器
│   ├── violation_recording_manager.py  # 违规录制管理
│   └── video_analysis_service.py        # AI分析服务
├── rules/                       # 违规规则模块
│   ├── base_rule.py             # 规则基类
│   ├── multi_person_rule.py     # 多人通行规则
│   ├── person_in_area_rule.py   # 区域有人规则
│   ├── squat_rule.py            # 违规动作规则
│   └── warning_light_rule.py    # 警示灯规则
├── web/                         # Web界面模块
│   ├── static/                  # 静态资源
│   ├── templates/               # HTML模板
│   ├── app.py                   # FastAPI应用
│   └── init_handler.py          # 初始化处理器
├── data/                        # 数据目录
│   ├── violations/              # 违规视频存储
│   ├── violations_confirmed/    # 确认违规
│   └── violations_false_positive/  # 误报
├── models/                      # 模型文件目录
├── config_multi.json            # 多通道配置文件
├── start_multi_channel.bat      # Windows启动脚本
├── start_multi_channel.sh       # Linux/macOS启动脚本
├── pyproject.toml               # 项目依赖配置
├── CLAUDE.md                    # 开发指南
└── README.md                    # 本文档
```

## 性能优化

### GPU加速

系统会自动检测并使用CUDA（如果可用）：

```json
{
  "common": {
    "force_cpu": false
  }
}
```

### CPU模式优化

在仅有CPU的环境下，可通过以下配置优化性能：

```json
{
  "common": {
    "force_cpu": true,
    "yolo_imgsz": 320,
    "detection_fps": 15
  }
}
```

性能参考（CPU模式）：
- yolo_imgsz=640: ~100ms/帧，约10 FPS
- yolo_imgsz=480: ~60ms/帧，约16 FPS
- yolo_imgsz=320: ~30ms/帧，约30 FPS

注意：降低图像尺寸会影响检测精度，请根据实际场景调整。

### 性能优化策略

系统已内置以下优化：
1. **条件绘制**：仅当Web界面激活时才绘制检测框
2. **条件缓冲**：仅当有活跃录制任务时才添加帧到缓冲区
3. **智能降采样**：保存视频时自动降采样到标准25fps
4. **线程池预热**：避免首次保存视频时的卡顿

## 故障排查

### 摄像头无法打开

检查 `video_source.path` 是否正确，RTSP URL格式是否标准：
```
rtsp://username:password@ip:port/path
```

### YOLO检测失败

确认模型文件存在且类别ID映射正确：
- 0: person
- 1: door_open
- 2: warning_light
- 3: squat

### 违规视频未保存

检查 `violation_video_path` 目录权限，确保路径存在。

### 性能过低

尝试以下优化：
1. 降低 `yolo_imgsz` 到 320
2. 限制 `detection_fps` 到 15
3. 启用GPU加速（如果可用）

## 许可证

MIT License

## 更新日志

### v2.0.0 (当前版本)

- **重大更新**：重构为多通道架构
- 支持同时监控多个视频源
- 性能优化：条件绘制、条件缓冲、智能降采样
- GPU加速修复：移除device参数覆盖问题
- 违规视频标准化：统一使用25fps保存
- 配置系统重构：多通道配置管理
- Web界面更新：支持多通道监控

### v1.1.0

- 新增持续时间延长机制
- 违规视频合并功能
- CPU性能优化
- 简化初始化流程

### v1.0.0

- 基础违规检测功能
- Web管理界面
- 多种违规规则支持
