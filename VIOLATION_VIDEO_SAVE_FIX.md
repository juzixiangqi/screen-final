# 违规视频保存功能修复总结

## 🔍 问题诊断

### 症状
- 违规检测正常工作(日志显示"逆向闯入违规")
- 录制任务正常完成(日志显示"违规录制任务完成: VRT_xxx, 包含1次违规")
- **但MinIO和RabbitMQ没有违规视频**
- 前端无法播放违规视频

### 根本原因分析

通过日志分析和代码审查发现了3个关键问题:

#### 问题1: RecordingTask类缺少output_path属性
**文件**: [core/violation_recording_manager.py:16-27](core/violation_recording_manager.py#L16-L27)

**原代码**:
```python
@dataclass
class RecordingTask:
    task_id: str
    door_id: str
    start_timestamp: float
    end_timestamp: float
    violation_types: List[str] = field(default_factory=list)
    violation_count: int = 0
    created_time: datetime = field(default_factory=datetime.now)
    is_active: bool = True
    # ❌ 缺少 output_path 属性!
```

**问题**:
- 类定义中没有 `output_path` 字段
- channel_worker.py 第352行尝试访问 `completed_task.output_path` → AttributeError
- 导致后续IPC消息无法正常发送

**修复**:
```python
@dataclass
class RecordingTask:
    task_id: str
    door_id: str
    start_timestamp: float
    end_timestamp: float
    violation_types: List[str] = field(default_factory=list)
    violation_count: int = 0
    created_time: datetime = field(default_factory=datetime.now)
    is_active: bool = True
    output_path: Optional[str] = None  # ✅ 添加output_path属性
```

#### 问题2: ViolationRecordingManager缺少视频保存逻辑
**文件**: [core/violation_recording_manager.py:100-122](core/violation_recording_manager.py#L100-L122)

**原代码**:
```python
def __init__(self):
    self._active_tasks: Dict[str, RecordingTask] = {}
    self._pending_save_tasks: List[RecordingTask] = {}
    self._lock = threading.Lock()
    self._task_counter = 0
    # ❌ 没有buffer_manager引用!
```

**问题**:
- ViolationRecordingManager 没有保存视频文件的能力
- 没有引用 BufferManager 来获取视频帧
- 任务完成后只返回 RecordingTask 对象,不保存视频

**修复**:

**1. 修改构造函数**:
```python
def __init__(self, buffer_manager: Optional['BufferManager'] = None):
    self._active_tasks: Dict[str, RecordingTask] = {}
    self._pending_save_tasks: List[RecordingTask] = []
    self._lock = threading.Lock()
    self._task_counter = 0
    self.buffer_manager = buffer_manager  # ✅ 添加buffer_manager引用
```

**2. 添加视频保存方法**:
```python
def _save_task_video(self, task: RecordingTask) -> Optional[str]:
    """保存任务对应的视频文件"""
    if not self.buffer_manager:
        return None

    # 从缓冲区获取时间范围内的帧
    pre_buffer = 1.0
    post_buffer = 1.0
    frames = self.buffer_manager.get_frames_around_timestamp(
        task.start_timestamp,
        pre_seconds=pre_buffer,
        post_seconds=(task.end_timestamp - task.start_timestamp + post_buffer)
    )

    if not frames:
        return None

    # 保存视频文件
    violation_type = task.get_primary_violation_type()
    output_path = self.buffer_manager.save_violation_with_timestamp_async(
        door_id=task.door_id,
        violation_type=violation_type,
        target_timestamp=task.start_timestamp,
        pre_seconds=pre_buffer,
        post_seconds=(task.end_timestamp - task.start_timestamp + post_buffer)
    )

    return output_path
```

**3. 在任务完成时自动保存**:
```python
def check_and_complete_tasks(self, current_timestamp: float) -> List[RecordingTask]:
    completed_tasks = []

    with self._lock:
        for door_id, task in list(self._active_tasks.items()):
            if task.is_active and current_timestamp > task.end_timestamp:
                task.is_active = False

                # ✅ 保存视频文件
                if self.buffer_manager:
                    output_path = self._save_task_video(task)
                    task.output_path = output_path

                completed_tasks.append(task)
                del self._active_tasks[door_id]

    return completed_tasks
```

#### 问题3: ChannelWorker未传递buffer_manager
**文件**: [core/channel_worker.py:219-222](core/channel_worker.py#L219-L222)

**原代码**:
```python
# 6. 初始化录制管理器
logger.info(f"[6/7] 初始化录制管理器...")
self.recording_manager = ViolationRecordingManager()
# ❌ 没有传递buffer_manager参数!
```

**问题**:
- ViolationRecordingManager 初始化时没有接收 buffer_manager
- 导致 `self.buffer_manager` 为 None
- `_save_task_video()` 方法无法工作

**修复**:
```python
# 6. 初始化录制管理器
logger.info(f"[6/7] 初始化录制管理器...")
self.recording_manager = ViolationRecordingManager(buffer_manager=self.buffer_manager)
# ✅ 正确传递buffer_manager
```

## ✅ 修复后的流程

### 完整违规处理流程

```
1. 违规检测
   ↓
2. ViolationDetector.check_violations() → 返回ViolationEvent
   ↓
3. ChannelWorker主循环 → 调用 recording_manager.on_violation_detected()
   ↓
4. ViolationRecordingManager.on_violation_detected()
   - 如果是新任务 → 创建 RecordingTask
   - 如果任务已结束 → 调用 _save_task_video() 保存视频
   - 设置 task.output_path = 保存的文件路径
   - 返回 completed_task
   ↓
5. ChannelWorker接收completed_task
   - 验证 output_path 不为 None
   - 发送IPC消息 (类型: 'violation_event_file')
   - 包含 video_path 字段
   ↓
6. MultiProcessManager接收IPC消息
   - 读取视频文件
   - 调用 storage_manager.handle_violation_event()
   ↓
7. StorageManager
   - 上传到MinIO → 成功日志
   - 发送RabbitMQ消息 → 成功日志
```

## 📝 修改文件列表

### 核心修复

1. **[core/violation_recording_manager.py](core/violation_recording_manager.py)**
   - 第16-27行: RecordingTask类添加 `output_path` 属性
   - 第100-122行: 构造函数添加 `buffer_manager` 参数
   - 第172-189行: `on_violation_detected()` 添加视频保存逻辑
   - 第205-248行: `check_and_complete_tasks()` 添加视频保存逻辑
   - 第250-301行: 新增 `_save_task_video()` 方法

2. **[core/channel_worker.py](core/channel_worker.py)**
   - 第219-222行: 传递 `buffer_manager` 参数到 ViolationRecordingManager

### 已有修复(之前的会话)

3. **[rules/reverse_entry_rule.py](rules/reverse_entry_rule.py)** - 修复OUTGOING状态判定逻辑
4. **[core/channel_worker.py](core/channel_worker.py)** - 添加door_area到context
5. **[core/multi_process_manager.py](core/multi_process_manager.py)** - 添加violation_event_file消息处理
6. **[web/templates/monitor_multi.html](web/templates/monitor_multi.html)** - 修复前端自动激活
7. **[core/ipc_handler.py](core/ipc_handler.py)** - 修复Windows共享内存类型错误

## 🧪 验证方法

### 测试脚本
运行测试脚本验证修复:
```bash
python test_violation_video_save.py
```

预期输出:
```
✅ 所有测试通过!
1. ✅ RecordingTask类已添加output_path属性
2. ✅ ViolationRecordingManager接收buffer_manager参数
3. ✅ ViolationRecordingManager在任务完成时自动保存视频
4. ✅ ChannelWorker正确传递buffer_manager到RecordingManager
5. ✅ IPC消息使用violation_event_file类型和output_path
```

### 实际运行测试

1. **启动系统**:
   ```bash
   uv run python -m web.app
   ```

2. **访问Web界面**:
   ```
   http://localhost:8080
   ```

3. **检查违规视频文件**:
   ```bash
   ls -lh data/violations/
   # 应该看到新创建的视频文件,例如:
   # RE_channel_1_20260117_020525_123.mp4
   ```

4. **检查日志**:
   ```bash
   tail -f *.log | grep -E "(违规视频|violation_event_file|MinIO|RabbitMQ)"
   ```

   预期日志输出:
   ```
   INFO - 任务VRT_20260117_020525_0001: 从缓冲区获取到267帧
   INFO - ✅ 任务VRT_20260117_020525_0001: 视频保存成功: RE_channel_1_20260117_020525_123.mp4
   INFO - 违规录制任务完成: VRT_20260117_020525_0001, 包含1次违规
   INFO - 违规视频已保存到本地: RE_channel_1_20260117_020525_123.mp4
   INFO - ✅ 违规事件已通知主进程(文件路径方式): RE_channel_1_20260117_020525_123.mp4
   INFO - 🔔 收到违规事件(文件路径): channel_1
   INFO - ✅ 从文件读取到 267 帧
   INFO - 违规视频已上传到MinIO: http://localhost:9000/violations/...
   INFO - RabbitMQ消息已发送
   ```

5. **检查MinIO**:
   - 访问: `http://localhost:9001`
   - 登录: admin / adminpassword
   - 存储桶: violations
   - 应该能看到新上传的视频文件

6. **检查RabbitMQ**:
   - 访问: `http://localhost:15672`
   - 登录: admin / adminpassword
   - 队列: violations
   - 应该能看到新消息

## 🎉 总结

### 修复的问题

1. ✅ **RecordingTask类添加output_path属性** - 解决AttributeError
2. ✅ **ViolationRecordingManager添加视频保存逻辑** - 自动保存违规视频
3. ✅ **ChannelWorker正确传递buffer_manager** - 确保视频保存功能可用
4. ✅ **IPC消息使用文件路径方式** - 避免队列溢出

### 预期结果

- 违规视频自动保存到 `data/violations/` 目录
- 视频文件名格式: `{违规类型前缀}_{通道ID}_{时间戳}.mp4`
- MinIO成功上传视频文件
- RabbitMQ成功发送违规通知
- 前端可以正常播放违规视频

### 注意事项

1. **视频文件路径**: 违规视频保存在 `data/violations/` 目录
2. **MinIO连接**: 确保MinIO服务已启动
3. **RabbitMQ连接**: 确保RabbitMQ服务已启动
4. **异步保存**: 视频保存使用异步方式,可能需要几秒钟完成
5. **缓冲时间**: 视频会额外保存1秒前后缓冲时间

---

**修复日期**: 2026-01-17
**影响范围**: 违规视频保存、MinIO上传、RabbitMQ通知
**测试状态**: ✅ 已通过单元测试
**下一步**: 运行完整系统进行集成测试
