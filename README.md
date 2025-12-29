# 🚪 YOLO安防违规监控平台

基于YOLO的智能门禁违规监控系统，实时监控多个门的人员通行情况和警示灯状态，自动识别违规行为并保存违规视频片段。

## 📋 项目特性

- ✅ **多门同时监控**：单摄像头覆盖多个门，独立判断每个门的违规情况
- ✅ **实时违规检测**：
  - 多人通行检测：门开启时同时通过人数超过阈值触发
  - 警示灯闪烁检测：连续检测到警示灯开启状态触发
  - **违规动作检测**：检测识别区域内的违规动作（如深蹲squat）
  - 识别区域有人检测：检测指定区域内是否有人员存在
- ✅ **智能视频缓冲**：维护10秒循环缓冲区，违规时自动保存前10秒视频
- ✅ **灵活标注初始化**：首次运行时通过Web界面进行可视化区域标注
- ✅ **模板化架构**：采用策略模式，易于扩展新的违规规则
- ✅ **多种运行模式**：支持Web界面和命令行两种运行方式
- ✅ **视频源支持**：同时支持实时摄像头流(RTSP/HTTP)和本地视频文件
- ✅ **流媒体播放**：支持HTTP Range请求，违规视频可在浏览器中流畅播放和拖动进度条

## 🏗️ 系统架构

```
项目采用分层模块化架构:
├── 视频输入层 - 统一处理摄像头流和本地文件
├── YOLO检测层 - 加载模型进行目标检测
├── 对象跟踪层 - DeepSORT跟踪人员轨迹并判断方向  
├── 违规判定层 - 执行可扩展的违规规则判定
├── 视频缓冲与存储层 - 循环缓冲并保存违规视频
└── Web界面层 - 提供初始化标注和实时监控界面
```

## 📦 环境要求

### 硬件要求

**最低配置：**
- CPU：4核心
- 内存：8GB
- 存储：100GB可用空间
- GPU：可选（推荐使用以提高检测速度）

**推荐配置：**
- CPU：8核心及以上
- 内存：16GB及以上
- 存储：500GB SSD
- GPU：NVIDIA GTX 1660或更高（支持CUDA 11.0+）

### 软件要求

- 操作系统：Windows 10/11、Linux（Ubuntu 20.04+）、macOS
- Python版本：3.12+
- CUDA版本：11.0+（如使用GPU）

## 🚀 快速开始

### 1. 环境准备

#### 安装Python 3.12+

确保系统已安装Python 3.12或更高版本：

```bash
python --version
```

#### 克隆项目

```bash
cd E:\aiCode\screenFinal
```

### 2. 安装依赖

项目使用`pyproject.toml`管理依赖，建议使用`uv`或`pip`安装：

#### 使用uv（推荐）

```bash
uv sync
```

#### 使用pip

```bash
pip install -e .
```

### 3. 准备YOLO模型

训练或准备YOLO模型，确保模型能识别以下类别：

| 类别ID | 类别名称 | 说明 |
|-------|---------|------|
| 0 | person | 人员 |
| 1 | door_open | 门（开启状态） |
| 2 | warning_light | 警示灯（开启状态） |
| 3 | squat | 违规动作（深蹲） |

将模型文件放置在`models/`目录下，例如：`models/yolo_model.pt`

> **注意**：类别ID必须与您的YOLO模型训练类别一致。如果类别ID不同，请修改`core/detector.py`中的`CLASS_NAMES`映射。

### 4. 首次运行（初始化配置）

#### 方式1：通过Web界面初始化（推荐）

```bash
python main.py init
```

然后在浏览器访问：`http://localhost:8080/init`

按照界面提示完成以下步骤：

1. **配置视频源**：
   - 选择视频源类型（摄像头/文件）
   - 输入视频源路径（例如：`E:\videos\test.mp4`或`rtsp://192.168.1.100/stream`）
   - 配置模型路径和存储路径

2. **框选识别区域**：
   - 视频第一帧加载后，使用鼠标拖拽框选YOLO检测的有效区域
   - 建议选择包含所有门的最小矩形区域

3. **标注门区域**：
   - 依次标注每个门的位置：
     - 先框选门区域
     - 再框选对应的警示灯区域
   - 可添加多个门
   - 每个门标注完成后自动添加到列表

4. **确认配置**：
   - 检查配置摘要信息
   - 点击"保存配置"

5. **初始化完成**：
   - 配置保存到`config.json`
   - 可进入监控页面

### 5. 日常运行

#### Web界面模式

启动系统并开启Web服务：

```bash
python main.py run --web
```

在浏览器访问：`http://localhost:8080`

功能：
- 实时监控页面：查看系统运行状态、FPS、违规次数
- 违规记录页面：查看历史违规事件列表
- 启动/停止监控

#### 命令行模式

直接运行监控（无Web界面）：

```bash
python main.py run
```

命令行实时输出：
- 检测状态（检测到的对象数、FPS等）
- 违规事件（高亮提示）
- 错误和异常信息

按`Ctrl+C`停止监控

### 6. 测试检测效果

使用本地视频测试：

```bash
python main.py test --video E:\videos\test.mp4
```

系统使用已有配置对视频进行检测，实时显示检测结果和违规判定。

### 7. 查看配置

显示当前系统配置：

```bash
python main.py config --show
```

输出内容包括：
- 视频源配置
- 模型路径
- 检测参数
- 门区域信息
- 启用的违规规则

## 📁 项目结构

```
screenFinal/
├── config/                    # 配置管理模块
│   ├── __init__.py
│   └── config_manager.py     # 配置文件加载、保存和验证
├── core/                      # 核心检测和处理模块
│   ├── __init__.py
│   ├── video_input.py        # 视频输入层
│   ├── detector.py           # YOLO检测层
│   ├── tracker.py            # 对象跟踪层
│   ├── violation_detector.py # 违规判定层
│   ├── video_buffer.py       # 视频缓冲与存储层
│   └── monitor_engine.py     # 监控引擎主流程
├── rules/                     # 违规规则模块
│   ├── __init__.py
│   ├── base_rule.py          # 违规规则基类
│   ├── multi_person_rule.py  # 多人通行规则
│   ├── warning_light_rule.py # 警示灯闪烁规则
│   ├── squat_rule.py         # 违规动作检测规则
│   └── person_in_area_rule.py # 识别区域有人规则
├── web/                       # Web界面模块
│   ├── __init__.py
│   ├── app.py                # Flask后端API
│   ├── init_handler.py       # 初始化处理器
│   ├── static/               # 静态资源
│   │   ├── css/
│   │   └── js/
│   │       └── init.js       # 初始化标注JavaScript
│   └── templates/            # HTML模板
│       ├── init.html         # 初始化标注页面
│       ├── monitor.html      # 实时监控页面
│       └── violations.html   # 违规记录页面
├── utils/                     # 工具函数模块
│   └── __init__.py
├── models/                    # YOLO模型存放目录
│   └── yolo_model.pt         # （需要自行放置）
├── data/                      # 数据目录
│   └── violations/           # 违规视频存储目录
├── main.py                    # 命令行入口
├── config.json               # 系统配置文件（初始化后生成）
├── pyproject.toml            # 项目依赖配置
└── README.md                 # 本文档
```

## 🎯 使用场景

### 场景1：监控实验室门禁

**需求**：实验室有3个门，要求同一时间只能一人通过，警示灯亮起时禁止通行

**配置**：
1. 使用网络摄像头监控3个门
2. 初始化时标注3个门区域和对应警示灯区域
3. 启用多人通行规则（阈值=1）和警示灯规则
4. 运行Web模式，实时查看监控状态

**效果**：
- 实时检测违规行为
- 自动保存违规前10秒视频
- Web界面查看违规记录

### 场景2：测试新训练的YOLO模型

**需求**：测试新训练的YOLO模型检测效果

**操作**：
1. 准备测试视频文件
2. 初始化时配置好门区域
3. 运行测试命令：
   ```bash
   python main.py test --video E:\test_videos\sample.mp4
   ```
4. 观察命令行输出的检测结果

### 场景3：启用违规动作检测

**需求**：检测监控区域内的违规动作（如深蹲）

**配置**：

1. 准备包含`squat`类别的YOLO模型

2. 在`config.json`中启用squat规则：

```json
{
  "violation_rules": [
    {
      "rule_name": "squat",
      "enabled": true,
      "parameters": {}
    }
  ]
}
```

3. 运行监控系统：

```bash
python main.py run --web
```

**效果**：
- 检测到squat动作时自动触发违规
- 每个动作仅触发一次（防止重复报警）
- 自动保存违规前后2秒视频

### 场景4：添加新的违规规则

**需求**：新增"逗留时间过长"违规规则

**步骤**：

1. 在`rules/`目录创建`loitering_rule.py`：

```python
from typing import Dict, Any, Optional
from .base_rule import BaseViolationRule, ViolationEvent

class LoiteringRule(BaseViolationRule):
    """逗留时间过长规则"""
    
    def __init__(self, enabled: bool = True, parameters: Optional[Dict[str, Any]] = None):
        super().__init__("loitering", enabled, parameters)
        self.threshold_seconds = self.parameters.get('threshold_seconds', 30)
        self.tracked_persons = {}  # 记录每个人在门区域的时间
    
    def get_rule_description(self) -> str:
        return f"逗留规则：在门区域逗留超过{self.threshold_seconds}秒触发违规"
    
    def check_violation(self, context: Dict[str, Any]) -> Optional[ViolationEvent]:
        # 实现判定逻辑
        # ...
        pass
```

2. 在`core/violation_detector.py`的`_init_rules`方法中添加规则加载：

```python
elif rule_name == 'loitering':
    from rules.loitering_rule import LoiteringRule
    rule = LoiteringRule(enabled=enabled, parameters=parameters)
    self.rules.append(rule)
```

3. 在`config.json`中添加规则配置：

```json
{
  "violation_rules": [
    {
      "rule_name": "loitering",
      "enabled": true,
      "parameters": {
        "threshold_seconds": 30
      }
    }
  ]
}
```

4. 重启系统，新规则自动生效

## ⚙️ 配置参数说明

### 检测参数

| 参数名 | 说明 | 默认值 |
|-------|------|-------|
| detection_confidence | YOLO检测置信度阈值 | 0.5 |
| detection_fps | 检测帧率（每秒处理帧数） | 10 |

### 跟踪参数

| 参数名 | 说明 | 默认值 |
|-------|------|-------|
| tracking_max_age | 跟踪对象最大丢失帧数 | 30 |
| tracking_min_hits | 最小连续检测次数确认跟踪 | 3 |

### 缓冲参数

| 参数名 | 说明 | 默认值 |
|-------|------|-------|
| buffer_duration | 缓冲时长（秒） | 10 |
| max_buffer_size_mb | 缓冲区最大内存占用（MB） | 500 |

### 存储参数

| 参数名 | 说明 | 默认值 |
|-------|------|-------|
| violation_retention_days | 违规视频保留天数 | 30 |
| video_codec | 视频编码格式 | H264 |
| video_quality | 视频质量（CRF值） | 23 |

### 规则参数

| 参数名 | 说明 | 默认值 |
|-------|------|-------|
| multi_person_threshold | 多人通行阈值 | 1 |
| warning_light_min_frames | 警示灯连续检测帧数 | 3 |

### 支持的违规规则

| 规则名称 | 说明 | 对应视频前缀 |
|---------|------|------------|
| multi_person | 多人通行检测，门开启时同时通过人数超过阈值触发 | MP |
| warning_light | 警示灯检测，连续检测到警示灯开启状态触发 | WL |
| squat | 违规动作检测，检测到深蹲等违规动作触发 | SQ |
| person_in_area | 识别区域有人检测，检测到指定区域内有人员触发 | PA |

### Web参数

| 参数名 | 说明 | 默认值 |
|-------|------|-------|
| web_port | Web服务端口 | 8080 |
| web_host | Web服务主机地址 | 0.0.0.0 |

## 🔧 常见问题

### 1. 检测效果不佳

**问题**：YOLO检测不准确或漏检

**解决方案**：
- 检查YOLO模型是否正确加载
- 调整检测置信度阈值（降低阈值可提高召回率）
- 确认识别区域是否正确框选
- 检查视频质量和光线条件

### 2. 误报率高

**问题**：频繁触发误报

**解决方案**：
- 提高检测置信度阈值
- 调整警示灯连续检测帧数（增加帧数可减少误报）
- 检查门区域和警示灯区域是否标注准确
- 优化YOLO模型训练数据

### 3. 系统运行缓慢

**问题**：FPS很低，处理速度慢

**解决方案**：
- 降低检测帧率（如从30fps降到10fps）
- 使用GPU加速（如有条件）
- 减小识别区域范围
- 降低视频分辨率

### 4. 违规视频未保存

**问题**：检测到违规但视频未保存

**解决方案**：
- 检查存储路径是否有写入权限
- 检查磁盘空间是否充足
- 查看系统日志中的错误信息
- 确认缓冲区配置正确

### 5. Web界面无法访问

**问题**：浏览器无法打开监控页面

**解决方案**：
- 检查Web服务是否正常启动
- 确认端口8080未被占用
- 检查防火墙设置
- 尝试使用`127.0.0.1:8080`而非`localhost:8080`

### 6. 违规视频无法播放

**问题**：在违规记录页面点击播放视频时无法播放

**解决方案**：
- 确保视频文件存在于`data/violations/`目录中
- 检查浏览器控制台是否有错误信息
- 确认视频文件格式为MP4（H.264编码）
- 系统已支持HTTP Range请求，支持视频进度条拖动

**技术说明**：违规视频通过后端API（`/api/violations/video/<filename>`）提供流媒体服务，支持分段传输和在线播放。

## 🔗 API接口说明

### 监控控制API

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/monitor/start` | POST | 启动监控 |
| `/api/monitor/stop` | POST | 停止监控 |
| `/api/monitor/status` | GET | 获取监控状态 |
| `/api/monitor/video_feed` | GET | MJPEG视频流 |

### 违规记录API

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/violations/list` | GET | 获取违规记录列表 |
| `/api/violations/video/<filename>` | GET | 流媒体播放违规视频（支持Range请求） |

### 配置API

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/config` | GET | 获取系统配置 |
| `/api/config` | PUT | 更新系统配置 |
| `/api/system/gpu_status` | GET | 获取GPU状态 |

## 📊 性能优化建议

### 1. GPU加速

如果有NVIDIA GPU，安装CUDA和对应版本的PyTorch以启用GPU加速：

```bash
# 示例：安装支持CUDA 11.8的PyTorch
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu118
```

### 2. 减少检测帧率

对于非实时性要求不高的场景，可以降低检测帧率以提高系统稳定性：

编辑`config.json`：
```json
{
  "detection_fps": 5
}
```

### 3. 优化识别区域

- 只框选必要的区域，减少YOLO需要处理的像素数
- 避免包含过多无关背景

### 4. 调整缓冲区大小

根据内存情况调整缓冲区：

```json
{
  "buffer_duration": 10,
  "max_buffer_size_mb": 300
}
```

## 🤝 贡献指南

欢迎贡献代码！请遵循以下步骤：

1. Fork本项目
2. 创建特性分支：`git checkout -b feature/新功能`
3. 提交更改：`git commit -am '添加新功能'`
4. 推送到分支：`git push origin feature/新功能`
5. 提交Pull Request

## 📄 许可证

本项目基于MIT许可证开源。

## 📧 联系方式

如有问题或建议，请通过以下方式联系：

- 提交Issue：[GitHub Issues](https://github.com/yourusername/screenFinal/issues)
- 邮件：your.email@example.com

## 🙏 致谢

- [Ultralytics YOLO](https://github.com/ultralytics/ultralytics) - YOLO模型框架
- [DeepSORT](https://github.com/nwojke/deep_sort) - 多目标跟踪算法
- [Flask](https://flask.palletsprojects.com/) - Web框架
- [OpenCV](https://opencv.org/) - 计算机视觉库

---

**注意**：本系统仅供学习和研究使用，实际部署时请确保符合相关法律法规和隐私保护要求。
