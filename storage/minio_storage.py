"""MinIO对象存储管理器
负责将违规视频上传到MinIO对象存储
支持高效H.264编码与CRF质量控制
"""

import logging
import uuid
import subprocess
import tempfile
import os
from pathlib import Path
from typing import Optional, Tuple
import cv2
import numpy as np


logger = logging.getLogger(__name__)


# 视频编码配置
DEFAULT_CRF = 23  # CRF质量级别 (18=高质量大文件, 23=平衡, 28=小文件)
DEFAULT_PRESET = "medium"  # 编码速度预设 (ultrafast/fast/medium/slow)
MAX_VIDEO_BITRATE = "2M"  # 最大码率限制


class MinIOStorageManager:
    """MinIO对象存储管理器"""

    def __init__(
        self,
        endpoint: str,
        access_key: str,
        secret_key: str,
        bucket_name: str,
        secure: bool = False,
    ):
        """
        初始化MinIO存储管理器

        Args:
            endpoint: MinIO服务地址 (例如: localhost:9000)
            access_key: 访问密钥
            secret_key: 密钥
            bucket_name: 存储桶名称
            secure: 是否使用HTTPS
        """
        self.endpoint = endpoint
        self.access_key = access_key
        self.secret_key = secret_key
        self.bucket_name = bucket_name
        self.secure = secure

        self._client = None
        self._connected = False

    def connect(self) -> bool:
        """
        连接到MinIO服务器

        Returns:
            是否连接成功
        """
        try:
            from minio import Minio

            self._client = Minio(
                self.endpoint,
                access_key=self.access_key,
                secret_key=self.secret_key,
                secure=self.secure,
            )

            # 检查并创建存储桶
            if not self._client.bucket_exists(self.bucket_name):
                self._client.make_bucket(self.bucket_name)
                logger.info(f"创建MinIO存储桶: {self.bucket_name}")
            else:
                logger.info(f"MinIO存储桶已存在: {self.bucket_name}")

            self._connected = True
            logger.info(f"成功连接到MinIO服务器: {self.endpoint}")
            return True

        except ImportError:
            logger.error("未安装minio库,请运行: pip install minio")
            return False
        except Exception as e:
            logger.error(f"连接MinIO服务器失败: {e}")
            return False

    def _encode_video_with_ffmpeg_pipe(
        self,
        frames: list,
        fps: float,
        output_path: str,
        crf: int = DEFAULT_CRF,
        preset: str = DEFAULT_PRESET,
    ) -> bool:
        """
        使用ffmpeg管道模式编码视频 - 避免中间文件，最高效

        Args:
            frames: 视频帧列表 (BGR格式)
            fps: 帧率
            output_path: 输出文件路径
            crf: 质量级别 (18-28, 越小越好)
            preset: 编码速度预设

        Returns:
            是否成功
        """
        if not frames:
            return False

        height, width = frames[0].shape[:2]

        try:
            # 使用ffmpeg管道模式，直接将原始帧输入
            # 这样避免了先写入未压缩文件再重新编码的开销
            cmd = [
                "ffmpeg",
                "-y",
                "-f",
                "rawvideo",
                "-vcodec",
                "rawvideo",
                "-s",
                f"{width}x{height}",
                "-pix_fmt",
                "bgr24",  # OpenCV默认BGR格式
                "-r",
                str(fps),
                "-i",
                "-",  # 从标准输入读取
                "-c:v",
                "libx264",
                "-profile:v",
                "baseline",  # 使用Baseline Profile确保最大兼容性
                "-level",
                "3.0",  # 兼容性级别
                "-crf",
                str(crf),
                "-preset",
                preset,
                "-pix_fmt",
                "yuv420p",  # 确保浏览器兼容
                "-movflags",
                "+faststart",  # 优化流媒体播放
                "-maxrate",
                MAX_VIDEO_BITRATE,
                "-bufsize",
                "4M",
                output_path,
            ]

            # Windows 上需要重定向 stdout/stderr 到 DEVNULL 避免管道缓冲区满导致死锁
            import platform

            if platform.system() == "Windows":
                process = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                process = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )

            # 写入所有帧到管道
            for frame in frames:
                process.stdin.write(frame.tobytes())

            process.stdin.close()
            process.wait(timeout=120)  # 2分钟超时

            if process.returncode != 0:
                logger.error(f"ffmpeg编码失败，返回码: {process.returncode}")
                return False

            # 检查文件大小
            if os.path.exists(output_path):
                file_size = os.path.getsize(output_path) / (1024 * 1024)
                logger.info(
                    f"ffmpeg管道编码完成: {len(frames)}帧, "
                    f"CRF={crf}, 文件大小={file_size:.2f}MB"
                )
                return True

            return False

        except subprocess.TimeoutExpired:
            process.kill()
            logger.error("ffmpeg编码超时")
            return False
        except Exception as e:
            logger.error(f"ffmpeg管道编码异常: {e}")
            return False

    def _encode_video_with_imageio(
        self, frames: list, fps: float, output_path: str, crf: int = DEFAULT_CRF
    ) -> bool:
        """
        使用imageio+pyav编码视频 - 作为ffmpeg的备选方案

        Args:
            frames: 视频帧列表 (BGR格式)
            fps: 帧率
            output_path: 输出文件路径
            crf: 质量级别

        Returns:
            是否成功
        """
        try:
            import imageio.v3 as iio

            # BGR转RGB
            rgb_frames = [cv2.cvtColor(frame, cv2.COLOR_BGR2RGB) for frame in frames]

            # 使用pyav插件支持更多参数
            iio.imwrite(
                output_path,
                rgb_frames,
                fps=fps,
                codec="libx264",
                plugin="pyav",
                out_pixel_format="yuv420p",
                filter_sequence=[
                    ("fps", f"fps={fps}"),
                    ("format", "pix_fmts=yuv420p"),
                ],
            )

            if os.path.exists(output_path):
                file_size = os.path.getsize(output_path) / (1024 * 1024)
                logger.info(
                    f"imageio编码完成: {len(frames)}帧, CRF={crf}, "
                    f"文件大小={file_size:.2f}MB"
                )
                return True

            return False

        except ImportError:
            logger.warning("未安装imageio或pyav")
            return False
        except Exception as e:
            logger.error(f"imageio编码失败: {e}")
            return False

    def _encode_video_with_opencv(
        self, frames: list, fps: float, output_path: str
    ) -> bool:
        """
        使用OpenCV编码视频 - 最后的回退方案

        Args:
            frames: 视频帧列表 (BGR格式)
            fps: 帧率
            output_path: 输出文件路径

        Returns:
            是否成功
        """
        if not frames:
            return False

        height, width = frames[0].shape[:2]

        # 尝试多种编码器
        fourcc_options = ["avc1", "H264", "mp4v", "X264"]

        writer = None
        for fourcc_code in fourcc_options:
            try:
                fourcc = cv2.VideoWriter_fourcc(*fourcc_code)
                writer = cv2.VideoWriter(output_path, fourcc, fps, (width, height))

                if writer.isOpened():
                    logger.info(f"使用OpenCV编码器: {fourcc_code}")
                    break
                else:
                    writer.release()
                    writer = None
            except Exception as e:
                logger.debug(f"编码器 {fourcc_code} 失败: {e}")
                if writer:
                    writer.release()
                    writer = None

        if writer is None or not writer.isOpened():
            logger.error("所有OpenCV编码器都失败")
            return False

        try:
            for frame in frames:
                writer.write(frame)
        finally:
            writer.release()

        if os.path.exists(output_path):
            file_size = os.path.getsize(output_path) / (1024 * 1024)
            logger.info(f"OpenCV编码完成: {len(frames)}帧, 文件大小={file_size:.2f}MB")
            return True

        return False

    def _check_ffmpeg_available(self) -> bool:
        """检查ffmpeg是否可用"""
        try:
            result = subprocess.run(
                ["ffmpeg", "-version"], capture_output=True, timeout=5
            )
            return result.returncode == 0
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return False

    def upload_violation_video(
        self, frames: list, fps: float, metadata: dict, crf: int = DEFAULT_CRF
    ) -> Optional[str]:
        """
        上传违规视频到MinIO - 支持高效压缩

        Args:
            frames: 视频帧列表 (numpy数组列表, BGR格式)
            fps: 帧率
            metadata: 元数据字典 (包含通道ID、时间等信息)
            crf: 视频质量 (18=高质量, 23=平衡, 28=小文件)

        Returns:
            MinIO中的对象名,失败返回None
        """
        if not self._connected:
            logger.error("MinIO未连接,无法上传视频")
            return None

        if not frames:
            logger.error("视频帧列表为空")
            return None

        try:
            # 生成唯一文件名
            object_name = f"{uuid.uuid4()}.mp4"

            # 创建临时文件
            with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tmp_file:
                temp_path = tmp_file.name

            encode_success = False
            height, width = frames[0].shape[:2]

            logger.info(
                f"开始编码视频: {len(frames)}帧, {width}x{height}, "
                f"fps={fps:.2f}, CRF={crf}"
            )

            # 策略: 优先使用ffmpeg管道模式 (CRF生效，无中间文件)
            if self._check_ffmpeg_available():
                logger.info("使用ffmpeg管道模式编码 (CRF压缩生效)")
                encode_success = self._encode_video_with_ffmpeg_pipe(
                    frames, fps, temp_path, crf=crf
                )

            # 备选: imageio+pyav
            if not encode_success:
                logger.info("尝试imageio+pyav编码")
                encode_success = self._encode_video_with_imageio(
                    frames, fps, temp_path, crf=crf
                )

            # 最后回退: OpenCV (无CRF控制，文件可能较大)
            if not encode_success:
                logger.warning("回退到OpenCV编码 (无CRF控制)")
                encode_success = self._encode_video_with_opencv(frames, fps, temp_path)

            if not encode_success:
                logger.error("所有编码方式都失败")
                Path(temp_path).unlink(missing_ok=True)
                return None

            # 上传到MinIO
            self._client.fput_object(
                bucket_name=self.bucket_name,
                object_name=object_name,
                file_path=temp_path,
            )

            # 删除临时文件
            Path(temp_path).unlink(missing_ok=True)

            logger.info(f"成功上传违规视频到MinIO: {object_name}")
            return object_name

        except Exception as e:
            logger.error(f"上传视频到MinIO失败: {e}")
            return None

    def get_presigned_url(self, object_name: str, expires: int = 3600) -> Optional[str]:
        """
        生成预签名URL用于访问对象

        Args:
            object_name: 对象名称
            expires: URL有效期(秒),默认1小时

        Returns:
            预签名URL,失败返回None
        """
        if not self._connected:
            return None

        try:
            # MinIO的presigned_get_object要求expires参数是timedelta类型
            # 这里将秒数转换为timedelta
            from datetime import timedelta

            if isinstance(expires, timedelta):
                # 如果已经是timedelta,直接使用
                expires_timedelta = expires
            elif isinstance(expires, int):
                # 如果是秒数,转换为timedelta
                expires_timedelta = timedelta(seconds=expires)
            else:
                logger.warning(f"expires参数类型错误: {type(expires)},使用默认值1小时")
                expires_timedelta = timedelta(hours=1)

            url = self._client.presigned_get_object(
                bucket_name=self.bucket_name,
                object_name=object_name,
                expires=expires_timedelta,
            )
            return url
        except Exception as e:
            logger.error(f"生成预签名URL失败: {e}")
            return None

    def delete_object(self, object_name: str) -> bool:
        """
        删除对象

        Args:
            object_name: 对象名称

        Returns:
            是否删除成功
        """
        if not self._connected:
            return False

        try:
            self._client.remove_object(self.bucket_name, object_name)
            logger.info(f"已删除MinIO对象: {object_name}")
            return True
        except Exception as e:
            logger.error(f"删除MinIO对象失败: {e}")
            return False

    def is_connected(self) -> bool:
        """检查是否已连接"""
        return self._connected

    def health_check(self) -> bool:
        """
        执行健康检查，验证连接是否正常

        Returns:
            连接是否健康
        """
        if not self._connected or not self._client:
            return False

        try:
            # 检查存储桶是否存在作为健康检查
            self._client.bucket_exists(self.bucket_name)
            return True
        except Exception as e:
            logger.warning(f"MinIO健康检查失败: {e}")
            self._connected = False
            return False

    def ensure_connected(self) -> bool:
        """
        确保连接可用，如果断开则尝试重连

        Returns:
            连接是否可用
        """
        if self.health_check():
            return True

        logger.info("尝试重新连接MinIO...")
        return self.connect()
