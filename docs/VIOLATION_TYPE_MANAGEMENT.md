# 违规类型统一管理 - 使用说明

## 概述

为了简化违规类型的管理，我们实现了统一的违规类型配置系统。现在**新增违规类型时，只需要在一个地方注册**，所有模块会自动使用新的配置。

## 核心改进

### 1. 统一的违规类型管理器

**位置**: [`rules/violation_types.py`](../rules/violation_types.py)

**功能**:
- 集中管理所有违规类型的配置（类型代码、文件名前缀、显示名称、描述、严重级别）
- 提供统一的查询接口
- 支持动态注册新的违规类型

**使用方法**:

```python
from rules.violation_types import get_violation_type_manager, ViolationTypeConfig

# 获取管理器实例
manager = get_violation_type_manager()

# 注册新的违规类型
config = ViolationTypeConfig(
    violation_type="weapon_detected",
    code_prefix="WD",
    display_name="武器检测",
    description="检测到武器类物品",
    severity="critical"
)
manager.register_violation_type(config)

# 查询违规类型
prefix = manager.get_code_prefix("weapon_detected")  # 返回 "WD"
name = manager.get_display_name("weapon_detected")  # 返回 "武器检测"
```

### 2. 通用禁止出现标签违规规则

**位置**: [`rules/prohibited_label_rule.py`](../rules/prohibited_label_rule.py)

**功能**:
- 通用的违规检测规则，可配置要检测的YOLO类别
- 支持同时检测多个类别（任一出现即触发）
- 采用持续时间延长机制，避免重复触发
- 全局单一状态（不区分门区域）

## 配置示例

### 场景1: 检测单一禁止标签（类似squat_rule）

```json
{
  "common": {
    "violation_rules": [
      {
        "rule_name": "prohibited_label",
        "enabled": true,
        "parameters": {
          "prohibited_labels": ["squat"],
          "duration_seconds": 3.0,
          "severity": "warning"
        }
      }
    ]
  }
}
```

### 场景2: 检测多个禁止标签

```json
{
  "common": {
    "violation_rules": [
      {
        "rule_name": "prohibited_label",
        "enabled": true,
        "parameters": {
          "prohibited_labels": ["weapon", "knife", "explosive"],
          "duration_seconds": 5.0,
          "severity": "critical"
        }
      }
    ]
  }
}
```

### 场景3: 自定义违规类型名称（用于区分不同实例）

```json
{
  "common": {
    "violation_rules": [
      {
        "rule_name": "prohibited_label",
        "enabled": true,
        "parameters": {
          "prohibited_labels": ["cigarette"],
          "violation_type_name": "smoking_detected",
          "duration_seconds": 10.0,
          "severity": "warning"
        }
      },
      {
        "rule_name": "prohibited_label",
        "enabled": true,
        "parameters": {
          "prohibited_labels": ["alcohol"],
          "violation_type_name": "drinking_detected",
          "duration_seconds": 10.0,
          "severity": "serious"
        }
      }
    ]
  }
}
```

**说明**: 同一个规则类可以创建多个实例，每个实例检测不同的标签，并使用不同的违规类型名称。

### 场景4: 同时使用多个违规规则

```json
{
  "common": {
    "violation_rules": [
      {
        "rule_name": "multi_person",
        "enabled": true,
        "parameters": {
          "max_persons": 2
        }
      },
      {
        "rule_name": "prohibited_label",
        "enabled": true,
        "parameters": {
          "prohibited_labels": ["weapon"],
          "duration_seconds": 10.0,
          "severity": "critical"
        }
      },
      {
        "rule_name": "warning_light",
        "enabled": true,
        "parameters": {
          "duration_seconds": 3.0
        }
      }
    ]
  }
}
```

## 参数说明

### ProhibitedLabelRule 参数

| 参数名 | 类型 | 必需 | 默认值 | 说明 |
|-------|------|------|--------|------|
| `prohibited_labels` | `List[str]` | ✅ | - | 禁止出现的YOLO类别列表 |
| `duration_seconds` | `float` | ❌ | `3.0` | 违规状态持续时间（秒） |
| `violation_type_name` | `str` | ❌ | `"prohibited_label"` | 自定义违规类型名称 |
| `severity` | `str` | ❌ | `"warning"` | 违规严重级别：`warning`, `serious`, `critical` |

## 文件名前缀

违规视频文件名格式: `{前缀}_{门ID}_{时间戳}.mp4`

已注册的违规类型及其前缀：

| 违规类型 | 前缀 | 显示名称 | 严重级别 |
|---------|------|---------|---------|
| `multi_person` | `MP` | 多人通行 | warning |
| `warning_light` | `WL` | 警示灯 | serious |
| `squat` | `SQ` | 违规动作 | warning |
| `person_in_area` | `PA` | 区域有人 | warning |
| `reverse_entry` | `RE` | 逆向闯入 | serious |
| `prohibited_label` | `PL` | 禁止出现标签 | warning |
| `mixed` | `MX` | 混合违规 | serious |

## 新增违规类型的步骤

### 方法1: 使用通用规则（推荐）

**最简单**，无需编写代码，只需配置：

1. 在 `config_multi.json` 中添加配置：

```json
{
  "common": {
    "violation_rules": [
      {
        "rule_name": "prohibited_label",
        "enabled": true,
        "parameters": {
          "prohibited_labels": ["your_new_label"],
          "violation_type_name": "your_violation_type",
          "duration_seconds": 5.0
        }
      }
    ]
  }
}
```

2. （可选）如果要自定义文件名前缀，在 `violation_types.py` 中注册：

```python
from rules.violation_types import get_violation_type_manager, ViolationTypeConfig

manager = get_violation_type_manager()
manager.register_violation_type(ViolationTypeConfig(
    violation_type="your_violation_type",
    code_prefix="YT",  # 自定义前缀
    display_name="您的违规类型",
    description="检测到XXX时触发违规"
))
```

### 方法2: 创建新的专用规则

**更灵活**，适用于复杂的违规逻辑：

1. 创建新的规则文件（如 `rules/your_rule.py`）：

```python
from .base_rule import BaseViolationRule, ViolationEvent
from typing import Dict, Any, Optional

class YourRule(BaseViolationRule):
    def __init__(self, enabled: bool = True, parameters: Optional[Dict[str, Any]] = None):
        super().__init__("your_rule", enabled, parameters)
        # 初始化参数
        self.your_parameter = self.parameters.get('your_parameter', default_value)

    def get_rule_description(self) -> str:
        return "您的规则描述"

    def check_violation(self, context: Dict[str, Any]) -> Optional[ViolationEvent]:
        # 实现违规检测逻辑
        if violation_condition:
            return self.create_violation_event(
                door_id=context['door_id'],
                violation_type=self.rule_name,
                details={...},
                severity="warning"
            )
        return None
```

2. 在 `core/violation_detector.py` 中导入并注册：

```python
from rules.your_rule import YourRule

# 在 _init_rules 方法中添加
elif rule_name == 'your_rule':
    rule = YourRule(enabled=enabled, parameters=parameters)
    self.rules.append(rule)
    logger.info(f"加载规则: {rule.get_rule_description()}")
```

3. （可选）在 `violation_types.py` 中注册违规类型（如果需要自定义前缀）：

```python
manager.register_violation_type(ViolationTypeConfig(
    violation_type="your_rule",
    code_prefix="YR",
    display_name="您的规则",
    description="规则描述"
))
```

4. 在配置文件中使用：

```json
{
  "common": {
    "violation_rules": [
      {
        "rule_name": "your_rule",
        "enabled": true,
        "parameters": {
          "your_parameter": "value"
        }
      }
    ]
  }
}
```

## 代码重构说明

### 重构的文件

1. **[`rules/violation_types.py`](../rules/violation_types.py)** (新增)
   - 统一的违规类型配置管理模块

2. **[`rules/prohibited_label_rule.py`](../rules/prohibited_label_rule.py)** (新增)
   - 通用的禁止出现标签违规规则

3. **[`storage/storage_manager.py`](../storage/storage_manager.py)** (修改)
   - 使用统一的违规类型管理器获取文件名前缀
   - 删除了硬编码的 `violation_prefix_map`

4. **[`core/video_buffer.py`](../core/video_buffer.py)** (修改)
   - 使用统一的违规类型管理器获取文件名前缀
   - 删除了两处硬编码的 `violation_prefix_map`

5. **[`core/violation_detector.py`](../core/violation_detector.py)** (修改)
   - 导入 `ProhibitedLabelRule`
   - 在 `_init_rules` 方法中添加对 `prohibited_label` 规则的支持

### 向后兼容性

✅ **完全向后兼容**，所有现有违规规则继续正常工作。

## 优势总结

### 之前的问题

- ❌ 违规类型映射分散在多个文件（`storage_manager.py`, `video_buffer.py` 等）
- ❌ 新增违规类型需要修改多处代码
- ❌ 容易遗漏某处修改，导致系统不一致
- ❌ 没有通用的违规检测规则

### 现在的优势

- ✅ 违规类型配置集中在一个模块
- ✅ 新增违规类型只需在 `violation_types.py` 中注册一次
- ✅ 提供通用的 `ProhibitedLabelRule`，无需编写代码即可使用
- ✅ 所有模块自动使用统一的配置
- ✅ 易于维护和扩展

## 示例：完整的配置文件

```json
{
  "common": {
    "model_path": "models/yolov8s.pt",
    "force_cpu": false,
    "detection_confidence": 0.5,
    "detection_fps": -1,
    "yolo_imgsz": 640,
    "violation_rules": [
      {
        "rule_name": "multi_person",
        "enabled": true,
        "parameters": {
          "max_persons": 2
        }
      },
      {
        "rule_name": "prohibited_label",
        "enabled": true,
        "parameters": {
          "prohibited_labels": ["weapon", "knife"],
          "duration_seconds": 10.0,
          "severity": "critical"
        }
      },
      {
        "rule_name": "warning_light",
        "enabled": true,
        "parameters": {
          "duration_seconds": 3.0
        }
      },
      {
        "rule_name": "squat",
        "enabled": true,
        "parameters": {
          "duration_seconds": 3.0
        }
      }
    ]
  },
  "channels": [
    {
      "channel_id": "channel_1",
      "channel_name": "前门监控",
      "enabled": true,
      "stream_active": true,
      "video_source": {
        "type": "camera",
        "path": "0"
      },
      "detection_area": {"x1": 0, "y1": 0, "x2": 640, "y2": 480},
      "doors": [
        {
          "door_id": "door_01",
          "door_area": {"x1": 0, "y1": 0, "x2": 320, "y2": 480},
          "warning_light_area": {"x1": 320, "y1": 0, "x2": 640, "y2": 240}
        }
      ]
    }
  ]
}
```

## 注意事项

1. **违规类型名称必须唯一**: 如果使用自定义的 `violation_type_name`，确保它与其他违规类型不冲突

2. **YOLO类别名称**: `prohibited_labels` 中的类别名称必须与YOLO模型训练时使用的类别名称完全一致

3. **持续时间**: `duration_seconds` 控制违规状态的持续时间，避免频繁触发

4. **严重级别**: 根据违规的严重程度选择合适的级别（`warning`, `serious`, `critical`）

5. **全局规则**: `ProhibitedLabelRule` 是全局规则，不区分门区域，适用于需要全局监控的场景

## 故障排查

### 问题1: 违规视频文件名前缀显示为 "VI"

**原因**: 违规类型未在 `violation_types.py` 中注册

**解决**: 在 `violation_types.py` 中注册违规类型：

```python
manager.register_violation_type(ViolationTypeConfig(
    violation_type="your_violation_type",
    code_prefix="YT",
    display_name="您的违规类型",
    description="描述"
))
```

### 问题2: ProhibitedLabelRule 没有触发违规

**检查项**:
1. 确认 `prohibited_labels` 参数已配置
2. 确认 YOLO 模型能够检测到指定的类别
3. 查看日志，确认规则是否被加载
4. 检查 `enabled` 是否为 `true`

### 问题3: 规则已触发但视频未保存

**检查项**:
1. 检查 `ViolationRecordingManager` 配置
2. 确认输出路径有写入权限
3. 查看日志中的错误信息

## 总结

通过统一的违规类型管理和通用的 `ProhibitedLabelRule`，新增违规类型变得非常简单：

- **使用通用规则**: 只需修改配置文件，无需编写代码
- **创建专用规则**: 只需3步（创建规则类、注册到ViolationDetector、可选注册类型）
- **统一配置**: 所有违规类型信息集中管理，避免遗漏

这样的设计大大降低了系统的维护成本，提高了开发效率！
