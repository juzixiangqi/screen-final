# AGENTS.md

本文件为AI编程助手提供本项目的工作指南。所有交流和文档更新必须使用中文。

## 构建与运行命令

### 环境配置
```bash
# 安装依赖（必须使用uv）
uv sync

# 添加新依赖
uv add <package_name>
```

### 运行系统
```bash
# 启动Web服务（主入口）
uv run python -m web.app

# Windows快速启动
start_multi_channel.bat

# Linux/macOS快速启动
./start_multi_channel.sh
```

### 测试命令
```bash
# 运行单个测试文件
uv run python test_<name>.py

# 运行所有测试（项目根目录下的test_*.py）
uv run python test_ipc_status.py
uv run python test_minio_upload.py
uv run python test_multiprocess_storage.py
```

### 开发调试
```bash
# 检查GPU状态
uv run python -c "import torch; print(f'CUDA: {torch.cuda.is_available()}')"

# 查看配置
uv run python -c "from config.multi_channel_config_manager import MultiChannelConfigManager; import json; print(json.dumps(MultiChannelConfigManager().load_config().model_dump(), indent=2, ensure_ascii=False))"
```

## 代码风格规范

### 导入规范
- 标准库导入在前，第三方库其次，本地模块最后
- 每组之间空一行
- 使用绝对导入，避免相对导入

```python
# 标准库
import logging
import time
from typing import List, Dict, Any, Optional, Tuple
from abc import ABC, abstractmethod
from dataclasses import dataclass

# 第三方库
import numpy as np
import torch
from ultralytics import YOLO
from pydantic import BaseModel, Field

# 本地模块
from config.multi_channel_config_manager import MultiChannelConfigManager
```

### 命名规范
- **类名**: PascalCase（如`DetectionResult`, `BaseViolationRule`）
- **函数/方法**: snake_case（如`check_violation`, `get_rule_description`）
- **变量**: snake_case（如`door_id`, `violation_type`）
- **常量**: UPPER_SNAKE_CASE（如`CLASS_NAMES`, `BUFFER_DURATION`）
- **私有成员**: 单下划线前缀（如`_init_rules`, `_process_frame`）

### 类型注解
- 所有函数参数和返回值必须添加类型注解
- 使用`Optional`表示可选参数
- 复杂类型使用`Dict`, `List`, `Tuple`等

```python
def check_violation(self, context: Dict[str, Any]) -> Optional[ViolationEvent]:
    """检查是否违规"""
    pass
```

### 文档字符串
- 所有类、方法、函数必须有文档字符串
- 使用三重双引号
- 说明功能、参数、返回值

```python
def create_violation_event(self, door_id: str, violation_type: str, 
                          details: Dict[str, Any], severity: str = "warning") -> ViolationEvent:
    """
    创建违规事件
    
    Args:
        door_id: 门编号
        violation_type: 违规类型
        details: 违规详情
        severity: 违规级别
        
    Returns:
        违规事件对象
    """
```

### 错误处理
- 使用try-except捕获具体异常
- 记录错误日志
- 非致命错误不应阻止系统运行

```python
try:
    result = self.minio_client.upload_file(file_path, object_name)
except Exception as e:
    logger.error(f"上传失败: {e}")
    # 降级处理，不阻止主流程
```

### 日志规范
- 使用标准logging模块
- 日志级别：DEBUG < INFO < WARNING < ERROR
- 在关键流程节点记录INFO级别日志
- 错误必须记录堆栈信息

```python
logger = logging.getLogger(__name__)
logger.info(f"通道{channel_id}已启动")
logger.error(f"处理失败: {e}", exc_info=True)
```

## 架构规范

### 多进程架构
- 每个通道运行在独立Python进程中
- 进程间通过`multiprocessing.Queue`通信
- Worker进程崩溃时自动重启（最多3次）

### 添加新违规规则
1. 创建`rules/<rule_name>_rule.py`继承`BaseViolationRule`
2. 实现`get_rule_description()`和`check_violation(context)`方法
3. 在`ViolationDetector._init_rules()`中注册
4. 在`config_multi.json`中添加规则配置

### 配置按类别置信度

YOLO检测支持为每个类别设置不同的置信度阈值：

1. 在 `config_multi.json` 的 `common.class_configs` 中配置每个类别：

```json
{
  "common": {
    "class_configs": [
      {
        "class_id": 0,
        "name": "person",
        "confidence": 0.7,
        "enabled": true
      },
      {
        "class_id": 1,
        "name": "door_open",
        "confidence": 0.6,
        "enabled": true
      }
    ]
  }
}
```

2. 配置字段说明：
   - `class_id`: 模型输出的类别ID
   - `name`: 类别名称（用于显示和日志）
   - `confidence`: 该类别的置信度阈值（0-1）
   - `enabled`: 是否启用该类别检测

3. 向后兼容：
   - 如果不提供 `class_configs`，将使用全局 `detection_confidence`
   - 如果提供 `class_configs`，优先级高于 `detection_confidence`
   - 未在 `class_configs` 中定义的类别将被忽略

### 配置管理
- 使用Pydantic模型定义配置结构
- 敏感信息通过环境变量注入
- 配置修改通过`MultiChannelConfigManager`进行

## 重要提示

1. **必须使用uv管理依赖**，不要使用pip直接安装
2. **所有文档和注释使用中文**
3. **代码修改后同步更新相关文档**（CLAUDE.md、AGENTS.md等）
4. **废弃代码移动到deprecated/目录**，不要直接删除
5. **保持向后兼容**，配置变更需兼容旧版本
6. **错误处理优先保证系统可用性**，非致命错误降级运行

## 项目结构

```
screenFinal/
├── config/              # 配置管理
├── core/                # 核心功能（检测、跟踪、录制等）
├── rules/               # 违规规则
├── storage/             # 存储和消息队列
├── web/                 # Web界面（FastAPI）
├── deprecated/          # 废弃代码
├── config_multi.json    # 多通道配置
└── pyproject.toml       # 项目配置
```
