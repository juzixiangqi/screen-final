"""
Web界面初始化处理器
提供灵活的区域标注功能
"""

import logging
import base64
import cv2
import numpy as np
from typing import Dict, Any, List, Optional


logger = logging.getLogger(__name__)


class InitHandler:
    """初始化处理器（仅用于获取视频首帧，配置保存由MultiChannelConfigManager处理）"""

    def __init__(self):
        """初始化处理器"""
        self.first_frame: Optional[np.ndarray] = None
        self.temp_config: Dict[str, Any] = {}
        
    def get_first_frame_from_source(self, video_source_type: str,
                                     video_source_path: str) -> Optional[str]:
        """
        从视频源获取第一帧

        Args:
            video_source_type: 视频源类型（camera或file）
            video_source_path: 视频源路径或URL

        Returns:
            Base64编码的图像字符串，失败返回None
        """
        try:
            # 根据视频源类型处理路径
            if video_source_type == 'camera':
                # 摄像头类型：可能是数字索引或RTSP URL
                # 尝试判断是数字索引还是URL
                if video_source_path.isdigit():
                    # USB摄像头，转换为整数
                    cap = cv2.VideoCapture(int(video_source_path))
                    logger.info(f"打开USB摄像头索引: {video_source_path}")
                else:
                    # RTSP/HTTP URL
                    cap = cv2.VideoCapture(video_source_path)
                    logger.info(f"打开网络摄像头URL: {video_source_path}")
            else:
                # 本地视频文件
                cap = cv2.VideoCapture(video_source_path)
                logger.info(f"打开视频文件: {video_source_path}")

            if not cap.isOpened():
                logger.error(f"无法打开视频源: {video_source_path} (type: {video_source_type})")
                return None

            # 读取第一帧
            ret, frame = cap.read()
            cap.release()

            if not ret or frame is None:
                logger.error("无法读取第一帧或帧为空")
                return None

            # 保存第一帧用于后续处理
            self.first_frame = frame

            # 转换为JPEG格式
            _, buffer = cv2.imencode('.jpg', frame)

            # Base64编码
            frame_base64 = base64.b64encode(buffer).decode('utf-8')

            logger.info(f"成功获取视频帧，尺寸: {frame.shape}")
            return frame_base64

        except Exception as e:
            logger.error(f"获取第一帧失败: {e}", exc_info=True)
            return None

    def validate_area(self, area: Dict[str, int], frame_size: tuple) -> bool:
        """
        验证区域坐标的有效性
        
        Args:
            area: 区域坐标 {x1, y1, x2, y2}
            frame_size: 帧尺寸 (width, height)
            
        Returns:
            是否有效
        """
        width, height = frame_size
        
        x1 = area.get('x1', 0)
        y1 = area.get('y1', 0)
        x2 = area.get('x2', 0)
        y2 = area.get('y2', 0)
        
        # 检查坐标范围
        if x1 < 0 or y1 < 0 or x2 > width or y2 > height:
            return False
        
        # 检查区域大小
        if x2 <= x1 or y2 <= y1:
            return False
        
        return True
