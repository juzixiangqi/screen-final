"""
Web界面初始化处理器
提供灵活的区域标注功能
"""

import logging
import base64
import cv2
import numpy as np
from typing import Dict, Any, List, Optional
from config.config_manager import (
    ConfigManager, SystemConfig, DetectionArea,
    DoorConfig, VideoSourceConfig, ViolationRuleConfig
)


logger = logging.getLogger(__name__)


class InitHandler:
    """初始化处理器"""
    
    def __init__(self):
        """初始化处理器"""
        self.config_manager = ConfigManager()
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
            # 打开视频源
            cap = cv2.VideoCapture(video_source_path)
            
            if not cap.isOpened():
                logger.error(f"无法打开视频源: {video_source_path}")
                return None
            
            # 读取第一帧
            ret, frame = cap.read()
            cap.release()
            
            if not ret:
                logger.error("无法读取第一帧")
                return None
            
            # 保存第一帧用于后续处理
            self.first_frame = frame
            
            # 转换为JPEG格式
            _, buffer = cv2.imencode('.jpg', frame)
            
            # Base64编码
            frame_base64 = base64.b64encode(buffer).decode('utf-8')
            
            return frame_base64
        
        except Exception as e:
            logger.error(f"获取第一帧失败: {e}")
            return None
    
    def save_initialization_config(self, config_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        保存初始化配置
        
        Args:
            config_data: 配置数据，包含：
                - video_source: {type, path}
                - detection_area: {x1, y1, x2, y2}
                - doors: [{door_id, door_name, door_area, warning_light_area}, ...]
                - violation_video_path: 存储路径
                - model_path: 模型路径
                
        Returns:
            结果字典
        """
        try:
            # 构建配置对象
            video_source = VideoSourceConfig(
                type=config_data['video_source']['type'],
                path=config_data['video_source']['path']
            )
            
            detection_area = DetectionArea(
                x1=config_data['detection_area']['x1'],
                y1=config_data['detection_area']['y1'],
                x2=config_data['detection_area']['x2'],
                y2=config_data['detection_area']['y2']
            )
            
            doors = []
            for door_data in config_data['doors']:
                door_config = DoorConfig(
                    door_id=door_data['door_id'],
                    door_name=door_data.get('door_name', ''),
                    door_area=DetectionArea(
                        x1=door_data['door_area']['x1'],
                        y1=door_data['door_area']['y1'],
                        x2=door_data['door_area']['x2'],
                        y2=door_data['door_area']['y2']
                    ),
                    warning_light_area=DetectionArea(
                        x1=door_data['warning_light_area']['x1'],
                        y1=door_data['warning_light_area']['y1'],
                        x2=door_data['warning_light_area']['x2'],
                        y2=door_data['warning_light_area']['y2']
                    )
                )
                doors.append(door_config)

            # 处理违规规则配置
            violation_rules = []
            if 'violation_rules' in config_data and config_data['violation_rules']:
                for rule_data in config_data['violation_rules']:
                    rule_config = ViolationRuleConfig(
                        rule_name=rule_data['rule_name'],
                        enabled=rule_data.get('enabled', True),
                        parameters=rule_data.get('parameters', {})
                    )
                    violation_rules.append(rule_config)

            # 创建系统配置
            system_config = SystemConfig(
                detection_area=detection_area,
                doors=doors,
                video_source=video_source,
                violation_video_path=config_data.get('violation_video_path', 'data/violations'),
                model_path=config_data.get('model_path', 'models/yolo_model.pt'),
                violation_rules=violation_rules if violation_rules else SystemConfig.model_fields['violation_rules'].default,
                # AI分析设置
                enable_ai_analysis=config_data.get('enable_ai_analysis', True),
                ai_analysis_frames=config_data.get('ai_analysis_frames', 5),
                # 高级配置
                detection_confidence=config_data.get('detection_confidence', 0.5),
                yolo_imgsz=config_data.get('yolo_imgsz', 640),
                force_cpu=config_data.get('force_cpu', False),
                buffer_duration=config_data.get('buffer_duration', 10),
                max_buffer_size_mb=config_data.get('max_buffer_size_mb', 500),
                video_quality=config_data.get('video_quality', 23),
                tracking_max_age=config_data.get('tracking_max_age', 30),
                tracking_min_hits=config_data.get('tracking_min_hits', 3)
            )
            
            # 保存配置
            self.config_manager.save_config(system_config)
            
            logger.info("初始化配置保存成功")
            return {'success': True, 'message': '配置保存成功'}
        
        except Exception as e:
            logger.error(f"保存配置失败: {e}")
            return {'success': False, 'message': str(e)}
    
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
