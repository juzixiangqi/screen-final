"""
Web界面后端API
提供实时监控、违规记录查询、配置管理等接口
"""

import logging
import os
import time
from flask import Flask, render_template, request, jsonify, send_file, Response
from flask_cors import CORS
import threading
import cv2
import numpy as np

import torch
from config.config_manager import ConfigManager
from web.init_handler import InitHandler
from core.monitor_engine import MonitorEngine


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


app = Flask(__name__)
CORS(app)  # 允许跨域请求

# 全局变量
config_manager = ConfigManager()
init_handler = InitHandler()
monitor_engine: MonitorEngine = None
monitor_thread: threading.Thread = None


@app.route('/')
def index():
    """主页"""
    # 检查配置文件是否存在
    if not config_manager.config_exists():
        # 重定向到初始化页面
        return render_template('init.html')
    else:
        # 重定向到监控页面
        return render_template('monitor.html')


@app.route('/init')
def init_page():
    """初始化页面"""
    return render_template('init.html')


@app.route('/monitor')
def monitor_page():
    """监控页面"""
    return render_template('monitor.html')


@app.route('/violations')
def violations_page():
    """违规记录页面"""
    return render_template('violations.html')


# === 初始化相关API ===

@app.route('/api/system/gpu_status', methods=['GET'])
def get_gpu_status():
    """
    获取GPU状态信息
    用于在初始化时检测GPU可用性
    """
    try:
        cuda_available = torch.cuda.is_available()
        
        if cuda_available:
            gpu_name = torch.cuda.get_device_name(0)
            gpu_count = torch.cuda.device_count()
            return jsonify({
                'success': True,
                'cuda_available': True,
                'device': 'cuda',
                'gpu_name': gpu_name,
                'gpu_count': gpu_count,
                'message': f'GPU加速已启用 ({gpu_name})'
            })
        else:
            return jsonify({
                'success': True,
                'cuda_available': False,
                'device': 'cpu',
                'gpu_name': None,
                'gpu_count': 0,
                'message': 'GPU不可用，将使用CPU进行计算'
            })
    except Exception as e:
        logger.error(f"检测GPU状态失败: {e}")
        return jsonify({
            'success': False,
            'cuda_available': False,
            'device': 'cpu',
            'message': f'检测失败: {str(e)}'
        })


@app.route('/api/init/get_first_frame', methods=['POST'])
def get_first_frame():
    """获取视频第一帧"""
    try:
        data = request.json
        video_type = data.get('type')
        video_path = data.get('path')
        
        if not video_type or not video_path:
            return jsonify({'success': False, 'message': '缺少必要参数'})
        
        frame_base64 = init_handler.get_first_frame_from_source(video_type, video_path)
        
        if frame_base64:
            return jsonify({'success': True, 'frame': frame_base64})
        else:
            return jsonify({'success': False, 'message': '无法获取视频帧'})
    
    except Exception as e:
        logger.error(f"获取第一帧失败: {e}")
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/init/save_config', methods=['POST'])
def save_config():
    """保存初始化配置"""
    try:
        config_data = request.json
        result = init_handler.save_initialization_config(config_data)
        return jsonify(result)
    
    except Exception as e:
        logger.error(f"保存配置失败: {e}")
        return jsonify({'success': False, 'message': str(e)})


# === 监控相关API ===

@app.route('/api/monitor/start', methods=['POST'])
def start_monitor():
    """启动监控"""
    global monitor_engine, monitor_thread
    
    try:
        if monitor_engine and monitor_engine.is_running:
            return jsonify({'success': False, 'message': '监控已在运行中'})
        
        # 加载配置
        if not config_manager.config_exists():
            return jsonify({'success': False, 'message': '配置文件不存在，请先初始化'})
        
        config_manager.load_config()
        
        # 创建监控引擎
        monitor_engine = MonitorEngine(config_manager)
        
        # 在新线程中启动监控
        monitor_thread = threading.Thread(target=monitor_engine.run, daemon=True)
        monitor_thread.start()
        
        return jsonify({'success': True, 'message': '监控启动成功'})
    
    except Exception as e:
        logger.error(f"启动监控失败: {e}")
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/monitor/stop', methods=['POST'])
def stop_monitor():
    """停止监控"""
    global monitor_engine
    
    try:
        if not monitor_engine or not monitor_engine.is_running:
            return jsonify({'success': False, 'message': '监控未运行'})
        
        monitor_engine.stop()
        return jsonify({'success': True, 'message': '监控停止成功'})
    
    except Exception as e:
        logger.error(f"停止监控失败: {e}")
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/monitor/status', methods=['GET'])
def get_monitor_status():
    """获取监控状态"""
    try:
        if not monitor_engine:
            return jsonify({'is_running': False})
        
        status = monitor_engine.get_status()
        return jsonify(status)
    
    except Exception as e:
        logger.error(f"获取监控状态失败: {e}")
        return jsonify({'success': False, 'message': str(e)})


def generate_video_frames():
    """
    生成MJPEG视频流帧
    尽可能快地输出帧，不做额外限制
    """
    last_frame = None
    
    while True:
        if monitor_engine and monitor_engine.is_running:
            frame = monitor_engine.get_current_frame()
            if frame is not None:
                # 检查是否是新帧（避免重复发送相同的帧）
                # 如果管理更新了帧，直接发送
                # 将帧编码为JPEG
                ret, jpeg = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
                if ret:
                    yield (b'--frame\r\n'
                           b'Content-Type: image/jpeg\r\n\r\n' + jpeg.tobytes() + b'\r\n')
                
                # 极短等待以避免100% CPU占用，但不影响帧率
                time.sleep(0.001)  # 1ms
            else:
                # 没有新帧，短暂等待
                time.sleep(0.001)
        else:
            # 监控未运行时输出占位图
            placeholder = create_placeholder_frame("Monitor Not Started")
            ret, jpeg = cv2.imencode('.jpg', placeholder, [cv2.IMWRITE_JPEG_QUALITY, 85])
            if ret:
                yield (b'--frame\r\n'
                       b'Content-Type: image/jpeg\r\n\r\n' + jpeg.tobytes() + b'\r\n')
            time.sleep(0.5)  # 占位图不需要高帧率


def create_placeholder_frame(text: str) -> np.ndarray:
    """
    创建占位图帧
    
    Args:
        text: 显示文本
        
    Returns:
        占位图帧
    """
    # 创建720p的黑色背景
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    frame[:] = (40, 40, 40)  # 深灰色背景
    
    # 添加文本
    font = cv2.FONT_HERSHEY_SIMPLEX
    font_scale = 1.5
    thickness = 3
    text_size = cv2.getTextSize(text, font, font_scale, thickness)[0]
    text_x = (1280 - text_size[0]) // 2
    text_y = (720 + text_size[1]) // 2
    cv2.putText(frame, text, (text_x, text_y), font, font_scale, (200, 200, 200), thickness)
    
    return frame


@app.route('/api/monitor/video_feed')
def video_feed():
    """
    MJPEG视频流端点
    """
    return Response(
        generate_video_frames(),
        mimetype='multipart/x-mixed-replace; boundary=frame'
    )


# === 违规记录相关API ===

@app.route('/api/violations/list', methods=['GET'])
def get_violations():
    """获取违规记录列表"""
    try:
        if not monitor_engine or not monitor_engine.violation_detector:
            return jsonify({'violations': []})
        
        limit = int(request.args.get('limit', 100))
        violations = monitor_engine.violation_detector.get_violation_history(limit)
        
        return jsonify({'violations': violations})
    
    except Exception as e:
        logger.error(f"获取违规记录失败: {e}")
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/violations/video/<path:filename>', methods=['GET'])
def get_violation_video(filename):
    """获取/播放违规视频，支持Range请求用于流媒体播放"""
    try:
        if not config_manager.config:
            # 尝试加载配置
            if config_manager.config_exists():
                config_manager.load_config()
            else:
                return jsonify({'success': False, 'message': '配置未加载'}), 400
        
        # 获取违规视频存储路径
        violation_video_path = config_manager.config.violation_video_path
        
        # 处理相对路径：转换为绝对路径
        if not os.path.isabs(violation_video_path):
            # 相对路径基于项目根目录
            project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            violation_video_path = os.path.join(project_root, violation_video_path)
        
        # 拼接完整的视频文件路径
        video_path = os.path.join(violation_video_path, filename)
        
        logger.info(f"请求视频文件: {video_path}")
        
        if not os.path.exists(video_path):
            logger.error(f"视频文件不存在: {video_path}")
            return jsonify({'success': False, 'message': '视频文件不存在'}), 404
        
        # 获取文件大小
        file_size = os.path.getsize(video_path)
        
        # 检查是否有Range请求头
        range_header = request.headers.get('Range')
        
        if range_header:
            # 解析Range请求
            byte_start, byte_end = 0, None
            match = range_header.replace('bytes=', '').split('-')
            if match[0]:
                byte_start = int(match[0])
            if len(match) > 1 and match[1]:
                byte_end = int(match[1])
            
            if byte_end is None:
                byte_end = file_size - 1
            
            content_length = byte_end - byte_start + 1
            
            # 创建部分内容响应
            def generate_partial():
                with open(video_path, 'rb') as f:
                    f.seek(byte_start)
                    remaining = content_length
                    chunk_size = 1024 * 1024  # 1MB chunks
                    while remaining > 0:
                        read_size = min(chunk_size, remaining)
                        data = f.read(read_size)
                        if not data:
                            break
                        remaining -= len(data)
                        yield data
            
            response = Response(
                generate_partial(),
                status=206,
                mimetype='video/mp4',
                direct_passthrough=True
            )
            response.headers['Content-Range'] = f'bytes {byte_start}-{byte_end}/{file_size}'
            response.headers['Accept-Ranges'] = 'bytes'
            response.headers['Content-Length'] = content_length
            response.headers['Content-Type'] = 'video/mp4'
            return response
        else:
            # 没有Range请求，返回完整文件
            return send_file(
                video_path, 
                mimetype='video/mp4',
                as_attachment=False,
                download_name=filename
            )
    
    except Exception as e:
        logger.error(f"获取违规视频失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': str(e)}), 500


# === 配置相关API ===

@app.route('/api/config', methods=['GET'])
def get_config():
    """获取系统配置"""
    try:
        if not config_manager.config_exists():
            return jsonify({'success': False, 'message': '配置文件不存在'})
        
        config = config_manager.load_config()
        return jsonify({'success': True, 'config': config.model_dump()})
    
    except Exception as e:
        logger.error(f"获取配置失败: {e}")
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/config', methods=['PUT'])
def update_config():
    """更新系统配置"""
    try:
        updates = request.json
        config_manager.update_config(updates)
        return jsonify({'success': True, 'message': '配置更新成功'})
    
    except Exception as e:
        logger.error(f"更新配置失败: {e}")
        return jsonify({'success': False, 'message': str(e)})


def run_web_server(host='0.0.0.0', port=8080):
    """
    运行Web服务器
    
    Args:
        host: 主机地址
        port: 端口号
    """
    logger.info(f"Web服务器启动: http://{host}:{port}")
    app.run(host=host, port=port, debug=False, threaded=True)


if __name__ == '__main__':
    run_web_server()
