# YOLO模型按标签置信度与动态类别配置 实施计划

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 实现YOLO检测支持按标签单独设置置信度阈值，并支持在初始化时动态配置类别名称，而非写死在代码中。

**Architecture:** 
- 修改配置模型支持 `class_configs` 字段，包含类别ID、名称、置信度阈值
- 修改YOLODetector接收类别配置，检测时按类别应用不同置信度
- 保持向后兼容，支持旧的单一置信度配置

**Tech Stack:** Python, Pydantic, Ultralytics YOLO

---

## Task 1: 更新配置模型 - 添加类别配置支持

**Files:**
- Modify: `config/multi_channel_config.py:1-120`

**Step 1: 添加 ClassConfig 模型类**

在 `CommonConfig` 之前添加新的 Pydantic 模型：

```python
class ClassConfig(BaseModel):
    """单个类别的配置"""
    
    class_id: int = Field(description="类别ID")
    name: str = Field(description="类别名称")
    confidence: float = Field(default=0.5, description="该类别的置信度阈值")
    enabled: bool = Field(default=True, description="是否启用该类别")
```

**Step 2: 修改 CommonConfig 添加 class_configs 字段**

修改 `CommonConfig` 类，添加类别配置列表：

```python
class CommonConfig(BaseModel):
    """公共配置 - 所有通道共享的参数"""

    # 模型配置
    model_path: str = Field(default="models/yolo_model.pt", description="YOLO模型路径")

    # 设备配置
    force_cpu: bool = Field(default=False, description="强制使用CPU计算(禁用GPU)")

    # 检测参数 - 向后兼容：如果未提供class_configs则使用此值
    detection_confidence: float = Field(default=0.5, description="YOLO检测全局置信度阈值(向后兼容)")
    
    # 新增：按类别配置
    class_configs: List[ClassConfig] = Field(
        default_factory=list,
        description="各类别详细配置(优先级高于detection_confidence)"
    )
    
    detection_fps: int = Field(
        default=-1, description="检测帧率(-1全速,0不限制,>0指定fps)"
    )

    # CPU优化参数
    yolo_imgsz: int = Field(default=640, description="YOLO输入图像尺寸")
    enable_performance_logging: bool = Field(default=False, description="启用性能日志")
    
    @field_validator('class_configs')
    @classmethod
    def validate_class_configs(cls, v: List[ClassConfig]) -> List[ClassConfig]:
        """验证类别配置"""
        if v:
            # 检查类别ID是否重复
            class_ids = [c.class_id for c in v]
            if len(class_ids) != len(set(class_ids)):
                raise ValueError("类别ID不能重复")
        return v
    
    def get_class_confidence(self, class_id: int) -> float:
        """获取指定类别的置信度阈值"""
        for config in self.class_configs:
            if config.class_id == class_id:
                return config.confidence
        # 如果没有找到特定配置，返回全局置信度
        return self.detection_confidence
    
    def get_class_name(self, class_id: int) -> str:
        """获取指定类别的名称"""
        for config in self.class_configs:
            if config.class_id == class_id:
                return config.name
        return f"class_{class_id}"
    
    def get_enabled_classes(self) -> List[int]:
        """获取启用的类别ID列表"""
        if not self.class_configs:
            return []
        return [c.class_id for c in self.class_configs if c.enabled]
    
    def get_class_names_dict(self) -> Dict[int, str]:
        """获取类别名称字典(兼容旧代码)"""
        if not self.class_configs:
            return {}
        return {c.class_id: c.name for c in self.class_configs if c.enabled}
```

**Step 3: 验证配置模型**

运行验证命令：
```bash
uv run python -c "from config.multi_channel_config import CommonConfig, ClassConfig; c = ClassConfig(class_id=0, name='person', confidence=0.6); print(c)"
```

Expected: 成功输出 ClassConfig 对象

**Step 4: Commit**

```bash
git add config/multi_channel_config.py
git commit -m "feat(config): 添加 ClassConfig 模型支持按类别配置"
```

---

## Task 2: 修改YOLO检测器支持动态类别和按类别置信度

**Files:**
- Modify: `core/detector.py:1-250`

**Step 1: 修改 YOLODetector 初始化参数**

修改 `__init__` 方法，添加 `class_configs` 参数：

```python
def __init__(
    self, 
    model_path: str, 
    confidence_threshold: float = 0.5,
    class_configs: Optional[List[Dict[str, Any]]] = None,
    device: Optional[str] = None, 
    imgsz: int = 640,
    enable_performance_logging: bool = False
):
    """
    初始化YOLO检测器
    
    Args:
        model_path: 模型文件路径
        confidence_threshold: 全局置信度阈值(向后兼容)
        class_configs: 类别配置列表，每个字典包含 class_id, name, confidence, enabled
        device: 计算设备，None表示自动选择
        imgsz: 输入图像尺寸
        enable_performance_logging: 是否启用性能日志
    """
    self.model_path = model_path
    self.confidence_threshold = confidence_threshold
    self.imgsz = imgsz
    self.device = device
    self.enable_performance_logging = enable_performance_logging
    
    # 解析类别配置
    self._class_configs = {}
    self._enabled_classes = set()
    
    if class_configs:
        for config in class_configs:
            class_id = config['class_id']
            self._class_configs[class_id] = {
                'name': config.get('name', f'class_{class_id}'),
                'confidence': config.get('confidence', confidence_threshold),
                'enabled': config.get('enabled', True)
            }
            if config.get('enabled', True):
                self._enabled_classes.add(class_id)
    
    # 如果没有提供类别配置，使用默认的CLASS_NAMES
    if not self._class_configs:
        for class_id, name in self.CLASS_NAMES.items():
            self._class_configs[class_id] = {
                'name': name,
                'confidence': confidence_threshold,
                'enabled': True
            }
            self._enabled_classes.add(class_id)
    
    self.model = None
    self.logger = logging.getLogger(__name__)
    
    if self.enable_performance_logging:
        self.logger.info(f"YOLO检测器初始化: {len(self._enabled_classes)}个启用的类别")
        for class_id in sorted(self._enabled_classes):
            config = self._class_configs[class_id]
            self.logger.info(f"  类别{class_id}: {config['name']}, 置信度={config['confidence']}")
```

**Step 2: 添加辅助方法**

在 `YOLODetector` 类中添加以下方法：

```python
def get_class_name(self, class_id: int) -> str:
    """获取类别名称"""
    if class_id in self._class_configs:
        return self._class_configs[class_id]['name']
    return self.CLASS_NAMES.get(class_id, f"class_{class_id}")

def get_class_confidence(self, class_id: int) -> float:
    """获取类别的置信度阈值"""
    if class_id in self._class_configs:
        return self._class_configs[class_id]['confidence']
    return self.confidence_threshold

def get_enabled_classes(self) -> List[int]:
    """获取启用的类别ID列表"""
    return list(self._enabled_classes)

def get_class_names_dict(self) -> Dict[int, str]:
    """获取类别名称字典(兼容旧代码)"""
    return {cid: self.get_class_name(cid) for cid in self._enabled_classes}
```

**Step 3: 修改 detect 方法支持按类别置信度过滤**

修改 `detect` 方法，在获取结果后按类别置信度进行过滤：

```python
def detect(self, frame: np.ndarray) -> List[DetectionResult]:
    """
    对单帧图像进行检测
    
    Args:
        frame: 输入图像 (BGR格式)
        
    Returns:
        检测结果列表
    """
    if self.model is None:
        raise RuntimeError("模型未加载，请先调用load_model()")
    
    start_time = time.time() if self.enable_performance_logging else 0
    
    try:
        # 使用最低置信度进行YOLO推理，然后在后处理中按类别过滤
        min_confidence = min(
            config['confidence'] 
            for config in self._class_configs.values()
        ) if self._class_configs else self.confidence_threshold
        
        results = self.model(
            frame,
            conf=min_confidence,  # 使用最低置信度确保所有可能的目标都被检测到
            verbose=False,
            imgsz=self.imgsz
        )
        
        detections = []
        
        # 解析检测结果
        for result in results:
            boxes = result.boxes
            if boxes is None:
                continue
                
            for box in boxes:
                class_id = int(box.cls[0])
                confidence = float(box.conf[0])
                
                # 检查类别是否启用
                if class_id not in self._enabled_classes:
                    continue
                
                # 获取该类别的置信度阈值
                class_threshold = self.get_class_confidence(class_id)
                
                # 按类别置信度过滤
                if confidence < class_threshold:
                    continue
                
                # 获取边界框坐标
                x1, y1, x2, y2 = box.xyxy[0].cpu().numpy()
                
                detection = DetectionResult(
                    class_id=class_id,
                    class_name=self.get_class_name(class_id),
                    confidence=confidence,
                    bbox=[float(x1), float(y1), float(x2), float(y2)]
                )
                detections.append(detection)
        
        # 性能日志
        if self.enable_performance_logging:
            elapsed = time.time() - start_time
            self.logger.debug(f"检测完成: {len(detections)}个目标, 耗时{elapsed:.3f}s")
        
        return detections
        
    except Exception as e:
        self.logger.error(f"检测失败: {e}", exc_info=True)
        return []
```

**Step 4: 运行测试**

```bash
uv run python -c "
from core.detector import YOLODetector
import numpy as np

# 测试新接口
detector = YOLODetector(
    model_path='models/yolo_model.pt',
    confidence_threshold=0.5,
    class_configs=[
        {'class_id': 0, 'name': 'person', 'confidence': 0.7, 'enabled': True},
        {'class_id': 1, 'name': 'door', 'confidence': 0.5, 'enabled': True},
    ]
)

print('类别名称:', detector.get_class_name(0))
print('类别置信度:', detector.get_class_confidence(0))
print('启用的类别:', detector.get_enabled_classes())
print('测试通过!')
"
```

Expected: 成功输出类别配置信息

**Step 5: Commit**

```bash
git add core/detector.py
git commit -m "feat(detector): 支持动态类别配置和按类别置信度过滤"
```

---

## Task 3: 更新中央推理服务传递类别配置

**Files:**
- Modify: `core/inference_service.py:60-100`

**Step 1: 修改 InferenceService 初始化参数**

```python
def __init__(
    self,
    model_path: str,
    confidence_threshold: float = 0.5,
    class_configs: Optional[List[Dict[str, Any]]] = None,
    imgsz: int = 640,
    batch_size: int = 4,
    max_queue_size: int = 100,
    inference_fps: int = 30,
):
    """
    初始化中央推理服务
    
    Args:
        model_path: YOLO模型路径
        confidence_threshold: 全局置信度阈值
        class_configs: 类别配置列表
        imgsz: 输入图像尺寸
        batch_size: 批处理大小
        max_queue_size: 最大队列大小
        inference_fps: 推理帧率限制
    """
    self.model_path = model_path
    self.confidence_threshold = confidence_threshold
    self.class_configs = class_configs
    self.imgsz = imgsz
    self.batch_size = batch_size
    self.max_queue_size = max_queue_size
    self.inference_fps = inference_fps
    
    self.detector: Optional[YOLODetector] = None
    self.request_queue: queue.Queue = queue.Queue(maxsize=max_queue_size)
    self.result_cache: Dict[str, DetectionResult] = {}
    self.running = False
    self.worker_thread: Optional[threading.Thread] = None
    
    self.logger = logging.getLogger(__name__)
```

**Step 2: 修改 start 方法传递类别配置**

```python
def start(self) -> None:
    """启动推理服务"""
    if self.running:
        return
    
    self.logger.info("启动中央推理服务...")
    
    # 初始化检测器，传递类别配置
    self.detector = YOLODetector(
        model_path=self.model_path,
        confidence_threshold=self.confidence_threshold,
        class_configs=self.class_configs,
        imgsz=self.imgsz,
        enable_performance_logging=False  # 中央服务不记录详细性能日志
    )
    self.detector.load_model()
    
    self.running = True
    self.worker_thread = threading.Thread(target=self._inference_worker, daemon=True)
    self.worker_thread.start()
    
    self.logger.info(f"中央推理服务已启动，批处理大小: {self.batch_size}")
```

**Step 3: Commit**

```bash
git add core/inference_service.py
git commit -m "feat(inference_service): 传递类别配置到YOLO检测器"
```

---

## Task 4: 更新通道工作器初始化逻辑

**Files:**
- Modify: `core/channel_worker.py:170-190`

**Step 1: 修改通道工作器中的检测器初始化**

找到 `_initialize_detector` 或 `__init__` 中的检测器初始化代码：

```python
def _initialize_detector(self) -> None:
    """初始化检测器"""
    self.logger.info("初始化YOLO检测器...")
    
    # 准备类别配置
    class_configs = None
    if self.common_config.class_configs:
        class_configs = [
            {
                'class_id': c.class_id,
                'name': c.name,
                'confidence': c.confidence,
                'enabled': c.enabled
            }
            for c in self.common_config.class_configs
        ]
    
    self.detector = YOLODetector(
        model_path=self.common_config.model_path,
        confidence_threshold=self.common_config.detection_confidence,
        class_configs=class_configs,
        imgsz=self.common_config.yolo_imgsz,
        enable_performance_logging=self.common_config.enable_performance_logging
    )
    self.detector.load_model()
    
    # 记录类别信息
    if self.common_config.enable_performance_logging:
        class_names = self.detector.get_class_names_dict()
        self.logger.info(f"检测器已加载，支持 {len(class_names)} 个类别:")
        for cid, name in sorted(class_names.items()):
            conf = self.detector.get_class_confidence(cid)
            self.logger.info(f"  [{cid}] {name}: 置信度阈值={conf}")
```

**Step 2: Commit**

```bash
git add core/channel_worker.py
git commit -m "feat(channel_worker): 支持从配置初始化类别配置"
```

---

## Task 5: 更新配置文件示例

**Files:**
- Modify: `config_multi.json`

**Step 1: 更新配置JSON添加类别配置示例**

```json
{
  "common": {
    "model_path": "models/yolo_model.pt",
    "force_cpu": false,
    "detection_confidence": 0.5,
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
      },
      {
        "class_id": 2,
        "name": "warning_light",
        "confidence": 0.8,
        "enabled": true
      },
      {
        "class_id": 3,
        "name": "squat",
        "confidence": 0.75,
        "enabled": true
      },
      {
        "class_id": 4,
        "name": "door_out",
        "confidence": 0.6,
        "enabled": true
      }
    ],
    "detection_fps": -1,
    "yolo_imgsz": 640,
    "enable_performance_logging": false
  },
  "channels": [
    // ... 保持原有通道配置不变
  ]
}
```

**Step 2: 验证配置加载**

```bash
uv run python -c "
from config.multi_channel_config_manager import MultiChannelConfigManager

manager = MultiChannelConfigManager('config_multi.json')
config = manager.load_config()

print('全局置信度:', config.common.detection_confidence)
print('类别配置数量:', len(config.common.class_configs))
for cc in config.common.class_configs:
    print(f'  [{cc.class_id}] {cc.name}: conf={cc.confidence}, enabled={cc.enabled}')
"
```

Expected: 成功输出所有类别配置

**Step 3: Commit**

```bash
git add config_multi.json
git commit -m "config: 添加class_configs配置示例"
```

---

## Task 6: 创建功能测试

**Files:**
- Create: `test_class_config.py`

**Step 1: 编写测试代码**

```python
"""测试按类别置信度和动态类别配置功能"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
from config.multi_channel_config import CommonConfig, ClassConfig
from core.detector import YOLODetector


def test_class_config_model():
    """测试类别配置模型"""
    print("\n=== 测试类别配置模型 ===")
    
    # 测试单个类别配置
    cc = ClassConfig(class_id=0, name="person", confidence=0.7, enabled=True)
    assert cc.class_id == 0
    assert cc.name == "person"
    assert cc.confidence == 0.7
    assert cc.enabled == True
    print("✓ ClassConfig模型工作正常")
    
    # 测试CommonConfig的辅助方法
    common = CommonConfig(
        detection_confidence=0.5,
        class_configs=[
            ClassConfig(class_id=0, name="person", confidence=0.7),
            ClassConfig(class_id=1, name="door", confidence=0.6),
        ]
    )
    
    assert common.get_class_confidence(0) == 0.7
    assert common.get_class_confidence(1) == 0.6
    assert common.get_class_confidence(99) == 0.5  # 未知类别使用全局置信度
    assert common.get_class_name(0) == "person"
    assert common.get_enabled_classes() == [0, 1]
    print("✓ CommonConfig辅助方法工作正常")


def test_detector_with_class_configs():
    """测试带类别配置的检测器"""
    print("\n=== 测试带类别配置的检测器 ===")
    
    class_configs = [
        {'class_id': 0, 'name': 'person', 'confidence': 0.7, 'enabled': True},
        {'class_id': 1, 'name': 'door_open', 'confidence': 0.5, 'enabled': True},
        {'class_id': 2, 'name': 'warning_light', 'confidence': 0.8, 'enabled': False},
    ]
    
    detector = YOLODetector(
        model_path='models/yolo_model.pt',
        confidence_threshold=0.5,
        class_configs=class_configs
    )
    
    # 测试类别名称
    assert detector.get_class_name(0) == 'person'
    assert detector.get_class_name(1) == 'door_open'
    assert detector.get_class_name(2) == 'warning_light'
    
    # 测试置信度
    assert detector.get_class_confidence(0) == 0.7
    assert detector.get_class_confidence(1) == 0.5
    assert detector.get_class_confidence(2) == 0.8
    
    # 测试启用的类别 (类别2被禁用)
    enabled = detector.get_enabled_classes()
    assert 0 in enabled
    assert 1 in enabled
    assert 2 not in enabled
    
    # 测试类别名称字典
    names_dict = detector.get_class_names_dict()
    assert names_dict[0] == 'person'
    assert names_dict[1] == 'door_open'
    assert 2 not in names_dict  # 被禁用的类别不应包含
    
    print("✓ 检测器类别配置工作正常")
    print(f"  启用的类别: {enabled}")
    print(f"  类别名称: {names_dict}")


def test_backward_compatibility():
    """测试向后兼容性 - 不传入class_configs"""
    print("\n=== 测试向后兼容性 ===")
    
    detector = YOLODetector(
        model_path='models/yolo_model.pt',
        confidence_threshold=0.6
    )
    
    # 应该使用默认CLASS_NAMES
    assert detector.get_class_name(0) == 'person'
    assert detector.get_class_name(1) == 'door_open'
    
    # 所有类别使用全局置信度
    assert detector.get_class_confidence(0) == 0.6
    assert detector.get_class_confidence(1) == 0.6
    
    # 所有默认类别都应该启用
    enabled = detector.get_enabled_classes()
    assert len(enabled) == len(detector.CLASS_NAMES)
    
    print("✓ 向后兼容性正常")
    print(f"  默认启用的类别数: {len(enabled)}")


def test_config_loading():
    """测试配置加载"""
    print("\n=== 测试配置加载 ===")
    
    from config.multi_channel_config_manager import MultiChannelConfigManager
    
    # 检查配置文件是否存在
    if not os.path.exists('config_multi.json'):
        print("⚠ config_multi.json不存在，跳过配置加载测试")
        return
    
    manager = MultiChannelConfigManager('config_multi.json')
    config = manager.load_config()
    
    print(f"✓ 配置加载成功")
    print(f"  全局置信度: {config.common.detection_confidence}")
    print(f"  类别配置数: {len(config.common.class_configs)}")
    
    if config.common.class_configs:
        for cc in config.common.class_configs:
            print(f"    [{cc.class_id}] {cc.name}: conf={cc.confidence}, enabled={cc.enabled}")


if __name__ == "__main__":
    print("开始测试按类别置信度和动态类别配置功能...")
    
    try:
        test_class_config_model()
        test_detector_with_class_configs()
        test_backward_compatibility()
        test_config_loading()
        
        print("\n" + "="*50)
        print("✓ 所有测试通过!")
        print("="*50)
        
    except Exception as e:
        print(f"\n✗ 测试失败: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
```

**Step 2: 运行测试**

```bash
uv run python test_class_config.py
```

Expected: 所有测试通过

**Step 3: Commit**

```bash
git add test_class_config.py
git commit -m "test: 添加按类别置信度和动态类别配置功能测试"
```

---

## Task 7: 更新文档

**Files:**
- Modify: `AGENTS.md` 添加新功能说明

**Step 1: 在AGENTS.md中添加配置说明**

在"添加新违规规则"章节后添加：

```markdown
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
```

**Step 2: Commit**

```bash
git add AGENTS.md
git commit -m "docs: 添加按类别置信度配置说明"
```

---

## 验证清单

完成所有任务后，验证以下内容：

- [ ] 配置模型支持 `ClassConfig` 和 `class_configs` 字段
- [ ] YOLO检测器可以接收 `class_configs` 参数
- [ ] 检测时按类别置信度正确过滤结果
- [ ] 向后兼容：不传 `class_configs` 时使用全局置信度
- [ ] 配置文件 `config_multi.json` 包含示例配置
- [ ] 所有测试通过
- [ ] 文档已更新

---

## 回滚方案

如果需要回滚：

```bash
# 查看提交历史
git log --oneline -10

# 回滚到修改前的状态
git reset --hard <commit-before-changes>

# 或逐个撤销提交
git revert <commit-hash>
```
