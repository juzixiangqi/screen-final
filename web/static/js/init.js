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
    violation_rules: []
};

// 可用的违规规则定义
const availableRules = [
    {
        rule_name: 'multi_person',
        display_name: '多人通行违规',
        description: '检测门开启时多人同时通过的情况，当通过人数超过阈值时触发违规',
        default_enabled: true,
        parameters: {
            threshold: { label: '人数阈值', type: 'number', default: 1, min: 1, max: 10 }
        }
    },
    {
        rule_name: 'warning_light',
        display_name: '警示灯闪烁违规',
        description: '检测警示灯连续开启状态，当连续多帧检测到警示灯开启时触发违规',
        default_enabled: true,
        parameters: {
            min_frames: { label: '连续帧数', type: 'number', default: 3, min: 2, max: 10 }
        }
    },
    {
        rule_name: 'squat',
        display_name: '违规动作违规',
        description: '检测识别区域内是否有违规动作（squat）存在，每个动作只能触发一次违规',
        default_enabled: false,
        parameters: {}
    },
    {
        rule_name: 'person_in_area',
        display_name: '识别区域有人违规',
        description: '检测到识别区域内有人员时触发违规（每人仅触发一次），防止人员误入危险区域',
        default_enabled: false,
        parameters: {}
    }
];

// 当前门标注状态
let currentDoor = {
    door_id: '',
    door_name: '',
    door_area: null,
    warning_light_area: null
};
let isAnnotatingDoor = true; // true: 标注门区域, false: 标注警示灯区域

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

    // 保存配置
    configData.video_source = { type: videoType, path: videoPath };
    configData.model_path = modelPath;
    configData.violation_video_path = violationPath;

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
        door_area: null,
        warning_light_area: null
    };
    isAnnotatingDoor = true;
    updateAnnotationType();
}

function redrawDoorCanvas() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(firstFrameImage, 0, 0, canvas.width, canvas.height);

    const scale = canvas.width / firstFrameImage.width;

    // 绘制已标注的门
    configData.doors.forEach((door, index) => {
        // 绘制门区域 - 只绘制轮廓，不填充
        const doorArea = door.door_area;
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

        // 绘制警示灯区域 - 只绘制轮廓，不填充
        const lightArea = door.warning_light_area;
        ctx.strokeStyle = '#ff4d4f';
        ctx.lineWidth = 2;
        ctx.strokeRect(
            lightArea.x1 * scale,
            lightArea.y1 * scale,
            (lightArea.x2 - lightArea.x1) * scale,
            (lightArea.y2 - lightArea.y1) * scale
        );
        ctx.fillStyle = '#ff4d4f';
        ctx.fillText('警示灯', lightArea.x1 * scale, lightArea.y1 * scale - 5);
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

    const color = isAnnotatingDoor ? '#1890ff' : '#ff4d4f';
    const label = isAnnotatingDoor ? currentDoor.door_name : '警示灯';

    ctx.strokeStyle = color;
    ctx.lineWidth = 3;
    ctx.strokeRect(startX, startY, currentX - startX, currentY - startY);
    // 不使用填充色，只绘制轮廓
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

    const doorAreaCheckbox = document.getElementById('annotate-door-area');
    const warningLightCheckbox = document.getElementById('annotate-warning-light');

    if (isAnnotatingDoor) {
        currentDoor.door_area = areaRect;

        // 根据是否勾选了警示灯，决定下一步
        if (warningLightCheckbox.checked) {
            // 需要标注警示灯，继续标注
            isAnnotatingDoor = false;
        } else {
            // 不需要标注警示灯，直接完成这个门
            configData.doors.push({ ...currentDoor });
            updateDoorList();
            redrawDoorCanvas();
            // 准备标注下一个门
            const doorNum = configData.doors.length + 1;
            currentDoor = {
                door_id: 'door' + doorNum,
                door_name: '门' + doorNum,
                door_area: null,
                warning_light_area: null
            };
        }
    } else {
        // 标注警示灯完成
        currentDoor.warning_light_area = areaRect;
        isAnnotatingDoor = true;
        // 当前门标注完成，添加到列表
        configData.doors.push({ ...currentDoor });
        updateDoorList();
        redrawDoorCanvas();
        // 准备标注下一个门
        const doorNum = configData.doors.length + 1;
        currentDoor = {
            door_id: 'door' + doorNum,
            door_name: '门' + doorNum,
            door_area: null,
            warning_light_area: null
        };
    }

    updateAnnotationType();
}

function updateAnnotationType() {
    const doorAreaCheckbox = document.getElementById('annotate-door-area');
    const warningLightCheckbox = document.getElementById('annotate-warning-light');

    let label = '';
    if (isAnnotatingDoor) {
        if (doorAreaCheckbox.checked) {
            label = currentDoor.door_name + ' - 门区域';
        } else if (warningLightCheckbox.checked) {
            label = currentDoor.door_name + ' - 警示灯区域';
        } else {
            label = '无需标注';
        }
    } else {
        if (warningLightCheckbox.checked) {
            label = currentDoor.door_name + ' - 警示灯区域';
        } else {
            label = '无需标注';
        }
    }

    document.getElementById('current-annotation-type').textContent = label;
}

function clearCurrentDoorAnnotation() {
    if (isAnnotatingDoor) {
        currentDoor.door_area = null;
    } else {
        currentDoor.warning_light_area = null;
        isAnnotatingDoor = true;
    }
    redrawDoorCanvas();
    updateAnnotationType();
}

function addNextDoor() {
    if (!currentDoor.door_area || !currentDoor.warning_light_area) {
        alert('请先完成当前门的标注（门区域和警示灯区域）');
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
            <span>${door.door_name} - 已标注门区域和警示灯区域</span>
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
    // 检查是否有一个正在标注的门（门区域和警示灯都标注了，但还没添加到列表）
    if (currentDoor.door_area && currentDoor.warning_light_area) {
        // 添加到列表
        configData.doors.push({ ...currentDoor });
        updateDoorList();
        redrawDoorCanvas();
        console.log('最后一个门已添加到列表');
    }

    const selectedRules = configData.violation_rules.map(r => r.rule_name);
    const doorAreaCheckbox = document.getElementById('annotate-door-area');
    const warningLightCheckbox = document.getElementById('annotate-warning-light');

    // 验证必需的标注是否已完成
    if (selectedRules.includes('multi_person')) {
        // 需要门区域
        const hasDoorArea = configData.doors.some(door => door.door_area);
        if (!hasDoorArea) {
            alert('多人通行违规检测需要标注门区域，请至少标注一个门区域');
            return;
        }
    }

    if (selectedRules.includes('warning_light')) {
        // 需要警示灯区域
        const hasWarningLight = configData.doors.some(door => door.warning_light_area);
        if (!hasWarningLight) {
            alert('警示灯违规检测需要标注警示灯区域，请至少标注一个警示灯区域');
            return;
        }
    }

    // 如果没有选择任何标注，确保至少有识别区域
    if (!doorAreaCheckbox.checked && !warningLightCheckbox.checked) {
        if (configData.doors.length > 0) {
            // 用户标注了门但没勾选选项，询问是否保留
            const keep = confirm('您未勾选标注选项，但已标注了门区域。是否保留这些标注？（选"确定"保留，选"取消"清除）');
            if (!keep) {
                configData.doors = [];
            }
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

// 完成规则选择，进入门/警示灯标注
function finishRuleSelection() {
    if (configData.violation_rules.length === 0) {
        alert('请至少选择一个违规检测规则');
        return;
    }

    updateProgress(4);
    document.getElementById('step3').style.display = 'none';
    document.getElementById('step4').style.display = 'block';

    // 初始化门标注画布
    initDoorCanvas();

    // 根据选择的规则，设置标注选项和提示
    setupAnnotationOptions();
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

    // 检查是否选择了需要门区域的规则
    const needsDoorArea = selectedRules.includes('multi_person');
    // 检查是否选择了需要警示灯区域的规则
    const needsWarningLight = selectedRules.includes('warning_light');

    // 获取复选框元素
    const doorAreaCheckbox = document.getElementById('annotate-door-area');
    const warningLightCheckbox = document.getElementById('annotate-warning-light');

    // 设置复选框状态和是否必选
    doorAreaCheckbox.checked = needsDoorArea;
    doorAreaCheckbox.disabled = needsDoorArea; // 如果是必需的，则不允许取消

    warningLightCheckbox.checked = needsWarningLight;
    warningLightCheckbox.disabled = needsWarningLight; // 如果是必需的，则不允许取消

    // 更新步骤4的标题和说明
    updateStep4Title(selectedRules);

    // 更新提示信息
    updateAnnotationHint();
}

// 更新步骤4的标题和说明
function updateStep4Title(selectedRules) {
    const stepTitle = document.querySelector('#step4 .step-title');
    const stepInstruction = document.getElementById('door-annotation-instruction');

    // 判断是否需要标注
    const needsDoorArea = selectedRules.includes('multi_person');
    const needsWarningLight = selectedRules.includes('warning_light');
    const needsAnnotation = needsDoorArea || needsWarningLight;

    if (needsAnnotation) {
        // 需要标注
        if (needsDoorArea && needsWarningLight) {
            stepTitle.textContent = '步骤 4: 标注门区域和警示灯区域';
            stepInstruction.textContent = '💡 您选择了多人通行违规检测和警示灯违规检测，需要标注门区域和警示灯区域';
        } else if (needsDoorArea) {
            stepTitle.textContent = '步骤 4: 标注门区域';
            stepInstruction.textContent = '💡 您选择了多人通行违规检测，需要标注门区域';
        } else if (needsWarningLight) {
            stepTitle.textContent = '步骤 4: 标注警示灯区域';
            stepInstruction.textContent = '💡 您选择了警示灯违规检测，需要标注警示灯区域';
        }
    } else {
        // 不需要标注
        stepTitle.textContent = '步骤 4: 区域标注（可选）';
        stepInstruction.textContent = '💡 您选择的规则不需要标注门或警示灯区域。如果需要，可以勾选下方选项进行标注';
    }
}

// 更新标注提示信息
function updateAnnotationHint() {
    const selectedRules = configData.violation_rules.map(r => r.rule_name);

    const doorAreaCheckbox = document.getElementById('annotate-door-area');
    const warningLightCheckbox = document.getElementById('annotate-warning-light');

    const hintDiv = document.getElementById('required-annotations-hint');
    const instructionDiv = document.getElementById('door-annotation-instruction');

    let hints = [];

    // 根据选择的规则给出提示
    if (selectedRules.includes('multi_person')) {
        hints.push('✅ <strong>门区域标注</strong>: 必需（多人通行违规检测需要）');
    } else if (doorAreaCheckbox.checked) {
        hints.push('⚠️ <strong>门区域标注</strong>: 可选（当前选择的规则不需要）');
    }

    if (selectedRules.includes('warning_light')) {
        hints.push('✅ <strong>警示灯区域标注</strong>: 必需（警示灯违规检测需要）');
    } else if (warningLightCheckbox.checked) {
        hints.push('⚠️ <strong>警示灯区域标注</strong>: 可选（当前选择的规则不需要）');
    }

    if (!doorAreaCheckbox.checked && !warningLightCheckbox.checked) {
        hints.push('ℹ️ 当前未选择任何标注，仅检测识别区域内的人员');
    }

    hintDiv.innerHTML = hints.join('<br>');

    // 更新说明文本
    if (selectedRules.includes('person_in_area') &&
        !selectedRules.includes('multi_person') &&
        !selectedRules.includes('warning_light')) {
        instructionDiv.innerHTML = '💡 您选择了"识别区域有人违规"，无需标注门和警示灯区域。如果需要标注，可以勾选上面的选项。';
    } else {
        instructionDiv.innerHTML = '💡 根据选择的违规规则标注相应区域。必需的区域已自动勾选。';
    }
}

function showConfigSummary() {
    const summary = document.getElementById('config-summary');
    summary.innerHTML = `
        <p><strong>视频源:</strong> ${configData.video_source.type} - ${configData.video_source.path}</p>
        <p><strong>模型路径:</strong> ${configData.model_path}</p>
        <p><strong>存储路径:</strong> ${configData.violation_video_path}</p>
        <p><strong>识别区域:</strong> (${configData.detection_area.x1}, ${configData.detection_area.y1}) - (${configData.detection_area.x2}, ${configData.detection_area.y2})</p>
        <p><strong>门数量:</strong> ${configData.doors.length}</p>
        <ul>
            ${configData.doors.map(door => `<li>${door.door_name}</li>`).join('')}
        </ul>
        <p><strong>启用的违规规则:</strong></p>
        <ul>
            ${configData.violation_rules.map(rule => {
                const ruleInfo = availableRules.find(r => r.rule_name === rule.rule_name);
                const paramsDesc = Object.entries(rule.parameters)
                    .map(([key, value]) => `${key}: ${value}`)
                    .join(', ');
                return `<li>${ruleInfo.display_name} (${paramsDesc})</li>`;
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
