# 多进程架构设计方案

## 📋 架构升级概述

### 当前架构(线程池)
```
主进程 (Python GIL限制)
├── ThreadPoolExecutor (max_workers=8)
│   ├── Worker Thread 1 → Channel 1 (YOLO推理)
│   ├── Worker Thread 2 → Channel 2 (YOLO推理)
│   ├── ...
│   └── Worker Thread 8 → Channel 8 (YOLO推理)
└── FastAPI Web Server
```

**问题:**
- Python GIL导致同一时刻只有一个线程执行Python字节码
- GPU资源无法充分利用,8路通道串行等待YOLO推理
- 实测性能: 8路通道每路仅5fps

### 目标架构(多进程)
```
主进程 (协调者)
├── WebRTC信令服务器
├── 进程管理器
└── 共享内存/消息队列

Worker Process 1  → Channel 1 (独立Python解释器)
Worker Process 2  → Channel 2 (独立Python解释器)
...
Worker Process 8  → Channel 8 (独立Python解释器)

每个Worker进程:
├── 独立的GIL (互不影响)
├── 独立的YOLO推理实例
├── VideoStreamTrack (WebRTC)
└── 进程间通信接口
```

**优势:**
- ✅ 每个进程有独立的GIL,真正并行执行
- ✅ 8路YOLO推理可同时进行,GPU利用率提升8倍
- ✅ 预期性能: 8路通道每路30fps(GPU模式)

## 🏗️ 核心设计

### 1. 进程架构

#### 主进程 (Main Process)
**职责:**
- 启动和管理8个Worker进程
- 运行FastAPI Web服务器
- WebRTC信令协商
- 监控Worker进程健康状态
- 进程崩溃自动重启

**关键模块:**
```python
# core/multi_process_manager.py
class MultiProcessManager:
    def __init__(self, config):
        self.workers = {}  # {channel_id: WorkerProcess}
        self.shared_state = multiprocessing.Manager()  # 共享状态

    def start_all_workers(self):
        """启动所有Worker进程"""

    def restart_worker(self, channel_id):
        """重启崩溃的Worker"""

    def stop_all_workers(self):
        """优雅关闭所有Worker"""
```

#### Worker进程 (Worker Process)
**职责:**
- 独立运行一路视频流的完整处理流程
- 视频采集 → YOLO推理 → 绘制检测框 → WebRTC推流
- 通过进程间通信报告状态

**关键模块:**
```python
# core/channel_worker.py
class ChannelWorker(multiprocessing.Process):
    def __init__(self, channel_config, common_config, ipc_queue):
        super().__init__()
        self.channel_config = channel_config
        self.common_config = common_config
        self.ipc_queue = ipc_queue  # 进程间通信队列

    def run(self):
        """Worker进程主循环"""
        # 1. 初始化YOLO检测器
        # 2. 创建VideoStreamTrack
        # 3. 启动视频处理循环
        pass
```

### 2. 帧率控制策略

#### 场景A: 本地视频文件 (高精度帧率控制)

**要求:** 严格按照原始视频帧率播放(如57fps),不能忽快忽慢

**实现:**
```python
# core/frame_rate_controller.py
import time
import ctypes
import threading

class HighPrecisionFrameController:
    """高精度帧率控制器 - 用于本地视频文件"""

    def __init__(self, target_fps: float):
        self.target_fps = target_fps
        self.frame_interval = 1.0 / target_fps
        self.next_frame_time = None

        # Windows: 设置系统计时器精度为1ms
        if sys.platform == 'win32':
            ctypes.windll.winmm.timeBeginPeriod(1)

    def start(self):
        """开始帧率控制"""
        self.next_frame_time = time.perf_counter()

    def wait_for_next_frame(self):
        """等待到下一帧应该发送的时间"""
        now = time.perf_counter()
        remaining = self.next_frame_time - now

        # Windows优化: 休眠 + 忙等待组合
        if sys.platform == 'win32':
            if remaining > 0.002:  # > 2ms
                # 先休眠剩余时间-1ms
                time.sleep(max(0, remaining - 0.001))
            # 最后2ms使用忙等待,消除误差
            while time.perf_counter() < self.next_frame_time:
                pass
        else:
            # Linux/macOS: 直接休眠
            if remaining > 0:
                time.sleep(remaining)

        # 更新下一帧时间
        self.next_frame_time += self.frame_interval
```

**使用示例:**
```python
# 在Worker进程的视频循环中
controller = HighPrecisionFrameController(target_fps=video_fps)
controller.start()

while True:
    # 1. 读取帧
    frame = video_input.read_frame()

    # 2. YOLO推理
    detections = detector.detect(frame)

    # 3. 绘制和推流
    annotated = draw_detections(frame, detections)
    webrtc_track.send_frame(annotated)

    # 4. 精确控制帧率
    controller.wait_for_next_frame()
```

#### 场景B: 实时摄像头 (最新帧优先)

**要求:** 低延迟优先,不强求固定帧率,跟随摄像头节奏

**实现:**
```python
# core/realtime_frame_handler.py
class RealtimeFrameHandler:
    """实时帧处理器 - 用于摄像头/RTSP流"""

    def __init__(self):
        self.last_frame_time = None

    def process_frame(self, frame, detector, track):
        """尽快处理并发送帧"""
        # 1. 使用真实时间戳作为pts
        current_time = time.time()

        # 2. YOLO推理
        detections = detector.detect(frame)

        # 3. 绘制和推流(带时间戳)
        annotated = draw_detections(frame, detections)
        track.send_frame(annotated, pts=current_time)

        # 不使用sleep,立即进入下一帧
```

**丢帧策略:**
```python
# 在Worker进程中
frame_queue = queue.Queue(maxsize=1)  # 只保留最新帧

while True:
    ret, frame = capture.read()
    if ret:
        if frame_queue.full():
            frame_queue.get_nowait()  # 丢弃旧帧
        frame_queue.put_nowait(frame)

    # 从队列取最新帧处理
    latest_frame = frame_queue.get()
    handler.process_frame(latest_frame, detector, track)
```

### 3. WebRTC VideoStreamTrack

#### 自定义VideoStreamTrack

```python
# core/webrtc_video_track.py
from aiortc import MediaStreamTrack
from av import VideoFrame

class YOLOVideoStreamTrack(MediaStreamTrack):
    """YOLO检测视频流Track - WebRTC"""

    kind = "video"

    def __init__(self, channel_id, frame_source):
        super().__init__()
        self.channel_id = channel_id
        self.frame_source = frame_source  # 帧数据源

    async def recv(self):
        """WebRTC接收帧的回调"""
        pts, time_base = await self.next_timestamp()

        # 从帧源获取最新帧(已标注)
        frame = await self.frame_source.get_frame()

        # 转换为VideoFrame
        video_frame = VideoFrame.from_ndarray(frame, format="bgr24")
        video_frame.pts = pts
        video_frame.time_base = time_base

        return video_frame
```

#### 帧数据源接口

```python
# core/frame_source.py
class AsyncFrameSource:
    """异步帧数据源 - 连接视频处理和WebRTC"""

    def __init__(self):
        self.frame_queue = asyncio.Queue(maxsize=1)  # 只保留最新帧

    async def put_frame(self, frame: np.ndarray):
        """放入新帧(非阻塞)"""
        if self.frame_queue.full():
            await self.frame_queue.get()  # 丢弃旧帧
        await self.frame_queue.put(frame)

    async def get_frame(self) -> np.ndarray:
        """获取最新帧(阻塞)"""
        return await self.frame_queue.get()
```

### 4. 进程间通信 (IPC)

#### 方案选择: 共享内存 + 队列

**原因:**
- 共享内存: 用于传输视频帧数据(避免序列化开销)
- Queue: 用于传输控制消息和状态

**实现:**

```python
# core/ipc_handler.py
class IPCHandler:
    """进程间通信处理器"""

    def __init__(self):
        # 共享内存: 存储当前帧(每个通道一个)
        self.shared_frames = {}  # {channel_id: SharedMemory}

        # 队列: 传输状态和控制消息
        self.status_queue = multiprocessing.Queue()
        self.control_queue = multiprocessing.Queue()

    def share_frame(self, channel_id: str, frame: np.ndarray):
        """将帧写入共享内存"""
        pass

    def get_frame(self, channel_id: str) -> np.ndarray:
        """从共享内存读取帧"""
        pass

    def report_status(self, channel_id: str, status: dict):
        """Worker报告状态到主进程"""
        self.status_queue.put({
            'channel_id': channel_id,
            'timestamp': time.time(),
            'stats': status
        })

    def send_control(self, channel_id: str, command: str):
        """主进程发送控制命令到Worker"""
        self.control_queue.put({
            'channel_id': channel_id,
            'command': command
        })
```

### 5. 异常处理和进程监控

#### 健康检查机制

```python
# core/process_monitor.py
class ProcessMonitor:
    """进程健康监控器"""

    def __init__(self, max_restart_attempts=3):
        self.restart_attempts = {}  # {channel_id: count}
        self.max_restart_attempts = max_restart_attempts

    def monitor_workers(self, workers: Dict[str, ChannelWorker]):
        """监控Worker进程健康"""
        while True:
            for channel_id, worker in workers.items():
                if not worker.is_alive():
                    logger.error(f"检测到Worker {channel_id} 崩溃")
                    self.handle_crashed_worker(channel_id, worker)

            time.sleep(1)  # 每秒检查一次

    def handle_crashed_worker(self, channel_id: str, worker: ChannelWorker):
        """处理崩溃的Worker"""
        # 检查重启次数
        attempts = self.restart_attempts.get(channel_id, 0)

        if attempts >= self.max_restart_attempts:
            logger.critical(f"Worker {channel_id} 重启次数过多,放弃重启")
            return

        # 重启Worker
        logger.info(f"正在重启Worker {channel_id} (第{attempts+1}次)")
        worker.restart()
        self.restart_attempts[channel_id] = attempts + 1
```

#### 异常捕获和日志

```python
# 在ChannelWorker.run()中
def run(self):
    try:
        # 初始化
        self._initialize_components()

        # 主循环
        while self.is_running:
            self._process_frame()

    except Exception as e:
        logger.error(f"Worker {self.channel_id} 异常: {e}", exc_info=True)
        # 通过IPC报告异常到主进程
        self.ipc_queue.put({
            'type': 'error',
            'channel_id': self.channel_id,
            'message': str(e),
            'traceback': traceback.format_exc()
        })
        raise  # 进程退出,触发监控重启
    finally:
        # 清理资源
        self._cleanup()
```

## 📦 依赖更新

### 新增依赖

```toml
# pyproject.toml
dependencies = [
    # ... 现有依赖 ...

    # WebRTC
    "aiortc>=1.6.0",           # WebRTC库
    "av>=12.0.0",              # 音视频编解码

    # 进程间通信
    "multiprocessing-shared-memory>=0.1.0",

    # 帧率控制
    "perf_counter>=1.0.0",
]
```

## 🔄 迁移计划

### 阶段1: 基础框架 (第1-2周)
- [ ] 创建`ChannelWorker`进程类
- [ ] 实现`MultiProcessManager`进程管理器
- [ ] 实现进程间通信(IPC)机制
- [ ] 添加进程监控和自动重启

### 阶段2: 帧率控制 (第3周)
- [ ] 实现`HighPrecisionFrameController`(本地视频)
- [ ] 实现`RealtimeFrameHandler`(摄像头)
- [ ] 添加Windows计时器精度优化

### 阶段3: WebRTC集成 (第4周)
- [ ] 实现`YOLOVideoStreamTrack`
- [ ] 实现`AsyncFrameSource`
- [ ] 集成aiortc到Worker进程

### 阶段4: 测试和优化 (第5周)
- [ ] 单进程功能测试
- [ ] 8进程并发测试
- [ ] 性能基准测试
- [ ] 内存和GPU优化

## 🧪 测试策略

### 单元测试
```python
# tests/test_frame_controller.py
def test_high_precision_controller():
    """测试高精度帧率控制器"""
    controller = HighPrecisionFrameController(target_fps=57.0)
    # 测试实际帧率误差<1%
    pass

# tests/test_webrtc_track.py
def test_video_stream_track():
    """测试WebRTC Track"""
    track = YOLOVideoStreamTrack(channel_id="test")
    # 测试帧接收和pts计算
    pass
```

### 集成测试
```python
# tests/test_multi_process.py
def test_8_channels_concurrent():
    """测试8路通道并发"""
    manager = MultiProcessManager(config_8_channels)
    manager.start_all_workers()

    # 运行10分钟,监控:
    # - 每路通道的实际fps
    # - GPU利用率
    # - 进程崩溃和重启次数
    # - 内存占用
```

### 性能测试
```bash
# 测试场景1: 本地视频(57fps)
python main_multi.py test --video test_57fps.mp4 --channels 8

# 测试场景2: USB摄像头
python main_multi.py test --camera 0 --channels 8

# 测试场景3: RTSP流
python main_multi.py test --rtsp rtsp://... --channels 8
```

## 📊 预期性能提升

### 当前性能(线程池)
- 2路通道: ~15fps/路
- 4路通道: ~10fps/路
- 8路通道: ~5fps/路 ❌

### 目标性能(多进程)
- 2路通道: ~50fps/路
- 4路通道: ~45fps/路
- 8路通道: ~30fps/路 ✅

**提升倍数: 6x**

## ⚠️ 注意事项

### 1. GPU资源竞争
**问题:** 8个进程同时调用GPU可能导致OOM

**解决方案:**
- 使用CUDA流(CUDA Stream)管理GPU任务队列
- 设置YOLO batch size=1,降低显存占用
- 监控GPU显存使用,超限时动态降低分辨率

### 2. 内存占用
**问题:** 8个独立进程,内存占用8倍

**解决方案:**
- 共享YOLO模型权重(使用CUDA IPC)
- 及时释放不需要的变量
- 设置进程内存限制(避免OOM)

### 3. WebRTC连接数
**问题:** 8个独立的PeerConnection消耗资源

**解决方案:**
- 考虑使用SFU(Selective Forwarding Unit)架构
- 或使用共享内存将帧传给主进程,统一推流

### 4. 调试难度
**问题:** 多进程调试比单线程复杂

**解决方案:**
- 每个Worker进程独立日志文件
- 使用multiprocessing.log_to_stderr()
- 集中式日志收集系统

## 🎯 实施优先级

### P0 (必须)
- [x] 多进程架构设计
- [ ] ChannelWorker实现
- [ ] 进程间通信
- [ ] 异常处理和重启

### P1 (重要)
- [ ] 高精度帧率控制
- [ ] WebRTC VideoStreamTrack
- [ ] 性能测试

### P2 (优化)
- [ ] GPU显存优化
- [ ] 内存共享优化
- [ ] 日志系统增强

---

**文档版本:** v1.0
**创建日期:** 2025-01-09
**最后更新:** 2025-01-09
