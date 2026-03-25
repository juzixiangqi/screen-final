"""
Web界面后端API
提供实时监控、违规记录查询、配置管理等接口
基于 FastAPI 实现，使用多进程架构
"""

import logging
import os
import time
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Request, Query
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    StreamingResponse,
    FileResponse,
    RedirectResponse,
)
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import threading
import cv2
import numpy as np

import torch
from config.multi_channel_config import MultiChannelSystemConfig
from config.multi_channel_config_manager import MultiChannelConfigManager
from config.settings import get_settings
from utils.logging_config import setup_logging
from web.init_handler import InitHandler

# 使用多进程架构替代线程池模式
from core.multi_process_manager import MultiProcessManager
from core.detector import YOLODetector


# 初始化日志系统
setup_logging(include_process_id=True)
logger = logging.getLogger(__name__)


app = FastAPI(title="YOLO安防违规监控平台")

# 获取环境变量配置
env_settings = get_settings()

# 添加CORS中间件 - 使用环境变量配置的白名单
app.add_middleware(
    CORSMiddleware,
    allow_origins=env_settings.get_cors_origins(),  # 使用配置的CORS白名单
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 获取当前文件所在目录
BASE_DIR = Path(__file__).resolve().parent

# 挂载静态文件
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

# 挂载前端静态文件（Vue3构建产物）
frontend_static_dir = BASE_DIR / "static" / "frontend"
if frontend_static_dir.exists():
    app.mount(
        "/static/frontend",
        StaticFiles(directory=str(frontend_static_dir)),
        name="frontend",
    )
    logger.info(f"前端静态文件已挂载: {frontend_static_dir}")

# 配置模板
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

# 全局变量（多通道系统 - 使用多进程架构）
multi_channel_config_manager = MultiChannelConfigManager()
init_handler = InitHandler()
multi_channel_engine: Optional[MultiProcessManager] = None  # 使用多进程管理器
monitor_thread: threading.Thread = None


# === Pydantic 请求模型 ===


class VideoSourceRequest(BaseModel):
    type: str
    path: str


class ConfigData(BaseModel):
    class Config:
        extra = "allow"  # 允许额外字段


# === 页面路由 ===


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    """主页 - 多通道系统"""
    # 检查多通道配置
    if multi_channel_config_manager.config_exists():
        return templates.TemplateResponse("monitor_multi.html", {"request": request})
    else:
        # 无配置,显示初始化页面
        return templates.TemplateResponse("init_multi.html", {"request": request})


@app.get("/init")
async def init_page(request: Request):
    """初始化配置页面 - 优先使用Vue3前端，未构建则回退到模板"""
    frontend_index = BASE_DIR / "static" / "frontend" / "index.html"
    if frontend_index.exists():
        # Vue3前端已构建，返回前端页面
        return FileResponse(str(frontend_index))
    else:
        # Vue前端未构建，使用传统模板
        return templates.TemplateResponse("init_multi.html", {"request": request})


@app.get("/monitor", response_class=HTMLResponse)
async def monitor_page(request: Request):
    """监控页面 - 多通道系统"""
    # 如果没有配置,重定向到初始化页面
    if not multi_channel_config_manager.config_exists():
        return RedirectResponse(url="/init", status_code=302)
    return templates.TemplateResponse("monitor_multi.html", {"request": request})


@app.get("/violations", response_class=HTMLResponse)
async def violations_page(request: Request):
    """违规记录页面"""
    return templates.TemplateResponse("violations.html", {"request": request})


# === 初始化相关API ===


@app.get("/api/system/gpu_status")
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
                "success": True,
                "cuda_available": True,
                "device": "cuda",
                "gpu_name": gpu_name,
                "gpu_count": gpu_count,
                "message": f"GPU加速已启用 ({gpu_name})",
            }
        else:
            return {
                "success": True,
                "cuda_available": False,
                "device": "cpu",
                "gpu_name": None,
                "gpu_count": 0,
                "message": "GPU不可用，将使用CPU进行计算",
            }
    except Exception as e:
        logger.error(f"检测GPU状态失败: {e}")
        return {
            "success": False,
            "cuda_available": False,
            "device": "cpu",
            "message": f"检测失败: {str(e)}",
        }


@app.post("/api/init/get_first_frame")
async def get_first_frame(data: VideoSourceRequest):
    """获取视频第一帧"""
    try:
        if not data.type or not data.path:
            return {"success": False, "message": "缺少必要参数"}

        frame_base64 = init_handler.get_first_frame_from_source(data.type, data.path)

        if frame_base64:
            return {"success": True, "frame": frame_base64}
        else:
            return {"success": False, "message": "无法获取视频帧"}

    except Exception as e:
        logger.error(f"获取第一帧失败: {e}")
        return {"success": False, "message": str(e)}


# === 监控相关API ===


@app.post("/api/monitor/start")
async def start_monitor():
    """启动多通道监控"""
    global multi_channel_engine, monitor_thread

    try:
        if multi_channel_engine and multi_channel_engine.is_running:
            return {"success": False, "message": "监控已在运行中"}

        # 加载多通道配置
        if not multi_channel_config_manager.config_exists():
            return {"success": False, "message": "配置文件不存在，请先初始化"}

        config = multi_channel_config_manager.load_config()

        # 创建多进程监控引擎
        multi_channel_engine = MultiProcessManager(config)

        # 初始化引擎
        if not multi_channel_engine.initialize():
            return {"success": False, "message": "监控引擎初始化失败"}

        # 启动监控
        multi_channel_engine.start()

        return {"success": True, "message": "多通道监控启动成功"}

    except Exception as e:
        logger.error(f"启动监控失败: {e}")
        import traceback

        traceback.print_exc()
        return {"success": False, "message": str(e)}


@app.post("/api/monitor/stop")
async def stop_monitor():
    """停止多通道监控"""
    global multi_channel_engine

    try:
        if not multi_channel_engine or not multi_channel_engine.is_running:
            return {"success": False, "message": "监控未运行"}

        multi_channel_engine.stop()
        return {"success": True, "message": "监控停止成功"}

    except Exception as e:
        logger.error(f"停止监控失败: {e}")
        return {"success": False, "message": str(e)}


@app.get("/api/monitor/status")
async def get_monitor_status():
    """获取监控状态(兼容旧API)"""
    try:
        if not multi_channel_engine:
            return {"is_running": False}

        stats = multi_channel_engine.get_all_stats()
        return {"is_running": multi_channel_engine.is_running, "channels": stats}

    except Exception as e:
        logger.error(f"获取监控状态失败: {e}")
        return {"success": False, "message": str(e)}


@app.get("/api/monitor/stats")
async def get_monitor_stats():
    """获取所有通道的统计信息"""
    try:
        if not multi_channel_engine:
            return {"channels": []}

        stats = multi_channel_engine.get_all_stats()
        return {"channels": stats}

    except Exception as e:
        logger.error(f"获取统计信息失败: {e}")
        return {"success": False, "message": str(e)}


def generate_video_frames():
    """
    生成MJPEG视频流帧 (已废弃,保留用于兼容)
    """
    while True:
        if multi_channel_engine and multi_channel_engine.is_running:
            # 获取第一个激活通道的帧
            channels = multi_channel_engine.get_active_channels()
            if channels:
                frame = multi_channel_engine.get_channel_frame(channels[0].channel_id)
                if frame is not None:
                    ret, jpeg = cv2.imencode(
                        ".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85]
                    )
                    if ret:
                        yield (
                            b"--frame\r\n"
                            b"Content-Type: image/jpeg\r\n\r\n"
                            + jpeg.tobytes()
                            + b"\r\n"
                        )
                    time.sleep(0.001)
                    continue

        # 占位图
        placeholder = create_placeholder_frame("Multi-Channel Monitor")
        ret, jpeg = cv2.imencode(".jpg", placeholder, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if ret:
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n" + jpeg.tobytes() + b"\r\n"
            )
        time.sleep(0.5)


def generate_channel_frames(channel_id: str):
    """
    生成指定通道的MJPEG视频流帧

    Args:
        channel_id: 通道ID
    """
    frame_count = 0
    last_log_time = time.time()
    consecutive_none_count = 0  # 连续获取None帧的计数
    max_consecutive_none = 10  # 最大连续None帧数

    logger.info(f"🎬 开始生成视频流: {channel_id}")

    while True:
        if multi_channel_engine and multi_channel_engine.is_running:
            frame = multi_channel_engine.get_channel_frame(channel_id)

            # 定期记录日志
            current_time = time.time()
            if current_time - last_log_time > 5:  # 每5秒记录一次
                if frame is not None:
                    logger.info(
                        f"✅ Channel {channel_id}: 正在推流, 已发送 {frame_count} 帧, 形状: {frame.shape}"
                    )
                else:
                    logger.warning(
                        f"⚠️ Channel {channel_id}: 无法获取帧 (frame is None), 连续None次数: {consecutive_none_count}"
                    )
                last_log_time = current_time

            if frame is not None:
                # 成功获取帧，重置计数器
                consecutive_none_count = 0

                # 验证帧的有效性
                if frame.size == 0 or frame.shape[0] == 0:
                    logger.warning(
                        f"⚠️ Channel {channel_id}: 获取到无效帧 (size={frame.size}, shape={frame.shape})"
                    )
                    time.sleep(0.1)
                    continue

                ret, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
                if ret:
                    frame_count += 1
                    yield (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n\r\n" + jpeg.tobytes() + b"\r\n"
                    )
                else:
                    logger.warning(f"⚠️ Channel {channel_id}: JPEG编码失败")

                time.sleep(0.001)  # 减少CPU占用
                continue
            else:
                # 获取到None帧，增加计数器
                consecutive_none_count += 1

                # 如果连续获取到太多None帧，说明Worker可能还未就绪
                if consecutive_none_count < max_consecutive_none:
                    # 短暂等待后重试
                    time.sleep(0.1)
                    continue

        # 占位图 - 显示更友好的等待信息
        if consecutive_none_count < max_consecutive_none:
            placeholder_text = f"Channel {channel_id}\n等待视频源..."
        else:
            placeholder_text = f"Channel {channel_id}\n视频源未就绪"

        placeholder = create_placeholder_frame(placeholder_text)
        ret, jpeg = cv2.imencode(".jpg", placeholder, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if ret:
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n" + jpeg.tobytes() + b"\r\n"
            )
        time.sleep(0.5)  # 占位图降低刷新频率


def create_placeholder_frame(text: str) -> np.ndarray:
    """
    创建占位图帧

    Args:
        text: 显示文本

    Returns:
        占位图帧
    """
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    frame[:] = (40, 40, 40)

    font = cv2.FONT_HERSHEY_SIMPLEX
    font_scale = 1.5
    thickness = 3
    text_size = cv2.getTextSize(text, font, font_scale, thickness)[0]
    text_x = (1280 - text_size[0]) // 2
    text_y = (720 + text_size[1]) // 2
    cv2.putText(
        frame, text, (text_x, text_y), font, font_scale, (200, 200, 200), thickness
    )

    return frame


@app.get("/api/monitor/video_feed")
async def video_feed():
    """
    MJPEG视频流端点 (兼容旧API,返回第一个激活通道)
    """
    return StreamingResponse(
        generate_video_frames(), media_type="multipart/x-mixed-replace; boundary=frame"
    )


@app.get("/api/channel/{channel_id}/video_feed")
async def channel_video_feed(channel_id: str):
    """
    指定通道的MJPEG视频流端点

    Args:
        channel_id: 通道ID
    """
    return StreamingResponse(
        generate_channel_frames(channel_id),
        media_type="multipart/x-mixed-replace; boundary=frame",
    )


@app.post("/api/channel/{channel_id}/activate")
async def activate_channel_stream(channel_id: str):
    """激活通道视频流(启用检测框绘制)"""
    try:
        if not multi_channel_engine:
            return JSONResponse(
                {"success": False, "message": "监控引擎未初始化"}, status_code=400
            )

        success = multi_channel_engine.activate_channel_stream(channel_id)
        if success:
            return {"success": True, "message": f"通道 {channel_id} 视频流已激活"}
        else:
            return JSONResponse(
                {"success": False, "message": f"通道 {channel_id} 不存在"},
                status_code=404,
            )
    except Exception as e:
        logger.error(f"激活通道视频流失败: {e}")
        return JSONResponse({"success": False, "message": str(e)}, status_code=500)


@app.post("/api/channel/{channel_id}/deactivate")
async def deactivate_channel_stream(channel_id: str):
    """停用通道视频流(禁用检测框绘制以节省性能)"""
    try:
        if not multi_channel_engine:
            return JSONResponse(
                {"success": False, "message": "监控引擎未初始化"}, status_code=400
            )

        success = multi_channel_engine.deactivate_channel_stream(channel_id)
        if success:
            return {"success": True, "message": f"通道 {channel_id} 视频流已停用"}
        else:
            return JSONResponse(
                {"success": False, "message": f"通道 {channel_id} 不存在"},
                status_code=404,
            )
    except Exception as e:
        logger.error(f"停用通道视频流失败: {e}")
        return JSONResponse({"success": False, "message": str(e)}, status_code=500)


# === 违规记录相关API ===


@app.get("/api/violations/list")
async def get_violations(limit: int = Query(default=100)):
    """获取违规记录列表（从多通道引擎聚合）"""
    try:
        all_violations = []

        if multi_channel_engine:
            # 从所有通道收集违规记录
            for channel_id, channel_engine in multi_channel_engine.channels.items():
                if (
                    hasattr(channel_engine, "violation_detector")
                    and channel_engine.violation_detector
                ):
                    violations = (
                        channel_engine.violation_detector.get_violation_history(limit)
                    )
                    all_violations.extend(violations)

        # 按时间戳排序（最新的在前）
        all_violations.sort(key=lambda v: v.get("timestamp", 0), reverse=True)

        # 限制返回数量
        return {"violations": all_violations[:limit]}

    except Exception as e:
        logger.error(f"获取违规记录失败: {e}")
        return {"violations": []}


@app.get("/api/violations/video/{filename:path}")
async def get_violation_video(filename: str, request: Request):
    """获取/播放违规视频，支持Range请求用于流媒体播放"""
    try:
        # 从多通道配置获取违规视频存储路径
        if not multi_channel_config_manager.config_exists():
            return JSONResponse(
                {"success": False, "message": "配置未加载"}, status_code=400
            )

        config = multi_channel_config_manager.load_config()
        violation_video_path = config.common.violation_video_path

        # 处理相对路径：转换为绝对路径
        if not os.path.isabs(violation_video_path):
            # 相对路径基于项目根目录
            project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            violation_video_path = os.path.join(project_root, violation_video_path)

        # 在多个目录中查找视频文件（AI分析后视频会被移动）
        search_dirs = [
            violation_video_path,  # 原始违规目录
            os.path.join(
                os.path.dirname(violation_video_path), "violations_confirmed"
            ),  # 确认违规
            os.path.join(
                os.path.dirname(violation_video_path), "violations_false_positive"
            ),  # 误报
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
            return JSONResponse(
                {"success": False, "message": "视频文件不存在"}, status_code=404
            )

        # 获取文件大小
        file_size = os.path.getsize(video_path)

        # 检查是否有Range请求头
        range_header = request.headers.get("Range")

        if range_header:
            # 解析Range请求
            byte_start, byte_end = 0, None
            match = range_header.replace("bytes=", "").split("-")
            if match[0]:
                byte_start = int(match[0])
            if len(match) > 1 and match[1]:
                byte_end = int(match[1])

            if byte_end is None:
                byte_end = file_size - 1

            content_length = byte_end - byte_start + 1

            # 创建部分内容响应
            def generate_partial():
                with open(video_path, "rb") as f:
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
                "Content-Range": f"bytes {byte_start}-{byte_end}/{file_size}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(content_length),
                "Content-Type": "video/mp4",
            }

            return StreamingResponse(
                generate_partial(),
                status_code=206,
                media_type="video/mp4",
                headers=headers,
            )
        else:
            # 没有Range请求，返回完整文件
            return FileResponse(video_path, media_type="video/mp4", filename=filename)

    except Exception as e:
        logger.error(f"获取违规视频失败: {e}")
        import traceback

        traceback.print_exc()
        return JSONResponse({"success": False, "message": str(e)}, status_code=500)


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
                    "message": "未提供模型路径且配置不存在",
                }

        # 检查模型文件是否存在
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
                    "message": f"模型文件不存在: {model_path}",
                }

        # 获取模型类别
        classes = YOLODetector.get_model_classes(model_path)

        if not classes:
            return {
                "success": False,
                "error": "NO_CLASSES",
                "message": "无法从模型读取类别信息",
            }

        # 添加默认配置
        default_confidence = 0.2
        for cls in classes:
            cls["confidence"] = default_confidence
            cls["enabled"] = True

        return {
            "success": True,
            "classes": classes,
            "model_info": {"path": model_path, "total_classes": len(classes)},
        }

    except Exception as e:
        logger.error(f"获取模型类别失败: {e}", exc_info=True)
        return {"success": False, "error": "INTERNAL_ERROR", "message": str(e)}


# === 配置相关API ===


@app.get("/api/config")
async def get_config():
    """获取系统配置（返回多通道配置）"""
    try:
        if multi_channel_config_manager.config_exists():
            config = multi_channel_config_manager.load_config()
            return {"success": True, "config": config.model_dump()}

        return {"success": False, "message": "配置文件不存在"}

    except Exception as e:
        logger.error(f"获取配置失败: {e}", exc_info=True)
        return {"success": False, "message": str(e)}


@app.put("/api/config")
async def update_config(request: Request):
    """更新系统配置（仅更新通用配置部分）"""
    try:
        updates = await request.json()
        # 多通道配置不支持部分更新，需要重新保存完整配置
        return {
            "success": False,
            "message": "多通道配置不支持部分更新，请使用初始化页面重新配置",
        }

    except Exception as e:
        logger.error(f"更新配置失败: {e}")
        return {"success": False, "message": str(e)}


# === 多通道配置相关API ===


@app.get("/api/init/multi_config")
async def get_multi_config():
    """获取多通道配置（用于初始化页面预填充）"""
    try:
        if multi_channel_config_manager.config_exists():
            config = multi_channel_config_manager.load_config()
            return {"success": True, "config": config.model_dump()}
        else:
            # 返回空配置，前端使用默认值
            return {"success": True, "config": None}

    except Exception as e:
        logger.error(f"获取多通道配置失败: {e}", exc_info=True)
        return {"success": False, "message": str(e)}


@app.post("/api/init/get_channel_frame")
async def get_channel_frame(request: Request):
    """获取指定通道的视频第一帧"""
    try:
        data = await request.json()
        channel_id = data.get("channel_id")
        video_source = data.get("video_source")

        logger.info(f"接收到通道 {channel_id} 的视频帧请求")

        if not video_source or not video_source.get("path"):
            logger.error(f"通道 {channel_id}: 视频源路径为空")
            return {"success": False, "message": "视频源路径不能为空"}

        if not video_source.get("path").strip():
            logger.error(f"通道 {channel_id}: 视频源路径为空白字符串")
            return {"success": False, "message": "视频源路径不能为空"}

        frame_base64 = init_handler.get_first_frame_from_source(
            video_source.get("type"), video_source.get("path")
        )

        if frame_base64:
            logger.info(f"通道 {channel_id}: 成功获取视频帧")
            return {"success": True, "frame": frame_base64}
        else:
            logger.error(f"通道 {channel_id}: 无法获取视频帧")
            return {
                "success": False,
                "message": "无法获取视频帧，请检查视频源地址是否正确",
            }

    except Exception as e:
        logger.error(f"获取通道视频帧失败: {e}", exc_info=True)
        return {"success": False, "message": f"获取视频帧失败: {str(e)}"}


@app.post("/api/init/save_multi_config")
async def save_multi_config(request: Request):
    """保存多通道配置"""
    try:
        from config.multi_channel_config import MultiChannelSystemConfig

        config_data = await request.json()

        # 自动修正视频源类型：检查并修正错误的类型设置
        if "channels" in config_data:
            for idx, channel in enumerate(config_data["channels"]):
                if "video_source" in channel and "path" in channel["video_source"]:
                    video_path = channel["video_source"]["path"]
                    video_type = channel["video_source"].get("type", "camera")

                    # 视频文件扩展名列表
                    video_extensions = (
                        ".mp4",
                        ".avi",
                        ".mov",
                        ".mkv",
                        ".flv",
                        ".wmv",
                        ".webm",
                        ".m4v",
                        ".mpg",
                        ".mpeg",
                    )

                    # 检查路径是否是视频文件
                    if video_path and video_path.lower().endswith(video_extensions):
                        # 如果路径是视频文件，但类型设置为 camera，则自动修正
                        if video_type != "file":
                            logger.warning(
                                f"Channel {channel.get('channel_id', idx)}: "
                                f"视频路径 '{video_path}' 是文件，但类型设置为 '{video_type}'，自动修正为 'file'"
                            )
                            channel["video_source"]["type"] = "file"
                    elif video_path and video_type == "file":
                        # 如果类型是 file，但路径不是视频文件，发出警告
                        if not video_path.lower().endswith(video_extensions):
                            logger.warning(
                                f"Channel {channel.get('channel_id', idx)}: "
                                f"视频源类型为 'file'，但路径 '{video_path}' 不是标准视频文件扩展名"
                            )

        # 调试日志：检查门配置
        if "channels" in config_data:
            for idx, channel in enumerate(config_data["channels"]):
                if "doors" in channel:
                    for door_idx, door in enumerate(channel["doors"]):
                        logger.info(
                            f"Channel {idx} Door {door_idx}: door_id={door.get('door_id')}, "
                            f"has_warning_light_area={'warning_light_area' in door}"
                        )

        # 创建配置对象
        config = MultiChannelSystemConfig(**config_data)

        # 保存配置
        multi_channel_config_manager.save_config(config)

        logger.info("多通道配置保存成功")
        return {"success": True, "message": "配置保存成功"}

    except Exception as e:
        logger.error(f"保存多通道配置失败: {e}")
        import traceback

        traceback.print_exc()
        return {"success": False, "message": str(e)}


# 支持的文件扩展名
SUPPORTED_MODEL_EXTENSIONS = (".pt", ".onnx", ".engine", ".weights")
SUPPORTED_VIDEO_EXTENSIONS = (
    ".mp4",
    ".avi",
    ".mov",
    ".mkv",
    ".flv",
    ".wmv",
    ".webm",
    ".m4v",
)


@app.get("/api/files/models")
async def get_available_models():
    """获取可用的YOLO模型文件列表

    Returns:
        { models: ['models/yolov8s.pt', ...], error: null }
        返回相对路径，格式为 models/filename
    """
    try:
        models_dir = Path("models")
        if not models_dir.exists():
            return {"models": [], "error": "models目录不存在"}

        models = []
        for file in models_dir.iterdir():
            if file.is_file() and file.suffix.lower() in SUPPORTED_MODEL_EXTENSIONS:
                # 返回相对路径: models/filename
                models.append(f"models/{file.name}")

        models.sort()
        return {"models": models}
    except Exception as e:
        logger.error(f"获取模型列表失败: {e}")
        return {"models": [], "error": str(e)}


@app.get("/api/files/videos")
async def get_available_videos():
    """获取可用的视频文件列表

    Returns:
        { videos: ['data/video/666.mp4', ...], error: null }
        返回相对路径，格式为 data/video/filename
    """
    try:
        videos_dir = Path("data/video")
        if not videos_dir.exists():
            return {"videos": [], "error": "data/video目录不存在"}

        videos = []
        for file in videos_dir.iterdir():
            if file.is_file() and file.suffix.lower() in SUPPORTED_VIDEO_EXTENSIONS:
                # 返回相对路径: data/video/filename
                videos.append(f"data/video/{file.name}")

        videos.sort()
        return {"videos": videos}
    except Exception as e:
        logger.error(f"获取视频列表失败: {e}")
        return {"videos": [], "error": str(e)}


def run_web_server(host: str = "127.0.0.1", port: int = 8080):
    """
    运行Web服务器

    Args:
        host: 主机地址
        port: 端口号
    """
    import uvicorn

    logger.info(f"Web服务器启动: http://{host}:{port}")
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    run_web_server()
