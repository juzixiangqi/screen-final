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
    violation_video_path: ''
};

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
    updateProgress(2);
    document.getElementById('step2').style.display = 'none';
    document.getElementById('step3').style.display = 'block';
    initDoorCanvas();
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
        // 绘制门区域
        const doorArea = door.door_area;
        ctx.strokeStyle = '#52c41a';
        ctx.lineWidth = 2;
        ctx.strokeRect(
            doorArea.x1 * scale,
            doorArea.y1 * scale,
            (doorArea.x2 - doorArea.x1) * scale,
            (doorArea.y2 - doorArea.y1) * scale
        );
        ctx.fillStyle = 'rgba(82, 196, 26, 0.2)';
        ctx.fillRect(
            doorArea.x1 * scale,
            doorArea.y1 * scale,
            (doorArea.x2 - doorArea.x1) * scale,
            (doorArea.y2 - doorArea.y1) * scale
        );
        ctx.fillStyle = '#52c41a';
        ctx.font = '14px Arial';
        ctx.fillText(door.door_name, doorArea.x1 * scale, doorArea.y1 * scale - 5);

        // 绘制警示灯区域
        const lightArea = door.warning_light_area;
        ctx.strokeStyle = '#ff4d4f';
        ctx.lineWidth = 2;
        ctx.strokeRect(
            lightArea.x1 * scale,
            lightArea.y1 * scale,
            (lightArea.x2 - lightArea.x1) * scale,
            (lightArea.y2 - lightArea.y1) * scale
        );
        ctx.fillStyle = 'rgba(255, 77, 79, 0.2)';
        ctx.fillRect(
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
    ctx.fillStyle = color.replace(')', ', 0.2)').replace('rgb', 'rgba');
    ctx.fillRect(startX, startY, currentX - startX, currentY - startY);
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

    if (isAnnotatingDoor) {
        currentDoor.door_area = areaRect;
        isAnnotatingDoor = false;
    } else {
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
    const label = isAnnotatingDoor ? currentDoor.door_name + ' - 门区域' : currentDoor.door_name + ' - 警示灯区域';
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
    if (configData.doors.length === 0) {
        alert('请至少标注一个门');
        return;
    }

    updateProgress(3);
    document.getElementById('step3').style.display = 'none';
    document.getElementById('step4').style.display = 'block';
    showConfigSummary();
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
            updateProgress(4);
            document.getElementById('step4').style.display = 'none';
            document.getElementById('step5').style.display = 'block';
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
    const percentage = (step / 5) * 100;
    progress.style.width = percentage + '%';
    progress.textContent = `步骤 ${step}/5`;
}
