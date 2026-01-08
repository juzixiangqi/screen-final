"""
视频缓冲与存储层
维护循环缓冲区并保存违规视频
支持保存后自动触发AI分析
"""

import logging
import os
import cv2
import numpy as np
from collections import deque
from typing import Optional, Tuple, Callable
from datetime import datetime
import threading


logger = logging.getLogger(__name__)


class VideoBuffer:
    """视频循环缓冲区"""
    
    def __init__(self, buffer_duration: int, fps: float, max_buffer_size_mb: int = 500):
        """
        初始化视频缓冲区
        
        Args:
            buffer_duration: 缓冲时长（秒）
            fps: 视频帧率
            max_buffer_size_mb: 最大缓冲区大小（MB）
        """
        self.buffer_duration = buffer_duration
        self.fps = fps
        self.max_buffer_size_mb = max_buffer_size_mb
        
        # 计算缓冲区容量（帧数）
        self.max_frames = int(buffer_duration * fps)
        
        # 使用双端队列实现循环缓冲
        self.buffer: deque = deque(maxlen=self.max_frames)
        
        # 缓冲区锁
        self.lock = threading.Lock()
        
        logger.info(f"初始化视频缓冲区: {buffer_duration}秒, {self.max_frames}帧")
    
    def add_frame(self, frame: np.ndarray, timestamp: float) -> None:
        """
        添加帧到缓冲区

        Args:
            frame: 视频帧
            timestamp: 时间戳
        """
        # 优化: 不进行深拷贝,使用引用
        # deque会自动管理内存,frame在外部会被修改,所以需要拷贝
        # 但我们可以使用更轻量的方式:只在真正需要时才拷贝
        with self.lock:
            # 使用copy()确保数据独立性,但这是必要的
            # 真正的优化应该减少add_frame调用频率
            self.buffer.append((frame.copy(), timestamp))
    
    def get_buffer_frames(self) -> list:
        """
        获取缓冲区中的所有帧

        Returns:
            帧列表，每个元素为(frame, timestamp)
        """
        with self.lock:
            return list(self.buffer)

    def get_frames_around_timestamp(self, target_timestamp: float, pre_seconds: float, post_seconds: float) -> list:
        """
        获取指定时间戳周围的视频帧

        Args:
            target_timestamp: 目标时间戳
            pre_seconds: 目标时间之前的秒数
            post_seconds: 目标时间之后的秒数

        Returns:
            帧列表，每个元素为(frame, timestamp)
        """
        with self.lock:
            if not self.buffer:
                return []

            # 计算时间范围
            start_time = target_timestamp - pre_seconds
            end_time = target_timestamp + post_seconds

            # 筛选在时间范围内的帧
            selected_frames = []
            for frame, timestamp in self.buffer:
                if start_time <= timestamp <= end_time:
                    selected_frames.append((frame, timestamp))

            return selected_frames
    
    def clear(self) -> None:
        """清空缓冲区"""
        with self.lock:
            self.buffer.clear()
    
    def get_buffer_size(self) -> Tuple[int, float]:
        """
        获取缓冲区大小
        
        Returns:
            (帧数, 内存占用MB)
        """
        with self.lock:
            frame_count = len(self.buffer)
            if frame_count > 0:
                # 估算内存占用
                first_frame = self.buffer[0][0]
                frame_size_mb = first_frame.nbytes / (1024 * 1024)
                total_size_mb = frame_size_mb * frame_count
                return frame_count, total_size_mb
            return 0, 0.0


class VideoSaver:
    """视频保存器"""
    
    def __init__(self, output_path: str, video_codec: str = "H264", 
                 video_quality: int = 23, enable_ai_analysis: bool = True):
        """
        初始化视频保存器
        
        Args:
            output_path: 输出路径
            video_codec: 视频编码格式
            video_quality: 视频质量（CRF值）
            enable_ai_analysis: 是否启用AI分析（保存后自动分析）
        """
        # 处理相对路径：转换为绝对路径
        if not os.path.isabs(output_path):
            # 相对路径基于项目根目录
            project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            output_path = os.path.join(project_root, output_path)
        
        self.output_path = output_path
        self.video_codec = video_codec
        self.video_quality = video_quality
        self.enable_ai_analysis = enable_ai_analysis
        
        # 确保输出目录存在
        os.makedirs(output_path, exist_ok=True)
        
        logger.info(f"初始化视频保存器: {output_path}, AI分析: {enable_ai_analysis}")
    
    def save_violation_video(self, frames: list, door_id: str, violation_type: str,
                            fps: float = 30.0) -> Optional[str]:
        """
        保存违规视频（使用H.264编码，浏览器兼容）

        Args:
            frames: 帧列表，每个元素为(frame, timestamp)
            door_id: 门编号
            violation_type: 违规类型
            fps: 视频帧率

        Returns:
            保存的文件路径，失败返回None
        """
        if not frames:
            logger.warning("没有帧可保存")
            return None

        try:
            import imageio.v3 as iio
            
            # 违规类型标识映射
            violation_prefix_map = {
                'multi_person': 'MP',
                'warning_light': 'WL',
                'squat': 'SQ',
                'person_in_area': 'PA',
                'mixed': 'MX'
            }

            violation_prefix = violation_prefix_map.get(violation_type, 'VI')
            timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
            filename = f"{violation_prefix}_{door_id}_{timestamp_str}.mp4"
            filepath = os.path.join(self.output_path, filename)

            # 使用 imageio + ffmpeg 保存 H.264 编码视频
            # OpenCV 的帧是 BGR 格式，需要转换为 RGB
            rgb_frames = [cv2.cvtColor(frame, cv2.COLOR_BGR2RGB) for frame, _ in frames]
            
            iio.imwrite(
                filepath,
                rgb_frames,
                fps=fps,
                codec='libx264',
                plugin='pyav'
            )
            
            logger.info(f"违规视频已保存(H.264): {filepath}")
            
            # 触发AI分析
            if self.enable_ai_analysis:
                self._submit_for_analysis(filepath, violation_type)

            return filepath

        except Exception as e:
            logger.error(f"保存违规视频失败: {e}")
            return None
    
    def save_violation_video_async(self, frames: list, door_id: str, 
                                   violation_type: str, fps: float = 30.0) -> Optional[str]:
        """
        异步保存违规视频，返回预生成的文件名
        
        Args:
            frames: 帧列表
            door_id: 门编号
            violation_type: 违规类型
            fps: 视频帧率
            
        Returns:
            预生成的文件名（不包含路径）
        """
        if not frames:
            logger.warning("没有帧可保存")
            return None
        
        # 预生成文件名
        violation_prefix_map = {
            'multi_person': 'MP',
            'warning_light': 'WL',
            'squat': 'SQ',
            'person_in_area': 'PA',
            'mixed': 'MX'
        }
        violation_prefix = violation_prefix_map.get(violation_type, 'VI')
        timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        filename = f"{violation_prefix}_{door_id}_{timestamp_str}.mp4"
        filepath = os.path.join(self.output_path, filename)
        
        def save_thread():
            try:
                import imageio.v3 as iio
                
                # 使用 imageio + ffmpeg 保存 H.264 编码视频
                # OpenCV 的帧是 BGR 格式，需要转换为 RGB
                rgb_frames = [cv2.cvtColor(frame, cv2.COLOR_BGR2RGB) for frame, _ in frames]
                
                iio.imwrite(
                    filepath,
                    rgb_frames,
                    fps=fps,
                    codec='libx264',
                    plugin='pyav'
                )
                
                logger.info(f"违规视频已保存(H.264): {filepath}")
                
                # 触发AI分析
                if self.enable_ai_analysis:
                    self._submit_for_analysis(filepath, violation_type)
                    
            except Exception as e:
                logger.error(f"异步保存违规视频失败: {e}")
        
        thread = threading.Thread(target=save_thread, daemon=True)
        thread.start()
        
        return filename  # 返回文件名（不包含路径）
    
    def _submit_for_analysis(self, video_path: str, violation_type: str) -> None:
        """
        提交视频到AI分析队列
        
        Args:
            video_path: 视频文件路径
            violation_type: 违规类型
        """
        try:
            from core.video_analysis_service import submit_video_for_analysis
            submit_video_for_analysis(video_path, violation_type)
            logger.debug(f"视频已提交AI分析: {os.path.basename(video_path)}")
        except Exception as e:
            logger.warning(f"AI分析服务不可用: {e}")


class BufferManager:
    """缓冲管理器"""
    
    def __init__(self, buffer_duration: int, fps: float, output_path: str,
                 video_codec: str = "H264", video_quality: int = 23,
                 max_buffer_size_mb: int = 500, enable_ai_analysis: bool = True):
        """
        初始化缓冲管理器
        
        Args:
            buffer_duration: 缓冲时长（秒）
            fps: 视频帧率
            output_path: 违规视频输出路径
            video_codec: 视频编码格式
            video_quality: 视频质量
            max_buffer_size_mb: 最大缓冲区大小（MB）
            enable_ai_analysis: 是否启用AI分析
        """
        self.video_buffer = VideoBuffer(buffer_duration, fps, max_buffer_size_mb)
        self.video_saver = VideoSaver(output_path, video_codec, video_quality, enable_ai_analysis)
        self.fps = fps
    
    def add_frame(self, frame: np.ndarray, timestamp: float) -> None:
        """
        添加帧到缓冲区
        
        Args:
            frame: 视频帧
            timestamp: 时间戳
        """
        self.video_buffer.add_frame(frame, timestamp)
    
    def save_violation(self, door_id: str, violation_type: str) -> Optional[str]:
        """
        保存违规视频
        
        Args:
            door_id: 门编号
            violation_type: 违规类型
            
        Returns:
            保存的文件路径
        """
        frames = self.video_buffer.get_buffer_frames()
        return self.video_saver.save_violation_video(frames, door_id, violation_type, self.fps)
    
    def save_violation_async(self, door_id: str, violation_type: str) -> Optional[str]:
        """
        异步保存违规视频

        Args:
            door_id: 门编号
            violation_type: 违规类型
            
        Returns:
            预生成的文件名
        """
        frames = self.video_buffer.get_buffer_frames()
        return self.video_saver.save_violation_video_async(frames, door_id, violation_type, self.fps)

    def save_violation_with_timestamp(self, door_id: str, violation_type: str,
                                     target_timestamp: float, pre_seconds: float,
                                     post_seconds: float) -> Optional[str]:
        """
        根据时间戳保存违规视频（保存指定时间范围内的帧）

        Args:
            door_id: 门编号
            violation_type: 违规类型
            target_timestamp: 目标时间戳
            pre_seconds: 目标时间之前的秒数
            post_seconds: 目标时间之后的秒数

        Returns:
            保存的文件路径，失败返回None
        """
        frames = self.video_buffer.get_frames_around_timestamp(
            target_timestamp, pre_seconds, post_seconds
        )
        return self.video_saver.save_violation_video(frames, door_id, violation_type, self.fps)

    def save_violation_with_timestamp_async(self, door_id: str, violation_type: str,
                                           target_timestamp: float, pre_seconds: float,
                                           post_seconds: float) -> Optional[str]:
        """
        根据时间戳异步保存违规视频

        Args:
            door_id: 门编号
            violation_type: 违规类型
            target_timestamp: 目标时间戳
            pre_seconds: 目标时间之前的秒数
            post_seconds: 目标时间之后的秒数

        Returns:
            预生成的文件名
        """
        frames = self.video_buffer.get_frames_around_timestamp(
            target_timestamp, pre_seconds, post_seconds
        )
        return self.video_saver.save_violation_video_async(frames, door_id, violation_type, self.fps)

    def get_frames_around_timestamp(self, target_timestamp: float, pre_seconds: float,
                                     post_seconds: float) -> list:
        """
        从缓冲区获取指定时间范围内的帧

        Args:
            target_timestamp: 目标时间戳
            pre_seconds: 目标时间之前的秒数
            post_seconds: 目标时间之后的秒数

        Returns:
            帧列表，元素为 (frame, timestamp) 元组
        """
        return self.video_buffer.get_frames_around_timestamp(
            target_timestamp, pre_seconds, post_seconds
        )

    def get_buffer_status(self) -> dict:
        """
        获取缓冲区状态
        
        Returns:
            状态字典
        """
        frame_count, size_mb = self.video_buffer.get_buffer_size()
        return {
            'frame_count': frame_count,
            'size_mb': round(size_mb, 2),
            'max_frames': self.video_buffer.max_frames,
            'max_size_mb': self.video_buffer.max_buffer_size_mb
        }
