"""
监控引擎
整合所有模块的主流程控制
"""

import logging
import time
import threading
from typing import Optional
import cv2
import numpy as np

from config.config_manager import ConfigManager, SystemConfig
from core.video_input import VideoInput
from core.detector import YOLODetector
from core.tracker import ObjectTracker
from core.violation_detector import ViolationDetector
from core.video_buffer import BufferManager


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class MonitorEngine:
    """监控引擎"""
    
    def __init__(self, config_manager: ConfigManager):
        """
        初始化监控引擎
        
        Args:
            config_manager: 配置管理器
        """
        self.config_manager = config_manager
        self.config: SystemConfig = config_manager.get_config()
        
        # 初始化各个模块
        self.video_input: Optional[VideoInput] = None
        self.detector: Optional[YOLODetector] = None
        self.tracker: Optional[ObjectTracker] = None
        self.violation_detector: Optional[ViolationDetector] = None
        self.buffer_manager: Optional[BufferManager] = None
        
        # 运行状态
        self.is_running = False
        self.frame_count = 0
        self.fps_counter = 0
        self.fps_start_time = time.time()
        self.current_fps = 0.0
        
        # 帧率控制
        self._last_frame_time = 0.0
        self._video_fps = 0.0  # 视频源原始帧率
        
        # 当前帧存储(用于视频流输出)
        self._current_frame: Optional[np.ndarray] = None
        self._frame_lock = threading.Lock()
        
        logger.info("监控引擎初始化完成")
    
    def initialize(self) -> bool:
        """
        初始化所有模块
        
        Returns:
            是否成功初始化
        """
        try:
            logger.info("开始初始化监控系统...")
            
            # 1. 初始化视频输入
            logger.info("初始化视频输入...")
            self.video_input = VideoInput(
                self.config.video_source.type,
                self.config.video_source.path
            )
            
            if not self.video_input.start():
                logger.error("视频输入初始化失败")
                return False
            
            # 2. 初始化YOLO检测器
            logger.info("初始化YOLO检测器...")
            self.detector = YOLODetector(
                self.config.model_path,
                self.config.detection_confidence
            )
            
            if not self.detector.load_model():
                logger.error("YOLO模型加载失败")
                return False
            
            # 3. 初始化对象跟踪器
            logger.info("初始化对象跟踪器...")
            self.tracker = ObjectTracker(
                max_age=self.config.tracking_max_age,
                min_hits=self.config.tracking_min_hits
            )
            
            # 添加门跟踪器
            for door in self.config.doors:
                door_area = (
                    door.door_area.x1,
                    door.door_area.y1,
                    door.door_area.x2,
                    door.door_area.y2
                )
                self.tracker.add_door_tracker(door.door_id, door_area)
            
            # 4. 初始化违规检测器
            logger.info("初始化违规检测器...")
            self.violation_detector = ViolationDetector(self.config.model_dump())
            
            # 获取视频源帧率
            self._video_fps = self.video_input.get_fps()
            logger.info(f"视频源帧率: {self._video_fps}")
            
            # 5. 初始化缓冲管理器
            logger.info("初始化缓冲管理器...")
            video_fps = self.video_input.get_fps()
            self.buffer_manager = BufferManager(
                buffer_duration=self.config.buffer_duration,
                fps=video_fps,
                output_path=self.config.violation_video_path,
                video_codec=self.config.video_codec,
                video_quality=self.config.video_quality,
                max_buffer_size_mb=self.config.max_buffer_size_mb
            )
            
            logger.info("监控系统初始化成功")
            return True
        
        except Exception as e:
            logger.error(f"监控系统初始化失败: {e}")
            return False
    
    def run(self) -> None:
        """运行监控系统"""
        if not self.initialize():
            logger.error("初始化失败，无法启动监控")
            return
        
        logger.info("监控系统开始运行...")
        self.is_running = True
        
        try:
            while self.is_running:
                # 读取视频帧
                ret, frame, timestamp = self.video_input.read()
                
                if not ret:
                    logger.warning("无法读取视频帧")
                    break
                
                # 处理帧
                self._process_frame(frame, timestamp)
                
                # 更新FPS统计
                self._update_fps()
                
                # 帧率控制
                self._frame_rate_control()
        
        except KeyboardInterrupt:
            logger.info("接收到中断信号，停止监控...")
        except Exception as e:
            logger.error(f"监控运行异常: {e}")
        finally:
            self.stop()
    
    def _process_frame(self, frame: np.ndarray, timestamp: float) -> None:
        """
        处理单帧
        
        Args:
            frame: 视频帧
            timestamp: 时间戳
        """
        # 添加帧到缓冲区
        self.buffer_manager.add_frame(frame, timestamp)
        
        # 获取检测区域
        detection_area = (
            self.config.detection_area.x1,
            self.config.detection_area.y1,
            self.config.detection_area.x2,
            self.config.detection_area.y2
        )
        
        # YOLO检测
        detections = self.detector.detect(frame, detection_area, timestamp)
        
        # 对象跟踪
        tracked_objects = self.tracker.update(detections, frame)
        
        # 违规检测（遍历每个门）
        for door_config in self.config.doors:
            door_id = door_config.door_id
            door_area = (
                door_config.door_area.x1,
                door_config.door_area.y1,
                door_config.door_area.x2,
                door_config.door_area.y2
            )
            warning_light_area = (
                door_config.warning_light_area.x1,
                door_config.warning_light_area.y1,
                door_config.warning_light_area.x2,
                door_config.warning_light_area.y2
            )
            
            # 获取门跟踪器
            door_tracker = self.tracker.get_door_tracker(door_id)
            
            # 检测违规
            violations = self.violation_detector.detect_violations(
                door_id=door_id,
                detections=detections,
                door_tracker=door_tracker,
                door_area=door_area,
                warning_light_area=warning_light_area
            )
            
            # 处理违规事件
            for violation in violations:
                logger.warning(f"[门{door_id}] 违规: {violation.violation_type}")
                # 同步保存违规视频并获取路径
                video_path = self.buffer_manager.save_violation(door_id, violation.violation_type)
                if video_path:
                    # 只保存文件名，不保存完整路径
                    import os
                    violation.video_path = os.path.basename(video_path)
                    logger.info(f"违规视频已保存: {violation.video_path}")
        
        self.frame_count += 1
        
        # 保存当前帧(带标注)用于视频流输出
        annotated_frame = self._annotate_frame(frame, detections, tracked_objects)
        with self._frame_lock:
            self._current_frame = annotated_frame
    
    def _update_fps(self) -> None:
        """更新FPS统计"""
        self.fps_counter += 1
        elapsed = time.time() - self.fps_start_time
        
        if elapsed >= 1.0:
            self.current_fps = self.fps_counter / elapsed
            logger.info(f"当前FPS: {self.current_fps:.2f}")
            self.fps_counter = 0
            self.fps_start_time = time.time()
    
    def _frame_rate_control(self) -> None:
        """
        帧率控制 - 智能限制帧率
        - detection_fps > 0: 使用配置的目标帧率
        - detection_fps <= 0: 使用视频源的原始帧率（全速但不超过视频帧率）
        """
        target_fps = self.config.detection_fps
        
        # 如果未配置或配置为0，使用视频源帧率
        if target_fps <= 0:
            target_fps = self._video_fps
        
        # 如果仍然无效，不限制
        if target_fps <= 0:
            return
        
        target_frame_time = 1.0 / target_fps
        current_time = time.time()
        elapsed = current_time - self._last_frame_time
        
        # 只有当处理速度快于目标帧率时才等待
        if elapsed < target_frame_time:
            time.sleep(target_frame_time - elapsed)
        
        self._last_frame_time = time.time()
    
    def stop(self) -> None:
        """停止监控系统"""
        logger.info("停止监控系统...")
        self.is_running = False
        
        if self.video_input:
            self.video_input.stop()
        
        logger.info(f"共处理{self.frame_count}帧")
        logger.info("监控系统已停止")
    
    def get_status(self) -> dict:
        """
        获取系统状态
        
        Returns:
            状态字典
        """
        return {
            'is_running': self.is_running,
            'frame_count': self.frame_count,
            'current_fps': round(self.current_fps, 2),
            'buffer_status': self.buffer_manager.get_buffer_status() if self.buffer_manager else {},
            'violation_count': len(self.violation_detector.violation_history) if self.violation_detector else 0
        }
    
    def get_current_frame(self) -> Optional[np.ndarray]:
        """
        获取当前处理帧(带标注)
        
        Returns:
            当前帧图像，如果没有则返回None
        """
        with self._frame_lock:
            if self._current_frame is not None:
                return self._current_frame.copy()
            return None
    
    def _annotate_frame(self, frame: np.ndarray, detections: list, tracked_objects: list) -> np.ndarray:
        """
        在帧上绘制标注信息
        
        Args:
            frame: 原始视频帧
            detections: 检测结果列表 (List[DetectionResult])
            tracked_objects: 跟踪对象列表 (List[TrackedObject])
            
        Returns:
            带标注的帧
        """
        annotated = frame.copy()
        
        # 绘制检测区域
        detection_area = self.config.detection_area
        cv2.rectangle(
            annotated,
            (detection_area.x1, detection_area.y1),
            (detection_area.x2, detection_area.y2),
            (255, 255, 0), 2
        )
        cv2.putText(
            annotated, "Detection Area",
            (detection_area.x1, detection_area.y1 - 10),
            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 0), 2
        )
        
        # 绘制每个门的区域和警示灯区域
        for door_config in self.config.doors:
            door_area = door_config.door_area
            warning_area = door_config.warning_light_area
            
            # 门区域 - 绿色
            cv2.rectangle(
                annotated,
                (door_area.x1, door_area.y1),
                (door_area.x2, door_area.y2),
                (0, 255, 0), 2
            )
            cv2.putText(
                annotated, f"Door {door_config.door_id}",
                (door_area.x1, door_area.y1 - 10),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2
            )
            
            # 警示灯区域 - 红色
            cv2.rectangle(
                annotated,
                (warning_area.x1, warning_area.y1),
                (warning_area.x2, warning_area.y2),
                (0, 0, 255), 2
            )
            cv2.putText(
                annotated, "Warning Light",
                (warning_area.x1, warning_area.y1 - 10),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 2
            )
        
        # 绘制检测到的人物
        for det in detections:
            if hasattr(det, 'bbox'):
                x1, y1, x2, y2 = map(int, det.bbox)
                cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 165, 255), 2)
                label = f"Person {det.confidence:.2f}" if hasattr(det, 'confidence') else "Person"
                cv2.putText(
                    annotated, label,
                    (x1, y1 - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 165, 255), 2
                )
        
        # 绘制跟踪ID (tracked_objects 是 List[TrackedObject])
        for tracked_obj in tracked_objects:
            if hasattr(tracked_obj, 'bbox') and hasattr(tracked_obj, 'track_id'):
                x1, y1, x2, y2 = map(int, tracked_obj.bbox)
                cv2.putText(
                    annotated, f"ID:{tracked_obj.track_id}",
                    (x1, y2 + 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 0, 255), 2
                )
        
        # 绘制FPS和帧计数
        cv2.putText(
            annotated, f"FPS: {self.current_fps:.1f} | Frame: {self.frame_count}",
            (10, 30),
            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2
        )
        
        return annotated
