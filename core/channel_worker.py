"""
通道Worker进程
每个通道运行在独立的Python进程中,拥有独立的GIL和YOLO推理实例
"""

import multiprocessing
import logging
import time
import traceback
import asyncio
from typing import Optional
import numpy as np
import cv2

from config.multi_channel_config import ChannelConfig, MultiChannelSystemConfig
from core.video_input import VideoInput
from core.detector import YOLODetector
from core.tracker import ObjectTracker
from core.violation_detector import ViolationDetector
from core.video_buffer import BufferManager
from core.violation_recording_manager import ViolationRecordingManager
from core.frame_rate_controller import FrameRateControllerFactory
from core.webrtc_video_track import AsyncFrameSource, YOLOVideoStreamTrack
from core.ipc_handler import IPCHandler, IPCStatus


logger = logging.getLogger(__name__)


class ChannelWorker(multiprocessing.Process):
    """
    通道Worker进程

    职责:
    - 独立运行一路视频流的完整处理流程
    - 视频采集 → YOLO推理 → 绘制检测框 → WebRTC推流
    - 通过IPC报告状态到主进程
    - 响应主进程的控制命令

    架构:
    - 每个Worker运行在独立的Python进程中
    - 拥有独立的GIL,不与其他Worker竞争
    - 独立的YOLO模型实例
    - 独立的VideoStreamTrack用于WebRTC推流
    """

    def __init__(
        self,
        channel_config: ChannelConfig,
        common_config: MultiChannelSystemConfig,
        worker_id: int = 0,
        ipc: Optional[IPCHandler] = None,
    ):
        """
        初始化Worker进程

        Args:
            channel_config: 通道配置
            common_config: 公共配置
            worker_id: Worker ID(用于重启计数)
            ipc: IPC处理器(必须由主进程创建并传递)
        """
        super().__init__()
        self.channel_config = channel_config
        self.common_config = common_config
        self.worker_id = worker_id

        self.channel_id = channel_config.channel_id
        self.daemon = True  # 设置为守护进程,主进程退出时自动结束

        # 进程控制
        self.is_running = multiprocessing.Event()
        self.should_stop = multiprocessing.Event()

        # IPC(由主进程创建并传递,确保进程间共享)
        self.ipc = ipc

        # 组件(在run()中初始化)
        self.video_input: Optional[VideoInput] = None
        self.detector: Optional[YOLODetector] = None
        self.tracker: Optional[ObjectTracker] = None
        self.violation_detector: Optional[ViolationDetector] = None
        self.buffer_manager: Optional[BufferManager] = None
        self.recording_manager: Optional[ViolationRecordingManager] = None
        self.frame_controller = None  # 帧率控制器
        self.frame_source: Optional[AsyncFrameSource] = None  # WebRTC帧源
        self.webrtc_track: Optional[YOLOVideoStreamTrack] = None  # WebRTC Track

        # 统计信息
        self.frame_count = 0
        self.violation_count = 0
        self.start_time = 0
        self.last_fps_update = 0

    def run(self):
        """
        Worker进程主循环

        流程:
        1. 初始化所有组件
        2. 启动帧率控制器
        3. 主循环: 读取帧 → 检测 → 标注 → 推流 → 帧率控制
        4. 异常处理和资源清理
        """
        process_name = f"Worker-{self.channel_id}"
        multiprocessing.current_process().name = process_name

        # 配置进程日志
        self._setup_logging()

        logger.info(f"{'=' * 60}")
        logger.info(f"Worker进程启动: {self.channel_id} (Worker ID: {self.worker_id})")
        logger.info(f"通道名称: {self.channel_config.channel_name}")
        logger.info(f"视频源: {self.channel_config.video_source.path}")
        logger.info(f"{'=' * 60}")

        try:
            # 检查IPC是否已初始化
            if self.ipc is None:
                logger.error(f"IPC处理器未传递,无法继续")
                return

            logger.info(f"IPC已就绪: {self.channel_id}")

            # 1. 初始化所有组件
            if not self._initialize_components():
                logger.error(f"组件初始化失败: {self.channel_id}")
                self.ipc.report_error("组件初始化失败", traceback.format_exc())
                return

            # 2. 启动主循环
            self.is_running.set()
            self.start_time = time.time()
            self.last_fps_update = self.start_time

            logger.info(f"Worker主循环开始: {self.channel_id}")
            self._main_loop()

        except KeyboardInterrupt:
            logger.info(f"收到键盘中断: {self.channel_id}")
        except Exception as e:
            logger.error(f"Worker异常: {self.channel_id}, 错误: {e}", exc_info=True)
            if self.ipc:
                self.ipc.report_error(str(e), traceback.format_exc())
        finally:
            # 4. 清理资源
            self._cleanup()
            logger.info(f"Worker进程已退出: {self.channel_id}")

    def _setup_logging(self):
        """配置进程日志"""
        # 使用统一的日志配置
        from utils.logging_config import setup_worker_logging

        setup_worker_logging(self.channel_id)

    def _initialize_components(self) -> bool:
        """初始化所有组件"""
        try:
            # 1. 初始化视频输入
            logger.info(f"[1/7] 初始化视频输入...")
            self.video_input = VideoInput(
                source_type=self.channel_config.video_source.type,
                source_path=self.channel_config.video_source.path,
            )

            if not self.video_input.start():
                logger.error(f"视频源打开失败: {self.channel_config.video_source.path}")
                return False

            fps = self.video_input.get_fps()
            logger.info(f"✅ 视频输入已初始化, fps={fps}")

            # 2. 初始化YOLO检测器
            logger.info(f"[2/7] 初始化YOLO检测器...")
            self.detector = YOLODetector(
                model_path=self.common_config.model_path,
                confidence_threshold=self.common_config.detection_confidence,
                imgsz=self.common_config.yolo_imgsz,
            )
            self.detector.load_model()
            logger.info(f"✅ YOLO检测器已初始化")

            # 3. 初始化跟踪器
            logger.info(f"[3/7] 初始化跟踪器...")
            self.tracker = ObjectTracker(
                max_age=self.common_config.tracking_max_age,
                min_hits=self.common_config.tracking_min_hits,
            )
            logger.info(f"✅ 跟踪器已初始化")

            # 4. 初始化违规检测器
            logger.info(f"[4/7] 初始化违规检测器...")
            # 使用通道的违规规则,如果为空则使用common的规则
            rules = self.channel_config.violation_rules
            if not rules:
                rules = self.common_config.violation_rules

            # 修复: 构建正确的config字典格式
            # ViolationDetector期望 config={'violation_rules': [...]} 格式
            violation_config = {
                "violation_rules": [rule.model_dump() for rule in rules]
            }
            self.violation_detector = ViolationDetector(config=violation_config)
            logger.info(f"✅ 违规检测器已初始化")

            # 5. 初始化缓冲区管理器
            logger.info(f"[5/7] 初始化缓冲区管理器...")
            self.buffer_manager = BufferManager(
                buffer_duration=self.common_config.buffer_duration,
                fps=fps if fps and fps > 0 else 30.0,
                output_path=self.common_config.violation_video_path,
                video_codec=self.common_config.video_codec,
                video_quality=self.common_config.video_quality,
                max_buffer_size_mb=self.common_config.max_buffer_size_mb,
                enable_ai_analysis=self.common_config.enable_ai_analysis,
            )
            logger.info(f"✅ 缓冲区管理器已初始化")

            # 6. 初始化录制管理器
            logger.info(f"[6/7] 初始化录制管理器...")
            self.recording_manager = ViolationRecordingManager(
                buffer_manager=self.buffer_manager
            )
            logger.info(f"✅ 录制管理器已初始化")

            # 7. 初始化帧率控制器和WebRTC组件
            logger.info(f"[7/7] 初始化帧率控制器和WebRTC...")

            # 根据视频源类型创建合适的帧率控制器
            if self.channel_config.video_source.type == "file":
                # 本地视频: 使用高精度帧率控制
                source_fps = fps if fps and fps > 0 else 30.0
                self.frame_controller = FrameRateControllerFactory.create(
                    source_type="file", source_fps=source_fps
                )
                self.frame_controller.start()
                logger.info(f"✅ 高精度帧率控制器已启动, 目标fps={source_fps}")

            elif self.channel_config.video_source.type == "camera":
                # 摄像头: 使用实时处理器
                self.frame_controller = FrameRateControllerFactory.create(
                    source_type="camera"
                )
                logger.info(f"✅ 实时帧处理器已启动")

            else:
                logger.error(
                    f"不支持的视频源类型: {self.channel_config.video_source.type}"
                )
                return False

            # 创建WebRTC帧源和Track(在独立线程中运行)
            # 注意: 这里需要asyncio事件循环,后续集成WebRTC时启用
            # self.frame_source = AsyncFrameSource()
            # self.webrtc_track = YOLOVideoStreamTrack(
            #     channel_id=self.channel_id,
            #     frame_source=self.frame_source,
            #     fps=fps if fps and fps > 0 else 30.0
            # )
            logger.info(f"✅ 帧率控制器已初始化")

            # 8. 读取初始帧验证
            logger.info(f"[8/7] 读取初始帧验证...")
            ret, first_frame, _ = self.video_input.read()
            if ret and first_frame is not None:
                logger.info(f"📹 初始帧形状: {first_frame.shape}")

                # 验证共享内存大小是否匹配
                if self.ipc and self.channel_config.stream_active:
                    frame_buffer = self.ipc.get_frame_buffer()
                    if first_frame.shape != frame_buffer.shape:
                        logger.error(
                            f"❌ 帧形状不匹配! frame={first_frame.shape}, buffer={frame_buffer.shape}"
                        )
                        logger.error(f"   这意味着主进程创建的共享内存大小不正确")
                    else:
                        logger.info(f"✅ 帧形状与共享内存匹配")

                # 绘制初始状态标注并写入
                if self.ipc and self.channel_config.stream_active:
                    try:
                        annotated_frame = first_frame.copy()
                        cv2.putText(
                            annotated_frame,
                            "Initializing...",
                            (10, 30),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            1,
                            (0, 255, 0),
                            2,
                        )
                        frame_buffer = self.ipc.get_frame_buffer()
                        frame_buffer.put_frame(annotated_frame)
                        logger.info(f"✅ 初始帧已写入共享内存: {annotated_frame.shape}")
                    except Exception as e:
                        logger.warning(f"写入初始帧失败: {e}", exc_info=True)
            else:
                logger.warning(f"⚠️ 无法读取初始帧")

            return True

        except Exception as e:
            logger.error(f"组件初始化异常: {e}", exc_info=True)
            return False

    def _main_loop(self):
        """主处理循环"""
        logger.info(f"进入主循环: {self.channel_id}")

        last_heartbeat = time.time()
        heartbeat_interval = 1.0  # 每秒发送一次心跳

        while self.is_running.is_set() and not self.should_stop.is_set():
            loop_start = time.time()

            # 1. 检查控制命令
            control_msg = self.ipc.receive_control(timeout=0.001)
            if control_msg:
                self._handle_control_command(control_msg)

            # 2. 读取视频帧
            ret, frame, video_timestamp = self.video_input.read()

            # 计算要使用的时间戳（需要在检测ret之前，因为视频结束时也需要使用）
            # 对于本地文件: video_timestamp = current_frame / fps
            # 对于摄像头: video_timestamp = time.time()
            timestamp_to_use = video_timestamp if video_timestamp > 0 else time.time()

            if not ret:
                # 检查是否是视频结束（仅对本地文件有效）
                if self.video_input.is_video_finished():
                    logger.info(
                        f"视频文件播放完毕，完成剩余录制任务: {self.channel_id}"
                    )

                    # 完成所有剩余的录制任务
                    if self.recording_manager:
                        # 使用较大的时间戳确保所有任务都能完成
                        final_timestamp = timestamp_to_use + 100.0
                        completed_tasks = (
                            self.recording_manager.check_and_complete_tasks(
                                final_timestamp
                            )
                        )

                        if completed_tasks:
                            logger.info(f"完成 {len(completed_tasks)} 个录制任务")
                            for task in completed_tasks:
                                logger.info(f"  任务{task.task_id}: {task.output_path}")

                            # 等待异步保存完成
                            logger.info("等待异步视频保存完成...")
                            time.sleep(3.0)  # 等待3秒确保保存完成

                            # 发送违规事件到主进程(用于MinIO上传)
                            for task in completed_tasks:
                                if task.output_path and self.ipc:
                                    try:
                                        import os

                                        # 检查文件是否存在
                                        if os.path.exists(task.output_path):
                                            self.ipc.status_queue.put(
                                                {
                                                    "type": "violation_event_file",
                                                    "channel_id": self.channel_id,
                                                    "timestamp": time.time(),
                                                    "data": {
                                                        "door_id": self.channel_id,
                                                        "violation_type": task.get_primary_violation_type(),
                                                        "video_path": task.output_path,
                                                        "fps": self.video_input.get_fps()
                                                        or 30.0,
                                                        "event_timestamp": task.start_timestamp,
                                                        "violation_count": len(
                                                            task.violation_types
                                                        ),
                                                    },
                                                },
                                                block=False,
                                            )
                                            logger.info(
                                                f"✅ 违规事件已通知主进程: {task.output_path}"
                                            )

                                            # 等待一小段时间,确保主进程读取到消息
                                            time.sleep(0.5)  # 等待500ms
                                        else:
                                            logger.error(
                                                f"❌ 违规视频文件不存在: {task.output_path}"
                                            )
                                    except Exception as e:
                                        logger.error(
                                            f"❌ 发送违规事件失败: {e}", exc_info=True
                                        )

                    # 发送视频结束通知
                    if self.ipc:
                        self.ipc.report_video_finished()
                        logger.info(f"视频结束通知已发送: {self.channel_id}")

                        # 🔧 重要修复: 等待2秒,确保主进程有时间处理VIDEO_FINISHED消息
                        # 避免监控线程误判为崩溃
                        logger.info(f"等待主进程处理视频结束通知...")
                        time.sleep(2.0)

                    logger.info(f"停止通道监控: {self.channel_id}")
                    # 停止Worker
                    self.is_running.clear()
                    self.should_stop.set()
                    break
                else:
                    # 其他读取失败（如摄像头断开），短暂等待后重试
                    logger.warning(f"无法读取帧: {self.channel_id}")
                    time.sleep(0.01)
                    continue

            # 3. YOLO检测
            detections = self.detector.detect(frame)

            # 4. 更新跟踪器
            tracked_objects = self.tracker.update(detections, frame)

            # 5. 违规检测
            # 违规检测分为两部分:
            # - 全局规则(如squat): 不依赖门区域
            # - 门相关规则(如multi_person): 依赖门区域
            violations = []

            # 5.1 全局规则检测(不需要门区域)
            global_context = {
                "door_id": self.channel_id,  # 使用channel_id作为door_id
                "channel_id": self.channel_id,
                "detections": detections,
                "tracked_objects": tracked_objects,
                "door_area": None,  # 全局规则不需要门区域
                "warning_light_area": None,
                "frame": frame,
                "frame_timestamp": timestamp_to_use,
            }
            global_violations = self.violation_detector.check_global_violations(
                global_context
            )
            violations.extend(global_violations)

            # 5.2 门相关规则检测(需要门区域)
            for door_config in self.channel_config.doors:
                door_id = door_config.door_id
                door_area = (
                    (
                        door_config.door_area.x1,
                        door_config.door_area.y1,
                        door_config.door_area.x2,
                        door_config.door_area.y2,
                    )
                    if door_config.door_area
                    else None
                )

                if not door_area:
                    logger.info(f"门 {door_id} 未配置区域，跳过门相关规则检测")
                    continue

                context = {
                    "door_id": door_id,
                    "channel_id": self.channel_id,
                    "detections": detections,
                    "tracked_objects": tracked_objects,
                    "door_area": door_area,
                    "warning_light_area": None,  # 暂不支持
                    "frame": frame,
                    "frame_timestamp": timestamp_to_use,  # 使用视频时间戳
                }

                # 检测违规(仅检测门相关规则)
                door_violations = self.violation_detector.check_door_violations(context)
                violations.extend(door_violations)

            # 6. 处理违规事件
            if violations:
                for violation in violations:
                    logger.info(f"检测到违规: {violation.violation_type}")
                    self.violation_count += 1

                    # 触发录制
                    if self.recording_manager:
                        logger.info(
                            f"🎬 [违规录制] 检测到违规: {violation.violation_type}, door_id={self.channel_id}, timestamp={timestamp_to_use:.2f}"
                        )

                        completed_task = self.recording_manager.on_violation_detected(
                            door_id=self.channel_id,
                            violation_type=violation.violation_type,
                            event_timestamp=violation.event_timestamp
                            or timestamp_to_use,
                            current_timestamp=timestamp_to_use,
                        )

                        if completed_task:
                            logger.info(
                                f"✅ [违规录制] 任务完成: {completed_task.task_id}, 包含{len(completed_task.violation_types)}次违规"
                            )
                            logger.info(
                                f"违规视频已保存到本地: {completed_task.output_path}"
                            )

                            # 方案: 不通过IPC传递视频帧,而是直接通知主进程文件路径
                            # 主进程会从文件路径读取视频并上传
                            try:
                                import os

                                # 等待视频文件完全写入（包括moov box）
                                # 首先等待文件出现
                                max_wait = 5.0
                                wait_interval = 0.1
                                waited = 0.0
                                while waited < max_wait:
                                    if os.path.exists(completed_task.output_path):
                                        break
                                    import time as t

                                    t.sleep(wait_interval)
                                    waited += wait_interval

                                if not os.path.exists(completed_task.output_path):
                                    logger.error(
                                        f"❌ 违规视频文件不存在(等待{waited:.1f}秒后超时): {completed_task.output_path}"
                                    )
                                    continue

                                # 等待视频编码完成（检查文件大小稳定）
                                logger.info(
                                    f"⏳ [视频保存] 等待视频编码完成: {completed_task.output_path}"
                                )
                                last_size = -1
                                stable_count = 0
                                max_encode_wait = 30.0  # 最多等待30秒编码
                                encode_waited = 0.0

                                while encode_waited < max_encode_wait:
                                    try:
                                        current_size = os.path.getsize(
                                            completed_task.output_path
                                        )
                                        if (
                                            current_size == last_size
                                            and current_size > 0
                                        ):
                                            stable_count += 1
                                            if (
                                                stable_count >= 5
                                            ):  # 连续5次大小不变认为完成
                                                logger.info(
                                                    f"✅ [视频保存] 视频编码完成: {completed_task.output_path} ({current_size / 1024 / 1024:.2f}MB)"
                                                )
                                                break
                                        else:
                                            stable_count = 0
                                            last_size = current_size
                                    except Exception:
                                        pass

                                    import time as t

                                    t.sleep(0.2)
                                    encode_waited += 0.2

                                if encode_waited >= max_encode_wait:
                                    logger.warning(
                                        f"⚠️ [视频保存] 等待视频编码超时，但仍尝试上传: {completed_task.output_path}"
                                    )

                                # 视频已就绪，发送IPC消息
                                event_data = {
                                    "type": "violation_event_file",
                                    "channel_id": self.channel_id,
                                    "timestamp": time.time(),
                                    "data": {
                                        "violation_type": completed_task.get_primary_violation_type(),
                                        "video_path": completed_task.output_path,
                                        "fps": self.video_input.get_fps() or 30.0,
                                        "event_timestamp": completed_task.start_timestamp,
                                        "violation_count": len(
                                            completed_task.violation_types
                                        ),
                                    },
                                }

                                self.ipc.status_queue.put(event_data, block=False)
                                logger.info(
                                    f"✅ 违规事件已通知主进程(文件路径方式): {completed_task.output_path}"
                                )
                                else:
                                    logger.error(
                                        f"❌ 违规视频文件不存在(等待{waited:.1f}秒后超时): {completed_task.output_path}"
                                    )
                            except Exception as e:
                                logger.error(f"❌ 发送违规事件失败: {e}", exc_info=True)
                        else:
                            logger.info(f"⏳ [违规录制] 任务进行中，尚未完成")

            # 7. 添加帧到缓冲区
            if self.buffer_manager:
                # 使用视频时间戳而不是time.time(),确保时间戳一致性
                # timestamp_to_use已在前面计算
                self.buffer_manager.add_frame(frame, timestamp_to_use)

            # 8. 绘制检测框和标注
            annotated_frame = self._draw_detections(frame, detections)

            # 9. 通过共享内存发送帧到主进程(用于Web显示)
            if self.ipc and self.channel_config.stream_active:
                try:
                    frame_buffer = self.ipc.get_frame_buffer()

                    # 详细日志：前10帧每帧都记录，之后每5秒记录一次
                    if self.frame_count < 10:
                        logger.info(
                            f"📤 [{self.channel_id}] 写入帧#{self.frame_count}: frame_shape={annotated_frame.shape}, buffer_shape={frame_buffer.shape}"
                        )
                    elif self.frame_count % 150 == 0:  # 假设30fps, 150帧约5秒
                        logger.info(
                            f"📤 [{self.channel_id}] 定期日志: 已写入{self.frame_count}帧, shape={annotated_frame.shape}"
                        )

                    frame_buffer.put_frame(annotated_frame)

                except Exception as e:
                    # 前10帧如果出错，详细记录
                    if self.frame_count < 10:
                        logger.error(
                            f"❌ [{self.channel_id}] 帧#{self.frame_count}写入失败: {e}",
                            exc_info=True,
                        )
                    else:
                        logger.warning(
                            f"⚠️ [{self.channel_id}] 帧写入失败(帧#{self.frame_count}): {e}"
                        )
            else:
                # 定期记录为什么没有写入
                if self.frame_count < 10 or self.frame_count % 150 == 0:
                    if not self.ipc:
                        logger.warning(f"⚠️ [{self.channel_id}] IPC未初始化，无法写入帧")
                    elif not self.channel_config.stream_active:
                        logger.info(
                            f"ℹ️ [{self.channel_id}] stream_active=False，跳过帧写入"
                        )

            # 10. 发送到WebRTC(如果启用)
            # if self.frame_source:
            #     asyncio.run(self.frame_source.put_frame(annotated_frame))

            # 11. 帧率控制
            if self.channel_config.video_source.type == "file":
                # 本地视频: 精确控制帧率
                self.frame_controller.wait_for_next_frame()
            else:
                # 摄像头: 最新帧优先,不sleep
                pass

            # 12. 更新统计
            self.frame_count += 1

            # 13. 定期发送心跳和状态报告
            if time.time() - last_heartbeat >= heartbeat_interval:
                self.ipc.send_heartbeat()
                self._report_status()
                last_heartbeat = time.time()

                # 同时检查并完成录制任务
                if self.recording_manager:
                    completed_tasks = self.recording_manager.check_and_complete_tasks(
                        timestamp_to_use
                    )
                    if completed_tasks:
                        logger.info(
                            f"📋 [定期检查] 发现 {len(completed_tasks)} 个已完成任务"
                        )
                        for task in completed_tasks:
                            logger.info(f"  任务 {task.task_id}: {task.output_path}")
                            # 发送违规事件到主进程
                            if task.output_path:
                                try:
                                    import os

                                    max_wait = 5.0
                                    wait_interval = 0.1
                                    waited = 0.0
                                    while waited < max_wait:
                                        if os.path.exists(task.output_path):
                                            break
                                        import time as t

                                        t.sleep(wait_interval)
                                        waited += wait_interval

                                    if os.path.exists(task.output_path):
                                        self.ipc.status_queue.put(
                                            {
                                                "type": "violation_event_file",
                                                "channel_id": self.channel_id,
                                                "timestamp": time.time(),
                                                "data": {
                                                    "door_id": self.channel_id,
                                                    "violation_type": task.get_primary_violation_type(),
                                                    "video_path": task.output_path,
                                                    "fps": self.video_input.get_fps()
                                                    or 30.0,
                                                    "event_timestamp": task.start_timestamp,
                                                    "violation_count": len(
                                                        task.violation_types
                                                    ),
                                                },
                                            },
                                            block=False,
                                        )
                                        logger.info(
                                            f"✅ [定期检查] 违规事件已通知主进程: {task.output_path}"
                                        )
                                    else:
                                        logger.error(
                                            f"❌ [定期检查] 违规视频文件不存在: {task.output_path}"
                                        )
                                except Exception as e:
                                    logger.error(
                                        f"❌ [定期检查] 发送违规事件失败: {e}",
                                        exc_info=True,
                                    )

    def _handle_control_command(self, command: dict):
        """处理控制命令"""
        cmd_type = command.get("type")

        if cmd_type == "stop":
            logger.info(f"收到停止命令: {self.channel_id}")
            self.is_running.clear()
            self.should_stop.set()

        elif cmd_type == "restart":
            logger.info(f"收到重启命令: {self.channel_id}")
            self.is_running.clear()
            self.should_stop.set()

    def _report_status(self):
        """报告状态到主进程"""
        status = IPCStatus(self.channel_id)
        status.is_running = self.is_running.is_set()
        status.frame_count = self.frame_count
        status.violation_count = self.violation_count

        # 计算fps
        elapsed = time.time() - self.start_time
        if elapsed > 0:
            status.fps = self.frame_count / elapsed

        logger.debug(
            f"[{self.channel_id}] 发送状态报告: fps={status.fps:.2f}, frames={status.frame_count}, violations={status.violation_count}"
        )
        self.ipc.report_status(status)

    def _draw_detections(self, frame: np.ndarray, detections) -> np.ndarray:
        """在帧上绘制检测框和标注"""
        annotated_frame = frame.copy()

        for detection in detections:
            # 绘制边界框
            x1, y1, x2, y2 = detection.bbox
            cv2.rectangle(
                annotated_frame, (int(x1), int(y1)), (int(x2), int(y2)), (0, 255, 0), 2
            )

            # 绘制标签
            label = f"{detection.class_name}: {detection.confidence:.2f}"
            cv2.putText(
                annotated_frame,
                label,
                (int(x1), int(y1) - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (0, 255, 0),
                2,
            )

        # 绘制统计信息
        info_text = f"Frame: {self.frame_count} | FPS: {self.frame_count / (time.time() - self.start_time):.1f}"
        cv2.putText(
            annotated_frame,
            info_text,
            (10, 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            1,
            (0, 255, 0),
            2,
        )

        return annotated_frame

    def _cleanup(self):
        """清理资源"""
        logger.info(f"清理资源: {self.channel_id}")

        try:
            # 等待所有视频保存完成（关键修复：确保moov box写入）
            if self.buffer_manager:
                logger.info(f"⏳ 等待视频保存完成: {self.channel_id}")
                self.buffer_manager.wait_for_all_saves_complete(timeout=60.0)

            # 停止视频输入
            if self.video_input:
                self.video_input.stop()

            # 清理IPC
            if self.ipc:
                self.ipc.cleanup()

            logger.info(f"✅ 资源已清理: {self.channel_id}")

        except Exception as e:
            logger.error(f"清理资源失败: {e}", exc_info=True)

    def stop(self):
        """停止Worker(从主进程调用)"""
        logger.info(f"停止Worker: {self.channel_id}")
        self.should_stop.set()
        self.is_running.clear()

        if self.ipc:
            self.ipc.send_stop_command()


# 测试代码
if __name__ == "__main__":
    import logging

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    from config.multi_channel_config_manager import MultiChannelConfigManager

    # 加载配置
    config_manager = MultiChannelConfigManager()
    config = config_manager.load_config()

    if config and config.channels:
        # 启动第一个通道的Worker进行测试
        channel_config = config.channels[0]

        worker = ChannelWorker(
            channel_config=channel_config, common_config=config.common, worker_id=1
        )

        print(f"\n启动Worker: {channel_config.channel_id}")
        worker.start()

        try:
            # 运行10秒
            time.sleep(10)

            # 停止Worker
            print(f"\n停止Worker: {channel_config.channel_id}")
            worker.stop()

            # 等待Worker退出
            worker.join(timeout=5)

            if worker.is_alive():
                print(f"⚠️ Worker仍在运行,强制终止")
                worker.terminate()
            else:
                print(f"✅ Worker已正常退出")

            # 输出统计
            print(f"\n统计信息:")
            print(f"  处理帧数: {worker.frame_count}")
            print(f"  违规次数: {worker.violation_count}")
            if worker.start_time > 0:
                elapsed = time.time() - worker.start_time
                print(f"  运行时长: {elapsed:.2f}秒")
                print(f"  平均fps: {worker.frame_count / elapsed:.2f}")

        except KeyboardInterrupt:
            print(f"\n收到键盘中断,停止Worker")
            worker.stop()
            worker.join()
    else:
        print("❌ 未找到配置或通道")
