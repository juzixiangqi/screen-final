# YOLO类别自动识别实施计划

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 实现YOLO模型类别的自动识别功能，支持零配置启动，前端可视化配置。

**Architecture:** 
- 后端修改YOLODetector和配置模型，支持从模型自动读取类别信息，默认置信度0.2
- 新增API端点供前端获取模型类别
- 前端初始化页面添加类别配置面板，支持从模型加载类别并调整置信度和启用状态

**Tech Stack:** Python 3.11, FastAPI, Pydantic, Ultralytics YOLO, JavaScript (原生)

---

## 前置检查

### Task 0: 确认项目结构

**Files:**
- Check: `config_multi.json`
- Check: `config/multi_channel_config.py`
- Check: `core/detector.py`
- Check: `core/channel_worker.py`
- Check: `web/app.py`
- Check: `web/static/js/init_multi.js`

**Step 1: 确认模型文件存在**

Run: `ls models/`
Expected: 显示可用的.pt模型文件

**Step 2: 确认当前配置**

Run: `cat config_multi.json | head -50`
Expected: 显示当前的class_configs配置

---

## 第一阶段: 后端配置模型调整

### Task 1: 修改配置模型 - 移除强制class_configs要求

**Files:**
- Modify: `config/multi_channel_config.py:112-115`

**Step 1: 查看当前配置模型**

Read: `config/multi_channel_config.py` lines 97-158

**Step 2: 修改CommonConfig类**

将 `class_configs` 字段的验证从必填改为可选，并添加 `default_class_confidence` 字段：

```python
class CommonConfig(BaseModel):
    """公共配置 - 所有通道共享的参数"""

    # 模型配置
    model_path: str = Field(default="models/yolo_model.pt", description="YOLO模型路径")

    # 设备配置
    force_cpu: bool = Field(default=False, description="强制使用CPU计算(禁用GPU)")

    # 检测参数 - 向后兼容：如果未提供class_configs则使用此值
    detection_confidence: float = Field(
        default=0.5, description="YOLO检测全局置信度阈值(向后兼容)"
    )

    # 新增：默认类别置信度（当自动识别类别时使用）
    default_class_confidence: float = Field(
        default=0.2,
        description="默认类别置信度阈值(自动识别类别时使用)",
        ge=0.0,
        le=1.0,
    )

    # 按类别配置（现在为可选）
    class_configs: List[ClassConfig] = Field(
        default_factory=list,
        description="各类别详细配置(可选，为空时自动从模型读取)",
    )
```

**Step 3: 移除强制验证**

删除或注释掉 `validate_class_configs` 验证器中的强制检查（如果存在）：

```python
@field_validator("class_configs")
@classmethod
def validate_class_configs(cls, v: List[ClassConfig]) -> List[ClassConfig]:
    """验证类别配置（不再强制要求提供）"""
    if v:
        # 检查类别ID是否重复
        class_ids = [c.class_id for c in v]
        if len(class_ids) != len(set(class_ids)):
            raise ValueError("类别ID不能重复")
    return v
```

**Step 4: 验证修改**

Run: `python -c "from config.multi_channel_config import CommonConfig; c = CommonConfig(); print('default_class_confidence:', c.default_class_confidence)"`
Expected: `default_class_confidence: 0.2`

**Step 5: Commit**

```bash
git add config/multi_channel_config.py
git commit -m "feat(config): 添加default_class_confidence字段，使class_configs可选"
```

---

### Task 2: 修改YOLODetector支持自动识别

**Files:**
- Modify: `core/detector.py:64-145`

**Step 1: 查看当前YOLODetector初始化代码**

Read: `core/detector.py` lines 64-122

**Step 2: 修改__init__方法**

```python
class YOLODetector:
    """YOLO检测器"""

    def __init__(
        self,
        model_path: str,
        class_configs: Optional[List[Dict[str, Any]]] = None,
        confidence_threshold: float = 0.5,
        default_class_confidence: float = 0.2,
        device: Optional[str] = None,
        imgsz: int = 640,
        enable_performance_logging: bool = False,
    ):
        """
        初始化YOLO检测器

        Args:
            model_path: 模型文件路径
            class_configs: 类别配置列表（可选，为空时自动从模型读取）
            confidence_threshold: 全局置信度阈值
            default_class_confidence: 默认类别置信度（自动识别时使用）
            device: 计算设备，None表示自动选择
            imgsz: 输入图像尺寸
            enable_performance_logging: 是否启用性能日志
        """
        self.model_path = model_path
        self.confidence_threshold = confidence_threshold
        self.default_class_confidence = default_class_confidence
        self.imgsz = imgsz
        self.device = device
        self.enable_performance_logging = enable_performance_logging

        # 性能统计
        self.total_detect_time = 0.0
        self.detect_count = 0

        # 自动选择设备
        if device is None:
            self.device = "cuda" if torch.cuda.is_available() else "cpu"

        logger.info(f"使用设备: {self.device}, 图像尺寸: {self.imgsz}")

        # 先加载模型以获取类别信息
        self.model: Optional[YOLO] = None
        if not self.load_model():
            raise RuntimeError(f"无法加载模型: {model_path}")

        # 解析类别配置
        self._class_configs: Dict[int, Dict[str, Any]] = {}
        self._enabled_classes: set = set()

        if class_configs:
            # 使用用户提供的配置
            self._parse_user_class_configs(class_configs)
            logger.info(f"使用用户提供的类别配置，共 {len(class_configs)} 个类别")
        else:
            # 自动从模型读取类别
            self._auto_detect_class_configs()
            logger.info(f"自动从模型读取类别配置，共 {len(self._class_configs)} 个类别")
```

**Step 3: 添加_parse_user_class_configs方法**

```python
    def _parse_user_class_configs(self, class_configs: List[Dict[str, Any]]) -> None:
        """
        解析用户提供的类别配置

        Args:
            class_configs: 用户提供的类别配置列表
        """
        for config in class_configs:
            class_id = config["class_id"]
            self._class_configs[class_id] = {
                "name": config.get("name", f"class_{class_id}"),
                "confidence": config.get("confidence", self.confidence_threshold),
                "enabled": config.get("enabled", True),
            }
            if config.get("enabled", True):
                self._enabled_classes.add(class_id)
```

**Step 4: 添加_auto_detect_class_configs方法**

```python
    def _auto_detect_class_configs(self) -> None:
        """
        自动从YOLO模型读取类别配置
        为每个类别生成默认配置（默认启用，置信度0.2）
        """
        if not self.model or not hasattr(self.model, "names"):
            logger.warning("模型未加载或没有names属性，无法自动识别类别")
            return

        model_names = dict(self.model.names)
        logger.info(f"从模型读取到 {len(model_names)} 个类别")

        for class_id, name in model_names.items():
            self._class_configs[class_id] = {
                "name": name,
                "confidence": self.default_class_confidence,
                "enabled": True,  # 默认全部启用
            }
            self._enabled_classes.add(class_id)

        # 显示识别的类别
        enabled_names = {cid: self._class_configs[cid]["name"] for cid in self._enabled_classes}
        logger.info(f"自动识别的类别: {enabled_names}")
```

**Step 5: 修改load_model方法**

```python
    def load_model(self) -> bool:
        """
        加载YOLO模型

        Returns:
            是否成功加载
        """
        try:
            logger.info(f"加载YOLO模型: {self.model_path}")
            self.model = YOLO(self.model_path)

            # 移动模型到指定设备
            if self.device == "cuda":
                self.model.to("cuda")

            logger.info("YOLO模型加载成功")
            return True

        except Exception as e:
            logger.error(f"加载YOLO模型失败: {e}", exc_info=True)
            return False
```

**Step 6: 添加类方法用于获取模型类别（无需实例化）**

```python
    @staticmethod
    def get_model_classes(model_path: str) -> List[Dict[str, Any]]:
        """
        静态方法：获取YOLO模型的类别信息（无需实例化检测器）

        Args:
            model_path: 模型文件路径

        Returns:
            类别列表，每个类别包含class_id, name
        """
        try:
            # 临时加载模型
            model = YOLO(model_path)

            if not hasattr(model, "names"):
                return []

            classes = []
            for class_id, name in model.names.items():
                classes.append({
                    "class_id": class_id,
                    "name": name,
                })

            # 释放模型
            del model
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

            return classes

        except Exception as e:
            logger.error(f"获取模型类别失败: {e}")
            return []
```

**Step 7: 修改channel_worker.py中的检测器初始化**

**Files:**
- Modify: `core/channel_worker.py:186-210`

```python
            # 2. 初始化YOLO检测器
            logger.info(f"[2/7] 初始化YOLO检测器...")

            # 准备类别配置
            class_configs = None
            if self.common_config.class_configs:
                # 使用用户提供的配置
                class_configs = [
                    {
                        "class_id": c.class_id,
                        "name": c.name,
                        "confidence": c.confidence,
                        "enabled": c.enabled,
                    }
                    for c in self.common_config.class_configs
                ]
                logger.info(f"使用配置的class_configs: {len(class_configs)} 个类别")
            else:
                logger.info("未提供class_configs，将自动从模型读取类别")

            self.detector = YOLODetector(
                model_path=self.common_config.model_path,
                class_configs=class_configs,
                confidence_threshold=self.common_config.detection_confidence,
                default_class_confidence=self.common_config.default_class_confidence,
                imgsz=self.common_config.yolo_imgsz,
                enable_performance_logging=self.common_config.enable_performance_logging,
            )
```

**Step 8: 删除或注释强制检查代码**

在 `core/channel_worker.py` 中找到并删除：

```python
# 删除这段代码
if not self.common_config.class_configs:
    raise ValueError("必须在配置中提供 class_configs 类别配置")
```

**Step 9: 测试检测器**

Run: `python -c "from core.detector import YOLODetector; print('YOLODetector导入成功')"`
Expected: `YOLODetector导入成功`

**Step 10: Commit**

```bash
git add core/detector.py core/channel_worker.py
git commit -m "feat(detector): 支持自动从YOLO模型读取类别配置"
```

---

## 第二阶段: 后端API开发

### Task 3: 新增获取模型类别API

**Files:**
- Modify: `web/app.py`

**Step 1: 查看当前app.py结构**

Read: `web/app.py` lines 1-50

**Step 2: 在import部分添加YOLODetector导入**

```python
from core.detector import YOLODetector
```

**Step 3: 在API路由部分添加新端点**

找到 `# === 配置相关API ===` 部分，在其上方添加：

```python
# === 模型相关API ===


@app.get("/api/model/classes")
async def get_model_classes(model_path: Optional[str] = Query(default=None)):
    """
    获取YOLO模型的类别信息
    
    用于初始化页面加载模型类别
    
    Args:
        model_path: 模型路径（可选，默认使用配置中的路径）
    
    Returns:
        类别列表和模型信息
    """
    try:
        # 确定模型路径
        if not model_path:
            # 从配置中获取
            if multi_channel_config_manager.config_exists():
                config = multi_channel_config_manager.load_config()
                model_path = config.common.model_path
            else:
                return {
                    "success": False,
                    "error": "NO_MODEL_PATH",
                    "message": "未提供模型路径且配置不存在"
                }
        
        # 检查模型文件是否存在
        import os
        if not os.path.exists(model_path):
            # 尝试相对路径
            project_root = Path(__file__).parent.parent
            alt_path = project_root / model_path
            if alt_path.exists():
                model_path = str(alt_path)
            else:
                return {
                    "success": False,
                    "error": "MODEL_NOT_FOUND",
                    "message": f"模型文件不存在: {model_path}"
                }
        
        # 获取模型类别
        classes = YOLODetector.get_model_classes(model_path)
        
        if not classes:
            return {
                "success": False,
                "error": "NO_CLASSES",
                "message": "无法从模型读取类别信息"
            }
        
        # 添加默认配置
        default_confidence = 0.2
        for cls in classes:
            cls["confidence"] = default_confidence
            cls["enabled"] = True
        
        return {
            "success": True,
            "classes": classes,
            "model_info": {
                "path": model_path,
                "total_classes": len(classes)
            }
        }
        
    except Exception as e:
        logger.error(f"获取模型类别失败: {e}", exc_info=True)
        return {
            "success": False,
            "error": "INTERNAL_ERROR",
            "message": str(e)
        }
```

**Step 4: 测试API**

Run: `python -c "from web.app import app; print('API添加成功')"`
Expected: `API添加成功`

**Step 5: Commit**

```bash
git add web/app.py
git commit -m "feat(api): 添加获取YOLO模型类别的API端点"
```

---

## 第三阶段: 前端开发

### Task 4: 在init_multi.js中添加类别配置功能

**Files:**
- Modify: `web/static/js/init_multi.js`

**Step 1: 查看当前init_multi.js结构**

Read: `web/static/js/init_multi.js` lines 1-50

**Step 2: 修改默认类别配置**

将第17-24行的DEFAULT_CLASS_CONFIGS改为空数组：

```javascript
// 默认类别配置（现在为空，从模型加载）
const DEFAULT_CLASS_CONFIGS = [];
```

**Step 3: 添加模型路径状态**

在全局状态部分（line 4-14）添加：

```javascript
// 全局状态
let currentStep = 1;
let channels = [];
let currentChannelIndex = 0;
let channelAnnotations = {};
let canvas, ctx;
let isDrawing = false;
let startX, startY;
let currentImage = null;
let currentAnnotationType = 'detection_area';
let currentDoorIndex = -1;
let classConfigs = []; // 类别配置列表
let currentModelPath = ''; // 当前选择的模型路径
```

**Step 4: 修改initializeClassConfigs函数**

```javascript
// 初始化类别配置
function initializeClassConfigs() {
    // 不再使用硬编码默认值，而是从模型加载
    classConfigs = [];
}
```

**Step 5: 添加从模型加载类别的函数**

在文件合适位置添加（建议在initializeClassConfigs之后）：

```javascript
// 从模型加载类别配置
async function loadClassesFromModel() {
    const modelPath = document.getElementById('model-path')?.value || '';
    
    if (!modelPath) {
        alert('请先选择模型文件');
        return;
    }
    
    try {
        const response = await fetch(`/api/model/classes?model_path=${encodeURIComponent(modelPath)}`);
        const data = await response.json();
        
        if (data.success) {
            classConfigs = data.classes;
            currentModelPath = modelPath;
            renderClassConfigs();
            
            // 显示成功消息
            const msg = document.getElementById('class-load-message');
            if (msg) {
                msg.textContent = `成功加载 ${data.classes.length} 个类别`;
                msg.className = 'success-message';
                setTimeout(() => { msg.textContent = ''; }, 3000);
            }
        } else {
            alert(`加载类别失败: ${data.message}`);
        }
    } catch (error) {
        console.error('加载类别失败:', error);
        alert('加载类别失败，请检查网络连接');
    }
}
```

**Step 6: 添加批量操作函数**

```javascript
// 全选所有类别
function selectAllClasses() {
    classConfigs.forEach(config => config.enabled = true);
    renderClassConfigs();
}

// 全不选
function deselectAllClasses() {
    classConfigs.forEach(config => config.enabled = false);
    renderClassConfigs();
}

// 设置所有类别的默认置信度
function setAllClassConfidences() {
    const defaultConf = parseFloat(document.getElementById('default-confidence')?.value || 0.2);
    classConfigs.forEach(config => {
        config.confidence = defaultConf;
    });
    renderClassConfigs();
}
```

**Step 7: 修改renderClassConfigs函数**

修改现有的renderClassConfigs函数（lines 40-74）以改进UI：

```javascript
// 渲染类别配置UI
function renderClassConfigs() {
    const container = document.getElementById('class-configs-container');
    if (!container) return;
    
    if (classConfigs.length === 0) {
        container.innerHTML = `
            <div class="no-classes-message">
                <p>尚未加载类别配置</p>
                <p>请点击"从模型加载类别"按钮，或手动添加类别</p>
            </div>
        `;
        return;
    }
    
    let html = `
        <table class="class-config-table">
            <thead>
                <tr>
                    <th>类别ID</th>
                    <th>类别名称</th>
                    <th>置信度阈值</th>
                    <th>启用</th>
                    <th>操作</th>
                </tr>
            </thead>
            <tbody>
    `;
    
    classConfigs.forEach((config, index) => {
        html += `
            <tr class="${!config.enabled ? 'disabled' : ''}">
                <td>${config.class_id}</td>
                <td>${config.name}</td>
                <td>
                    <input type="number" 
                           value="${config.confidence}" 
                           min="0.01" max="1.0" step="0.05"
                           onchange="updateClassConfig(${index}, 'confidence', this.value)"
                           class="confidence-input">
                </td>
                <td>
                    <input type="checkbox" 
                           ${config.enabled ? 'checked' : ''}
                           onchange="toggleClassConfig(${index}, this.checked)">
                </td>
                <td>
                    <button class="delete-btn" onclick="removeClassConfig(${index})">删除</button>
                </td>
            </tr>
        `;
    });
    
    html += '</tbody></table>';
    container.innerHTML = html;
}
```

**Step 8: Commit**

```bash
git add web/static/js/init_multi.js
git commit -m "feat(frontend): 添加从模型加载类别的功能"
```

---

### Task 5: 修改init_multi.html添加类别配置UI

**Files:**
- Modify: `web/templates/init_multi.html`

**Step 1: 查看当前HTML结构**

找到模型选择部分（可能在Step 1或Step 2）

**Step 2: 在模型选择后添加类别配置面板**

在模型配置部分后面添加：

```html
<!-- 类别配置面板 -->
<div class="config-section" id="class-config-section">
    <h3>类别配置</h3>
    <p class="section-desc">配置YOLO模型要检测的类别及其置信度阈值</p>
    
    <div class="class-config-controls">
        <button type="button" class="btn btn-primary" onclick="loadClassesFromModel()">
            从模型加载类别
        </button>
        <button type="button" class="btn btn-secondary" onclick="addClassConfig()">
            手动添加类别
        </button>
        <span id="class-load-message"></span>
    </div>
    
    <div class="class-config-batch-controls">
        <button type="button" class="btn btn-small" onclick="selectAllClasses()">全选</button>
        <button type="button" class="btn btn-small" onclick="deselectAllClasses()">全不选</button>
        <label>
            默认置信度:
            <input type="number" id="default-confidence" value="0.2" 
                   min="0.01" max="1.0" step="0.05" class="confidence-input">
            <button type="button" class="btn btn-small" onclick="setAllClassConfidences()">应用到全部</button>
        </label>
    </div>
    
    <div id="class-configs-container" class="class-configs-container">
        <div class="no-classes-message">
            <p>尚未加载类别配置</p>
            <p>请点击"从模型加载类别"按钮，或手动添加类别</p>
        </div>
    </div>
</div>
```

**Step 3: 添加CSS样式（如果内联）**

在HTML的`<style>`部分添加：

```css
.class-config-section {
    margin: 20px 0;
    padding: 15px;
    border: 1px solid #ddd;
    border-radius: 8px;
}

.class-config-controls {
    margin-bottom: 15px;
    display: flex;
    gap: 10px;
    align-items: center;
}

.class-config-batch-controls {
    margin-bottom: 15px;
    padding: 10px;
    background: #f5f5f5;
    border-radius: 4px;
    display: flex;
    gap: 15px;
    align-items: center;
    flex-wrap: wrap;
}

.class-config-table {
    width: 100%;
    border-collapse: collapse;
}

.class-config-table th,
.class-config-table td {
    padding: 10px;
    text-align: left;
    border-bottom: 1px solid #ddd;
}

.class-config-table th {
    background: #f5f5f5;
    font-weight: bold;
}

.class-config-table tr.disabled {
    opacity: 0.5;
}

.confidence-input {
    width: 80px;
    padding: 5px;
}

.no-classes-message {
    text-align: center;
    padding: 30px;
    color: #666;
}

.success-message {
    color: #4caf50;
    margin-left: 10px;
}
```

**Step 4: Commit**

```bash
git add web/templates/init_multi.html
git commit -m "feat(ui): 在初始化页面添加类别配置面板"
```

---

## 第四阶段: 测试与验证

### Task 6: 测试后端功能

**Step 1: 测试配置模型**

Run: `python -c "
from config.multi_channel_config import CommonConfig
config = CommonConfig()
print('default_class_confidence:', config.default_class_confidence)
print('class_configs (empty):', config.class_configs)
"`
Expected: 
```
default_class_confidence: 0.2
class_configs (empty): []
```

**Step 2: 测试检测器自动识别**

Run: `python -c "
from core.detector import YOLODetector
classes = YOLODetector.get_model_classes('models/yolov8s.pt')
print(f'Found {len(classes)} classes')
print('First 3:', classes[:3])
"`
Expected: 显示类别列表（如果模型存在）

**Step 3: 测试API**

启动Web服务器：
Run: `python -m web.app`

在另一个终端测试API：
Run: `curl "http://localhost:8080/api/model/classes?model_path=models/yolov8s.pt"`
Expected: 返回JSON格式的类别列表

**Step 4: Commit测试结果**

```bash
git commit -m "test: 验证后端类别自动识别功能" --allow-empty
```

---

### Task 7: 测试前端功能

**Step 1: 启动完整系统**

Run: `start_multi_channel.bat` 或 `uv run python -m web.app`

**Step 2: 打开初始化页面**

访问: `http://localhost:8080/init`

**Step 3: 测试流程**

1. 选择模型文件
2. 点击"从模型加载类别"按钮
3. 验证类别列表是否正确显示
4. 修改某些类别的置信度
5. 禁用某些类别
6. 保存配置

**Step 4: 验证配置文件**

Run: `cat config_multi.json | python -m json.tool`
Expected: 看到保存的class_configs配置

**Step 5: 测试零配置启动**

1. 删除config_multi.json
2. 使用默认配置启动系统
3. 验证系统自动从模型读取类别

**Step 6: Commit测试文档**

```bash
git commit -m "docs: 添加测试验证步骤" --allow-empty
```

---

### Task 8: 文档更新

**Files:**
- Modify: `AGENTS.md`
- Modify: `README.md`（如果存在）

**Step 1: 更新AGENTS.md**

在配置按类别置信度部分更新为：

```markdown
### 配置按类别置信度

YOLO检测支持为每个类别设置不同的置信度阈值：

1. **自动识别模式**（推荐）：
   - 在 `config_multi.json` 中不提供 `class_configs`
   - 系统启动时会自动从YOLO模型读取所有类别
   - 所有类别默认启用，默认置信度0.2（可通过 `default_class_confidence` 调整）

2. **手动配置模式**（精细控制）：
   - 在 `config_multi.json` 的 `common.class_configs` 中配置每个类别：

   ```json
   {
     "common": {
       "default_class_confidence": 0.2,
       "class_configs": [
         {
           "class_id": 0,
           "name": "person",
           "confidence": 0.7,
           "enabled": true
         }
       ]
     }
   }
   ```

3. **配置字段说明**：
   - `default_class_confidence`: 默认置信度阈值（0-1），自动识别时使用
   - `class_id`: 模型输出的类别ID
   - `name`: 类别名称（用于显示和日志）
   - `confidence`: 该类别的置信度阈值（0-1）
   - `enabled`: 是否启用该类别检测
```

**Step 2: Commit文档更新**

```bash
git add AGENTS.md
git commit -m "docs: 更新类别配置文档，添加自动识别说明"
```

---

## 第五阶段: 集成测试

### Task 9: 完整系统测试

**Step 1: 清理环境**

Run: `rm config_multi.json`（备份旧配置）

**Step 2: 测试完整初始化流程**

1. 访问 `/init`
2. 选择模型
3. 点击"加载类别"
4. 调整配置
5. 配置通道
6. 保存

**Step 3: 验证启动**

Run: `uv run python -m web.app`

Expected: 系统正常启动，日志显示"自动从模型读取类别配置"

**Step 4: 功能验证**

1. 启动监控
2. 检查检测框是否正确显示
3. 检查只有启用的类别被检测

**Step 5: 回滚测试**

1. 停止系统
2. 恢复旧配置
3. 验证旧配置仍然工作

**Step 6: 最终Commit**

```bash
git add -A
git commit -m "feat: 完成YOLO类别自动识别功能实现

- 支持从YOLO模型自动读取类别信息
- 默认置信度0.2，所有类别默认启用
- 前端可视化配置界面
- 向后兼容现有配置"
```

---

## 验收标准

- [ ] 未提供class_configs时系统能正常启动
- [ ] 系统自动从YOLO模型读取所有类别
- [ ] 默认置信度为0.2
- [ ] 前端能加载并显示模型类别
- [ ] 用户可以在前端启用/禁用类别
- [ ] 用户可以在前端调整置信度
- [ ] 现有配置文件继续工作（向后兼容）
- [ ] 文档已更新

---

## 回滚计划

如果出现问题：

1. 恢复配置文件中的class_configs
2. 回滚代码到上一个commit：
   ```bash
   git log --oneline -5
   git reset --hard <commit-hash>
   ```
3. 或者使用 `git revert` 撤销特定commit

## 注意事项

1. 临时加载模型获取类别时会占用GPU内存，确保有足够显存
2. 大型模型（如YOLOv8x）加载可能需要更长时间
3. 前端加载类别时需要显示loading状态
4. 错误处理需要完善，避免页面卡住
