# 智能安防违规检测系统 - 全流程说明

## 系统架构概览

本系统采用**多进程架构**，每个通道运行在独立的Python进程中，拥有独立的GIL和YOLO推理实例，实现真正的并行计算。

```
┌─────────────────────────────────────────────────────────────┐
│                        主进程 (协调者)                        │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  ┌──────────────────┐         ┌──────────────────┐         │
│  │ MultiProcess     │────────▶│  FastAPI Web     │         │
│  │ Manager          │         │  Server (8080)   │         │
│  │                  │◀────────│                  │         │
│  └──────────────────┘         └──────────────────┘         │
│         │                                                    │
│         │ 启动/监控/重启                                      │
│         │                                                    │
│         ▼                                                    │
│  ┌─────────────────────────────────────────────────────┐   │
│  │              Worker进程1 (channel_1)                 │   │
│  │  • 独立Python解释器                                   │   │
│  │  • 独立GIL                                           │   │
│  │  • 独立YOLO模型实例                                   │   │
│  └─────────────────────────────────────────────────────┘   │
│  ┌─────────────────────────────────────────────────────┐   │
│  │              Worker进程2 (channel_2)                 │   │
│  │  • 独立Python解释器                                   │   │
│  │  • 独立GIL                                           │   │
│  │  • 独立YOLO模型实例                                   │   │
│  └─────────────────────────────────────────────────────┘   │
│  └─────────────────────────────────────────────────────┘   │
│  ...                                                       │
│  ┌─────────────────────────────────────────────────────┐   │
│  │              Worker进程8 (channel_8)                 │   │
│  └─────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
```

---

## 一、系统启动流程

### 1.1 启动命令

```bash
# Windows
start_multi_channel.bat

# Linux/macOS
./start_multi_channel.sh

# 或直接运行
uv run python -m web.app
```

### 1.2 启动步骤

```
1. FastAPI Web Server 启动
   ├── 加载配置文件 (config_multi.json)
   ├── 初始化 MinIO 存储管理器
   ├── 初始化 RabbitMQ 发布器
   └── 启动 HTTP/WebSocket 服务 (端口 8080)

2. MultiProcessManager 初始化
   ├── 读取通道配置
   ├── 为每个通道创建 Worker 进程
   └── 启动进程监控器 (ProcessMonitor)

3. Worker 进程启动 (每个通道独立)
   ├── 初始化 VideoInput (视频源)
   ├── 初始化 YOLODetector (独立模型实例)
   ├── 初始化 ObjectTracker (DeepSORT)
   ├── 初始化 ViolationDetector (违规规则)
   ├── 初始化 VideoBuffer (循环缓冲区)
   ├── 初始化 RecordingManager (录制管理)
   ├── 初始化 WebRTCVideoTrack (视频推流)
   ├── 初始化 IPC Handler (进程间通信)
   └── 启动主处理循环
```

---

## 二、单帧处理流程 (每个Worker进程内部)

### 2.1 处理流程图

```
┌─────────────────────────────────────────────────────────────┐
│                    帧处理主循环 (24-30 FPS)                  │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  1️⃣ VideoInput - 读取视频帧                                  │
│     ├── 从摄像头/RTSP/视频文件读取帧                         │
│     ├── 获取时间戳 (time.time())                             │
│     └── 传递给下一阶段                                       │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  2️⃣ FrameRateController - 帧率控制                           │
│     ├── 视频文件: 高精度帧率控制                              │
│     │   └── 按原始帧率播放,使用time.sleep()精确控制          │
│     └── 摄像头/RTSP: 实时流处理                              │
│         └── 尽可能快处理,不限制帧率                          │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  3️⃣ YOLODetector - 目标检测                                  │
│     ├── 在检测区域运行YOLO推理                               │
│     ├── 返回检测结果:                                        │
│     │   ├── person (人员) - 类别ID: 0                        │
│     │   ├── door_open (门开启) - 类别ID: 1                   │
│     │   ├── warning_light (警示灯) - 类别ID: 2               │
│     │   ├── squat (违规动作) - 类别ID: 3                     │
│     │   └── door_out (门出口) - 类别ID: 4                    │
│     └── GPU加速: 自动使用CUDA                                │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  4️⃣ ObjectTracker - 多目标跟踪                               │
│     ├── 使用DeepSORT更新跟踪器                               │
│     ├── 为每个门创建DoorTracker:                             │
│     │   ├── 统计进入/离开人数                                │
│     │   ├── 判断移动方向 (通过轨迹分析)                       │
│     │   └── 追踪对象生命周期                                 │
│     └── 返回跟踪对象字典 {track_id: TrackedObject}          │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  5️⃣ ViolationDetector - 违规检测 (策略模式)                  │
│     ├── 对每个门评估所有启用的违规规则:                       │
│     │   ├── person_in_area - 区域有人规则                    │
│     │   ├── multi_person - 多人通行规则                      │
│     │   ├── squat - 违规动作规则                             │
│     │   ├── warning_light - 警示灯规则                       │
│     │   └── reverse_entry - 逆向闯入规则                     │
│     └── 返回违规事件列表                                      │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  6️⃣ VideoBuffer - 缓冲视频帧                                 │
│     ├── 添加当前帧到循环缓冲区                               │
│     ├── 维护最近N秒的帧 (默认5-10秒)                         │
│     └── 批处理优化: 减少10倍锁竞争                           │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  7️⃣ ViolationRecordingManager - 违规录制管理                │
│     ├── 检查是否有违规事件                                   │
│     ├── 如果有违规:                                           │
│     │   ├── 创建录制任务                                     │
│     │   ├── 延长录制时长 (duration秒)                        │
│     │   ├── 从VideoBuffer提取违规前后帧                      │
│     │   ├── 保存视频到本地 (降采样到25fps)                   │
│     │   ├── 上传到MinIO对象存储                              │
│     │   └── 发送RabbitMQ消息通知                             │
│     └── 合并连续违规到单个视频文件                           │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│  8️⃣ WebRTCVideoTrack - 视频推流                              │
│     ├── 检查 stream_active 标志                              │
│     ├── 如果激活:                                             │
│     │   ├── 绘制检测框和跟踪ID                               │
│     │   ├── 绘制违规标注                                     │
│     │   └── 推送到WebRTC流                                   │
│     └── 低延迟传输 (<100ms)                                  │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
                    ┌─────────┐
                    │ 返回步骤1 │
                    └─────────┘
```

---

## 三、违规检测流程详解

### 3.1 违规规则 (策略模式)

系统支持5种违规规则，每个规则独立实现：

```
ViolationDetector
    │
    ├── PersonInAreaRule (区域有人规则)
    │   ├── 检测区域内是否有人员
    │   ├── 超过阈值时长触发违规
    │   └── 配置参数: threshold_seconds
    │
    ├── MultiPersonRule (多人通行规则)
    │   ├── 检测同一门多人通过
    │   ├── 同时跟踪超过阈值人数触发违规
    │   └── 配置参数: max_persons
    │
    ├── SquatRule (违规动作规则)
    │   ├── 检测深蹲/蹲下动作
    │   ├── YOLO直接检测squat类别
    │   └── 配置参数: 无 (直接使用YOLO结果)
    │
    ├── WarningLightRule (警示灯规则)
    │   ├── 检测警示灯状态
    │   ├── YOLO直接检测warning_light类别
    │   └── 配置参数: 无 (直接使用YOLO结果)
    │
    └── ReverseEntryRule (逆向闯入规则)
        ├── 检测逆向进入行为
        ├── 通过DoorTracker判断移动方向
        ├── 需要door_out和door_open区域
        └── 配置参数: 无 (使用跟踪器统计)
```

### 3.2 违规处理流程

```
检测到违规事件
    │
    ▼
┌─────────────────────────────────────────────────────────────┐
│  ViolationRecordingManager                                   │
│  1. 检查是否有活动的录制任务                                 │
│  2. 如果没有: 创建新任务                                     │
│  3. 如果有: 延长录制时长 (duration秒)                        │
│  4. 合并连续违规到单个任务                                   │
└─────────────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────────────┐
│  VideoBuffer - 提取违规片段                                  │
│  1. 计算时间范围 (违规时间 - 缓冲时长) 到 (违规时间 + 延长时长)│
│  2. 按时间范围提取帧                                         │
│  3. 返回帧序列                                               │
└─────────────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────────────┐
│  保存视频到本地                                              │
│  1. 创建VideoWriter (ffmpeg编码器)                          │
│  2. 逐帧写入 (自动降采样到25fps)                             │
│  3. 保存到 data/violations/ 目录                            │
│  4. 生成文件名: channel_timestamp_violation.mp4             │
└─────────────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────────────┐
│  MinIOStorage - 上传到对象存储                               │
│  1. 连接MinIO服务器                                          │
│  2. 创建存储桶 (如不存在)                                    │
│  3. 上传视频文件                                             │
│  4. 添加元数据 (通道ID、违规类型、时间戳)                    │
│  5. 生成预签名URL (24小时有效期)                            │
│  6. 失败时降级运行 (不影响系统)                              │
└─────────────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────────────┐
│  RabbitMQPublisher - 发送消息通知                            │
│  1. 连接RabbitMQ服务器                                       │
│  2. 声明队列 (持久化)                                        │
│  3. 发布违规消息 (JSON格式)                                  │
│     {                                                        │
│       "channel_id": "channel_1",                             │
│       "violation_type": "multi_person",                     │
│       "timestamp": 1234567890.123,                           │
│       "video_url": "https://...",                            │
│       "metadata": {...}                                      │
│     }                                                        │
│  4. 失败时重试 (max_retries=3)                              │
│  5. 失败时降级运行 (不影响系统)                              │
└─────────────────────────────────────────────────────────────┘
```

---

## 四、进程间通信 (IPC)

### 4.1 通信机制

```
主进程
    │
    ├── multiprocessing.Queue (命令队列)
    │   └── 主进程 → Worker: 控制命令
    │       ├── START - 启动监控
    │       ├── STOP - 停止监控
    │       └── UPDATE_CONFIG - 更新配置
    │
    └── multiprocessing.Queue (状态队列)
        └── Worker → 主进程: 状态报告
            ├── fps - 处理帧率
            ├── frame_count - 处理帧数
            ├── violation_count - 违规计数
            └── health_status - 健康状态
```

### 4.2 进程监控

```
ProcessMonitor (主进程)
    │
    ├── 定期检查Worker进程健康状态
    ├── 如果Worker崩溃:
    │   ├── 记录错误日志
    │   ├── 自动重启Worker
    │   └── 最多重启3次
    └── 超过3次崩溃:
        └── 标记Worker为失败状态,不再重启
```

---

## 五、Web界面交互流程

### 5.1 用户访问

```
Web浏览器
    │
    ▼
http://localhost:8080
    │
    ▼
FastAPI Web Server
    │
    ├── GET /  - 返回主页面
    ├── GET /api/monitor/stats - 获取通道统计
    ├── GET /api/channel/{id}/webrtc - WebRTC信令
    └── GET /api/violations/list - 获取违规记录
```

### 5.2 WebRTC视频流

```
Worker进程                          Web浏览器
    │                                    │
    │  1. WebSocket握手                  │
    │◀──────────────────────────────────│
    │                                    │
    │  2. WebRTC offer                   │
    │◀──────────────────────────────────│
    │                                    │
    │  3. WebRTC answer                  │
    │──────────────────────────────────▶│
    │                                    │
    │  4. 实时视频流 (H.264)             │
    │──────────────────────────────────▶│
    │  (标注后的检测框、跟踪ID)           │
    │                                    │
    └── 低延迟 (<100ms) ─────────────────┘
```

### 5.3 控制命令

```
用户操作                              FastAPI Server          MultiProcessManager
    │                                      │                         │
    │ 点击"启动监控"按钮                     │                         │
    │─────────────────────────────────────▶│                         │
    │                                      │ POST /api/monitor/start  │
    │                                      │─────────────────────────▶│
    │                                      │                         │ 启动所有Worker
    │                                      │                         │ 通过IPC发送START命令
    │                                      │◀────────────────────────│
    │ 200 OK                               │                         │
    │◀─────────────────────────────────────│                         │
    │                                      │                         │
    │ 显示实时统计信息                      │                         │
    │◀─────────────────────────────────────│                         │
    │ (FPS、帧数、违规计数)                 │                         │
```

---

## 六、性能优化策略

### 6.1 多进程架构优势

```
传统多线程架构:
    └── 所有线程共享GIL → YOLO推理串行化 → GPU利用率低

多进程架构 (本系统):
    └── 每个进程独立GIL → YOLO推理真正并行 → GPU利用率提升8倍

性能对比 (8路通道):
    多线程:  总FPS = 10 (所有通道共享)
    多进程:  总FPS = 80 (8 × 10, 每通道独立)
```

### 6.2 按需推流优化

```
stream_active标志:
    ├── true  - 绘制标注 + WebRTC推流 (消耗更多CPU)
    └── false - 跳过绘制 + 不推流 (节省性能)

建议: 关闭不需要查看的通道的stream_active
```

### 6.3 批处理优化

```
VideoBuffer批处理:
    ├── 批处理大小: 10帧
    ├── 减少10倍锁竞争
    └── 提升并发性能
```

### 6.4 帧率控制优化

```
Windows系统:
    ├── 设置1ms计时器精度
    ├── timeBeginPeriod(1)
    └── 提升帧率控制精度

视频文件:
    ├── 高精度帧率控制
    └── 严格按照原始帧率播放

摄像头/RTSP:
    ├── 实时流处理
    └── 尽可能快处理
```

---

## 七、关键代码位置

### 7.1 核心模块

| 模块 | 文件路径 | 功能描述 |
|-----|---------|---------|
| MultiProcessManager | [core/multi_process_manager.py](../core/multi_process_manager.py) | 进程管理器 |
| ChannelWorker | [core/channel_worker.py](../core/channel_worker.py) | Worker进程 |
| VideoInput | [core/video_input.py](../core/video_input.py) | 视频输入处理 |
| YOLODetector | [core/detector.py](../core/detector.py) | YOLO检测器 |
| ObjectTracker | [core/tracker.py](../core/tracker.py) | DeepSORT跟踪器 |
| ViolationDetector | [core/violation_detector.py](../core/violation_detector.py) | 违规检测器 |
| VideoBuffer | [core/video_buffer.py](../core/video_buffer.py) | 视频缓冲区 |
| RecordingManager | [core/violation_recording_manager.py](../core/violation_recording_manager.py) | 录制管理器 |
| FrameRateController | [core/frame_rate_controller.py](../core/frame_rate_controller.py) | 帧率控制器 |
| WebRTCVideoTrack | [core/webrtc_video_track.py](../core/webrtc_video_track.py) | WebRTC视频流 |
| IpcHandler | [core/ipc_handler.py](../core/ipc_handler.py) | 进程间通信 |
| MinIOStorage | [storage/minio_storage.py](../storage/minio_storage.py) | MinIO存储管理 |
| RabbitMQPublisher | [storage/rabbitmq_publisher.py](../storage/rabbitmq_publisher.py) | RabbitMQ发布器 |
| WebApp | [web/app.py](../web/app.py) | FastAPI应用 |

### 7.2 违规规则

| 规则 | 文件路径 | 功能描述 |
|-----|---------|---------|
| PersonInAreaRule | [rules/person_in_area_rule.py](../rules/person_in_area_rule.py) | 区域有人规则 |
| MultiPersonRule | [rules/multi_person_rule.py](../rules/multi_person_rule.py) | 多人通行规则 |
| SquatRule | [rules/squat_rule.py](../rules/squat_rule.py) | 违规动作规则 |
| WarningLightRule | [rules/warning_light_rule.py](../rules/warning_light_rule.py) | 警示灯规则 |
| ReverseEntryRule | [rules/reverse_entry_rule.py](../rules/reverse_entry_rule.py) | 逆向闯入规则 |

### 7.3 配置管理

| 模块 | 文件路径 | 功能描述 |
|-----|---------|---------|
| MultiChannelConfig | [config/multi_channel_config.py](../config/multi_channel_config.py) | 配置Pydantic模型 |
| ConfigManager | [config/multi_channel_config_manager.py](../config/multi_channel_config_manager.py) | 配置管理器 |
| Settings | [config/settings.py](../config/settings.py) | 环境变量配置 |

---

## 八、数据流完整示例

### 场景: 监控到多人通行违规

```
时间轴: 10:00:00.000

┌─────────────────────────────────────────────────────────────┐
│ Worker进程1 (channel_1 - 前门监控)                           │
└─────────────────────────────────────────────────────────────┘

1. VideoInput: 读取视频帧 #12345
   ├── 来源: RTSP流
   └── 时间戳: 10:00:00.000

2. YOLODetector: 检测到3个person
   ├── person_1: 置信度0.92, 位置[100,200,300,400]
   ├── person_2: 置信度0.87, 位置[320,210,520,410]
   └── person_3: 置信度0.79, 位置[540,220,740,420]

3. ObjectTracker: 更新跟踪器
   ├── track_1: 进入门door_01 (从左侧进入)
   ├── track_2: 进入门door_01 (从左侧进入)
   └── track_3: 进入门door_01 (从左侧进入)

4. ViolationDetector: 评估规则
   ├── PersonInAreaRule: 通过 (区域允许有人)
   ├── MultiPersonRule: ❌ 违规! 同时3人通过 (阈值2人)
   ├── SquatRule: 通过 (无深蹲动作)
   ├── WarningLightRule: 通过 (警示灯关闭)
   └── ReverseEntryRule: 通过 (正向进入)

5. VideoBuffer: 缓冲当前帧
   └── 添加到循环缓冲区 (保留最近5秒)

6. ViolationRecordingManager: 处理违规
   ├── 创建录制任务: "channel_1_100000_multi_person.mp4"
   ├── 延长录制时长: 10秒
   └── 标记违规事件

7. WebRTCVideoTrack: 推送视频
   ├── 绘制3个person检测框 (绿色)
   ├── 绘制3个track_id (黄色)
   ├── 绘制door_01区域 (蓝色)
   ├── 绘制违规标注 (红色"多人通行违规!")
   └── 推送到WebRTC流

8. IpcHandler: 报告状态到主进程
   ├── fps: 28
   ├── frame_count: 12345
   └── violation_count: 1

9. 10秒后: 录制完成
   ├── 从VideoBuffer提取: 9:59:55 ~ 10:00:10 (15秒)
   ├── 保存到本地: data/violations/...
   ├── 上传到MinIO: bucket="violations"
   ├── 生成URL: https://minio.example.com/violations/...
   └── 发送RabbitMQ消息:
       {
         "channel_id": "channel_1",
         "channel_name": "前门监控",
         "violation_type": "multi_person",
         "violation_desc": "多人通行违规",
         "timestamp": "2025-01-26T10:00:00Z",
         "video_url": "https://...",
         "metadata": {
           "door_id": "door_01",
           "person_count": 3,
           "max_allowed": 2
         }
       }

10. 用户在Web界面查看:
    ├── 实时看到违规标注
    ├── 违规记录列表新增一条
    └── 点击播放违规视频
```

---

## 九、故障处理机制

### 9.1 Worker进程崩溃

```
Worker进程崩溃
    │
    ▼
ProcessMonitor检测到
    │
    ├── 记录错误日志
    ├── 检查重启次数
    ├── 如果 < 3次:
    │   ├── 自动重启Worker
    │   └── 重启次数 +1
    └── 如果 >= 3次:
        ├── 标记Worker为失败状态
        └── 不再重启
```

### 9.2 MinIO连接失败

```
MinIO上传失败
    │
    ▼
捕获异常
    │
    ├── 记录警告日志 (不中断系统)
    ├── 视频仍保存在本地
    └── 系统继续运行 (降级模式)
```

### 9.3 RabbitMQ连接失败

```
RabbitMQ发送失败
    │
    ▼
捕获异常
    │
    ├── 记录警告日志 (不中断系统)
    ├── 重试3次 (间隔2秒)
    └── 系统继续运行 (降级模式)
```

---

## 十、总结

本系统是一个高性能的智能安防违规检测系统，核心特点:

1. **多进程架构**: 每个通道独立进程,真正并行计算,GPU利用率提升8倍
2. **分层设计**: 清晰的模块划分,易于维护和扩展
3. **策略模式**: 灵活的违规规则系统,易于添加新规则
4. **高性能优化**: 批处理、按需推流、高精度帧率控制
5. **容错机制**: 自动重启、降级运行,系统稳定性高
6. **实时监控**: WebRTC低延迟推流,实时查看监控画面
7. **可扩展性**: 支持最多8路通道同时监控

---

**相关文档:**
- [多进程架构设计](MULTIPROCESS_DESIGN.md)
- [测试记录](TESTING_RECORD.md)
- [项目说明](README.md)
- [系统流程图](system_flow.excalidraw)
