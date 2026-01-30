# 智能安防违规检测系统 - 流程图文档

本目录包含系统的完整流程图文档，使用 Excalidraw 格式绘制。

## 📊 流程图列表

### 1. [系统架构流程图](system_flow.excalidraw)
**文件**: `system_flow.excalidraw`

**描述**: 系统整体架构和数据流程
- 多进程架构设计
- 主进程与Worker进程关系
- 每个Worker内部的完整处理流程
- MinIO和RabbitMQ集成
- Web界面交互流程

**查看方式**:
1. 访问 https://excalidraw.com
2. 点击菜单 → Open → 选择 `system_flow.excalidraw` 文件

**核心内容**:
```
主进程
  ├── MultiProcessManager (进程管理器)
  ├── FastAPI Web Server (端口8080)
  └── 8个Worker进程 (每个独立GIL)
      ├── VideoInput (读取帧)
      ├── FrameRateController (帧率控制)
      ├── YOLODetector (目标检测)
      ├── ObjectTracker (DeepSORT跟踪)
      ├── ViolationDetector (违规检测)
      ├── VideoBuffer (循环缓冲)
      ├── RecordingManager (录制管理)
      ├── WebRTCVideoTrack (视频推流)
      └── IPC Handler (进程间通信)
```

---

### 2. [违规检测详细流程图](violation_flow.excalidraw)
**文件**: `violation_flow.excalidraw`

**描述**: 违规检测和录制的详细流程
- 违规事件触发流程
- 录制任务创建和延长机制
- 视频提取和保存流程
- MinIO上传和RabbitMQ通知
- 错误处理和降级运行

**查看方式**:
1. 访问 https://excalidraw.com
2. 点击菜单 → Open → 选择 `violation_flow.excalidraw` 文件

**核心流程**:
```
检测到违规
  ↓
检查是否有活动的录制任务
  ├─ 是 → 延长录制时长 (duration秒)
  └─ 否 → 创建新录制任务
      ↓
从VideoBuffer提取违规片段
  ↓
保存视频到本地 (降采样到25fps)
  ↓
上传到MinIO (生成预签名URL)
  ↓
发送RabbitMQ消息通知
  ↓
流程完成
```

---

### 3. [文字版流程说明](SYSTEM_FLOW.md)
**文件**: `SYSTEM_FLOW.md`

**描述**: 完整的文字版流程说明文档
- 系统架构概览
- 启动流程详解
- 单帧处理流程
- 违规检测流程
- 进程间通信机制
- Web界面交互流程
- 性能优化策略
- 故障处理机制
- 关键代码位置索引
- 完整数据流示例

**查看方式**: 直接使用 Markdown 阅读器打开

---

## 🚀 快速开始

### 在线查看 (推荐)

1. **访问 Excalidraw 在线编辑器**
   ```
   https://excalidraw.com
   ```

2. **打开流程图文件**
   - 点击左上角菜单 (☰)
   - 选择 "Open"
   - 选择对应的 `.excalidraw` 文件

3. **查看和编辑**
   - 可以缩放、平移查看
   - 可以添加自己的注释
   - 可以导出为 PNG/SVG

### 本地查看

1. **安装 VS Code 插件** (可选)
   ```
   搜索插件: "Excalidraw"
   ```

2. **直接在 VS Code 中查看**
   - 打开 `.excalidraw` 文件
   - 使用插件预览

### 导出为图片

在 Excalidraw 中:
1. 点击菜单 (☰) → Export
2. 选择格式: PNG / SVG
3. 选择分辨率: 1x / 2x / 3x
4. 保存到本地

---

## 📖 流程图说明

### 颜色编码

所有流程图使用统一的颜色编码:

| 颜色 | 含义 |
|-----|------|
| 🔵 蓝色 (#a5d8ff) | 主进程容器 |
| 🟦 浅蓝 (#c5f6fa) | Worker进程容器 |
| 🟨 黄色 (#ffec99) | 进程管理器/IPC通信 |
| 🟪 紫色 (#d0bfff) | Web服务/WebRTC |
| 🟩 绿色 (#96f2d7) | MinIO存储 |
| 🟥 红色 (#ffc9c9) | RabbitMQ消息队列 |
| 🔴 深红 (#ffe3e3) | YOLO检测/违规检测 |
| ⬜ 白色 (#fff) | 通用处理模块 |
| ⬛ 灰色 (#f0f0f0) | 说明/注释框 |

### 符号说明

| 符号 | 含义 |
|-----|------|
| `→` | 数据流向 |
| `←` | 控制流向 |
| `◆` | 判断节点 |
| `▶` | 处理节点 |
| `⚠️` | 错误/警告 |
| `✓` | 成功/完成 |
| `✗` | 失败/拒绝 |

---

## 🔗 相关文档

- [系统设计文档](../MULTIPROCESS_DESIGN.md) - 多进程架构详细设计
- [测试记录](../TESTING_RECORD.md) - 测试过程和问题追踪
- [项目说明](../README.md) - 项目概述和快速开始
- [开发者指南](../CLAUDE.md) - 开发规范和最佳实践

---

## 📝 文档更新日志

### 2025-01-26
- 创建系统架构流程图
- 创建违规检测详细流程图
- 编写完整的文字版流程说明
- 添加文档索引和说明

---

## 💡 提示

1. **建议查看顺序**:
   - 先看 [SYSTEM_FLOW.md](SYSTEM_FLOW.md) 了解整体流程
   - 再看 [system_flow.excalidraw](system_flow.excalidraw) 理解架构
   - 最后看 [violation_flow.excalidraw](violation_flow.excalidraw) 深入细节

2. **交互式学习**:
   - 在 Excalidraw 中打开流程图
   - 点击每个模块查看详细信息
   - 使用搜索功能快速定位

3. **本地使用**:
   - 可以下载流程图并在本地保存
   - 可以根据项目修改自定义流程图
   - 建议版本化管理流程图

---

---

## 测试文档

### 手动测试指南
- **MANUAL_TEST_GUIDE.md** - Person违规检测完整测试手册
- **TEST_CHECKLIST.md** - 可打印的快速测试检查表

### 验证脚本
目录: `../verification_scripts/`

| 脚本 | 用途 |
|------|------|
| `check_rabbitmq.py` | 检查RabbitMQ消息 |
| `check_minio.py` | 检查MinIO文件 |
| `check_local_videos.py` | 检查本地视频 |
| `generate_report.py` | 生成完整测试报告 |

**使用方法**:
```bash
# 一键生成测试报告
uv run python verification_scripts/generate_report.py
```

---

**维护者**: Claude Code
**最后更新**: 2026-01-30
**版本**: 1.1.0
