# 项目架构优化说明

## 优化概述

本次优化实现了两个核心功能:

1. **中央推理服务** - 所有通道共享一个YOLO实例,减少GPU内存占用
2. **异步存储队列** - 缓冲MinIO上传和RabbitMQ发送,避免阻塞检测流程

## 新文件

### 1. core/inference_service.py
中央推理服务进程和客户端实现

- `InferenceService`: 中央推理服务进程,统一管理YOLO模型
- `InferenceClient`: Worker进程使用的客户端,发送检测请求并接收结果
- `InferenceRequest/InferenceResponse`: 请求和响应数据类

### 2. storage/async_storage_queue.py
异步存储队列实现

- `AsyncStorageQueue`: 异步任务队列,支持优先级和批量处理
- `StorageTask`: 存储任务数据类
- `StorageTaskType`: 任务类型枚举(上传、发送消息、AI分析)
- `StorageTaskPriority`: 任务优先级枚举

### 3. storage/optimized_storage_manager.py
优化的存储管理器

- `OptimizedStorageManager`: 基于异步队列的存储管理器
- 非阻塞接口,检测流程零延迟
- 自动重试和错误恢复

## 配置选项

在 `config_multi.json` 的 `common` 部分添加以下配置:

```json
{
  "common": {
    "enable_central_inference": false,
    "inference_batch_size": 4,
    "inference_max_queue": 100,
    "enable_async_storage": true,
    "storage_queue_size": 1000,
    "storage_worker_count": 3
  }
}
```

### 配置说明

- `enable_central_inference`: 是否启用中央推理服务
  - `true`: 所有通道共享一个YOLO实例(推荐用于多通道场景)
  - `false`: 每个通道独立加载YOLO(当前默认)

- `inference_batch_size`: 中央推理服务的批处理大小
  - 越大GPU利用率越高,但延迟可能增加
  - 推荐值: 4-8

- `enable_async_storage`: 是否启用异步存储队列
  - `true`: 存储操作异步执行,不阻塞检测(推荐)
  - `false`: 同步存储,可能阻塞检测流程

- `storage_queue_size`: 存储队列最大长度
  - 队列满时会丢弃低优先级任务
  - 推荐值: 1000-5000

- `storage_worker_count`: 存储工作线程数
  - 控制并发处理存储任务的数量
  - 推荐值: 2-5

## 性能对比

### 优化前(当前架构)

```
┌─────────────────────────────────────────────────────────────┐
│                        主进程                                │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────┐ │
│  │  Worker 1   │  │  Worker 2   │  │  Worker N           │ │
│  │ ┌─────────┐ │  │ ┌─────────┐ │  │ ┌─────────┐         │ │
│  │ │YOLO模型 │ │  │ │YOLO模型 │ │  │ │YOLO模型 │         │ │
│  │ │(1.5GB)  │ │  │ │(1.5GB)  │ │  │ │(1.5GB)  │         │ │
│  │ └─────────┘ │  │ └─────────┘ │  │ └─────────┘         │ │
│  └─────────────┘  └─────────────┘  └─────────────────────┘ │
│                                                            │
│  GPU内存占用: N × 1.5GB (8通道 = 12GB)                      │
│  模型加载时间: N × 5秒                                      │
│  存储阻塞: 是(同步上传)                                     │
└─────────────────────────────────────────────────────────────┘
```

### 优化后(中央推理服务)

```
┌─────────────────────────────────────────────────────────────┐
│                        主进程                                │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────┐ │
│  │  Worker 1   │  │  Worker 2   │  │  Worker N           │ │
│  │ (无模型)    │  │ (无模型)    │  │ (无模型)            │ │
│  └─────────────┘  └─────────────┘  └─────────────────────┘ │
│                                                            │
│  ┌───────────────────────────────────────────────────────┐ │
│  │              中央推理服务进程                          │ │
│  │              ┌─────────────┐                          │ │
│  │              │ YOLO模型    │                          │ │
│  │              │ (1.5GB)     │                          │ │
│  │              └─────────────┘                          │ │
│  └───────────────────────────────────────────────────────┘ │
│                                                            │
│  GPU内存占用: 1.5GB (与通道数无关)                          │
│  模型加载时间: 5秒 (仅一次)                                 │
│  存储阻塞: 否(异步队列)                                     │
└─────────────────────────────────────────────────────────────┘
```

## 使用建议

### 场景1: 单通道或双通道
- 保持默认配置即可
- `enable_central_inference: false`
- `enable_async_storage: true`

### 场景2: 4-8通道
- 启用中央推理服务
- `enable_central_inference: true`
- `inference_batch_size: 4`
- `enable_async_storage: true`

### 场景3: 8通道以上
- 必须启用中央推理服务
- `enable_central_inference: true`
- `inference_batch_size: 8`
- `enable_async_storage: true`
- `storage_worker_count: 5`

### 场景4: 高并发存储
- 增大存储队列
- `storage_queue_size: 5000`
- `storage_worker_count: 5`
- 启用持久化(可选)

## 注意事项

1. **中央推理服务**需要额外的进程间通信开销,单通道场景可能不如独立模型高效
2. **异步存储队列**会占用额外内存,队列大小需要根据系统内存调整
3. 启用优化后,存储操作变为异步,失败时会有重试机制,但无法立即知道结果
4. 建议在生产环境先进行小规模测试,确认稳定后再全面启用

## 回滚方案

如果优化后出现问题,可以通过配置快速回滚到原有架构:

```json
{
  "common": {
    "enable_central_inference": false,
    "enable_async_storage": false
  }
}
```

修改配置后重启服务即可。
