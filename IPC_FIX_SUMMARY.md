# IPC通信修复总结

## 问题描述

用户报告: "我目前还是无法再开启监控后看到视频"

经过调试发现两个关键问题:
1. **IPC通信失败** - Worker进程无法发送状态报告到主进程
2. **统计API返回空数据** - `/api/monitor/stats` 返回 `{"channels": []}`

## 根本原因

### 主要问题: IPC队列未正确共享

**错误的设计:**
```python
# 主进程
ipc = IPCHandler(channel_id)
self.ipc_handlers[channel_id] = ipc

# Worker进程
self.ipc = IPCHandler(self.channel_id)  # 创建了新的队列对象!
```

在多进程环境中,如果主进程和Worker进程各自创建`IPCHandler`实例,它们会创建**不同的队列对象**,导致进程间通信失败。

**症状:**
- Worker日志显示: `状态报告失败: ` (异常信息为空)
- 主进程状态收集线程收不到任何消息
- 统计API返回空数组

### 次要问题: 共享内存形状不匹配

**错误日志:**
```
ValueError: could not broadcast input from array into shape (480,640,3)
```

**原因:**
- `IPCFrameBuffer`使用默认形状 (480, 640, 3)
- 实际视频形状是 (720, 1280, 3)

## 解决方案

### 1. 修复IPC队列共享机制

**文件:** [core/channel_worker.py](core/channel_worker.py:47-76)

**修改前:**
```python
def __init__(
    self,
    channel_config: ChannelConfig,
    common_config: MultiChannelSystemConfig,
    worker_id: int = 0
):
    # ...
    # IPC(在start()后创建,避免跨进程问题)
    self.ipc: Optional[IPCHandler] = None

def run(self):
    # ...
    # 1. 初始化IPC
    self.ipc = IPCHandler(self.channel_id)  # 错误: 创建了新队列
```

**修改后:**
```python
def __init__(
    self,
    channel_config: ChannelConfig,
    common_config: MultiChannelSystemConfig,
    worker_id: int = 0,
    ipc: Optional[IPCHandler] = None  # 接收IPC作为参数
):
    # ...
    # IPC(由主进程创建并传递,确保进程间共享)
    self.ipc = ipc

def run(self):
    # ...
    # 检查IPC是否已初始化
    if self.ipc is None:
        logger.error(f"IPC处理器未传递,无法继续")
        return
```

**文件:** [core/multi_process_manager.py](core/multi_process_manager.py:212-222)

**修改后:**
```python
# 创建IPC处理器(主进程创建,确保进程间共享)
ipc = IPCHandler(channel_id)
self.ipc_handlers[channel_id] = ipc

# 创建Worker进程,传递IPC处理器
worker = ChannelWorker(
    channel_config=channel_config,
    common_config=self.config.common,
    worker_id=len(self.workers) + 1,
    ipc=ipc  # 传递IPC处理器,确保进程间共享
)
```

### 2. 修复共享内存形状不匹配

**文件:** [core/ipc_handler.py](core/ipc_handler.py:121-157)

**实现:** 在`IPCFrameBuffer.put_frame()`中添加自动形状检测和重建逻辑:

```python
def put_frame(self, frame: np.ndarray):
    """
    放入帧到共享内存

    Args:
        frame: OpenCV帧(BGR格式)
    """
    # 如果形状不匹配,重新创建共享内存
    if frame.shape != self.shape:
        logger.info(f"帧形状变化: {self.shape} -> {frame.shape}, 重新创建共享内存")

        # 关闭旧的共享内存
        if hasattr(self, '_shm') and self._owned:
            self._shm.close()
            try:
                self._shm.unlink()
            except:
                pass

        # 更新形状
        self.shape = frame.shape
        self.nbytes = np.prod(self.shape) * np.dtype(self.dtype).itemsize

        # 创建新的共享内存
        self.shm_name = f"frame_buffer_{self.channel_id}"
        self._shm = multiprocessing.shared_memory.SharedMemory(
            name=self.shm_name,
            create=True,
            size=self.nbytes
        )
        self._owned = True

        # 创建numpy数组视图
        self._array = np.ndarray(self.shape, dtype=self.dtype, buffer=self._shm.buf)

    # 零拷贝: 直接写入共享内存
    np.copyto(self._array, frame)
```

### 3. 增强错误日志

**文件:** [core/ipc_handler.py](core/ipc_handler.py:225-241)

**修改前:**
```python
except Exception as e:
    logger.warning(f"状态报告失败: {e}")  # 异常信息为空
```

**修改后:**
```python
except Exception as e:
    import traceback
    logger.warning(f"状态报告失败: {type(e).__name__}: {e}\n{traceback.format_exc()}")
```

## 验证结果

### 修复前
```bash
$ curl http://127.0.0.1:8080/api/monitor/stats
{"channels": []}  # 空数组
```

**Worker日志:**
```
2026-01-16 21:41:50,450 - channel_1 - core.ipc_handler - WARNING - 状态报告失败:
```

### 修复后
```bash
$ curl http://127.0.0.1:8080/api/monitor/stats
{
    "channels": [
        {
            "channel_id": "channel_1",
            "is_running": true,
            "frame_count": 48,
            "violation_count": 0,
            "fps": 47.57,
            "last_update": 1768571078.447456,
            "error_count": 0,
            "last_error": null
        }
    ]
}
```

## 关键要点

### Python Multiprocessing 队列共享规则

1. **队列必须在主进程中创建**
2. **通过参数传递给子进程**
3. **子进程不能自己创建新的队列对象**

### 正确的模式
```python
# 主进程
queue = multiprocessing.Queue()
process = WorkerProcess(queue=queue)  # 传递队列
process.start()

# 子进程
class WorkerProcess(multiprocessing.Process):
    def __init__(self, queue):
        self.queue = queue  # 接收队列

    def run(self):
        self.queue.put(data)  # 使用接收到的队列
```

### 错误的模式
```python
# 子进程
class WorkerProcess(multiprocessing.Process):
    def run(self):
        self.queue = multiprocessing.Queue()  # 错误! 创建了新队列
        self.queue.put(data)  # 这个队列主进程无法访问
```

## 相关文件

- [core/channel_worker.py](core/channel_worker.py) - Worker进程实现
- [core/multi_process_manager.py](core/multi_process_manager.py) - 多进程管理器
- [core/ipc_handler.py](core/ipc_handler.py) - IPC处理器和共享内存

## 测试方法

创建测试脚本验证IPC通信: [test_ipc_status.py](test_ipc_status.py)

```bash
$ uv run python test_ipc_status.py
✅ IPC状态报告测试成功!
```

## 日期

修复日期: 2026-01-16
