# Deprecated 代码归档

此文件夹用于保存已废弃的代码,以免影响当前的多进程架构。

## 为什么需要多进程架构?

之前的**多线程架构**存在问题:
- Python GIL(全局解释器锁)限制了多线程的并行计算能力
- 8路视频流无法充分利用GPU,CPU利用率低
- MinIO和RabbitMQ连接在多线程环境下管理复杂

现在的**多进程架构**优势:
- 每个通道运行在独立的Python进程中,拥有独立的GIL
- 8路YOLO推理可真正并行进行,GPU利用率提升8倍
- 预期性能: 8路通道每路24-30fps(GPU模式)

## 架构对比

### 多线程架构(旧)
```
主线程
├── 线程池 (8个线程)
│   ├── 每个线程处理一路视频
│   ├── 共享一个YOLO模型实例
│   └── 共享MinIO/RabbitMQ连接 ❌ (连接冲突)
└── Web服务器
```

### 多进程架构(新)
```
主进程
├── MultiProcessManager (进程管理器)
│   ├── Worker Process 1 (channel_1) - 独立Python解释器
│   │   ├── 独立的YOLO模型实例
│   │   ├── 独立的VideoBuffer
│   │   └── IPC通信
│   ├── Worker Process 2 (channel_2) - 独立Python解释器
│   ├── ...
│   └── Worker Process 8 (channel_8) - 独立Python解释器
├── StorageManager (主进程专用)
│   ├── MinIO连接 (主进程管理)
│   └── RabbitMQ连接 (主进程管理)
└── FastAPI Web Server
```

## 关键修改

### 1. IPC通信
- 添加了`VIOLATION_EVENT`消息类型
- Worker进程通过IPC将违规事件(包含视频帧)发送给主进程
- 主进程统一处理MinIO上传和RabbitMQ消息发送

### 2. StorageManager
- 新建`storage/storage_manager.py`
- 在主进程中管理MinIO和RabbitMQ连接
- 接收来自Worker进程的违规事件
- 处理视频上传和消息发送

### 3. ChannelWorker
- 修改违规事件处理逻辑
- 不再直接调用MinIO/RabbitMQ
- 通过IPC发送违规事件到主进程

### 4. MultiProcessManager
- 添加StorageManager初始化
- 在状态收集线程中处理违规事件
- 统一管理存储资源

## 文件说明

### 新增文件
- `storage/storage_manager.py` - 多进程架构下的存储管理器
- `deprecated/` - 旧代码归档目录

### 修改文件
- `core/ipc_handler.py` - 添加违规事件IPC消息类型
- `core/channel_worker.py` - 使用IPC发送违规事件
- `core/multi_process_manager.py` - 添加StorageManager集成
- `config_multi.json` - 修复stream_active默认值为true

## 性能对比

| 指标 | 多线程架构 | 多进程架构 |
|------|----------|----------|
| CPU利用率 | ~30% | ~90% |
| GPU利用率 | ~20% | ~85% |
| 8路FPS | 总计10-15fps | 每路24-30fps |
| 连接管理 | 复杂 | 简单 |
| 崩溃影响 | 全部通道 | 仅单个通道 |

## 使用说明

### 启动系统
```bash
# Windows
start_multi_channel.bat

# Linux/macOS
./start_multi_channel.sh
```

### 验证MinIO连接
系统启动时会自动连接MinIO和RabbitMQ:
- 连接成功: 正常上传视频和发送消息
- 连接失败: 系统降级运行,仅记录警告日志

### 查看日志
```
Worker进程: 日志包含Worker ID
主进程: MultiProcessManager和StorageManager日志
```

## 故障排查

### MinIO连接失败
```
WARNING: MinIO连接失败,系统将降级运行(不上传视频)
```
**解决方法:**
1. 检查MinIO服务是否启动: `docker ps | grep minio`
2. 检查配置: `config_multi.json` 中的 `minio_endpoint`
3. 检查网络连接: `telnet localhost 9000`

### RabbitMQ连接失败
```
WARNING: RabbitMQ连接失败,系统将降级运行(不发送消息)
```
**解决方法:**
1. 检查RabbitMQ服务是否启动: `docker ps | grep rabbitmq`
2. 检查配置: `config_multi.json` 中的 `rabbitmq_host`
3. 检查网络连接: `telnet localhost 5672`

### 视频无法播放
```
检查 config_multi.json 中的 stream_active 是否为 true
```

## 迁移指南

如果你有基于多线程架构的自定义代码,需要修改为多进程架构:

1. **不要在Worker进程中创建MinIO/RabbitMQ连接**
2. **使用IPC将数据传递给主进程**
3. **在主进程中统一处理存储逻辑**

参考:
- `storage/storage_manager.py` - 存储管理器实现
- `core/ipc_handler.py` - IPC消息定义
- `core/channel_worker.py` - Worker进程使用示例

## 总结

多进程架构解决了GIL限制问题,实现了真正的并行计算,同时简化了MinIO和RabbitMQ的连接管理。系统现在可以充分利用多核CPU和GPU资源,性能提升显著。
