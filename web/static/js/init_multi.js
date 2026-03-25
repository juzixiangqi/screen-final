// 多通道初始化脚本

// 全局状态
let currentStep = 1;
let channels = [];
let currentChannelIndex = 0;
let channelAnnotations = {}; // 存储每个通道的标注数据
let canvas, ctx;
let isDrawing = false;
let startX, startY;
let currentImage = null;
let currentAnnotationType = 'detection_area'; // 当前标注类型: detection_area 或 door_area
let currentDoorIndex = -1; // 当前正在标注的门索引
let classConfigs = []; // 类别配置列表

// 默认类别配置（现在为空，从模型加载）
const DEFAULT_CLASS_CONFIGS = [];

// 初始化
document.addEventListener('DOMContentLoaded', function() {
    initializeChannels();
    initializeClassConfigs();
    renderChannels();
    renderClassConfigs();
    updateStepIndicators();
});

// 初始化类别配置
function initializeClassConfigs() {
    // 不再使用硬编码默认值，而是从模型加载
    classConfigs = [];
}

// 从模型加载类别配置
async function loadClassesFromModel() {
    // 获取模型路径，优先从选择框获取
    let modelPath = '';
    const modelSelect = document.getElementById('model-select');
    if (modelSelect && modelSelect.value) {
        modelPath = modelSelect.value;
    }

    if (!modelPath) {
        alert('请先选择模型文件');
        return;
    }

    // 显示加载状态
    const msg = document.getElementById('class-load-message');
    if (msg) {
        msg.textContent = '正在加载...';
        msg.className = 'loading-message';
    }

    try {
        const response = await fetch(`/api/model/classes?model_path=${encodeURIComponent(modelPath)}`);
        const data = await response.json();

        if (data.success) {
            classConfigs = data.classes;
            renderClassConfigs();

            // 显示成功消息
            if (msg) {
                msg.textContent = `成功加载 ${data.classes.length} 个类别`;
                msg.className = 'success-message';
                setTimeout(() => { msg.textContent = ''; }, 3000);
            }
        } else {
            alert(`加载类别失败: ${data.message}`);
            if (msg) {
                msg.textContent = '加载失败';
                msg.className = 'error-message';
            }
        }
    } catch (error) {
        console.error('加载类别失败:', error);
        alert('加载类别失败，请检查网络连接');
        if (msg) {
            msg.textContent = '加载失败';
            msg.className = 'error-message';
        }
    }
}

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

// 更新类别配置
function updateClassConfig(index, field, value) {
    if (field === 'class_id') {
        classConfigs[index][field] = parseInt(value);
    } else if (field === 'confidence') {
        classConfigs[index][field] = parseFloat(value);
    } else {
        classConfigs[index][field] = value;
    }
}

// 切换类别启用状态
function toggleClassConfig(index, enabled) {
    classConfigs[index].enabled = enabled;
    renderClassConfigs();
}

// 添加新类别配置
function addClassConfig() {
    const newId = classConfigs.length > 0 ? Math.max(...classConfigs.map(c => c.class_id)) + 1 : 0;
    classConfigs.push({
        class_id: newId,
        name: `class_${newId}`,
        confidence: 0.5,
        enabled: true
    });
    renderClassConfigs();
}

// 删除类别配置
function removeClassConfig(index) {
    if (classConfigs.length <= 1) {
        alert('至少需要保留一个类别配置');
        return;
    }
    classConfigs.splice(index, 1);
    renderClassConfigs();
}

// 初始化默认通道(8个)
function initializeChannels() {
    for (let i = 0; i < 8; i++) {
        channels.push({
            channel_id: `channel_${i + 1}`,
            channel_name: `通道${i + 1}`,
            video_source: {
                type: 'camera',
                path: ''
            },
            detection_area: null,
            doors: [],
            enabled: i < 4, // 默认启用前4个
            stream_active: true
        });
        channelAnnotations[channels[i].channel_id] = {
            detection_area: null,
            doors: []  // 门区域列表
        };
    }
}

// 渲染通道卡片
function renderChannels() {
    const container = document.getElementById('channels-container');
    container.innerHTML = '';

    channels.forEach((channel, index) => {
        const card = document.createElement('div');
        card.className = `channel-card ${channel.enabled ? 'active' : ''}`;
        card.innerHTML = `
            <div class="channel-header">
                <div class="channel-title">${channel.channel_id} - ${channel.channel_name}</div>
                <div class="channel-toggle">
                    <label style="margin: 0; margin-right: 10px;">启用</label>
                    <label class="toggle-switch">
                        <input type="checkbox" ${channel.enabled ? 'checked' : ''} onchange="toggleChannel(${index})">
                        <span class="slider"></span>
                    </label>
                </div>
            </div>
            <div class="channel-config ${channel.enabled ? 'show' : ''}">
                <div class="grid-2">
                    <div class="form-group">
                        <label>通道名称:</label>
                        <input type="text" value="${channel.channel_name}" onchange="updateChannelName(${index}, this.value)">
                    </div>
                    <div class="form-group">
                        <label>视频源类型:</label>
                        <select onchange="updateVideoSourceType(${index}, this.value)">
                            <option value="camera" ${channel.video_source.type === 'camera' ? 'selected' : ''}>摄像头 (RTSP/USB)</option>
                            <option value="file" ${channel.video_source.type === 'file' ? 'selected' : ''}>本地视频文件</option>
                        </select>
                    </div>
                </div>
                <div class="form-group">
                    <label>视频源地址:</label>
                    <input type="text" value="${channel.video_source.path}"
                           placeholder="${channel.video_source.type === 'camera' ? 'rtsp://... 或 摄像头索引(如0)' : '视频文件路径'}"
                           onchange="updateVideoPath(${index}, this.value)">
                    <small style="color: #999;">
                        ${channel.video_source.type === 'camera' ?
                            'RTSP示例: rtsp://admin:password@192.168.1.100:554/stream1 或 USB摄像头索引: 0' :
                            '示例: E:\\\\videos\\\\test.mp4'}
                    </small>
                </div>
            </div>
        `;
        container.appendChild(card);
    });
}

// 切换通道启用状态
function toggleChannel(index) {
    channels[index].enabled = !channels[index].enabled;
    renderChannels();
}

// 更新通道名称
function updateChannelName(index, name) {
    channels[index].channel_name = name;
}

// 更新视频源类型
function updateVideoSourceType(index, type) {
    channels[index].video_source.type = type;
}

// 更新视频路径（自动检测视频源类型）
function updateVideoPath(index, path) {
    channels[index].video_source.path = path;

    // 自动检测视频源类型
    // 如果路径以 .mp4, .avi, .mov, .mkv, .flv, .wmv 结尾，则为文件类型
    const videoExtensions = ['.mp4', '.avi', '.mov', '.mkv', '.flv', '.wmv', '.webm', '.m4v'];
    const lowerPath = path.toLowerCase().trim();

    // 检查是否是视频文件扩展名
    const isVideoFile = videoExtensions.some(ext => lowerPath.endsWith(ext));

    if (isVideoFile) {
        // 视频文件，自动设置为 file 类型
        if (channels[index].video_source.type !== 'file') {
            channels[index].video_source.type = 'file';
            // 重新渲染以更新UI显示的类型
            renderChannels();
            console.log(`自动检测到视频文件: ${path}, 类型设置为: file`);
        }
    } else if (path && !path.startsWith('rtsp://') && !path.startsWith('http://') && !path.startsWith('https://')) {
        // 如果不是视频文件，也不是 RTSP/HTTP 流，也不是纯数字（摄像头索引）
        // 则可能是用户输入的文件路径，暂时不改变类型
        const isNumeric = /^\d+$/.test(path.trim());
        if (!isNumeric && channels[index].video_source.type === 'camera') {
            // 可能是错误的配置，提示用户
            console.warn(`路径 "${path}" 可能不是摄像头源，请确认视频源类型是否正确`);
        }
    }
}

// 添加新通道
function addChannel() {
    if (channels.length >= 8) {
        alert('最多支持8个通道');
        return;
    }

    const newChannel = {
        channel_id: `channel_${channels.length + 1}`,
        channel_name: `通道${channels.length + 1}`,
        video_source: {
            type: 'camera',
            path: ''
        },
        detection_area: null,
        doors: [],
        enabled: true,
        stream_active: true
    };

    channels.push(newChannel);
    channelAnnotations[newChannel.channel_id] = {
        detection_area: null,
        doors: []
    };

    renderChannels();
}

// 步骤导航
function goToStep(step) {
    // 验证当前步骤
    if (step > currentStep) {
        if (!validateCurrentStep()) {
            return;
        }
    }

    // 隐藏所有步骤
    for (let i = 1; i <= 4; i++) {
        document.getElementById(`step${i}`).style.display = 'none';
    }
    document.getElementById('step-complete').style.display = 'none';

    // 显示目标步骤
    if (step <= 4) {
        document.getElementById(`step${step}`).style.display = 'block';
    } else {
        document.getElementById('step-complete').style.display = 'block';
    }

    currentStep = step;
    updateStepIndicators();

    // 步骤3特殊处理
    if (step === 3) {
        initializeAnnotationStep();
    }

    // 步骤4特殊处理
    if (step === 4) {
        // 同步标注数据到channels数组
        syncAnnotationsToChannels();
        generateSummary();
    }

    // 滚动到顶部
    window.scrollTo(0, 0);
}

// 验证当前步骤
function validateCurrentStep() {
    if (currentStep === 2) {
        const enabledChannels = channels.filter(ch => ch.enabled);
        if (enabledChannels.length === 0) {
            alert('请至少启用一个通道');
            return false;
        }

        for (let channel of enabledChannels) {
            if (!channel.video_source.path) {
                alert(`通道 ${channel.channel_id} 的视频源地址不能为空`);
                return false;
            }
        }
    }
    return true;
}

// 更新步骤指示器
function updateStepIndicators() {
    const indicators = document.querySelectorAll('.step-indicator');
    indicators.forEach((indicator, index) => {
        const stepNum = index + 1;
        if (stepNum < currentStep) {
            indicator.style.opacity = '0.5';
        } else if (stepNum === currentStep) {
            indicator.style.opacity = '1';
        } else {
            indicator.style.opacity = '0.5';
        }
    });
}

// 初始化标注步骤
function initializeAnnotationStep() {
    const selector = document.getElementById('channel-selector');
    selector.innerHTML = '';

    const enabledChannels = channels.filter(ch => ch.enabled);
    enabledChannels.forEach((channel, index) => {
        const option = document.createElement('option');
        option.value = index;
        option.textContent = `${channel.channel_id} - ${channel.channel_name}`;
        selector.appendChild(option);
    });

    if (enabledChannels.length > 0) {
        currentChannelIndex = 0;
        currentAnnotationType = 'detection_area';  // 重置为检测区域
        currentDoorIndex = -1;
        loadChannelAnnotations();
    }

    // 初始化canvas
    canvas = document.getElementById('annotation-canvas');
    ctx = canvas.getContext('2d');

    // 绑定鼠标事件
    canvas.addEventListener('mousedown', startDrawing);
    canvas.addEventListener('mousemove', draw);
    canvas.addEventListener('mouseup', stopDrawing);
}

// 设置标注类型
function setAnnotationType(type) {
    currentAnnotationType = type;
    currentDoorIndex = -1;

    // 更新按钮状态
    document.getElementById('btn-detection-area').style.backgroundColor = type === 'detection_area' ? '#52c41a' : '#1890ff';
    document.getElementById('btn-add-door').style.backgroundColor = type === 'detection_area' ? '#1890ff' : '#52c41a';

    // 更新提示文本
    const modeText = document.getElementById('current-mode-text');
    if (type === 'detection_area') {
        modeText.textContent = '检测区域';
    } else {
        modeText.textContent = '门区域';
    }

    loadChannelAnnotations();
}

// 添加门区域
function addDoor() {
    const channel = channels.filter(ch => ch.enabled)[currentChannelIndex];
    const annotations = channelAnnotations[channel.channel_id];

    // 生成门ID
    const doorIndex = annotations.doors.length;
    const doorId = `door_${doorIndex + 1}`;

    // 添加新门
    annotations.doors.push({
        door_id: doorId,
        door_name: `门${doorIndex + 1}`,
        door_area: null
    });

    // 切换到该门的标注模式
    setAnnotationType('door_area');
    currentDoorIndex = doorIndex;

    loadChannelAnnotations();
}

// 切换通道
function switchChannel() {
    const selector = document.getElementById('channel-selector');
    currentChannelIndex = parseInt(selector.value);
    loadChannelAnnotations();
}

// 加载通道标注
function loadChannelAnnotations() {
    const channel = channels.filter(ch => ch.enabled)[currentChannelIndex];
    const annotations = channelAnnotations[channel.channel_id];

    // 重绘Canvas上的所有标注
    redrawAnnotations();

    // 更新标注列表显示
    updateAnnotationList(annotations);
}

// 加载通道视频帧
async function loadChannelFrame() {
    const channel = channels.filter(ch => ch.enabled)[currentChannelIndex];

    try {
        const response = await fetch('/api/init/get_channel_frame', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                channel_id: channel.channel_id,
                video_source: channel.video_source
            })
        });

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}: ${response.statusText}`);
        }

        const data = await response.json();

        if (!data.success) {
            throw new Error(data.message || '获取视频帧失败');
        }

        // 后端返回的是base64编码的图片
        if (!data.frame) {
            throw new Error('响应中没有图片数据');
        }

        // 创建图片对象
        const img = new Image();
        img.onload = function() {
            currentImage = img;

            // 设置canvas尺寸
            const maxWidth = 800;
            const scale = Math.min(maxWidth / img.width, 1);
            canvas.width = img.width * scale;
            canvas.height = img.height * scale;

            // 绘制图像
            ctx.drawImage(img, 0, 0, canvas.width, canvas.height);

            // 显示canvas
            document.getElementById('canvas-container').style.display = 'block';

            // 重绘已有标注
            redrawAnnotations();
        };
        img.onerror = function() {
            alert('图片加载失败');
            console.error('Image load error');
        };

        // 从base64创建图片URL
        img.src = 'data:image/jpeg;base64,' + data.frame;

    } catch (error) {
        alert(`加载视频帧失败: ${error.message}\n请检查视频源地址是否正确`);
        console.error('Error loading frame:', error);
    }
}

// 开始绘制
function startDrawing(e) {
    isDrawing = true;
    const rect = canvas.getBoundingClientRect();
    startX = e.clientX - rect.left;
    startY = e.clientY - rect.top;
}

// 绘制
function draw(e) {
    if (!isDrawing) return;

    const rect = canvas.getBoundingClientRect();
    const currentX = e.clientX - rect.left;
    const currentY = e.clientY - rect.top;

    // 重绘
    redrawAnnotations();

    // 绘制当前矩形
    ctx.strokeStyle = '#1890ff';
    ctx.lineWidth = 3;
    ctx.strokeRect(startX, startY, currentX - startX, currentY - startY);
}

// 停止绘制
function stopDrawing(e) {
    if (!isDrawing) return;
    isDrawing = false;

    const rect = canvas.getBoundingClientRect();
    const endX = e.clientX - rect.left;
    const endY = e.clientY - rect.top;

    // 计算实际坐标(考虑缩放)
    const scale = currentImage ? currentImage.width / canvas.width : 1;
    const x1 = Math.round(Math.min(startX, endX) * scale);
    const y1 = Math.round(Math.min(startY, endY) * scale);
    const x2 = Math.round(Math.max(startX, endX) * scale);
    const y2 = Math.round(Math.max(startY, endY) * scale);

    // 保存标注
    const channel = channels.filter(ch => ch.enabled)[currentChannelIndex];
    const annotations = channelAnnotations[channel.channel_id];

    if (currentAnnotationType === 'detection_area') {
        // 保存检测区域
        annotations.detection_area = {
            x1: x1,
            y1: y1,
            x2: x2,
            y2: y2
        };
    } else if (currentAnnotationType === 'door_area' && currentDoorIndex >= 0) {
        // 保存门区域
        annotations.doors[currentDoorIndex].door_area = {
            x1: x1,
            y1: y1,
            x2: x2,
            y2: y2
        };
    }

    redrawAnnotations();
    updateAnnotationList(annotations);
}

// 重绘所有标注
function redrawAnnotations() {
    if (!currentImage) return;

    // 清除并重绘图像
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(currentImage, 0, 0, canvas.width, canvas.height);

    const channel = channels.filter(ch => ch.enabled)[currentChannelIndex];
    const annotations = channelAnnotations[channel.channel_id];
    const scale = canvas.width / currentImage.width;

    // 绘制检测区域(绿色)
    if (annotations.detection_area) {
        const area = annotations.detection_area;
        ctx.strokeStyle = '#52c41a';
        ctx.lineWidth = 3;
        ctx.strokeRect(
            area.x1 * scale,
            area.y1 * scale,
            (area.x2 - area.x1) * scale,
            (area.y2 - area.y1) * scale
        );

        ctx.fillStyle = '#52c41a';
        ctx.font = 'bold 16px Arial';
        ctx.fillText('检测区域', area.x1 * scale, area.y1 * scale - 10);
    }

    // 绘制所有门区域(蓝色)
    annotations.doors.forEach((door, index) => {
        if (door.door_area) {
            const area = door.door_area;

            // 当前正在标注的门用不同颜色
            if (currentAnnotationType === 'door_area' && currentDoorIndex === index) {
                ctx.strokeStyle = '#ff4d4f';  // 红色 - 当前标注
                ctx.lineWidth = 4;
            } else {
                ctx.strokeStyle = '#1890ff';  // 蓝色 - 已标注
                ctx.lineWidth = 3;
            }

            ctx.strokeRect(
                area.x1 * scale,
                area.y1 * scale,
                (area.x2 - area.x1) * scale,
                (area.y2 - area.y1) * scale
            );

            ctx.fillStyle = currentAnnotationType === 'door_area' && currentDoorIndex === index ? '#ff4d4f' : '#1890ff';
            ctx.font = 'bold 16px Arial';
            ctx.fillText(`${door.door_name} (${door.door_id})`, area.x1 * scale, area.y1 * scale - 10);
        }
    });
}

// 更新标注列表
function updateAnnotationList(annotations) {
    const detectionDisplay = document.getElementById('detection-area-display');
    const doorsDisplay = document.getElementById('doors-area-display');

    // 显示检测区域
    if (annotations.detection_area) {
        const area = annotations.detection_area;
        detectionDisplay.innerHTML = `
            <div class="annotation-item">
                <div>
                    <strong>🎯 检测区域:</strong> (${area.x1}, ${area.y1}) -> (${area.x2}, ${area.y2})
                </div>
                <span class="badge badge-success">已标注</span>
            </div>
        `;
    } else {
        detectionDisplay.innerHTML = '<p style="color: #999;">暂无检测区域标注</p>';
    }

    // 显示门区域列表
    if (annotations.doors.length > 0) {
        let doorsHtml = '<h5 style="margin-top: 15px;">门区域列表</h5>';
        annotations.doors.forEach((door, index) => {
            const isCurrent = currentAnnotationType === 'door_area' && currentDoorIndex === index;
            if (door.door_area) {
                const area = door.door_area;
                doorsHtml += `
                    <div class="annotation-item" style="${isCurrent ? 'border-color: #ff4d4f; background: #fff1f0;' : ''}">
                        <div>
                            <strong>🚪 ${door.door_name} (${door.door_id}):</strong> (${area.x1}, ${area.y1}) -> (${area.x2}, ${area.y2})
                            ${isCurrent ? '<span style="color: #ff4d4f; margin-left: 10px;">(当前标注)</span>' : ''}
                        </div>
                        <div>
                            <span class="badge badge-success">已标注</span>
                            <button onclick="editDoor(${index})" style="margin-left: 10px; padding: 4px 8px; font-size: 12px;">编辑</button>
                            <button onclick="deleteDoor(${index})" style="margin-left: 5px; padding: 4px 8px; font-size: 12px; background-color: #ff4d4f;">删除</button>
                        </div>
                    </div>
                `;
            } else {
                doorsHtml += `
                    <div class="annotation-item" style="${isCurrent ? 'border-color: #ff4d4f; background: #fff1f0;' : ''}">
                        <div>
                            <strong>🚪 ${door.door_name} (${door.door_id}):</strong> 未标注
                            ${isCurrent ? '<span style="color: #ff4d4f; margin-left: 10px;">(当前标注)</span>' : ''}
                        </div>
                        <div>
                            <span class="badge badge-error">未标注</span>
                            <button onclick="editDoor(${index})" style="margin-left: 10px; padding: 4px 8px; font-size: 12px;">开始标注</button>
                            <button onclick="deleteDoor(${index})" style="margin-left: 5px; padding: 4px 8px; font-size: 12px; background-color: #ff4d4f;">删除</button>
                        </div>
                    </div>
                `;
            }
        });
        doorsDisplay.innerHTML = doorsHtml;
    } else {
        doorsDisplay.innerHTML = '<p style="color: #999;">暂无门区域,点击"添加门区域"按钮添加</p>';
    }
}

// 编辑门区域
function editDoor(doorIndex) {
    setAnnotationType('door_area');
    currentDoorIndex = doorIndex;
    loadChannelAnnotations();
}

// 删除门区域
function deleteDoor(doorIndex) {
    if (!confirm('确定要删除这个门区域吗?')) {
        return;
    }

    const channel = channels.filter(ch => ch.enabled)[currentChannelIndex];
    const annotations = channelAnnotations[channel.channel_id];

    annotations.doors.splice(doorIndex, 1);

    // 如果删除的是当前门,重置索引
    if (currentDoorIndex === doorIndex) {
        currentDoorIndex = -1;
        setAnnotationType('detection_area');
    } else if (currentDoorIndex > doorIndex) {
        currentDoorIndex--;
    }

    loadChannelAnnotations();
}

// 清除标注
function clearAnnotation() {
    const channel = channels.filter(ch => ch.enabled)[currentChannelIndex];
    const annotations = channelAnnotations[channel.channel_id];

    if (currentAnnotationType === 'detection_area') {
        annotations.detection_area = null;
    } else if (currentAnnotationType === 'door_area' && currentDoorIndex >= 0) {
        annotations.doors[currentDoorIndex].door_area = null;
    }

    redrawAnnotations();
    updateAnnotationList(annotations);
}

// 同步标注数据到channels数组
function syncAnnotationsToChannels() {
    channels.forEach(channel => {
        if (!channel.enabled) return;

        const annotations = channelAnnotations[channel.channel_id];
        if (annotations) {
            // 同步检测区域
            channel.detection_area = annotations.detection_area ? {...annotations.detection_area} : null;

            // 同步门区域，不包含warning_light_area（可选字段）
            channel.doors = annotations.doors.map(door => ({
                door_id: door.door_id,
                door_name: door.door_name,
                door_area: door.door_area ? {...door.door_area} : null
            }));
        }
    });
}

// 确认标注(已废弃,改为自动保存)
function confirmAnnotation() {
    const channel = channels.filter(ch => ch.enabled)[currentChannelIndex];
    const annotations = channelAnnotations[channel.channel_id];

    // 自动保存到通道配置
    channel.detection_area = annotations.detection_area ? {...annotations.detection_area} : null;
    channel.doors = annotations.doors.map(door => ({
        door_id: door.door_id,
        door_name: door.door_name,
        door_area: door.door_area ? {...door.door_area} : null
        // warning_light_area 是可选字段，不设置时后端会使用None
    }));

    alert(`通道 ${channel.channel_id} 的标注已保存`);

    // 自动切换到下一个通道
    const enabledChannels = channels.filter(ch => ch.enabled);
    if (currentChannelIndex < enabledChannels.length - 1) {
        currentChannelIndex++;
        document.getElementById('channel-selector').value = currentChannelIndex;
        currentAnnotationType = 'detection_area';
        currentDoorIndex = -1;
        loadChannelAnnotations();
    } else {
        alert('所有通道已标注完成!');
    }
}

// 生成配置摘要
function generateSummary() {
    // 公共配置
    const commonTable = document.getElementById('common-config-table');
    const enabledClasses = classConfigs.filter(c => c.enabled);
    const classConfigsSummary = enabledClasses.map(c => 
        `${c.name}(ID:${c.class_id}, 置信度:${c.confidence})`
    ).join('<br>');
    
    commonTable.innerHTML = `
        <tr><td>AI智能分析</td><td>${document.getElementById('enable-ai-analysis').checked ? '启用' : '禁用'}</td></tr>
        <tr><td>AI分析帧数</td><td>${document.getElementById('ai-analysis-frames').value}帧</td></tr>
        <tr><td>模型路径</td><td>${document.getElementById('model-path').value}</td></tr>
        <tr><td>检测类别配置</td><td>${classConfigsSummary || '未配置'}</td></tr>
        <tr><td>图像尺寸</td><td>${document.getElementById('yolo-imgsz').value}</td></tr>
        <tr><td>强制CPU</td><td>${document.getElementById('force-cpu').checked ? '是' : '否'}</td></tr>
    `;

    // 通道配置
    const channelsTable = document.getElementById('channels-config-table').querySelector('tbody');
    channelsTable.innerHTML = '';

    const enabledChannels = channels.filter(ch => ch.enabled);
    enabledChannels.forEach(channel => {
        const row = document.createElement('tr');
        const areaText = channel.detection_area ?
            `(${channel.detection_area.x1},${channel.detection_area.y1})->(${channel.detection_area.x2},${channel.detection_area.y2})` :
            '<span style="color: #999;">未标注</span>';

        row.innerHTML = `
            <td>${channel.channel_id}</td>
            <td>${channel.channel_name}</td>
            <td>${channel.video_source.type === 'camera' ? '摄像头' : '文件'}<br><small>${channel.video_source.path}</small></td>
            <td>${areaText}</td>
            <td>${channel.doors.length}</td>
            <td><span class="badge badge-success">启用</span></td>
        `;
        channelsTable.appendChild(row);
    });
}

// 保存配置
async function saveConfiguration() {
    // 收集违规规则
    const violationRules = [];
    if (document.getElementById('rule-warning-light').checked) {
        violationRules.push({
            rule_name: 'warning_light',
            enabled: true,
            parameters: {duration_seconds: 3}
        });
    }
    if (document.getElementById('rule-multi-person').checked) {
        violationRules.push({
            rule_name: 'multi_person',
            enabled: true,
            parameters: {threshold: 1}
        });
    }
    if (document.getElementById('rule-person-area').checked) {
        violationRules.push({
            rule_name: 'person_in_area',
            enabled: true,
            parameters: {duration_seconds: 3}
        });
    }
    if (document.getElementById('rule-squat').checked) {
        violationRules.push({
            rule_name: 'squat',
            enabled: true,
            parameters: {duration_seconds: 3}
        });
    }
    if (document.getElementById('rule-reverse-entry').checked) {
        violationRules.push({
            rule_name: 'reverse_entry',
            enabled: true,
            parameters: {
                door_out_debounce_frames: parseInt(document.getElementById('reverse-entry-debounce').value),
                overlap_threshold: parseFloat(document.getElementById('reverse-entry-overlap').value)
            }
        });
    }
    if (document.getElementById('rule-prohibited-label').checked) {
        const labelsText = document.getElementById('prohibited-labels').value;
        const labels = labelsText.split(',').map(l => l.trim()).filter(l => l);
        violationRules.push({
            rule_name: 'prohibited_label',
            enabled: true,
            parameters: {
                prohibited_labels: labels,
                violation_type_name: document.getElementById('prohibited-label-type-name').value,
                duration_seconds: parseFloat(document.getElementById('prohibited-label-duration').value),
                severity: document.getElementById('prohibited-label-severity').value
            }
        });
    }

    // 验证所有通道都有检测区域
    const enabledChannels = channels.filter(ch => ch.enabled);
    for (let channel of enabledChannels) {
        if (!channel.detection_area) {
            alert(`通道 ${channel.channel_id} 的检测区域未标注,请先完成标注`);
            goToStep(3);
            return;
        }
    }

    // 验证至少有一个启用的类别
    const enabledClassConfigs = classConfigs.filter(c => c.enabled);
    if (enabledClassConfigs.length === 0) {
        alert('请至少启用一个检测类别');
        return;
    }

    // 构建配置对象
    const config = {
        common: {
            model_path: document.getElementById('model-path').value,
            force_cpu: document.getElementById('force-cpu').checked,
            class_configs: classConfigs,
            detection_fps: -1,
            yolo_imgsz: parseInt(document.getElementById('yolo-imgsz').value),
            enable_performance_logging: false,
            tracking_max_age: 30,
            tracking_min_hits: 3,
            buffer_duration: 10,
            max_buffer_size_mb: 500,
            violation_retention_days: 30,
            video_codec: 'H264',
            video_quality: 23,
            multi_person_threshold: 1,
            warning_light_min_frames: 3,
            web_port: 8080,
            web_host: '127.0.0.1',
            enable_ai_analysis: document.getElementById('enable-ai-analysis').checked,
            ai_analysis_frames: parseInt(document.getElementById('ai-analysis-frames').value),
            violation_rules: violationRules
        },
        channels: enabledChannels.map(ch => {
            // 获取标注数据
            const annotations = channelAnnotations[ch.channel_id];

            return {
                channel_id: ch.channel_id,
                channel_name: ch.channel_name,
                video_source: ch.video_source,
                detection_area: ch.detection_area,
                doors: annotations.doors
                    .filter(door => door.door_area)  // 只包含已标注的门
                    .map(door => ({
                        door_id: door.door_id,
                        door_name: door.door_name,
                        door_area: door.door_area
                        // warning_light_area 是可选字段，不设置时后端会使用None
                    })),
                enabled: true,
                stream_active: true
            };
        })
    };

    try {
        const response = await fetch('/api/init/save_multi_config', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(config)
        });

        if (!response.ok) {
            throw new Error('保存配置失败');
        }

        const result = await response.json();
        if (!result.success) {
            throw new Error(result.message || '保存配置失败');
        }

        // 显示成功页面
        document.getElementById('step4').style.display = 'none';
        document.getElementById('step-complete').style.display = 'block';

        // 启动倒计时
        let countdown = 3;
        const countdownElement = document.getElementById('countdown');
        const timer = setInterval(() => {
            countdown--;
            if (countdownElement) {
                countdownElement.textContent = countdown;
            }
            if (countdown <= 0) {
                clearInterval(timer);
                goToMonitor();
            }
        }, 1000);

    } catch (error) {
        alert(`保存配置失败: ${error.message}`);
        console.error('Error saving config:', error);
    }
}

// 进入监控页面
function goToMonitor() {
    // 使用当前时间戳避免浏览器缓存
    window.location.href = '/?t=' + Date.now();
}

// 切换逆向闯入规则参数显示
function toggleReverseEntryParams() {
    const checkbox = document.getElementById('rule-reverse-entry');
    const paramsDiv = document.getElementById('reverse-entry-params');
    if (paramsDiv) {
        paramsDiv.style.display = checkbox.checked ? 'block' : 'none';
    }
}

// 切换通用标签检测规则参数显示
function toggleProhibitedLabelParams() {
    const checkbox = document.getElementById('rule-prohibited-label');
    const paramsDiv = document.getElementById('prohibited-label-params');
    if (paramsDiv) {
        paramsDiv.style.display = checkbox.checked ? 'block' : 'none';
    }
}
