"""
Web界面后端API
提供实时监控、违规记录查询、配置管理等接口
基于 FastAPI 实现
"""

import logging
import os
import time
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Request, Query
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import threading
import cv2
import numpy as np

import torch
from config.config_manager import ConfigManager
from web.init_handler import InitHandler
from core.monitor_engine import MonitorEngine


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


app = FastAPI(title="YOLO安防违规监控平台")

# 添加CORS中间件
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 获取当前文件所在目录
BASE_DIR = Path(__file__).resolve().parent

# 挂载静态文件
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

# 配置模板
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

# 全局变量
config_manager = ConfigManager()
init_handler = InitHandler()
monitor_engine: MonitorEngine = None
monitor_thread: threading.Thread = None


# === Pydantic 请求模型 ===

class VideoSourceRequest(BaseModel):
    type: str
    path: str


class ConfigData(BaseModel):
    class Config:
        extra = "allow"  # 允许额外字段


# === 页面路由 ===

@app.get('/', response_class=HTMLResponse)
async def index(request: Request):
    """主页"""
    if not config_manager.config_exists():
        return templates.TemplateResponse('init.html', {"request": request})
    else:
        return templates.TemplateResponse('monitor.html', {"request": request})


@app.get('/init', response_class=HTMLResponse)
async def init_page(request: Request):
    """初始化页面"""
    return templates.TemplateResponse('init.html', {"request": request})


@app.get('/monitor', response_class=HTMLResponse)
async def monitor_page(request: Request):
    """监控页面"""
    return templates.TemplateResponse('monitor.html', {"request": request})


@app.get('/violations', response_class=HTMLResponse)
async def violations_page(request: Request):
    """违规记录页面"""
    return templates.TemplateResponse('violations.html', {"request": request})


# === 初始化相关API ===

@app.get('/api/system/gpu_status')
async def get_gpu_status():
    """
    获取GPU状态信息
    用于在初始化时检测GPU可用性
    """
    try:
        cuda_available = torch.cuda.is_available()
        
        if cuda_available:
            gpu_name = torch.cuda.get_device_name(0)
            gpu_count = torch.cuda.device_count()
            return {
                'success': True,
                'cuda_available': True,
                'device': 'cuda',
                'gpu_name': gpu_name,
                'gpu_count': gpu_count,
                'message': f'GPU加速已启用 ({gpu_name})'
            }
        else:
            return {
                'success': True,
                'cuda_available': False,
                'device': 'cpu',
                'gpu_name': None,
                'gpu_count': 0,
                'message': 'GPU不可用，将使用CPU进行计算'
            }
    except Exception as e:
        logger.error(f"检测GPU状态失败: {e}")
        return {
            'success': False,
            'cuda_available': False,
            'device': 'cpu',
            'message': f'检测失败: {str(e)}'
        }


@app.post('/api/init/get_first_frame')
async def get_first_frame(data: VideoSourceRequest):
    """获取视频第一帧"""
    try:
        if not data.type or not data.path:
            return {'success': False, 'message': '缺少必要参数'}
        
        frame_base64 = init_handler.get_first_frame_from_source(data.type, data.path)
        
        if frame_base64:
            return {'success': True, 'frame': frame_base64}
        else:
            return {'success': False, 'message': '无法获取视频帧'}
    
    except Exception as e:
        logger.error(f"获取第一帧失败: {e}")
        return {'success': False, 'message': str(e)}


@app.post('/api/init/save_config')
async def save_config(request: Request):
    """保存初始化配置"""
    try:
        config_data = await request.json()
        result = init_handler.save_initialization_config(config_data)
        return result
    
    except Exception as e:
        logger.error(f"保存配置失败: {e}")
        return {'success': False, 'message': str(e)}


# === 监控相关API ===

@app.post('/api/monitor/start')
async def start_monitor():
    """启动监控"""
    global monitor_engine, monitor_thread
    
    try:
        if monitor_engine and monitor_engine.is_running:
            return {'success': False, 'message': '监控已在运行中'}
        
        # 加载配置
        if not config_manager.config_exists():
            return {'success': False, 'message': '配置文件不存在，请先初始化'}
        
        config_manager.load_config()
        
        # 创建监控引擎
        monitor_engine = MonitorEngine(config_manager)
        
        # 在新线程中启动监控
        monitor_thread = threading.Thread(target=monitor_engine.run, daemon=True)
        monitor_thread.start()
        
        return {'success': True, 'message': '监控启动成功'}
    
    except Exception as e:
        logger.error(f"启动监控失败: {e}")
        return {'success': False, 'message': str(e)}


@app.post('/api/monitor/stop')
async def stop_monitor():
    """停止监控"""
    global monitor_engine
    
    try:
        if not monitor_engine or not monitor_engine.is_running:
            return {'success': False, 'message': '监控未运行'}
        
        monitor_engine.stop()
        return {'success': True, 'message': '监控停止成功'}
    
    except Exception as e:
        logger.error(f"停止监控失败: {e}")
        return {'success': False, 'message': str(e)}


@app.get('/api/monitor/status')
async def get_monitor_status():
    """获取监控状态"""
    try:
        if not monitor_engine:
            return {'is_running': False}
        
        status = monitor_engine.get_status()
        return status
    
    except Exception as e:
        logger.error(f"获取监控状态失败: {e}")
        return {'success': False, 'message': str(e)}


def generate_video_frames():
    """
    生成MJPEG视频流帧
    尽可能快地输出帧，不做额外限制
    """
    while True:
        if monitor_engine and monitor_engine.is_running:
            frame = monitor_engine.get_current_frame()
            if frame is not None:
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


@app.get('/api/monitor/video_feed')
async def video_feed():
    """
    MJPEG视频流端点
    """
    return StreamingResponse(
        generate_video_frames(),
        media_type='multipart/x-mixed-replace; boundary=frame'
    )


# === 违规记录相关API ===

@app.get('/api/violations/list')
async def get_violations(limit: int = Query(default=100)):
    """获取违规记录列表"""
    try:
        if not monitor_engine or not monitor_engine.violation_detector:
            return {'violations': []}
        
        violations = monitor_engine.violation_detector.get_violation_history(limit)
        
        return {'violations': violations}
    
    except Exception as e:
        logger.error(f"获取违规记录失败: {e}")
        return {'success': False, 'message': str(e)}


@app.get('/api/violations/video/{filename:path}')
async def get_violation_video(filename: str, request: Request):
    """获取/播放违规视频，支持Range请求用于流媒体播放"""
    try:
        if not config_manager.config:
            # 尝试加载配置
            if config_manager.config_exists():
                config_manager.load_config()
            else:
                return JSONResponse({'success': False, 'message': '配置未加载'}, status_code=400)
        
        # 获取违规视频存储路径
        violation_video_path = config_manager.config.violation_video_path
        
        # 处理相对路径：转换为绝对路径
        if not os.path.isabs(violation_video_path):
            # 相对路径基于项目根目录
            project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            violation_video_path = os.path.join(project_root, violation_video_path)
        
        # 在多个目录中查找视频文件（AI分析后视频会被移动）
        search_dirs = [
            violation_video_path,                                    # 原始违规目录
            os.path.join(os.path.dirname(violation_video_path), 'violations_confirmed'),    # 确认违规
            os.path.join(os.path.dirname(violation_video_path), 'violations_false_positive') # 误报
        ]
        
        video_path = None
        for search_dir in search_dirs:
            candidate_path = os.path.join(search_dir, filename)
            if os.path.exists(candidate_path):
                video_path = candidate_path
                break
        
        logger.info(f"请求视频文件: {filename}, 找到路径: {video_path}")
        
        if not video_path:
            logger.error(f"视频文件不存在: {video_path}")
            return JSONResponse({'success': False, 'message': '视频文件不存在'}, status_code=404)
        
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
            
            headers = {
                'Content-Range': f'bytes {byte_start}-{byte_end}/{file_size}',
                'Accept-Ranges': 'bytes',
                'Content-Length': str(content_length),
                'Content-Type': 'video/mp4'
            }
            
            return StreamingResponse(
                generate_partial(),
                status_code=206,
                media_type='video/mp4',
                headers=headers
            )
        else:
            # 没有Range请求，返回完整文件
            return FileResponse(
                video_path,
                media_type='video/mp4',
                filename=filename
            )
    
    except Exception as e:
        logger.error(f"获取违规视频失败: {e}")
        import traceback
        traceback.print_exc()
        return JSONResponse({'success': False, 'message': str(e)}, status_code=500)


# === 配置相关API ===

@app.get('/api/config')
async def get_config():
    """获取系统配置"""
    try:
        if not config_manager.config_exists():
            return {'success': False, 'message': '配置文件不存在'}
        
        config = config_manager.load_config()
        return {'success': True, 'config': config.model_dump()}
    
    except Exception as e:
        logger.error(f"获取配置失败: {e}")
        return {'success': False, 'message': str(e)}


@app.put('/api/config')
async def update_config(request: Request):
    """更新系统配置"""
    try:
        updates = await request.json()
        config_manager.update_config(updates)
        return {'success': True, 'message': '配置更新成功'}
    
    except Exception as e:
        logger.error(f"更新配置失败: {e}")
        return {'success': False, 'message': str(e)}


def run_web_server(host: str = '127.0.0.1', port: int = 8080):
    """
    运行Web服务器
    
    Args:
        host: 主机地址
        port: 端口号
    """
    import uvicorn
    logger.info(f"Web服务器启动: http://{host}:{port}")
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == '__main__':
    run_web_server()
