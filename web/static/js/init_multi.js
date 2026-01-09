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

// 初始化
document.addEventListener('DOMContentLoaded', function() {
    initializeChannels();
    renderChannels();
    updateStepIndicators();
});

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
            stream_active: false
        });
        channelAnnotations[channels[i].channel_id] = {
            detection_area: null,
            doors: []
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

// 更新视频路径
function updateVideoPath(index, path) {
    channels[index].video_source.path = path;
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
        stream_active: false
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
    channelAnnotations[channel.channel_id].detection_area = {
        x1: x1,
        y1: y1,
        x2: x2,
        y2: y2
    };

    redrawAnnotations();
    updateAnnotationList(channelAnnotations[channel.channel_id]);
    document.getElementById('confirm-annotation-btn').disabled = false;
}

// 重绘所有标注
function redrawAnnotations() {
    if (!currentImage) return;

    // 清除并重绘图像
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(currentImage, 0, 0, canvas.width, canvas.height);

    // 绘制检测区域
    const channel = channels.filter(ch => ch.enabled)[currentChannelIndex];
    const annotations = channelAnnotations[channel.channel_id];

    if (annotations.detection_area) {
        const area = annotations.detection_area;
        const scale = canvas.width / currentImage.width;

        ctx.strokeStyle = '#52c41a';
        ctx.lineWidth = 3;
        ctx.strokeRect(
            area.x1 * scale,
            area.y1 * scale,
            (area.x2 - area.x1) * scale,
            (area.y2 - area.y1) * scale
        );

        // 添加标签
        ctx.fillStyle = '#52c41a';
        ctx.font = '16px Arial';
        ctx.fillText('检测区域', area.x1 * scale, area.y1 * scale - 10);
    }
}

// 更新标注列表
function updateAnnotationList(annotations) {
    const listContainer = document.getElementById('current-channel-annotations');
    listContainer.innerHTML = '';

    if (annotations.detection_area) {
        const area = annotations.detection_area;
        const item = document.createElement('div');
        item.className = 'annotation-item';
        item.innerHTML = `
            <div>
                <strong>检测区域:</strong> (${area.x1}, ${area.y1}) -> (${area.x2}, ${area.y2})
            </div>
            <span class="badge badge-success">已标注</span>
        `;
        listContainer.appendChild(item);
    } else {
        listContainer.innerHTML = '<p style="color: #999;">暂无标注</p>';
    }
}

// 清除标注
function clearAnnotation() {
    const channel = channels.filter(ch => ch.enabled)[currentChannelIndex];
    channelAnnotations[channel.channel_id].detection_area = null;

    redrawAnnotations();
    updateAnnotationList(channelAnnotations[channel.channel_id]);
    document.getElementById('confirm-annotation-btn').disabled = true;
}

// 确认标注
function confirmAnnotation() {
    const channel = channels.filter(ch => ch.enabled)[currentChannelIndex];
    const annotations = channelAnnotations[channel.channel_id];

    if (!annotations.detection_area) {
        alert('请先标注检测区域');
        return;
    }

    // 保存到通道配置
    channel.detection_area = {...annotations.detection_area};

    alert(`通道 ${channel.channel_id} 的检测区域已确认`);

    // 自动切换到下一个通道
    const enabledChannels = channels.filter(ch => ch.enabled);
    if (currentChannelIndex < enabledChannels.length - 1) {
        currentChannelIndex++;
        document.getElementById('channel-selector').value = currentChannelIndex;
        loadChannelAnnotations();
    } else {
        alert('所有通道已标注完成!');
    }
}

// 生成配置摘要
function generateSummary() {
    // 公共配置
    const commonTable = document.getElementById('common-config-table');
    commonTable.innerHTML = `
        <tr><td>MinIO地址</td><td>${document.getElementById('minio-endpoint').value}</td></tr>
        <tr><td>存储桶</td><td>${document.getElementById('minio-bucket').value}</td></tr>
        <tr><td>RabbitMQ地址</td><td>${document.getElementById('rabbitmq-host').value}:${document.getElementById('rabbitmq-port').value}</td></tr>
        <tr><td>模型路径</td><td>${document.getElementById('model-path').value}</td></tr>
        <tr><td>检测置信度</td><td>${document.getElementById('detection-confidence').value}</td></tr>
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

    // 构建配置对象
    const config = {
        common: {
            model_path: document.getElementById('model-path').value,
            force_cpu: document.getElementById('force-cpu').checked,
            detection_confidence: parseFloat(document.getElementById('detection-confidence').value),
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
            enable_ai_analysis: true,
            ai_analysis_frames: 5,
            violation_rules: violationRules,
            minio_endpoint: document.getElementById('minio-endpoint').value,
            minio_access_key: document.getElementById('minio-access-key').value,
            minio_secret_key: document.getElementById('minio-secret-key').value,
            minio_bucket_name: document.getElementById('minio-bucket').value,
            minio_secure: false,
            rabbitmq_host: document.getElementById('rabbitmq-host').value,
            rabbitmq_port: parseInt(document.getElementById('rabbitmq-port').value),
            rabbitmq_username: document.getElementById('rabbitmq-username').value,
            rabbitmq_password: document.getElementById('rabbitmq-password').value,
            rabbitmq_queue: 'violations',
            rabbitmq_exchange: '',
            rabbitmq_virtual_host: '/',
            message_max_retries: 3,
            message_retry_delay: 2
        },
        channels: channels.filter(ch => ch.enabled).map(ch => ({
            channel_id: ch.channel_id,
            channel_name: ch.channel_name,
            video_source: ch.video_source,
            detection_area: ch.detection_area,
            doors: ch.doors,
            enabled: true,
            stream_active: false
        }))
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

        // 显示成功页面
        document.getElementById('step4').style.display = 'none';
        document.getElementById('step-complete').style.display = 'block';
    } catch (error) {
        alert(`保存配置失败: ${error.message}`);
        console.error('Error saving config:', error);
    }
}

// 进入监控页面
function goToMonitor() {
    window.location.href = '/';
}
