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
from core.violation_recording_manager import ViolationRecordingManager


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
        self.recording_manager: Optional[ViolationRecordingManager] = None  # 违规录制管理器
        
        # 运行状态
        self.is_running = False
        self.frame_count = 0
        
        # 性能日志开关
        self.enable_performance_logging = getattr(self.config, 'enable_performance_logging', False)

        # FPS统计 - 分别统计读取FPS和处理FPS
        self.read_fps_counter = 0
        self.read_fps_start_time = time.time()
        self.current_read_fps = 0.0

        self.process_fps_counter = 0
        self.process_fps_start_time = time.time()
        self.current_process_fps = 0.0
        
        # 性能统计
        self.perf_stats = {
            'frame_read': [],
            'yolo_detect': [],
            'tracking': [],
            'violation_check': [],
            'buffer_add': [],
            'annotate': [],
            'total': []
        }
        self.perf_log_interval = 30  # 每30帧输出一次性能汇总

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
            
            # 确定设备
            device = 'cpu' if getattr(self.config, 'force_cpu', False) else None
            imgsz = getattr(self.config, 'yolo_imgsz', 640)
            
            self.detector = YOLODetector(
                self.config.model_path,
                self.config.detection_confidence,
                device=device,
                imgsz=imgsz,
                enable_performance_logging=self.enable_performance_logging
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
            
            # 获取视频源帧率和类型
            self._video_fps = self.video_input.get_fps()
            self._video_source_type = self.config.video_source.type
            logger.info(f"视频源类型: {self._video_source_type}, 帧率: {self._video_fps}")

            # 5. 初始化缓冲管理器
            logger.info("初始化缓冲管理器...")
            # BufferManager使用的fps逻辑:
            # - 对于file: 如果detection_fps <= 0，使用视频源fps（保持同步）
            # - 对于camera: 如果detection_fps <= 0，使用默认30fps（全速）
            # - 如果detection_fps > 0，使用配置的fps
            if self.config.detection_fps <= 0:
                if self._video_source_type == 'file':
                    # 本地视频：使用视频源fps，与原视频同步
                    buffer_fps = self._video_fps
                else:
                    # 摄像头：使用默认30fps
                    buffer_fps = 30
            else:
                # 限速模式：使用配置的fps
                buffer_fps = self.config.detection_fps

            logger.info(f"缓冲区使用fps: {buffer_fps} (检测fps配置={self.config.detection_fps}, 视频源fps={self._video_fps}, 视频源类型={self._video_source_type})")
            self.buffer_manager = BufferManager(
                buffer_duration=self.config.buffer_duration,
                fps=buffer_fps,
                output_path=self.config.violation_video_path,
                video_codec=self.config.video_codec,
                video_quality=self.config.video_quality,
                max_buffer_size_mb=self.config.max_buffer_size_mb,
                enable_ai_analysis=getattr(self.config, 'enable_ai_analysis', True)
            )
            
            # 6. 初始化违规录制管理器
            logger.info("初始化违规录制管理器...")
            self.recording_manager = ViolationRecordingManager()
            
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
                # 读取视频帧（总是读取，保持与视频同步）
                ret, frame, timestamp = self.video_input.read()

                if not ret:
                    logger.warning("无法读取视频帧")
                    break

                # 更新读取FPS统计
                self.read_fps_counter += 1
                read_elapsed = time.time() - self.read_fps_start_time
                if read_elapsed >= 1.0:
                    self.current_read_fps = self.read_fps_counter / read_elapsed
                    self.read_fps_counter = 0
                    self.read_fps_start_time = time.time()

                # 帧率控制 - 检查是否应该处理这一帧
                if not self._should_process_frame():
                    # 跳过处理这一帧(仅当配置了具体的detection_fps时才会执行到这里)
                    continue

                # 处理帧
                self._process_frame(frame, timestamp)

                # 更新处理FPS统计
                self.process_fps_counter += 1
                process_elapsed = time.time() - self.process_fps_start_time
                if process_elapsed >= 1.0:
                    self.current_process_fps = self.process_fps_counter / process_elapsed
                    # 显示FPS信息
                    logger.info(f"读取FPS: {self.current_read_fps:.2f} | 处理FPS: {self.current_process_fps:.2f}")
                    self.process_fps_counter = 0
                    self.process_fps_start_time = time.time()

                # 记录处理时间用于下一次帧率控制
                self._last_frame_time = time.time()
        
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
        frame_start = time.time()
        
        # 添加帧到缓冲区
        buffer_start = time.time()
        self.buffer_manager.add_frame(frame, timestamp)
        buffer_time = time.time() - buffer_start
        
        # 获取检测区域
        detection_area = (
            self.config.detection_area.x1,
            self.config.detection_area.y1,
            self.config.detection_area.x2,
            self.config.detection_area.y2
        )
        
        # YOLO检测
        yolo_start = time.time()
        detections = self.detector.detect(frame, detection_area, timestamp)
        yolo_time = time.time() - yolo_start
        
        # 对象跟踪
        track_start = time.time()
        tracked_objects = self.tracker.update(detections, frame)
        track_time = time.time() - track_start

        # 违规检测
        violation_start = time.time()
        if len(self.config.doors) == 0:
            # 没有门配置: 使用全局检测模式(用于仅检测人或警示灯的场景)
            violations = self.violation_detector.detect_violations_global(
                detections=detections,
                detection_area=detection_area  # 传入检测区域用于警示灯检测
            )

            # 处理违规事件 - 使用录制管理器
            for violation in violations:
                logger.warning(f"[全局] 违规: {violation.violation_type}")
                self._handle_violation_with_manager(violation, timestamp)
        else:
            # 有门配置: 遍历每个门进行检测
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

                # 处理违规事件 - 使用录制管理器
                for violation in violations:
                    logger.warning(f"[门{door_id}] 违规: {violation.violation_type}")
                    self._handle_violation_with_manager(violation, timestamp)
        violation_time = time.time() - violation_start
        
        # 检查并完成已超时的录制任务
        completed_tasks = self.recording_manager.check_and_complete_tasks(timestamp)
        for task in completed_tasks:
            self._save_recording_task(task)

        self.frame_count += 1

        # 保存当前帧(带标注)用于视频流输出
        annotate_start = time.time()
        annotated_frame = self._annotate_frame(frame, detections, tracked_objects)
        annotate_time = time.time() - annotate_start
        
        with self._frame_lock:
            self._current_frame = annotated_frame
        
        total_time = time.time() - frame_start
        
        # 记录性能数据
        if self.enable_performance_logging:
            self.perf_stats['buffer_add'].append(buffer_time)
            self.perf_stats['yolo_detect'].append(yolo_time)
            self.perf_stats['tracking'].append(track_time)
            self.perf_stats['violation_check'].append(violation_time)
            self.perf_stats['annotate'].append(annotate_time)
            self.perf_stats['total'].append(total_time)
            
            # 每隔一定帧数输出性能汇总
            if self.frame_count % self.perf_log_interval == 0:
                self._log_performance_summary()

    def _log_performance_summary(self) -> None:
        """输出性能汇总日志"""
        def calc_stats(data):
            if not data:
                return 0, 0, 0
            return sum(data)/len(data)*1000, min(data)*1000, max(data)*1000
        
        yolo_avg, yolo_min, yolo_max = calc_stats(self.perf_stats['yolo_detect'])
        track_avg, track_min, track_max = calc_stats(self.perf_stats['tracking'])
        viol_avg, viol_min, viol_max = calc_stats(self.perf_stats['violation_check'])
        buf_avg, buf_min, buf_max = calc_stats(self.perf_stats['buffer_add'])
        ann_avg, ann_min, ann_max = calc_stats(self.perf_stats['annotate'])
        total_avg, total_min, total_max = calc_stats(self.perf_stats['total'])
        
        logger.info("="*60)
        logger.info(f"[PERF] 帧{self.frame_count} 性能汇总 (最近{len(self.perf_stats['total'])}帧):")
        logger.info(f"  YOLO检测:  平均={yolo_avg:.1f}ms, 最小={yolo_min:.1f}ms, 最大={yolo_max:.1f}ms")
        logger.info(f"  对象跟踪:  平均={track_avg:.1f}ms, 最小={track_min:.1f}ms, 最大={track_max:.1f}ms")
        logger.info(f"  违规检测:  平均={viol_avg:.1f}ms, 最小={viol_min:.1f}ms, 最大={viol_max:.1f}ms")
        logger.info(f"  缓冲添加:  平均={buf_avg:.1f}ms, 最小={buf_min:.1f}ms, 最大={buf_max:.1f}ms")
        logger.info(f"  帧标注:    平均={ann_avg:.1f}ms, 最小={ann_min:.1f}ms, 最大={ann_max:.1f}ms")
        logger.info(f"  帧总计:    平均={total_avg:.1f}ms, 最小={total_min:.1f}ms, 最大={total_max:.1f}ms")
        logger.info(f"  理论FPS:   {1000/total_avg:.1f}fps" if total_avg > 0 else "  理论FPS:   N/A")
        logger.info("="*60)
        
        # 清空统计数据
        for key in self.perf_stats:
            self.perf_stats[key] = []

    def _save_violation_video(self, violation) -> None:
        """
        异步保存违规视频（不阻塞主监控循环）

        Args:
            violation: 违规事件对象
        """
        door_id = violation.door_id if hasattr(violation, 'door_id') else "global"
        filename = None

        # 根据违规类型和事件时间戳选择保存方式（全部使用异步方法）
        if violation.event_timestamp is not None:
            # 使用时间戳异步保存
            if violation.violation_type == 'multi_person':
                # 多人通行违规: 保存上一次门开启前3秒 + 后3秒 (共6秒)
                filename = self.buffer_manager.save_violation_with_timestamp_async(
                    door_id=door_id,
                    violation_type=violation.violation_type,
                    target_timestamp=violation.event_timestamp,
                    pre_seconds=3.0,
                    post_seconds=3.0
                )
            elif violation.violation_type == 'warning_light':
                # 警示灯违规: 保存亮前2秒 + 亮后2秒 (共4秒)
                filename = self.buffer_manager.save_violation_with_timestamp_async(
                    door_id=door_id,
                    violation_type=violation.violation_type,
                    target_timestamp=violation.event_timestamp,
                    pre_seconds=2.0,
                    post_seconds=2.0
                )
            elif violation.violation_type == 'squat':
                # 违规动作违规: 保存检测到动作前2秒 + 后2秒 (共4秒)
                filename = self.buffer_manager.save_violation_with_timestamp_async(
                    door_id=door_id,
                    violation_type=violation.violation_type,
                    target_timestamp=violation.event_timestamp,
                    pre_seconds=2.0,
                    post_seconds=2.0
                )
            elif violation.violation_type == 'person_in_area':
                # 识别区域有人违规: 保存检测到人前2秒 + 后2秒 (共4秒)
                filename = self.buffer_manager.save_violation_with_timestamp_async(
                    door_id=door_id,
                    violation_type=violation.violation_type,
                    target_timestamp=violation.event_timestamp,
                    pre_seconds=2.0,
                    post_seconds=2.0
                )
            else:
                # 其他违规类型: 使用默认的缓冲区保存方式
                filename = self.buffer_manager.save_violation_async(door_id, violation.violation_type)
        else:
            # 没有时间戳: 使用默认的缓冲区保存方式
            filename = self.buffer_manager.save_violation_async(door_id, violation.violation_type)

        # 设置视频文件名到违规记录
        if filename:
            violation.video_path = filename
            logger.info(f"违规视频保存任务已提交: {filename}")
        else:
            logger.warning(f"违规视频保存失败: {violation.violation_type}")
    
    def _handle_violation_with_manager(self, violation, current_timestamp: float) -> None:
        """
        使用录制管理器处理违规事件
        
        实现合并逻辑：
        - 如果当前有活跃任务且时间窗口未关闭，则延长任务
        - 否则创建新任务
        
        Args:
            violation: 违规事件对象
            current_timestamp: 当前帧时间戳
        """
        door_id = violation.door_id if hasattr(violation, 'door_id') else "global"
        event_timestamp = violation.event_timestamp if violation.event_timestamp else current_timestamp
        
        # 通知录制管理器有新的违规
        completed_task = self.recording_manager.on_violation_detected(
            door_id=door_id,
            violation_type=violation.violation_type,
            event_timestamp=event_timestamp,
            current_timestamp=current_timestamp
        )
        
        # 如果有已完成的任务需要保存
        if completed_task:
            self._save_recording_task(completed_task)
    
    def _save_recording_task(self, task) -> None:
        """
        异步保存录制任务的视频（不阻塞主监控循环）
        
        Args:
            task: 录制任务对象
        """
        start_time, end_time = task.get_time_range()
        primary_type = task.get_primary_violation_type()
        
        logger.info(f"保存录制任务 {task.task_id}: 门{task.door_id}, "
                   f"类型={primary_type}, 时间范围=[{start_time:.2f}, {end_time:.2f}], "
                   f"违规次数={task.violation_count}")
        
        # 计算时间范围的中心点作为目标时间戳
        target_timestamp = (start_time + end_time) / 2
        pre_seconds = target_timestamp - start_time
        post_seconds = end_time - target_timestamp
        
        # 使用缓冲管理器异步保存视频（避免阻塞主循环）
        filename = self.buffer_manager.save_violation_with_timestamp_async(
            door_id=task.door_id,
            violation_type=primary_type,
            target_timestamp=target_timestamp,
            pre_seconds=pre_seconds,
            post_seconds=post_seconds
        )
        
        if filename:
            logger.info(f"合并违规视频保存任务已提交: {filename} (包含{task.violation_count}次违规)")
            
            # 更新违规历史记录中的视频路径
            if self.violation_detector and self.violation_detector.violation_history:
                for v in reversed(self.violation_detector.violation_history):
                    if (v.door_id == task.door_id and 
                        v.violation_type in task.violation_types and
                        v.video_path is None):
                        v.video_path = filename
                        break
        else:
            logger.warning(f"合并违规视频保存失败")
    
    def _should_process_frame(self) -> bool:
        """
        判断是否应该处理当前帧 - 帧率控制逻辑

        对于camera (实时监控):
        - detection_fps <= 0: 全速运行，处理所有帧
        - detection_fps > 0: 按配置的目标帧率处理帧

        对于file (本地视频):
        - detection_fps <= 0: FileSource已经按原始FPS控制读取速度,处理所有读取的帧
        - detection_fps > 0: 按配置的目标帧率处理帧(跳过部分帧)

        Returns:
            是否应该处理这一帧
        """
        # 对于本地视频且detection_fps <= 0,FileSource已经控制了读取速度
        # 直接处理所有读取的帧,不再跳过
        if self._video_source_type == 'file' and self.config.detection_fps <= 0:
            return True

        # 确定目标fps
        target_fps = self.config.detection_fps

        # 如果配置为全速，直接处理所有帧
        if target_fps <= 0:
            return True  # 全速运行，不限制

        current_time = time.time()
        elapsed = current_time - self._last_frame_time

        # 计算需要的帧间隔时间
        target_frame_time = 1.0 / target_fps

        # 如果距离上次处理时间不足间隔，跳过这一帧
        if elapsed < target_frame_time:
            return False

        return True
    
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
        status = {
            'is_running': self.is_running,
            'frame_count': self.frame_count,
            'read_fps': round(self.current_read_fps, 2),
            'process_fps': round(self.current_process_fps, 2),
            'buffer_status': self.buffer_manager.get_buffer_status() if self.buffer_manager else {},
            'violation_count': len(self.violation_detector.violation_history) if self.violation_detector else 0
        }
        
        # 添加录制管理器状态
        if self.recording_manager:
            status['recording_status'] = self.recording_manager.get_status()
        
        return status
    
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
        
        # 绘制检测到的对象（人物、违规动作等）
        for det in detections:
            if hasattr(det, 'bbox'):
                x1, y1, x2, y2 = map(int, det.bbox)
                class_name = det.class_name if hasattr(det, 'class_name') else 'unknown'
                confidence = det.confidence if hasattr(det, 'confidence') else 0.0
                
                # 根据类别设置不同的颜色和标签
                if class_name == 'person':
                    color = (0, 165, 255)  # 橙色
                    label = f"Person {confidence:.2f}"
                elif class_name == 'squat':
                    color = (0, 0, 255)  # 红色 - 违规动作
                    label = f"Squat {confidence:.2f}"
                elif class_name == 'door_open':
                    color = (0, 255, 0)  # 绿色
                    label = f"Door {confidence:.2f}"
                elif class_name == 'warning_light':
                    color = (255, 0, 0)  # 蓝色
                    label = f"Light {confidence:.2f}"
                else:
                    color = (128, 128, 128)  # 灰色
                    label = f"{class_name} {confidence:.2f}"
                
                cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
                cv2.putText(
                    annotated, label,
                    (x1, y1 - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2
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
        fps_text = f"Read: {self.current_read_fps:.1f}fps | Process: {self.current_process_fps:.1f}fps | Frame: {self.frame_count}"
        cv2.putText(
            annotated, fps_text,
            (10, 30),
            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2
        )
        
        return annotated
