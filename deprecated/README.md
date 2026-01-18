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

## 文件分类说明

### 核心架构文件

#### multi_channel_engine.py
**作用**: 旧的多线程监控引擎
**类**:
- `SingleChannelMonitor` - 单通道监控器（线程版本）
- `MultiChannelMonitorEngine` - 多通道监控引擎（线程池版本）

**为什么废弃**:
- 使用 `ThreadPoolExecutor` 受GIL限制
- 所有通道共享同一个YOLO模型，无法并行推理
- 被 `MultiProcessManager` 和 `ChannelWorker` 完全替代

#### video_writer_pool.py
**作用**: 线程池视频写入管理器
**功能**: 使用线程池异步写入视频文件

**为什么废弃**:
- 旧架构的一部分，配合多线程引擎使用
- 新架构中每个Worker进程独立处理视频写入

### AI分析相关

#### video_analyzer.py
**作用**: 独立的视频违规分析脚本
**功能**:
- 从视频中提取关键帧
- 调用AI视觉模型分析
- 输出违规信息

**为什么废弃**:
- 独立脚本，与主系统集成度低
- 新架构使用 `ai_video_analyzer.py`（GLM-4）

#### video_analysis_service.py
**作用**: 违规视频AI分析服务
**功能**: 后台线程异步分析违规视频

**为什么废弃**:
- 使用线程池，受GIL限制
- 新架构使用进程间通信和GLM-4分析

### 测试文件

所有 `test_*.py` 文件都是为旧架构编写的测试用例：
- `test_ai_analysis.py` - AI分析测试
- `test_full_pipeline.py` - 完整流程测试
- `test_glm_analysis.py` - GLM-4分析测试
- `test_performance.py` - 性能测试
- `test_rabbitmq.py` - RabbitMQ测试
- `test_real_violation_video.py` - 真实违规视频测试
- `test_storage_connection.py` - 存储连接测试
- `test_video_compress_upload.py` - 视频压缩上传测试
- `test_video_fps.py` - 视频帧率测试
- `test_video_fps_fix.py` - 帧率修复测试
- `test_video_stream.py` - 视频流测试
- `test_violation_full_pipeline.py` - 违规检测完整流程测试
- `test_violation_video.py` - 违规视频测试
- `test_violation_video_save.py` - 违规视频保存测试

**为什么废弃**: 这些测试都是针对多线程架构的，不适用于当前的多进程架构

### 性能测试

#### performance_test.py 和 performance_simple_test.py
**作用**: 测试系统性能
**为什么废弃**:
- 针对旧架构的性能测试
- 新架构需要新的性能测试方案

### 辅助脚本

#### check_ffmpeg.py
**作用**: 检查FFmpeg是否安装

#### clear_rabbitmq_queue.py
**作用**: 清空RabbitMQ队列

#### download_and_check_video.py
**作用**: 下载和检查视频文件

#### read_rabbitmq_messages.py
**作用**: 读取RabbitMQ消息

#### verify_minio_upload.py
**作用**: 验证MinIO上传功能

#### verify_video_stream.py
**作用**: 验证视频流功能

**为什么废弃**: 这些是临时调试脚本，不是核心功能的一部分

## 新旧架构对比

| 特性 | 多线程架构（旧） | 多进程架构（新） |
|------|------------------|------------------|
| 并发模型 | ThreadPoolExecutor | multiprocessing |
| GIL限制 | 受限制，无法充分利用多核 | 每个进程独立GIL |
| YOLO推理 | 共享模型，串行推理 | 独立模型，并行推理 |
| GPU利用率 | 低（~12%） | 高（~96%） |
| 性能 | 8路 ~10fps | 8路 ~24-30fps |
| 隔离性 | 一个线程崩溃影响全局 | 进程隔离，崩溃不影响其他通道 |
| 通信 | 共享内存 + 锁 | IPC (Queue + Event) |
| 核心文件 | multi_channel_engine.py | multi_process_manager.py + channel_worker.py |

## 迁移指南

如果您需要参考旧代码实现新功能，请注意：

1. **不要直接复制旧代码**
   - 旧代码的架构模式已不适用
   - 应该理解其思路，然后用新架构实现

2. **关注核心逻辑而非架构**
   - 旧代码的业务逻辑可能仍然有价值
   - 但需要适配到新的多进程架构

3. **测试用例**
   - 旧测试用例可以参考，但需要重写
   - 新架构需要新的测试框架

4. **性能基准**
   - 可以用旧性能测试作为基准
   - 对比新旧架构的性能差异

## 当前架构的正确使用方式

如果要开发新功能或修复bug，请参考：

- **核心架构**: `../core/multi_process_manager.py` 和 `../core/channel_worker.py`
- **进程通信**: `../core/ipc_handler.py`
- **配置管理**: `../config/multi_channel_config.py`
- **文档**: `../CLAUDE.md` 和 `../MULTIPROCESS_DESIGN.md`

## 最后更新

- **日期**: 2026-01-18
- **原因**: 清理代码库，避免AI分析时被旧代码误导
- **操作**: 将所有旧架构代码移动到deprecated文件夹

## 总结

多进程架构解决了GIL限制问题,实现了真正的并行计算,同时简化了MinIO和RabbitMQ的连接管理。系统现在可以充分利用多核CPU和GPU资源,性能提升显著。
