"""
MinIO对象存储管理器
负责将违规视频上传到MinIO对象存储
"""

import logging
import uuid
from pathlib import Path
from typing import Optional
import cv2
import numpy as np


logger = logging.getLogger(__name__)


class MinIOStorageManager:
    """MinIO对象存储管理器"""

    def __init__(self, endpoint: str, access_key: str, secret_key: str,
                 bucket_name: str, secure: bool = False):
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
                secure=self.secure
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

    def upload_violation_video(self, frames: list, fps: float,
                               metadata: dict) -> Optional[str]:
        """
        上传违规视频到MinIO

        Args:
            frames: 视频帧列表 (numpy数组列表)
            fps: 帧率
            metadata: 元数据字典 (包含通道ID、时间等信息)

        Returns:
            MinIO中的对象名,失败返回None
        """
        if not self._connected:
            logger.error("MinIO未连接,无法上传视频")
            return None

        try:
            # 生成唯一文件名 (UUID防止冲突)
            file_ext = ".mp4"
            object_name = f"{uuid.uuid4()}{file_ext}"

            # 创建临时文件
            import tempfile
            with tempfile.NamedTemporaryFile(suffix=file_ext, delete=False) as tmp_file:
                temp_path = tmp_file.name

            # 使用OpenCV写入视频到临时文件
            if len(frames) == 0:
                logger.error("视频帧列表为空")
                return None

            height, width = frames[0].shape[:2]

            # 尝试使用ffmpeg进行编码(优先,支持CRF质量控制)
            # 如果ffmpeg不可用,回退到OpenCV
            use_ffmpeg = False
            try:
                import subprocess
                # 检查ffmpeg是否可用
                result = subprocess.run(['ffmpeg', '-version'],
                                      capture_output=True, timeout=2)
                if result.returncode == 0:
                    use_ffmpeg = True
                    logger.info("使用ffmpeg进行视频编码(CRF=23,高质量压缩)")
            except (FileNotFoundError, subprocess.TimeoutExpired):
                logger.warning("ffmpeg不可用,回退到OpenCV编码器")

            if use_ffmpeg:
                # 使用ffmpeg编码,支持CRF质量控制
                # 先保存为未压缩的avi临时文件
                temp_uncompressed = temp_path.replace('.mp4', '_temp.avi')
                try:
                    # 使用OpenCV写入未压缩视频
                    fourcc = cv2.VideoWriter_fourcc(*'DIB ')  # 未压缩RGB
                    writer = cv2.VideoWriter(temp_uncompressed, fourcc, fps, (width, height))
                    if not writer.isOpened():
                        raise RuntimeError("无法创建临时VideoWriter")

                    for frame in frames:
                        writer.write(frame)
                    writer.release()

                    # 使用ffmpeg重新编码为H.264,设置CRF=23(高质量,较小文件)
                    subprocess.run([
                        'ffmpeg', '-y',  # 覆盖输出文件
                        '-i', temp_uncompressed,  # 输入文件
                        '-c:v', 'libx264',  # H.264编码器
                        '-crf', '23',  # CRF值(18-28,23为高质量默认值)
                        '-preset', 'medium',  # 编码速度平衡
                        '-pix_fmt', 'yuv420p',  # 像素格式,确保兼容性
                        temp_path  # 输出文件
                    ], check=True, capture_output=True, timeout=60)

                    logger.info(f"ffmpeg编码完成: {temp_path}")

                except Exception as e:
                    logger.error(f"ffmpeg编码失败: {e},回退到OpenCV")
                    use_ffmpeg = False
                finally:
                    # 删除临时文件
                    Path(temp_uncompressed).unlink(missing_ok=True)

            if not use_ffmpeg:
                # 回退到OpenCV编码器(无CRF控制,文件较大)
                # 尝试多种编码器,按优先级排序
                # 1. H264 (NVIDIA GPU加速) - 最优性能
                # 2. mp4v (MP4容器默认编码) - 良好兼容性
                # 3. X264 (开源H264) - 需要额外安装
                # 4. avc1 (Apple H264) - macOS默认
                fourcc_options = ['H264', 'mp4v', 'X264', 'avc1', 'H264']

                writer = None
                for fourcc_code in fourcc_options:
                    try:
                        fourcc = cv2.VideoWriter_fourcc(*fourcc_code)
                        writer = cv2.VideoWriter(temp_path, fourcc, fps, (width, height))

                        # 测试是否可以写入
                        if writer.isOpened():
                            logger.info(f"成功使用编码器: {fourcc_code} (注意:OpenCV编码器可能无法设置CRF,文件较大)")
                            break
                        else:
                            writer.release()
                            writer = None
                    except Exception as e:
                        logger.debug(f"编码器 {fourcc_code} 失败: {e}")
                        if writer:
                            writer.release()
                            writer = None

                # 如果所有编码器都失败,使用默认的mp4v
                if writer is None or not writer.isOpened():
                    logger.warning("所有指定编码器失败,使用默认编码器mp4v")
                    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
                    writer = cv2.VideoWriter(temp_path, fourcc, fps, (width, height))

                if not writer.isOpened():
                    logger.error("无法创建VideoWriter")
                    return None
                try:
                    for frame in frames:
                        writer.write(frame)
                finally:
                    writer.release()

            # 上传到MinIO
            self._client.fput_object(
                bucket_name=self.bucket_name,
                object_name=object_name,
                file_path=temp_path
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
                expires=expires_timedelta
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
