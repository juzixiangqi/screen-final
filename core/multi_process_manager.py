"""
多进程管理器
管理所有Worker进程的生命周期
"""

import multiprocessing
import logging
import time
import threading
from typing import Dict, List, Optional
from collections import defaultdict

from config.multi_channel_config import MultiChannelSystemConfig
from core.channel_worker import ChannelWorker
from core.ipc_handler import IPCHandler, IPCMessage, IPCStatus


logger = logging.getLogger(__name__)


class ProcessMonitor:
    """进程健康监控器"""

    def __init__(self, max_restart_attempts: int = 3):
        """
        初始化进程监控器

        Args:
            max_restart_attempts: 最大重启次数
        """
        self.max_restart_attempts = max_restart_attempts
        self.restart_attempts: Dict[str, int] = defaultdict(int)
        self.last_restart_time: Dict[str, float] = {}

    def record_restart(self, channel_id: str):
        """记录重启"""
        self.restart_attempts[channel_id] += 1
        self.last_restart_time[channel_id] = time.time()

    def can_restart(self, channel_id: str) -> bool:
        """检查是否可以重启"""
        attempts = self.restart_attempts[channel_id]

        if attempts >= self.max_restart_attempts:
            logger.critical(f"Channel {channel_id} 重启次数过多({attempts}), 放弃重启")
            return False

        # 检查重启频率(避免频繁重启)
        if channel_id in self.last_restart_time:
            elapsed = time.time() - self.last_restart_time[channel_id]
            if elapsed < 10:  # 10秒内不重复重启
                logger.warning(f"Channel {channel_id} 重启过快,跳过")
                return False

        return True

    def reset(self, channel_id: str):
        """重置重启计数"""
        if channel_id in self.restart_attempts:
            del self.restart_attempts[channel_id]
        if channel_id in self.last_restart_time:
            del self.last_restart_time[channel_id]


class MultiProcessManager:
    """
    多进程管理器

    职责:
    - 启动和管理所有Worker进程
    - 监控Worker进程健康状态
    - 进程崩溃自动重启
    - 收集和聚合Worker状态
    - 提供统一的控制接口

    架构:
    主进程
    ├── MultiProcessManager
    │   ├── Worker进程1 (channel_1)
    │   ├── Worker进程2 (channel_2)
    │   ├── ...
    │   └── Worker进程8 (channel_8)
    ├── ProcessMonitor (监控线程)
    └── StatusCollector (状态收集线程)
    """

    def __init__(self, config: MultiChannelSystemConfig):
        """
        初始化多进程管理器

        Args:
            config: 多通道系统配置
        """
        self.config = config

        # Worker进程字典 {channel_id: ChannelWorker}
        self.workers: Dict[str, ChannelWorker] = {}

        # IPC处理器字典 {channel_id: IPCHandler}
        self.ipc_handlers: Dict[str, IPCHandler] = {}

        # 运行状态
        self.is_running = False
        self.monitor_thread: Optional[threading.Thread] = None
        self.status_thread: Optional[threading.Thread] = None

        # 监控器
        self.process_monitor = ProcessMonitor(max_restart_attempts=3)

        # 聚合状态
        self.channel_status: Dict[str, IPCStatus] = {}

        # 已正常结束的通道（视频播放完毕）
        self._finished_channels: set = set()

        # 线程锁
        self._lock = threading.Lock()

        # 存储管理器(在主进程中管理MinIO和RabbitMQ)
        self.storage_manager: Optional['StorageManager'] = None

    def start_all_workers(self) -> bool:
        """
        启动所有Worker进程

        Returns:
            是否成功启动
        """
        if self.is_running:
            logger.warning("多进程管理器已在运行")
            return True

        logger.info(f"{'='*60}")
        logger.info(f"启动多进程监控引擎")
        logger.info(f"通道数量: {len(self.config.channels)}")
        logger.info(f"{'='*60}")

        # 过滤启用的通道
        enabled_channels = [ch for ch in self.config.channels if ch.enabled]

        if not enabled_channels:
            logger.error("没有启用的通道")
            return False

        # 启动Worker进程
        for channel_config in enabled_channels:
            if not self._start_worker(channel_config):
                logger.error(f"启动Worker失败: {channel_config.channel_id}")
                # 继续启动其他Worker
                continue

        # 启动监控线程
        self.is_running = True
        self.monitor_thread = threading.Thread(
            target=self._monitor_workers,
            name="ProcessMonitor",
            daemon=True
        )
        self.monitor_thread.start()

        # 启动状态收集线程
        self.status_thread = threading.Thread(
            target=self._collect_status,
            name="StatusCollector",
            daemon=True
        )
        self.status_thread.start()

        # 初始化存储管理器
        logger.info("初始化存储管理器...")
        from storage.storage_manager import StorageManager

        minio_config = {
            'minio_endpoint': self.config.common.minio_endpoint,
            'minio_access_key': self.config.common.minio_access_key,
            'minio_secret_key': self.config.common.minio_secret_key,
            'minio_bucket_name': self.config.common.minio_bucket_name,
            'minio_secure': self.config.common.minio_secure
        }

        rabbitmq_config = {
            'rabbitmq_host': self.config.common.rabbitmq_host,
            'rabbitmq_port': self.config.common.rabbitmq_port,
            'rabbitmq_username': self.config.common.rabbitmq_username,
            'rabbitmq_password': self.config.common.rabbitmq_password,
            'rabbitmq_exchange': self.config.common.rabbitmq_exchange,
            'rabbitmq_virtual_host': self.config.common.rabbitmq_virtual_host,
            'message_max_retries': 3,
            'message_retry_delay': 2
        }

        self.storage_manager = StorageManager(
            minio_config,
            rabbitmq_config,
            enable_ai_analysis=self.config.common.enable_ai_analysis,
            ai_analysis_frames=self.config.common.ai_analysis_frames,
            glm_api_key=self.config.common.glm_api_key
        )
        self.storage_manager.start()

        logger.info(f"✅ 多进程监控引擎已启动, 运行中Worker数量: {len(self.workers)}")
        return True

    def _start_worker(self, channel_config) -> bool:
        """
        启动单个Worker进程

        Args:
            channel_config: 通道配置

        Returns:
            是否成功启动
        """
        channel_id = channel_config.channel_id

        try:
            # 步骤1: 先清理该通道的旧IPC(如果存在)
            if channel_id in self.ipc_handlers:
                logger.info(f"🧹 清理通道 {channel_id} 的旧IPC...")
                self.ipc_handlers[channel_id].cleanup()
                del self.ipc_handlers[channel_id]
                # Windows需要额外等待,确保共享内存完全释放
                import time
                time.sleep(1.0)

            # 步骤2: 先读取第一帧获取视频分辨率
            video_shape = None
            try:
                from core.video_input import VideoInput
                temp_video = VideoInput(
                    source_type=channel_config.video_source.type,
                    source_path=channel_config.video_source.path
                )
                if temp_video.start():
                    ret, first_frame, _ = temp_video.read()
                    if ret and first_frame is not None:
                        video_shape = first_frame.shape
                        logger.info(f"📹 检测到视频分辨率: {channel_id} -> {video_shape}")
                    temp_video.stop()
            except Exception as e:
                logger.warning(f"⚠️ 无法预读取视频帧: {e}，使用默认分辨率")

            # 使用检测到的分辨率或默认分辨率
            frame_shape = video_shape if video_shape else (480, 640, 3)
            logger.info(f"🎨 创建共享内存，形状: {frame_shape}")

            # 步骤3: 创建IPC处理器(主进程创建,确保进程间共享)
            ipc = IPCHandler(channel_id, frame_shape=frame_shape)
            self.ipc_handlers[channel_id] = ipc

            # 创建Worker进程,传递IPC处理器
            worker = ChannelWorker(
                channel_config=channel_config,
                common_config=self.config.common,
                worker_id=len(self.workers) + 1,
                ipc=ipc  # 传递IPC处理器,确保进程间共享
            )

            # 启动进程
            worker.start()
            self.workers[channel_id] = worker

            logger.info(f"✅ Worker已启动: {channel_id} (PID: {worker.pid}), 共享内存: {frame_shape}")
            return True

        except Exception as e:
            logger.error(f"启动Worker失败: {channel_id}, 错误: {e}", exc_info=True)
            return False

    def _monitor_workers(self):
        """监控Worker进程健康状态(监控线程)"""
        logger.info("进程监控线程已启动")

        while self.is_running:
            try:
                # 检查所有Worker
                for channel_id, worker in list(self.workers.items()):
                    if not worker.is_alive():
                        # 🔧 重要修复: 在判断是否崩溃之前,先尝试读取所有待处理的IPC消息
                        # 这可以避免因线程时序问题导致的误判(视频结束时Worker发送VIDEO_FINISHED后立即退出)
                        self._try_drain_ipc_messages(channel_id)

                        # 再次检查是否是正常结束（视频播放完毕）
                        if channel_id in self._finished_channels:
                            logger.info(f"Worker正常结束: {channel_id} (视频播放完毕)")
                            # 清理该通道，不重启
                            self._cleanup_finished_channel(channel_id)
                        else:
                            logger.error(f"检测到Worker崩溃: {channel_id} (PID: {worker.pid})")
                            self._handle_crashed_worker(channel_id, worker)

                # 休眠1秒
                time.sleep(1)

            except Exception as e:
                logger.error(f"监控线程异常: {e}", exc_info=True)

        logger.info("进程监控线程已退出")

    def _try_drain_ipc_messages(self, channel_id: str):
        """
        尝试读取并处理指定通道的所有待处理IPC消息

        用于解决线程时序问题:
        - Worker在视频结束时发送VIDEO_FINISHED消息后立即退出
        - 监控线程检测到Worker退出时,状态收集线程可能还没处理消息
        - 导致误判为崩溃并重启Worker

        Args:
            channel_id: 通道ID
        """
        ipc = self.ipc_handlers.get(channel_id)
        if not ipc:
            return

        try:
            # 非阻塞读取所有待处理消息
            message_count = 0
            while True:
                try:
                    report = ipc.get_status_report(timeout=0.01)  # 10ms超时
                    if report is None:
                        break

                    message_count += 1
                    msg_type = report.get('type')

                    logger.info(f"📨 [drain] 从 {channel_id} 读取消息: {msg_type}")

                    # 处理消息(使用相同的处理逻辑)
                    self._process_status_report(report)

                except Empty:
                    break

            if message_count > 0:
                logger.info(f"✅ [drain] 从 {channel_id} 处理了 {message_count} 条待处理消息")

        except Exception as e:
            logger.warning(f"读取待处理IPC消息失败: {channel_id}, 错误: {e}")

    def _cleanup_finished_channel(self, channel_id: str):
        """
        清理正常结束的通道
        
        Args:
            channel_id: 通道ID
        """
        # 从工作器字典中移除
        if channel_id in self.workers:
            del self.workers[channel_id]
        
        # 清理IPC（保留以便获取最后状态）
        # if channel_id in self.ipc_handlers:
        #     self.ipc_handlers[channel_id].cleanup()
        
        logger.info(f"✅ 通道{channel_id}已正常结束并清理")

    def _handle_crashed_worker(self, channel_id: str, worker: ChannelWorker):
        """
        处理崩溃的Worker

        Args:
            channel_id: 通道ID
            worker: 崩溃的Worker实例
        """
        # 清理旧Worker
        if channel_id in self.workers:
            del self.workers[channel_id]

        # 清理IPC
        if channel_id in self.ipc_handlers:
            self.ipc_handlers[channel_id].cleanup()

        # 检查是否可以重启
        if not self.process_monitor.can_restart(channel_id):
            logger.critical(f"放弃重启Worker: {channel_id}")
            return

        # 记录重启
        self.process_monitor.record_restart(channel_id)

        # 查找通道配置
        channel_config = None
        for ch in self.config.channels:
            if ch.channel_id == channel_id:
                channel_config = ch
                break

        if not channel_config:
            logger.error(f"找不到通道配置: {channel_id}")
            return

        # 重启Worker
        logger.info(f"正在重启Worker: {channel_id} (第{self.process_monitor.restart_attempts[channel_id]}次)")
        time.sleep(2)  # 等待2秒,避免快速重启

        if self._start_worker(channel_config):
            logger.info(f"✅ Worker重启成功: {channel_id}")
        else:
            logger.error(f"❌ Worker重启失败: {channel_id}")

    def _collect_status(self):
        """收集Worker状态(状态收集线程)"""
        logger.info("状态收集线程已启动")

        while self.is_running:
            try:
                # 从所有IPC队列获取状态报告
                # 🔧 修复: 使用list()创建副本,避免迭代时字典大小改变
                for channel_id, ipc in list(self.ipc_handlers.items()):
                    # 非阻塞获取所有待处理消息
                    msg_count = 0
                    while True:
                        try:
                            report = ipc.get_status_report(timeout=0.001)
                        except Empty:
                            break

                        if report is None:
                            break

                        msg_count += 1
                        msg_type = report.get('type')

                        # 🔴 重要: 确保打印所有消息类型,不要使用logger.debug
                        logger.info(f"📨 主进程收到消息: {msg_type} from {channel_id}")

                        # 处理状态报告
                        self._process_status_report(report)

                    if msg_count > 0:
                        logger.info(f"从 {channel_id} 收到 {msg_count} 条消息")

                # 休眠0.1秒
                time.sleep(0.1)

            except Exception as e:
                logger.error(f"状态收集线程异常: {e}", exc_info=True)

        logger.info("状态收集线程已退出")

    def _process_status_report(self, report: dict):
        """
        处理状态报告

        Args:
            report: 状态报告字典
        """
        msg_type = report.get('type')
        channel_id = report.get('channel_id')

        if msg_type == IPCMessage.STATUS_REPORT:
            # 更新状态
            status = IPCStatus.from_dict(report['data'])
            with self._lock:
                self.channel_status[channel_id] = status

        elif msg_type == IPCMessage.ERROR_REPORT:
            # 处理错误报告
            error_data = report['data']
            logger.error(f"Worker错误: {channel_id}, 错误: {error_data.get('error')}")

        elif msg_type == IPCMessage.HEARTBEAT:
            # 心跳,更新最后活跃时间
            pass

        elif msg_type == IPCMessage.VIDEO_FINISHED:
            # 视频播放完毕，记录该通道为正常结束
            logger.info(f"Worker通知视频结束: {channel_id}")
            with self._lock:
                self._finished_channels.add(channel_id)

        elif msg_type == IPCMessage.VIOLATION_EVENT:
            # 处理违规事件
            logger.info(f"收到违规事件: {channel_id}")
            if self.storage_manager:
                # 将帧列表转换回numpy数组
                import numpy as np
                event_data = report['data']
                frames_list = event_data['frames']
                frames = [np.array(frame, dtype=np.uint8) for frame in frames_list]

                # 更新事件数据
                event_data['channel_id'] = channel_id
                event_data['frames'] = frames

                # 交给存储管理器处理
                self.storage_manager.handle_violation_event(event_data)

        elif msg_type == 'violation_event_file':
            # 处理违规事件(文件路径方式)
            logger.info(f"收到违规事件(文件路径): {channel_id}")
            if self.storage_manager:
                event_data = report['data']
                video_path = event_data.get('video_path')

                logger.info(f"违规视频路径: {video_path}")

                # 等待文件保存完成(异步保存可能需要几秒钟)
                import os
                import time
                max_wait = 10.0  # 最多等待10秒
                wait_interval = 0.5
                waited = 0.0
                file_ready = False

                while waited < max_wait:
                    if os.path.exists(video_path):
                        # 文件存在,但需要确保写入完成
                        # 检查文件大小是否稳定(连续两次检查大小不变)
                        try:
                            size1 = os.path.getsize(video_path)
                            time.sleep(0.5)
                            if os.path.exists(video_path):
                                size2 = os.path.getsize(video_path)
                                if size1 == size2 and size2 > 0:
                                    # 文件大小稳定且大于0,说明写入完成
                                    file_ready = True
                                    logger.info(f"✅ 文件准备就绪(等待{waited:.1f}秒): {video_path} ({size2/1024/1024:.2f}MB)")
                                    break
                        except:
                            pass
                    time.sleep(wait_interval)
                    waited += wait_interval

                if not file_ready or not os.path.exists(video_path):
                    logger.error(f"❌ 违规视频文件未就绪(等待{waited:.1f}秒后超时): {video_path}")
                    return

                logger.info(f"✅ 违规视频文件已就绪: {video_path}")

                # 直接传递文件路径,不读取视频帧 (更高效)
                # 存储管理器会直接上传文件,避免重复编码
                event_data['channel_id'] = channel_id
                # video_path 已经存在于 event_data 中

                # 交给存储管理器处理
                self.storage_manager.handle_violation_event(event_data)
                logger.info(f"✅ 违规事件已提交到存储管理器(文件路径方式)")

    def stop_all_workers(self):
        """停止所有Worker进程"""
        if not self.is_running:
            logger.warning("多进程管理器未运行")
            return

        logger.info(f"正在停止所有Worker...")

        # 停止监控
        self.is_running = False

        # 停止所有Worker
        for channel_id, worker in self.workers.items():
            logger.info(f"停止Worker: {channel_id}")
            worker.stop()

        # 等待所有Worker退出(最多等待5秒)
        for channel_id, worker in self.workers.items():
            worker.join(timeout=5)

            if worker.is_alive():
                logger.warning(f"Worker未及时退出: {channel_id}, 强制终止")
                worker.terminate()

        # 清理IPC
        for ipc in self.ipc_handlers.values():
            ipc.cleanup()

        # 等待监控线程退出
        if self.monitor_thread:
            self.monitor_thread.join(timeout=2)

        if self.status_thread:
            self.status_thread.join(timeout=2)

        # 停止存储管理器
        if self.storage_manager:
            self.storage_manager.stop()

        # 清空字典
        self.workers.clear()
        self.ipc_handlers.clear()

        logger.info(f"✅ 所有Worker已停止")

    def get_all_stats(self) -> List[dict]:
        """
        获取所有通道的统计信息

        Returns:
            统计信息列表
        """
        with self._lock:
            stats = []
            for channel_id, status in self.channel_status.items():
                stats.append(status.to_dict())
            return stats

    def get_channel_status(self, channel_id: str) -> Optional[IPCStatus]:
        """
        获取指定通道的状态

        Args:
            channel_id: 通道ID

        Returns:
            通道状态,或None
        """
        with self._lock:
            return self.channel_status.get(channel_id)

    def get_channel_frame(self, channel_id: str):
        """
        从共享内存获取通道的当前帧

        Args:
            channel_id: 通道ID

        Returns:
            numpy数组格式的帧，或None
        """
        ipc = self.ipc_handlers.get(channel_id)
        if not ipc:
            logger.debug(f"获取帧失败: {channel_id}, IPC处理器不存在")
            return None

        try:
            frame_buffer = ipc.get_frame_buffer()
            frame = frame_buffer.get_frame()

            if frame is not None:
                logger.debug(f"成功获取帧: {channel_id}, 形状: {frame.shape}")
            else:
                logger.debug(f"获取帧为None: {channel_id}")

            return frame

        except Exception as e:
            logger.warning(f"获取帧失败: {channel_id}, 错误: {e}")

        return None

    def restart_worker(self, channel_id: str) -> bool:
        """
        手动重启Worker

        Args:
            channel_id: 通道ID

        Returns:
            是否成功重启
        """
        worker = self.workers.get(channel_id)
        if not worker:
            logger.warning(f"Worker不存在: {channel_id}")
            return False

        # 发送重启命令
        ipc = self.ipc_handlers.get(channel_id)
        if ipc:
            ipc.send_restart_command()

        # 等待Worker退出
        worker.join(timeout=5)

        # 清理
        if channel_id in self.workers:
            del self.workers[channel_id]

        # 重置重启计数
        self.process_monitor.reset(channel_id)

        # 查找通道配置并重启
        channel_config = None
        for ch in self.config.channels:
            if ch.channel_id == channel_id:
                channel_config = ch
                break

        if channel_config:
            return self._start_worker(channel_config)

        return False

    def is_engine_running(self) -> bool:
        """检查是否正在运行"""
        return self.is_running

    def get_active_worker_count(self) -> int:
        """获取活跃Worker数量"""
        return len([w for w in self.workers.values() if w.is_alive()])

    # ==================== Web API兼容方法 ====================
    # 以下方法用于兼容旧的MultiChannelMonitorEngine API

    def initialize(self) -> bool:
        """
        初始化引擎（兼容旧API）
        
        多进程架构中，初始化在Worker进程中完成
        这里仅返回配置是否有效
        
        Returns:
            是否初始化成功
        """
        if not self.config.channels:
            logger.error("没有配置任何通道")
            return False
        
        enabled_channels = [ch for ch in self.config.channels if ch.enabled]
        if not enabled_channels:
            logger.error("没有启用的通道")
            return False
        
        logger.info(f"多进程引擎初始化完成，待启动通道数: {len(enabled_channels)}")
        return True

    def start(self) -> bool:
        """
        启动监控（兼容旧API）
        
        Returns:
            是否启动成功
        """
        return self.start_all_workers()

    def stop(self):
        """
        停止监控（兼容旧API）
        """
        self.stop_all_workers()

    def activate_channel_stream(self, channel_id: str) -> bool:
        """
        激活通道视频流（启用检测框绘制）
        
        多进程架构中通过IPC发送命令给Worker
        
        Args:
            channel_id: 通道ID
            
        Returns:
            是否成功
        """
        # 更新配置中的stream_active状态
        channel = self.config.get_channel(channel_id)
        if not channel:
            logger.warning(f"通道不存在: {channel_id}")
            return False
        
        channel.stream_active = True
        logger.info(f"通道 {channel_id} 视频流已激活")
        return True

    def deactivate_channel_stream(self, channel_id: str) -> bool:
        """
        停用通道视频流（禁用检测框绘制以节省性能）
        
        Args:
            channel_id: 通道ID
            
        Returns:
            是否成功
        """
        channel = self.config.get_channel(channel_id)
        if not channel:
            logger.warning(f"通道不存在: {channel_id}")
            return False
        
        channel.stream_active = False
        logger.info(f"通道 {channel_id} 视频流已停用")
        return True

    def get_active_channels(self) -> list:
        """
        获取所有激活视频流的通道
        
        Returns:
            激活的通道配置列表
        """
        return [ch for ch in self.config.channels if ch.stream_active]

    @property
    def channels(self) -> Dict[str, ChannelWorker]:
        """
        通道字典属性（兼容旧API）
        
        Returns:
            通道Worker字典
        """
        return self.workers
