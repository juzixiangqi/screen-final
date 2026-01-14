"""
测试违规视频压缩、MinIO上传和RabbitMQ消息发送

功能：
1. 使用ffmpeg对视频进行高压缩，控制10秒视频在1MB以内
2. 测试视频：根据原视频帧率，保留（帧率*保存秒数）的帧数
3. 摄像头实时流：帧率使用可配置的默认值（默认24fps）
4. 测试MinIO是否正常保存
5. 测试RabbitMQ发送信息是否正常
"""

import sys
import io
import os
import time
import tempfile
import subprocess
import uuid
import cv2
import numpy as np
from pathlib import Path

# 修复Windows控制台编码问题
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')


# ==================== 配置 ====================
# 默认摄像头帧率（可配置）
DEFAULT_CAMERA_FPS = 24

# ffmpeg路径（winget安装的路径）
FFMPEG_PATH = r"C:\Users\wyu\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-8.0.1-full_build\bin\ffmpeg.exe"

# 压缩配置 - 目标：10秒视频1MB
# CRF=32-35 获得更小的文件
# 码率限制：100KB/s = 800Kbps
COMPRESS_CRF = 32  # 较高CRF获得更小文件
COMPRESS_PRESET = 'medium'
COMPRESS_MAX_BITRATE = '800k'  # 10秒1MB需要约800kbps
COMPRESS_BUFSIZE = '1600k'


def get_ffmpeg_path():
    """获取ffmpeg可执行文件路径"""
    # 优先使用配置的路径
    if os.path.exists(FFMPEG_PATH):
        return FFMPEG_PATH
    # 尝试系统PATH
    return 'ffmpeg'


def check_ffmpeg():
    """检查ffmpeg是否可用"""
    ffmpeg = get_ffmpeg_path()
    try:
        result = subprocess.run([ffmpeg, '-version'], capture_output=True, timeout=5)
        if result.returncode == 0:
            print(f"  ffmpeg路径: {ffmpeg}")
            return True
        return False
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def compress_video_ffmpeg(frames: list, fps: float, output_path: str, 
                          target_duration_seconds: float = 10) -> bool:
    """
    使用ffmpeg高压缩视频
    
    目标：10秒视频控制在1MB以内
    
    Args:
        frames: 视频帧列表 (BGR格式)
        fps: 帧率
        output_path: 输出文件路径
        target_duration_seconds: 目标时长（秒）
        
    Returns:
        是否成功
    """
    if not frames:
        return False
    
    height, width = frames[0].shape[:2]
    
    # 计算应保留的帧数
    target_frames = int(fps * target_duration_seconds)
    actual_frames = len(frames)
    
    # 如果帧数过多，进行均匀采样
    if actual_frames > target_frames:
        print(f"  帧数过多 ({actual_frames} > {target_frames})，进行均匀采样")
        step = actual_frames / target_frames
        sampled_frames = [frames[int(i * step)] for i in range(target_frames)]
    else:
        sampled_frames = frames
        # 如果帧数不足，保持原样
        target_frames = actual_frames
    
    print(f"  最终帧数: {len(sampled_frames)}, fps: {fps:.2f}, 预计时长: {len(sampled_frames)/fps:.2f}s")
    
    try:
        # 先写入临时原始视频文件，避免管道超时
        with tempfile.NamedTemporaryFile(suffix='.avi', delete=False) as tmp:
            temp_raw_path = tmp.name
        
        # 用OpenCV写入临时文件
        fourcc = cv2.VideoWriter_fourcc(*'MJPG')
        out = cv2.VideoWriter(temp_raw_path, fourcc, fps, (width, height))
        for frame in sampled_frames:
            out.write(frame)
        out.release()
        
        # 再用ffmpeg压缩
        ffmpeg = get_ffmpeg_path()
        cmd = [
            ffmpeg, '-y',
            '-i', temp_raw_path,
            '-c:v', 'libx264',
            '-crf', str(COMPRESS_CRF),
            '-preset', COMPRESS_PRESET,
            '-pix_fmt', 'yuv420p',
            '-movflags', '+faststart',
            '-maxrate', COMPRESS_MAX_BITRATE,
            '-bufsize', COMPRESS_BUFSIZE,
            output_path
        ]
        
        result = subprocess.run(cmd, capture_output=True, timeout=60)
        
        # 清理临时文件
        Path(temp_raw_path).unlink(missing_ok=True)
        
        if result.returncode != 0:
            stderr = result.stderr.decode('utf-8', errors='ignore')
            print(f"  ffmpeg错误: {stderr[:300]}")
            return False
        
        if os.path.exists(output_path):
            file_size_kb = os.path.getsize(output_path) / 1024
            file_size_mb = file_size_kb / 1024
            print(f"  ✅ 压缩完成: {len(sampled_frames)}帧, CRF={COMPRESS_CRF}")
            print(f"  文件大小: {file_size_kb:.1f}KB ({file_size_mb:.2f}MB)")
            return True
        
        return False
        
    except Exception as e:
        print(f"  ffmpeg压缩异常: {e}")
        return False


def generate_test_frames(width: int, height: int, fps: float, 
                         duration_seconds: float, source_type: str = 'file') -> list:
    """
    生成测试视频帧
    
    Args:
        width: 视频宽度
        height: 视频高度
        fps: 帧率（测试视频用原帧率，摄像头用默认值）
        duration_seconds: 时长（秒）
        source_type: 来源类型 'file' 或 'camera'
        
    Returns:
        帧列表
    """
    # 计算帧数
    if source_type == 'camera':
        actual_fps = DEFAULT_CAMERA_FPS
        print(f"  摄像头模式：使用默认帧率 {actual_fps} fps")
    else:
        actual_fps = fps
        print(f"  视频文件模式：使用原视频帧率 {actual_fps} fps")
    
    frame_count = int(actual_fps * duration_seconds)
    print(f"  生成 {frame_count} 帧 ({duration_seconds}s × {actual_fps}fps)")
    
    frames = []
    for i in range(frame_count):
        # 创建带时间戳的测试帧
        frame = np.zeros((height, width, 3), dtype=np.uint8)
        frame[:] = (40, 40, 40)  # 深灰背景
        
        # 添加移动的矩形模拟人物
        x = int((i / frame_count) * (width - 100))
        y = int(height * 0.3 + 50 * np.sin(i / 10))
        cv2.rectangle(frame, (x, y), (x + 80, y + 150), (0, 255, 0), -1)
        
        # 添加帧号和时间信息
        timestamp = i / actual_fps
        text = f"Frame: {i+1}/{frame_count} Time: {timestamp:.2f}s"
        cv2.putText(frame, text, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        
        # 添加来源信息
        source_text = f"Source: {source_type} FPS: {actual_fps}"
        cv2.putText(frame, source_text, (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)
        
        frames.append(frame)
    
    return frames, actual_fps


def test_minio_upload(frames: list, fps: float):
    """测试MinIO上传"""
    print("\n" + "=" * 60)
    print("测试MinIO上传")
    print("=" * 60)
    
    try:
        from config.multi_channel_config_manager import MultiChannelConfigManager
        
        config_manager = MultiChannelConfigManager()
        config = config_manager.load_config()
        
        if not config:
            print("❌ 无法加载配置")
            return None
        
        # 检查MinIO配置
        if not config.common.minio_access_key or not config.common.minio_secret_key:
            print("❌ MinIO凭据未配置")
            return None
        
        from storage.minio_storage import MinIOStorageManager
        
        minio = MinIOStorageManager(
            endpoint=config.common.minio_endpoint,
            access_key=config.common.minio_access_key,
            secret_key=config.common.minio_secret_key,
            bucket_name=config.common.minio_bucket_name,
            secure=config.common.minio_secure
        )
        
        print(f"连接MinIO: {config.common.minio_endpoint}")
        if not minio.connect():
            print("❌ MinIO连接失败")
            return None
        
        print("✅ MinIO连接成功")
        
        # 使用高压缩CRF上传
        print(f"\n上传视频 ({len(frames)}帧, fps={fps:.2f})...")
        print(f"  压缩配置: CRF={COMPRESS_CRF}, 码率限制={COMPRESS_MAX_BITRATE}")
        
        # 创建临时文件进行压缩
        with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as tmp:
            temp_path = tmp.name
        
        # 使用高压缩
        if compress_video_ffmpeg(frames, fps, temp_path):
            # 手动上传
            object_name = f"test_{uuid.uuid4()}.mp4"
            minio._client.fput_object(
                bucket_name=config.common.minio_bucket_name,
                object_name=object_name,
                file_path=temp_path
            )
            
            # 检查上传后的文件大小
            stat = minio._client.stat_object(config.common.minio_bucket_name, object_name)
            uploaded_size_kb = stat.size / 1024
            uploaded_size_mb = uploaded_size_kb / 1024
            
            print(f"\n✅ MinIO上传成功!")
            print(f"  对象名: {object_name}")
            print(f"  文件大小: {uploaded_size_kb:.1f}KB ({uploaded_size_mb:.2f}MB)")
            
            # 生成预签名URL
            url = minio.get_presigned_url(object_name)
            if url:
                print(f"  预签名URL: {url[:80]}...")
            
            # 清理临时文件
            Path(temp_path).unlink(missing_ok=True)
            
            return object_name
        else:
            print("❌ 视频压缩失败")
            Path(temp_path).unlink(missing_ok=True)
            return None
            
    except Exception as e:
        print(f"❌ MinIO测试异常: {e}")
        import traceback
        traceback.print_exc()
        return None


def test_rabbitmq_publish(object_name: str):
    """测试RabbitMQ消息发送"""
    print("\n" + "=" * 60)
    print("测试RabbitMQ消息发送")
    print("=" * 60)
    
    try:
        from config.multi_channel_config_manager import MultiChannelConfigManager
        
        config_manager = MultiChannelConfigManager()
        config = config_manager.load_config()
        
        if not config:
            print("❌ 无法加载配置")
            return False
        
        # 检查RabbitMQ配置
        if not config.common.rabbitmq_username or not config.common.rabbitmq_password:
            print("❌ RabbitMQ凭据未配置")
            return False
        
        from storage.rabbitmq_publisher import RabbitMQPublisher
        
        rabbitmq = RabbitMQPublisher(
            host=config.common.rabbitmq_host,
            port=config.common.rabbitmq_port,
            username=config.common.rabbitmq_username,
            password=config.common.rabbitmq_password,
            queue=config.common.rabbitmq_queue,
            virtual_host=config.common.rabbitmq_virtual_host
        )
        
        print(f"连接RabbitMQ: {config.common.rabbitmq_host}:{config.common.rabbitmq_port}")
        if not rabbitmq.connect():
            print("❌ RabbitMQ连接失败")
            return False
        
        print("✅ RabbitMQ连接成功")
        
        # 发送测试消息
        test_message = {
            'violation_id': str(uuid.uuid4()),
            'channel_id': 'test_channel',
            'channel_name': '测试通道',
            'violation_type': 'person_in_area',
            'timestamp': time.time(),
            'video_object_name': object_name or 'test_video.mp4',
            'test_mode': True,
            'compression_config': {
                'crf': COMPRESS_CRF,
                'max_bitrate': COMPRESS_MAX_BITRATE,
                'preset': COMPRESS_PRESET
            }
        }
        
        print("\n发送测试消息...")
        if rabbitmq.publish_violation_message(test_message):
            print("✅ RabbitMQ消息发送成功!")
            print(f"  违规ID: {test_message['violation_id']}")
            print(f"  队列: {config.common.rabbitmq_queue}")
            return True
        else:
            print("❌ RabbitMQ消息发送失败")
            return False
            
    except Exception as e:
        print(f"❌ RabbitMQ测试异常: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    print("=" * 70)
    print("违规视频压缩与上传测试")
    print("=" * 70)
    print()
    
    # 1. 检查ffmpeg
    print("1. 检查ffmpeg...")
    if check_ffmpeg():
        print("  ✅ ffmpeg可用")
    else:
        print("  ❌ ffmpeg不可用，请先安装ffmpeg")
        return
    
    print()
    
    # 2. 测试配置说明
    print("2. 压缩配置")
    print(f"  CRF: {COMPRESS_CRF} (值越大压缩率越高)")
    print(f"  最大码率: {COMPRESS_MAX_BITRATE}")
    print(f"  预设: {COMPRESS_PRESET}")
    print(f"  目标: 10秒视频 ≈ 1MB")
    print()
    
    # 3. 测试视频文件模式（使用原视频帧率）
    print("3. 测试视频文件模式")
    print("-" * 40)
    
    # 模拟原视频帧率51.6fps
    original_fps = 51.6
    duration = 10  # 秒
    
    frames_file, fps_file = generate_test_frames(
        width=720, height=1280,
        fps=original_fps,
        duration_seconds=duration,
        source_type='file'
    )
    
    with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as tmp:
        temp_path_file = tmp.name
    
    print("\n  压缩视频...")
    compress_video_ffmpeg(frames_file, fps_file, temp_path_file, duration)
    Path(temp_path_file).unlink(missing_ok=True)
    
    print()
    
    # 4. 测试摄像头模式（使用默认帧率）
    print("4. 测试摄像头模式")
    print("-" * 40)
    
    frames_camera, fps_camera = generate_test_frames(
        width=720, height=1280,
        fps=30,  # 这个值会被忽略，使用DEFAULT_CAMERA_FPS
        duration_seconds=duration,
        source_type='camera'
    )
    
    with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as tmp:
        temp_path_camera = tmp.name
    
    print("\n  压缩视频...")
    compress_video_ffmpeg(frames_camera, fps_camera, temp_path_camera, duration)
    Path(temp_path_camera).unlink(missing_ok=True)
    
    # 5. 测试MinIO上传
    object_name = test_minio_upload(frames_file, fps_file)
    
    # 6. 测试RabbitMQ消息发送
    test_rabbitmq_publish(object_name)
    
    print("\n" + "=" * 70)
    print("测试完成!")
    print("=" * 70)
    print()
    print("总结:")
    print(f"  - 压缩配置: CRF={COMPRESS_CRF}, 码率={COMPRESS_MAX_BITRATE}")
    print(f"  - 测试视频模式: 使用原视频帧率 ({original_fps}fps)")
    print(f"  - 摄像头模式: 使用默认帧率 ({DEFAULT_CAMERA_FPS}fps)")
    print(f"  - 目标: 10秒视频 ≤ 1MB")


if __name__ == '__main__':
    main()
