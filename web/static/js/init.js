// 初始化标注JavaScript

let firstFrameImage = null;
let canvas = null;
let ctx = null;
let isDrawing = false;
let startX = 0;
let startY = 0;
let currentRect = null;

// 配置数据
let configData = {
    video_source: {},
    detection_area: null,
    doors: [],
    model_path: '',
    violation_video_path: '',
    violation_rules: [],
    // AI分析设置
    enable_ai_analysis: true,
    ai_analysis_frames: 5,
    // 高级配置
    detection_confidence: 0.5,
    yolo_imgsz: 640,
    force_cpu: false,
    buffer_duration: 10,
    max_buffer_size_mb: 500,
    video_quality: 23,
    tracking_max_age: 30,
    tracking_min_hits: 3
};

// 可用的违规规则定义
const availableRules = [
    {
        rule_name: 'multi_person',
        display_name: '多人通行违规',
        description: '检测门开启时多人同时通过的情况。【需要标注门区域】',
        default_enabled: true,
        requires_door_area: true,
        parameters: {
            threshold: { label: '人数阈值', type: 'number', default: 1, min: 1, max: 10 }
        }
    },
    {
        rule_name: 'warning_light',
        display_name: '警示灯闪烁违规',
        description: '检测识别区域内警示灯闪烁状态。【仅需YOLO识别区域】',
        default_enabled: true,
        requires_door_area: false,
        parameters: {
            duration_seconds: { label: '状态持续时间(秒)', type: 'number', default: 3, min: 1, max: 30 }
        }
    },
    {
        rule_name: 'squat',
        display_name: '违规动作违规',
        description: '检测识别区域内违规动作（squat）。【仅需YOLO识别区域】',
        default_enabled: false,
        requires_door_area: false,
        parameters: {
            duration_seconds: { label: '状态持续时间(秒)', type: 'number', default: 3, min: 1, max: 30 }
        }
    },
    {
        rule_name: 'person_in_area',
        display_name: '识别区域有人违规',
        description: '检测识别区域内有人员时触发违规。【仅需YOLO识别区域】',
        default_enabled: false,
        requires_door_area: false,
        parameters: {
            duration_seconds: { label: '状态持续时间(秒)', type: 'number', default: 3, min: 1, max: 30 }
        }
    }
];

// 当前门标注状态
let currentDoor = {
    door_id: '',
    door_name: '',
    door_area: null
};

// 步骤1: 加载视频第一帧
async function loadFirstFrame() {
    const videoType = document.getElementById('video-type').value;
    const videoPath = document.getElementById('video-path').value;
    const modelPath = document.getElementById('model-path').value;
    const violationPath = document.getElementById('violation-path').value;

    if (!videoPath) {
        alert('请输入视频源路径');
        return;
    }

    // 保存基本配置
    configData.video_source = { type: videoType, path: videoPath };
    configData.model_path = modelPath;
    configData.violation_video_path = violationPath;
    
    // 保存AI分析设置（必填）
    configData.enable_ai_analysis = document.getElementById('enable-ai-analysis').checked;
    
    // 保存高级配置
    configData.detection_confidence = parseFloat(document.getElementById('detection-confidence').value) || 0.5;
    configData.yolo_imgsz = parseInt(document.getElementById('yolo-imgsz').value) || 640;
    configData.force_cpu = document.getElementById('force-cpu').checked;
    configData.buffer_duration = parseInt(document.getElementById('buffer-duration').value) || 10;
    configData.max_buffer_size_mb = parseInt(document.getElementById('max-buffer-size').value) || 500;
    configData.video_quality = parseInt(document.getElementById('video-quality').value) || 23;
    configData.ai_analysis_frames = parseInt(document.getElementById('ai-analysis-frames').value) || 5;
    configData.tracking_max_age = parseInt(document.getElementById('tracking-max-age').value) || 30;
    configData.tracking_min_hits = parseInt(document.getElementById('tracking-min-hits').value) || 3;

    try {
        const response = await fetch('/api/init/get_first_frame', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ type: videoType, path: videoPath })
        });

        const result = await response.json();
        if (result.success) {
            firstFrameImage = new Image();
            firstFrameImage.src = 'data:image/jpeg;base64,' + result.frame;
            firstFrameImage.onload = () => {
                updateProgress(1);
                document.getElementById('step1').style.display = 'none';
                document.getElementById('step2').style.display = 'block';
                initDetectionAreaCanvas();
            };
        } else {
            alert('获取视频帧失败: ' + result.message);
        }
    } catch (error) {
        alert('请求失败: ' + error.message);
    }
}

// 初始化识别区域标注画布
function initDetectionAreaCanvas() {
    canvas = document.getElementById('annotation-canvas');
    ctx = canvas.getContext('2d');

    // 设置画布尺寸
    const maxWidth = window.innerWidth * 0.8;
    const scale = Math.min(1, maxWidth / firstFrameImage.width);
    canvas.width = firstFrameImage.width * scale;
    canvas.height = firstFrameImage.height * scale;

    // 绘制图像
    ctx.drawImage(firstFrameImage, 0, 0, canvas.width, canvas.height);

    // 添加鼠标事件
    canvas.addEventListener('mousedown', startDrawDetectionArea);
    canvas.addEventListener('mousemove', drawDetectionArea);
    canvas.addEventListener('mouseup', endDrawDetectionArea);
}

function startDrawDetectionArea(e) {
    isDrawing = true;
    const rect = canvas.getBoundingClientRect();
    startX = e.clientX - rect.left;
    startY = e.clientY - rect.top;
}

function drawDetectionArea(e) {
    if (!isDrawing) return;

    const rect = canvas.getBoundingClientRect();
    const currentX = e.clientX - rect.left;
    const currentY = e.clientY - rect.top;

    // 重绘图像
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(firstFrameImage, 0, 0, canvas.width, canvas.height);

    // 绘制矩形
    ctx.strokeStyle = '#1890ff';
    ctx.lineWidth = 3;
    ctx.strokeRect(startX, startY, currentX - startX, currentY - startY);
    ctx.fillStyle = 'rgba(24, 144, 255, 0.2)';
    ctx.fillRect(startX, startY, currentX - startX, currentY - startY);

    // 添加文字标签
    ctx.fillStyle = '#1890ff';
    ctx.font = '16px Arial';
    ctx.fillText('识别区域', startX, startY - 5);
}

function endDrawDetectionArea(e) {
    if (!isDrawing) return;
    isDrawing = false;

    const rect = canvas.getBoundingClientRect();
    const endX = e.clientX - rect.left;
    const endY = e.clientY - rect.top;

    // 计算实际坐标（考虑缩放）
    const scale = canvas.width / firstFrameImage.width;
    currentRect = {
        x1: Math.round(Math.min(startX, endX) / scale),
        y1: Math.round(Math.min(startY, endY) / scale),
        x2: Math.round(Math.max(startX, endX) / scale),
        y2: Math.round(Math.max(startY, endY) / scale)
    };
}

function clearCurrentAnnotation() {
    if (!canvas || !ctx) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(firstFrameImage, 0, 0, canvas.width, canvas.height);
    currentRect = null;
}

function finishDetectionArea() {
    if (!currentRect) {
        alert('请先框选识别区域');
        return;
    }

    configData.detection_area = currentRect;
    updateProgress(3);
    document.getElementById('step2').style.display = 'none';
    document.getElementById('step3').style.display = 'block';
    renderRuleSelection();
}

// 初始化门区域标注画布
function initDoorCanvas() {
    canvas = document.getElementById('annotation-canvas-doors');
    ctx = canvas.getContext('2d');

    const maxWidth = window.innerWidth * 0.8;
    const scale = Math.min(1, maxWidth / firstFrameImage.width);
    canvas.width = firstFrameImage.width * scale;
    canvas.height = firstFrameImage.height * scale;

    redrawDoorCanvas();

    canvas.removeEventListener('mousedown', startDrawDetectionArea);
    canvas.removeEventListener('mousemove', drawDetectionArea);
    canvas.removeEventListener('mouseup', endDrawDetectionArea);

    canvas.addEventListener('mousedown', startDrawDoor);
    canvas.addEventListener('mousemove', drawDoor);
    canvas.addEventListener('mouseup', endDrawDoor);

    // 初始化第一个门
    currentDoor = {
        door_id: 'door1',
        door_name: '门1',
        door_area: null
    };
    updateAnnotationType();
}

function redrawDoorCanvas() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(firstFrameImage, 0, 0, canvas.width, canvas.height);

    const scale = canvas.width / firstFrameImage.width;

    // 绘制已标注的门区域
    configData.doors.forEach((door, index) => {
        const doorArea = door.door_area;
        if (doorArea) {
            ctx.strokeStyle = '#52c41a';
            ctx.lineWidth = 2;
            ctx.strokeRect(
                doorArea.x1 * scale,
                doorArea.y1 * scale,
                (doorArea.x2 - doorArea.x1) * scale,
                (doorArea.y2 - doorArea.y1) * scale
            );
            ctx.fillStyle = '#52c41a';
            ctx.font = '14px Arial';
            ctx.fillText(door.door_name, doorArea.x1 * scale, doorArea.y1 * scale - 5);
        }
    });
}

function startDrawDoor(e) {
    isDrawing = true;
    const rect = canvas.getBoundingClientRect();
    startX = e.clientX - rect.left;
    startY = e.clientY - rect.top;
}

function drawDoor(e) {
    if (!isDrawing) return;

    const rect = canvas.getBoundingClientRect();
    const currentX = e.clientX - rect.left;
    const currentY = e.clientY - rect.top;

    redrawDoorCanvas();

    const color = '#1890ff';
    const label = currentDoor.door_name;

    ctx.strokeStyle = color;
    ctx.lineWidth = 3;
    ctx.strokeRect(startX, startY, currentX - startX, currentY - startY);
    ctx.fillStyle = color;
    ctx.font = '16px Arial';
    ctx.fillText(label, startX, startY - 5);
}

function endDrawDoor(e) {
    if (!isDrawing) return;
    isDrawing = false;

    const rect = canvas.getBoundingClientRect();
    const endX = e.clientX - rect.left;
    const endY = e.clientY - rect.top;

    const scale = canvas.width / firstFrameImage.width;
    const areaRect = {
        x1: Math.round(Math.min(startX, endX) / scale),
        y1: Math.round(Math.min(startY, endY) / scale),
        x2: Math.round(Math.max(startX, endX) / scale),
        y2: Math.round(Math.max(startY, endY) / scale)
    };

    // 直接标注门区域
    currentDoor.door_area = areaRect;
    configData.doors.push({ ...currentDoor });
    updateDoorList();
    redrawDoorCanvas();
    
    // 准备标注下一个门
    const doorNum = configData.doors.length + 1;
    currentDoor = {
        door_id: 'door' + doorNum,
        door_name: '门' + doorNum,
        door_area: null
    };

    updateAnnotationType();
}

function updateAnnotationType() {
    const label = currentDoor.door_name + ' - 门区域';
    document.getElementById('current-annotation-type').textContent = label;
}

function clearCurrentDoorAnnotation() {
    currentDoor.door_area = null;
    redrawDoorCanvas();
    updateAnnotationType();
}

function addNextDoor() {
    if (!currentDoor.door_area) {
        alert('请先完成当前门区域的标注');
        return;
    }
    // 门已自动添加到列表中
}

function updateDoorList() {
    const list = document.getElementById('door-list');
    list.innerHTML = '';
    configData.doors.forEach((door, index) => {
        const item = document.createElement('div');
        item.className = 'annotation-item';
        item.innerHTML = `
            <span>${door.door_name} - 已标注门区域</span>
            <button class="delete-btn" onclick="deleteDoor(${index})">删除</button>
        `;
        list.appendChild(item);
    });
}

function deleteDoor(index) {
    configData.doors.splice(index, 1);
    updateDoorList();
    redrawDoorCanvas();
}

function finishDoorAnnotation() {
    // 检查是否有一个正在标注的门（门区域标注了，但还没添加到列表）
    if (currentDoor.door_area) {
        configData.doors.push({ ...currentDoor });
        updateDoorList();
        redrawDoorCanvas();
        console.log('最后一个门已添加到列表');
    }

    const selectedRules = configData.violation_rules.map(r => r.rule_name);

    // 验证必需的标注是否已完成
    if (selectedRules.includes('multi_person')) {
        const hasDoorArea = configData.doors.some(door => door.door_area);
        if (!hasDoorArea) {
            alert('多人通行违规检测需要标注门区域，请至少标注一个门区域');
            return;
        }
    }

    // 进入配置确认步骤
    updateProgress(5);
    document.getElementById('step4').style.display = 'none';
    document.getElementById('step5').style.display = 'block';
    showConfigSummary();
}

// 渲染规则选择界面
function renderRuleSelection() {
    const container = document.getElementById('violation-rules-list');
    container.innerHTML = '';

    availableRules.forEach(rule => {
        const ruleItem = document.createElement('div');
        ruleItem.className = 'rule-item';
        ruleItem.id = `rule-${rule.rule_name}`;

        // 构建参数输入HTML
        let paramsHtml = '';
        if (rule.parameters) {
            paramsHtml = '<div class="rule-params">';
            for (const [paramKey, paramConfig] of Object.entries(rule.parameters)) {
                paramsHtml += `
                    <div class="form-group">
                        <label>${paramConfig.label}:</label>
                        <input type="${paramConfig.type}"
                               id="param-${rule.rule_name}-${paramKey}"
                               value="${paramConfig.default}"
                               min="${paramConfig.min || ''}"
                               max="${paramConfig.max || ''}"
                               style="width: 150px; display: inline-block;">
                    </div>
                `;
            }
            paramsHtml += '</div>';
        }

        ruleItem.innerHTML = `
            <div class="rule-header">
                <input type="checkbox"
                       class="rule-checkbox"
                       id="checkbox-${rule.rule_name}"
                       ${rule.default_enabled ? 'checked' : ''}
                       onchange="toggleRuleSelection('${rule.rule_name}')">
                <div class="rule-name">${rule.display_name}</div>
            </div>
            <div class="rule-description">${rule.description}</div>
            ${paramsHtml}
        `;

        // 默认选中状态
        if (rule.default_enabled) {
            ruleItem.classList.add('selected');
            // 添加到配置
            configData.violation_rules.push({
                rule_name: rule.rule_name,
                enabled: true,
                parameters: {}
            });
            // 设置默认参数值
            if (rule.parameters) {
                for (const [paramKey, paramConfig] of Object.entries(rule.parameters)) {
                    configData.violation_rules[configData.violation_rules.length - 1].parameters[paramKey] = paramConfig.default;
                }
            }
        }

        container.appendChild(ruleItem);
    });
}

// 切换规则选择状态
function toggleRuleSelection(ruleName) {
    const checkbox = document.getElementById(`checkbox-${ruleName}`);
    const ruleItem = document.getElementById(`rule-${ruleName}`);
    const rule = availableRules.find(r => r.rule_name === ruleName);

    if (checkbox.checked) {
        ruleItem.classList.add('selected');
        // 添加到配置
        const params = {};
        if (rule.parameters) {
            for (const [paramKey, paramConfig] of Object.entries(rule.parameters)) {
                const input = document.getElementById(`param-${ruleName}-${paramKey}`);
                params[paramKey] = parseFloat(input.value);
            }
        }
        configData.violation_rules.push({
            rule_name: ruleName,
            enabled: true,
            parameters: params
        });
    } else {
        ruleItem.classList.remove('selected');
        // 从配置中移除
        configData.violation_rules = configData.violation_rules.filter(r => r.rule_name !== ruleName);
    }
}

// 完成规则选择，根据是否需要门区域决定下一步
function finishRuleSelection() {
    if (configData.violation_rules.length === 0) {
        alert('请至少选择一个违规检测规则');
        return;
    }

    // 检查是否有规则需要门区域标注
    const needsDoorArea = configData.violation_rules.some(rule => {
        const ruleInfo = availableRules.find(r => r.rule_name === rule.rule_name);
        return ruleInfo && ruleInfo.requires_door_area;
    });

    if (needsDoorArea) {
        // 需要门区域标注，进入步骤4
        updateProgress(4);
        document.getElementById('step3').style.display = 'none';
        document.getElementById('step4').style.display = 'block';
        initDoorCanvas();
        setupAnnotationOptions();
    } else {
        // 不需要门区域标注，直接进入确认页面
        updateProgress(5);
        document.getElementById('step3').style.display = 'none';
        document.getElementById('step5').style.display = 'block';
        showConfigSummary();
    }
}

// 返回识别区域标注
function backToDetectionArea() {
    updateProgress(2);
    document.getElementById('step3').style.display = 'none';
    document.getElementById('step2').style.display = 'block';
}

// 返回规则选择
function backToRuleSelection() {
    updateProgress(3);
    document.getElementById('step4').style.display = 'none';
    document.getElementById('step3').style.display = 'block';
}

// 根据选择的规则设置标注选项
function setupAnnotationOptions() {
    const selectedRules = configData.violation_rules.map(r => r.rule_name);

    // 更新步骤4的标题和说明
    updateStep4Title(selectedRules);

    // 更新提示信息
    updateAnnotationHint();
}

// 更新步骤4的标题和说明
function updateStep4Title(selectedRules) {
    const stepTitle = document.querySelector('#step4 .step-title');
    const stepInstruction = document.getElementById('door-annotation-instruction');

    stepTitle.textContent = '步骤 4: 标注门区域';
    stepInstruction.textContent = '💡 您选择了多人通行违规检测，需要标注门区域。请在图像上框选每个门的区域。';
}

// 更新标注提示信息
function updateAnnotationHint() {
    const hintDiv = document.getElementById('required-annotations-hint');
    hintDiv.innerHTML = '✅ <strong>门区域标注</strong>: 用于多人通行违规检测，请框选每个门的区域';
}

function showConfigSummary() {
    const summary = document.getElementById('config-summary');
    
    // 构建门区域信息
    let doorsHtml = '';
    if (configData.doors.length > 0) {
        doorsHtml = `
            <p><strong>门区域数量:</strong> ${configData.doors.length}</p>
            <ul>
                ${configData.doors.map(door => `<li>${door.door_name}</li>`).join('')}
            </ul>
        `;
    } else {
        doorsHtml = '<p><strong>门区域:</strong> 未标注（当前规则不需要）</p>';
    }
    
    summary.innerHTML = `
        <h3 style="margin-top: 0; color: #1890ff;">📹 基本配置</h3>
        <p><strong>视频源:</strong> ${configData.video_source.type} - ${configData.video_source.path}</p>
        <p><strong>模型路径:</strong> ${configData.model_path}</p>
        <p><strong>存储路径:</strong> ${configData.violation_video_path}</p>
        <p><strong>识别区域:</strong> (${configData.detection_area.x1}, ${configData.detection_area.y1}) - (${configData.detection_area.x2}, ${configData.detection_area.y2})</p>
        ${doorsHtml}
        
        <h3 style="color: #1890ff;">🤖 AI分析设置</h3>
        <p><strong>AI二次分析:</strong> ${configData.enable_ai_analysis ? '✅ 已启用' : '❌ 未启用'}</p>
        ${configData.enable_ai_analysis ? `<p><strong>AI分析提取帧数:</strong> ${configData.ai_analysis_frames} 帧</p>` : ''}
        
        <h3 style="color: #1890ff;">⚙️ 高级配置</h3>
        <p><strong>检测置信度:</strong> ${configData.detection_confidence}</p>
        <p><strong>YOLO图像尺寸:</strong> ${configData.yolo_imgsz}</p>
        <p><strong>计算模式:</strong> ${configData.force_cpu ? 'CPU模式' : '自动检测 (GPU优先)'}</p>
        <p><strong>视频缓冲时长:</strong> ${configData.buffer_duration} 秒</p>
        <p><strong>最大缓冲内存:</strong> ${configData.max_buffer_size_mb} MB</p>
        <p><strong>视频质量 (CRF):</strong> ${configData.video_quality}</p>
        
        <h3 style="color: #1890ff;">🚨 违规检测规则</h3>
        <ul>
            ${configData.violation_rules.map(rule => {
                const ruleInfo = availableRules.find(r => r.rule_name === rule.rule_name);
                const paramsDesc = Object.entries(rule.parameters)
                    .map(([key, value]) => `${key}: ${value}`)
                    .join(', ');
                const paramsStr = paramsDesc ? ` (${paramsDesc})` : '';
                return `<li>${ruleInfo.display_name}${paramsStr}</li>`;
            }).join('')}
        </ul>
    `;
}

async function saveConfiguration() {
    try {
        const response = await fetch('/api/init/save_config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(configData)
        });

        const result = await response.json();
        if (result.success) {
            updateProgress(6);
            document.getElementById('step5').style.display = 'none';
            document.getElementById('step6').style.display = 'block';
        } else {
            alert('保存配置失败: ' + result.message);
        }
    } catch (error) {
        alert('请求失败: ' + error.message);
    }
}

function goToMonitor() {
    window.location.href = '/monitor';
}

function restartInitialization() {
    window.location.reload();
}

function updateProgress(step) {
    const progress = document.getElementById('progress');
    const percentage = (step / 6) * 100;
    progress.style.width = percentage + '%';
    progress.textContent = `步骤 ${step}/6`;
}

// 切换高级配置面板显示
function toggleAdvancedConfig() {
    const panel = document.getElementById('advanced-config-panel');
    const icon = document.getElementById('advanced-toggle-icon');
    
    if (panel.style.display === 'none') {
        panel.style.display = 'block';
        icon.textContent = '▲';
    } else {
        panel.style.display = 'none';
        icon.textContent = '▼';
    }
}
