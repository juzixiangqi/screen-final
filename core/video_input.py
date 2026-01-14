"""
视频输入层
统一处理多种视频源（摄像头流、本地文件），提供标准化的视频帧读取接口
"""

import cv2
import time
import logging
from typing import Optional, Tuple
import numpy as np
from datetime import datetime


logger = logging.getLogger(__name__)


class VideoSource:
    """视频源基类"""
    
    def __init__(self, source_path: str):
        """
        初始化视频源
        
        Args:
            source_path: 视频源路径或URL
        """
        self.source_path = source_path
        self.cap: Optional[cv2.VideoCapture] = None
        self.fps: float = 0.0
        self.frame_width: int = 0
        self.frame_height: int = 0
        self.is_opened: bool = False
    
    def open(self) -> bool:
        """
        打开视频源
        
        Returns:
            是否成功打开
        """
        raise NotImplementedError
    
    def read_frame(self) -> Tuple[bool, Optional[np.ndarray], float]:
        """
        读取一帧视频
        
        Returns:
            (是否成功, 帧数据, 时间戳)
        """
        raise NotImplementedError
    
    def release(self) -> None:
        """释放视频源"""
        raise NotImplementedError
    
    def get_first_frame(self) -> Optional[np.ndarray]:
        """
        获取第一帧（用于初始化标注）
        
        Returns:
            第一帧图像，失败返回None
        """
        if not self.is_opened:
            if not self.open():
                return None
        
        ret, frame, _ = self.read_frame()
        if ret:
            return frame
        return None


class CameraSource(VideoSource):
    """摄像头视频源"""
    
    def __init__(self, source_path: str, retry_times: int = 3, retry_interval: int = 5):
        """
        初始化摄像头视频源
        
        Args:
            source_path: RTSP/HTTP流地址
            retry_times: 重连次数
            retry_interval: 重连间隔（秒）
        """
        super().__init__(source_path)
        self.retry_times = retry_times
        self.retry_interval = retry_interval
        self.last_frame_time = 0.0
    
    def open(self) -> bool:
        """
        打开摄像头流
        
        Returns:
            是否成功打开
        """
        for attempt in range(self.retry_times):
            try:
                logger.info(f"尝试连接摄像头流: {self.source_path} (尝试 {attempt + 1}/{self.retry_times})")
                self.cap = cv2.VideoCapture(self.source_path)
                
                if self.cap.isOpened():
                    self.fps = self.cap.get(cv2.CAP_PROP_FPS)
                    self.frame_width = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                    self.frame_height = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                    self.is_opened = True
                    logger.info(f"成功连接摄像头流，分辨率: {self.frame_width}x{self.frame_height}, FPS: {self.fps}")
                    return True
                
                if attempt < self.retry_times - 1:
                    time.sleep(self.retry_interval)
            
            except Exception as e:
                logger.error(f"连接摄像头失败: {e}")
                if attempt < self.retry_times - 1:
                    time.sleep(self.retry_interval)
        
        logger.error(f"无法连接摄像头流: {self.source_path}")
        return False
    
    def read_frame(self) -> Tuple[bool, Optional[np.ndarray], float]:
        """
        读取一帧视频
        
        Returns:
            (是否成功, 帧数据, 时间戳)
        """
        if not self.is_opened or self.cap is None:
            return False, None, 0.0
        
        try:
            ret, frame = self.cap.read()
            timestamp = time.time()
            
            if ret:
                self.last_frame_time = timestamp
                return True, frame, timestamp
            else:
                # 尝试重连
                logger.warning("摄像头帧读取失败，尝试重连...")
                self.release()
                if self.open():
                    ret, frame = self.cap.read()
                    timestamp = time.time()
                    if ret:
                        return True, frame, timestamp
                
                return False, None, 0.0
        
        except Exception as e:
            logger.error(f"读取帧失败: {e}", exc_info=True)
            return False, None, 0.0
    
    def release(self) -> None:
        """释放摄像头资源"""
        if self.cap is not None:
            self.cap.release()
            self.is_opened = False
            logger.info("摄像头资源已释放")


class FileSource(VideoSource):
    """本地文件视频源"""

    def __init__(self, source_path: str):
        """
        初始化文件视频源

        Args:
            source_path: 视频文件路径
        """
        super().__init__(source_path)
        self.total_frames: int = 0
        self.current_frame: int = 0
        self._last_read_time: float = 0.0  # 上次读取时间戳
        self._start_time: float = 0.0  # 视频开始播放的时间
        self._video_finished: bool = False  # 视频是否播放完毕

    def open(self) -> bool:
        """
        打开视频文件

        Returns:
            是否成功打开
        """
        try:
            self.cap = cv2.VideoCapture(self.source_path)

            if self.cap.isOpened():
                self.fps = self.cap.get(cv2.CAP_PROP_FPS)
                self.frame_width = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                self.frame_height = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                self.total_frames = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))
                self.is_opened = True
                self._video_finished = False
                self._start_time = time.time()  # 记录开始时间
                self._last_read_time = time.time()
                self.current_frame = 0  # 重置帧计数
                logger.info(f"成功打开视频文件: {self.source_path}")
                logger.info(f"分辨率: {self.frame_width}x{self.frame_height}, FPS: {self.fps}, 总帧数: {self.total_frames}")
                return True
            else:
                logger.error(f"无法打开视频文件: {self.source_path}")
                return False

        except Exception as e:
            logger.error(f"打开视频文件失败: {e}", exc_info=True)
            return False

    def read_frame(self) -> Tuple[bool, Optional[np.ndarray], float]:
        """
        读取一帧视频,返回基于帧号计算的视频时间戳
        视频播放完毕后返回False，不再返回最后一帧

        Returns:
            (是否成功, 帧数据, 视频时间戳)
            视频时间戳 = 帧号 / fps，确保与原始视频播放速度一致
        """
        if not self.is_opened or self.cap is None:
            return False, None, 0.0

        # 如果视频已经播放完毕，返回False通知调用方视频已结束
        if self._video_finished:
            return False, None, 0.0

        try:
            ret, frame = self.cap.read()

            if ret:
                self.current_frame += 1
                # 保存最后一帧
                self._last_frame = frame.copy()
                # 使用基于帧号的视频时间戳（关键修复）
                # 这确保时间戳与原始视频的fps一致
                video_timestamp = self.current_frame / self.fps if self.fps > 0 else 0.0
                return True, frame, video_timestamp
            else:
                # 视频播放完毕
                logger.info(f"视频文件已播放完毕，共播放{self.current_frame}帧")
                self._video_finished = True
                # 返回False通知调用方视频已结束，而不是返回最后一帧
                return False, None, 0.0

        except Exception as e:
            logger.error(f"读取帧失败: {e}", exc_info=True)
            return False, None, 0.0
    
    def is_finished(self) -> bool:
        """
        检查视频是否已播放完毕
        
        Returns:
            是否已结束
        """
        return self._video_finished
    
    def get_video_timestamp(self) -> float:
        """
        获取当前帧的视频时间戳（秒）
        
        Returns:
            基于帧号和fps计算的时间戳
        """
        if self.fps > 0:
            return self.current_frame / self.fps
        return 0.0
    
    def release(self) -> None:
        """释放视频文件资源"""
        if self.cap is not None:
            self.cap.release()
            self.is_opened = False
            logger.info("视频文件资源已释放")
    
    def seek(self, frame_number: int) -> bool:
        """
        跳转到指定帧
        
        Args:
            frame_number: 帧号
            
        Returns:
            是否成功跳转
        """
        if not self.is_opened or self.cap is None:
            return False
        
        if 0 <= frame_number < self.total_frames:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, frame_number)
            self.current_frame = frame_number
            return True
        return False


class VideoInput:
    """视频输入管理器"""
    
    def __init__(self, source_type: str, source_path: str):
        """
        初始化视频输入管理器
        
        Args:
            source_type: 视频源类型（camera或file）
            source_path: 视频源路径或URL
        """
        self.source_type = source_type
        self.source_path = source_path
        self.video_source: Optional[VideoSource] = None
        
        # 创建相应的视频源对象
        if source_type == 'camera':
            self.video_source = CameraSource(source_path)
        elif source_type == 'file':
            self.video_source = FileSource(source_path)
        else:
            raise ValueError(f"不支持的视频源类型: {source_type}")
    
    def start(self) -> bool:
        """
        启动视频输入
        
        Returns:
            是否成功启动
        """
        if self.video_source is None:
            return False
        return self.video_source.open()
    
    def read(self) -> Tuple[bool, Optional[np.ndarray], float]:
        """
        读取一帧
        
        Returns:
            (是否成功, 帧数据, 时间戳)
        """
        if self.video_source is None:
            return False, None, 0.0
        return self.video_source.read_frame()
    
    def stop(self) -> None:
        """停止视频输入"""
        if self.video_source is not None:
            self.video_source.release()
    
    def get_first_frame(self) -> Optional[np.ndarray]:
        """
        获取第一帧
        
        Returns:
            第一帧图像
        """
        if self.video_source is None:
            return None
        return self.video_source.get_first_frame()
    
    def get_fps(self) -> float:
        """获取视频帧率"""
        if self.video_source is None:
            return 0.0
        return self.video_source.fps
    
    def get_resolution(self) -> Tuple[int, int]:
        """
        获取视频分辨率
        
        Returns:
            (宽度, 高度)
        """
        if self.video_source is None:
            return 0, 0
        return self.video_source.frame_width, self.video_source.frame_height

    def is_video_finished(self) -> bool:
        """
        检查视频是否已播放完毕（仅对本地文件有效）
        
        Returns:
            是否已结束。摄像头始终返回False
        """
        if self.video_source is None:
            return False
        
        # 仅FileSource有is_finished方法
        if hasattr(self.video_source, 'is_finished'):
            return self.video_source.is_finished()
        
        return False
