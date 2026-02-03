"""
视频缓冲与存储层
维护循环缓冲区并保存违规视频
支持保存后自动触发AI分析
"""

import logging
import os
import time
import cv2
import numpy as np
from collections import deque
from typing import Optional, Tuple, Callable
from datetime import datetime
import threading


logger = logging.getLogger(__name__)


class VideoBuffer:
    """视频循环缓冲区 - 优化版,支持批处理减少锁竞争"""

    def __init__(
        self,
        buffer_duration: int,
        fps: float,
        max_buffer_size_mb: int = 500,
        batch_size: int = 10,
    ):
        """
        初始化视频缓冲区

        Args:
            buffer_duration: 缓冲时长（秒）
            fps: 视频帧率
            max_buffer_size_mb: 最大缓冲区大小（MB）
            batch_size: 批处理大小,减少锁竞争(默认10帧)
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

        # 批处理优化: 缓存待添加的帧
        self._pending_frames = []
        self._batch_size = batch_size

        logger.info(
            f"初始化视频缓冲区: {buffer_duration}秒, {self.max_frames}帧, 批处理大小={batch_size}"
        )

    def add_frame(self, frame: np.ndarray, timestamp: float) -> None:
        """
        添加帧到缓冲区 (批处理优化,减少锁竞争)

        Args:
            frame: 视频帧
            timestamp: 时间戳
        """
        # 添加到待处理队列(无锁操作)
        self._pending_frames.append((frame.copy(), timestamp))

        # 达到批处理大小时,批量刷新到主缓冲区
        if len(self._pending_frames) >= self._batch_size:
            self._flush_pending_frames()

    def _flush_pending_frames(self) -> None:
        """
        将待处理的帧批量刷新到主缓冲区 (只获取一次锁)
        """
        if not self._pending_frames:
            return

        with self.lock:
            # 批量添加,只需一次锁操作
            self.buffer.extend(self._pending_frames)

        # 清空待处理队列
        self._pending_frames.clear()

    def force_flush(self) -> None:
        """
        强制刷新所有待处理的帧到缓冲区
        用于违规事件触发时,确保所有帧都已保存
        """
        self._flush_pending_frames()

    def get_buffer_frames(self) -> list:
        """
        获取缓冲区中的所有帧 (自动刷新待处理帧)

        Returns:
            帧列表，每个元素为(frame, timestamp)
        """
        # 先刷新待处理的帧,确保获取到最新数据
        self._flush_pending_frames()

        with self.lock:
            return list(self.buffer)

    def get_frames_around_timestamp(
        self, target_timestamp: float, pre_seconds: float, post_seconds: float
    ) -> list:
        """
        获取指定时间戳周围的视频帧 (自动刷新待处理帧)

        Args:
            target_timestamp: 目标时间戳
            pre_seconds: 目标时间之前的秒数
            post_seconds: 目标时间之后的秒数

        Returns:
            帧列表，每个元素为(frame, timestamp)
        """
        # 先刷新待处理的帧,确保获取到最新数据
        self._flush_pending_frames()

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
        self._flush_pending_frames()  # 先刷新待处理帧
        with self.lock:
            self.buffer.clear()
            self._pending_frames.clear()

    def get_buffer_size(self) -> Tuple[int, float]:
        """
        获取缓冲区大小 (包括待处理的帧)

        Returns:
            (帧数, 内存占用MB)
        """
        # 先刷新待处理的帧
        self._flush_pending_frames()

        with self.lock:
            frame_count = len(self.buffer)
            if frame_count > 0:
                # 估算内存占用
                first_frame = self.buffer[0][0]
                frame_size_mb = first_frame.nbytes / (1024 * 1024)
                total_size_mb = frame_size_mb * frame_count
                return frame_count, total_size_mb
            return 0, 0.0

    def get_buffer_status(self) -> dict:
        """
        获取缓冲区详细状态 (用于监控)

        Returns:
            状态字典,包含帧数、内存占用、待处理帧数等
        """
        # 先刷新待处理的帧
        self._flush_pending_frames()

        with self.lock:
            frame_count = len(self.buffer)
            pending_count = len(self._pending_frames)

            if frame_count > 0:
                first_frame = self.buffer[0][0]
                frame_size_mb = first_frame.nbytes / (1024 * 1024)
                total_size_mb = frame_size_mb * frame_count
            else:
                total_size_mb = 0.0

            return {
                "frame_count": frame_count,
                "pending_frames": pending_count,
                "total_size_mb": total_size_mb,
                "max_frames": self.max_frames,
                "usage_percent": (frame_count / self.max_frames * 100)
                if self.max_frames > 0
                else 0,
            }


class VideoSaver:
    """视频保存器"""

    def __init__(
        self,
        output_path: str,
        video_codec: str = "H264",
        video_quality: int = 23,
        enable_ai_analysis: bool = True,
    ):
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

        # 跟踪活跃的保存线程（用于优雅关闭）
        self._active_save_threads: list[threading.Thread] = []
        self._save_threads_lock = threading.Lock()
        self._stop_flag = threading.Event()

        logger.info(f"初始化视频保存器: {output_path}, AI分析: {enable_ai_analysis}")

    def _encode_with_ffmpeg(
        self,
        frames: list,
        output_path: str,
        fps: float = 30.0,
    ) -> bool:
        """
        使用ffmpeg编码视频 - 确保最大兼容性

        Args:
            frames: 帧列表，每个元素为(frame, timestamp)
            output_path: 输出文件路径
            fps: 视频帧率

        Returns:
            是否成功
        """
        if not frames:
            return False

        height, width = frames[0][0].shape[:2]

        try:
            import subprocess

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
                "3.0",
                "-pix_fmt",
                "yuv420p",  # 确保浏览器兼容
                "-movflags",
                "+faststart",  # 优化流媒体播放
                "-crf",
                "23",
                "-preset",
                "medium",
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
            for frame, _ in frames:
                process.stdin.write(frame.tobytes())

            process.stdin.close()
            process.wait(timeout=120)

            if process.returncode != 0:
                logger.error(f"ffmpeg编码失败，返回码: {process.returncode}")
                return False

            return True

        except subprocess.TimeoutExpired:
            process.kill()
            logger.error("ffmpeg编码超时")
            return False
        except Exception as e:
            logger.error(f"ffmpeg编码异常: {e}")
            return False

    def save_violation_video(
        self,
        frames: list,
        violation_type: str,
        fps: float = 30.0,
        door_id: Optional[str] = None,
    ) -> Optional[str]:
        """
        保存违规视频（使用H.264编码，浏览器兼容）

        Args:
            frames: 帧列表，每个元素为(frame, timestamp)
            violation_type: 违规类型
            fps: 视频帧率
            door_id: 门编号（可选，用于文件名标识）

        Returns:
            保存的文件路径，失败返回None
        """
        if not frames:
            logger.warning("没有帧可保存")
            return None

        try:
            # ✅ 使用统一的违规类型管理器获取文件名前缀
            from rules.violation_types import get_violation_type_manager

            violation_type_manager = get_violation_type_manager()
            violation_prefix = violation_type_manager.get_code_prefix(violation_type)

            timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
            # 如果提供了door_id，则包含在文件名中
            if door_id:
                filename = f"{violation_prefix}_{door_id}_{timestamp_str}.mp4"
            else:
                filename = f"{violation_prefix}_{timestamp_str}.mp4"
            filepath = os.path.join(self.output_path, filename)

            # 使用ffmpeg编码视频
            if self._encode_with_ffmpeg(frames, filepath, fps):
                logger.info(f"违规视频已保存(H.264): {filepath}")
            else:
                logger.error(f"ffmpeg编码失败，尝试使用imageio")
                # 降级到imageio
                import imageio.v3 as iio

                rgb_frames = [
                    cv2.cvtColor(frame, cv2.COLOR_BGR2RGB) for frame, _ in frames
                ]
                iio.imwrite(
                    filepath,
                    rgb_frames,
                    fps=fps,
                    codec="libx264",
                    plugin="pyav",
                    out_pixel_format="yuv420p",
                )
                logger.info(f"违规视频已保存(imageio): {filepath}")

            # 触发AI分析
            if self.enable_ai_analysis:
                self._submit_for_analysis(filepath, violation_type)

            return filepath

        except Exception as e:
            logger.error(f"保存违规视频失败: {e}")
            return None

    def save_violation_video_async(
        self,
        frames: list,
        violation_type: str,
        fps: float = 30.0,
        door_id: Optional[str] = None,
    ) -> Optional[str]:
        """
        异步保存违规视频，返回预生成的完整文件路径

        Args:
            frames: 帧列表
            violation_type: 违规类型
            fps: 视频帧率
            door_id: 门编号（可选，用于文件名标识）

        Returns:
            完整文件路径(包含路径)
        """
        if not frames:
            logger.warning("没有帧可保存")
            return None

        # 🔍 诊断日志: 记录关键参数
        logger.info(f"🎬 [视频保存] 准备保存违规视频")
        if door_id:
            logger.info(
                f"📊 [视频保存] door_id={door_id}, violation_type={violation_type}"
            )
        else:
            logger.info(f"📊 [视频保存] violation_type={violation_type}")
        logger.info(f"🎞️ [视频保存] 帧数={len(frames)}, fps={fps}")
        logger.info(
            f"📐 [视频保存] 第一帧尺寸={frames[0][0].shape if frames else 'N/A'}"
        )

        # ✅ 使用统一的违规类型管理器获取文件名前缀
        from rules.violation_types import get_violation_type_manager

        violation_type_manager = get_violation_type_manager()
        violation_prefix = violation_type_manager.get_code_prefix(violation_type)

        timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        # 如果提供了door_id，则包含在文件名中
        if door_id:
            filename = f"{violation_prefix}_{door_id}_{timestamp_str}.mp4"
        else:
            filename = f"{violation_prefix}_{timestamp_str}.mp4"
        filepath = os.path.join(self.output_path, filename)

        logger.info(f"📁 [视频保存] 输出路径: {filepath}")

        def save_thread():
            try:
                # 检查是否已收到停止信号
                if self._stop_flag.is_set():
                    logger.warning(f"⚠️ [视频保存] 收到停止信号，取消保存: {filepath}")
                    return

                import time

                logger.info(f"🎥 [视频保存] 开始编码: {filepath}")
                logger.info(
                    f"⚙️ [视频保存] 编码参数: fps={fps}, codec=libx264, frames={len(frames)}"
                )

                save_start = time.time()

                # 使用ffmpeg编码视频（确保最大兼容性）
                if self._encode_with_ffmpeg(frames, filepath, fps):
                    save_time = time.time() - save_start
                    file_size = os.path.getsize(filepath) / (1024 * 1024)
                    logger.info(f"✅ [视频保存] 视频保存成功: {filepath}")
                    logger.info(f"⏱️ [视频保存] 编码耗时: {save_time:.2f}秒")
                    logger.info(f"📦 [视频保存] 文件大小: {file_size:.2f}MB")
                else:
                    logger.error(f"❌ [视频保存] ffmpeg编码失败，尝试使用imageio")
                    # 降级到imageio
                    import imageio.v3 as iio

                    rgb_frames = [
                        cv2.cvtColor(frame, cv2.COLOR_BGR2RGB) for frame, _ in frames
                    ]
                    iio.imwrite(
                        filepath,
                        rgb_frames,
                        fps=fps,
                        codec="libx264",
                        plugin="pyav",
                        out_pixel_format="yuv420p",
                    )
                    logger.info(f"✅ [视频保存] 视频保存成功(imageio): {filepath}")

                # 触发AI分析（如果未收到停止信号）
                if self.enable_ai_analysis and not self._stop_flag.is_set():
                    self._submit_for_analysis(filepath, violation_type)

            except Exception as e:
                logger.error(f"❌ [视频保存] 异步保存失败: {e}", exc_info=True)
            finally:
                # 从活跃线程列表中移除
                with self._save_threads_lock:
                    current_thread = threading.current_thread()
                    if current_thread in self._active_save_threads:
                        self._active_save_threads.remove(current_thread)

        # 改为非daemon线程,确保保存完成
        thread = threading.Thread(target=save_thread, daemon=False)
        with self._save_threads_lock:
            self._active_save_threads.append(thread)
        thread.start()

        return filepath  # ✅ 返回完整文件路径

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

    def wait_for_all_saves_complete(self, timeout: float = 60.0) -> bool:
        """
        等待所有活跃的保存线程完成

        在系统关闭时调用，确保所有视频文件都完整写入（包括moov box）

        Args:
            timeout: 最大等待时间（秒）

        Returns:
            是否所有线程都已完成
        """
        logger.info(f"⏳ 等待视频保存线程完成，超时时间: {timeout}秒...")

        # 设置停止标志，阻止新的保存任务
        self._stop_flag.set()

        start_time = time.time()
        all_completed = True

        with self._save_threads_lock:
            active_threads = self._active_save_threads.copy()

        if not active_threads:
            logger.info("✅ 没有活跃的保存线程")
            return True

        logger.info(f"发现 {len(active_threads)} 个活跃保存线程")

        for i, thread in enumerate(active_threads, 1):
            if thread.is_alive():
                remaining_timeout = timeout - (time.time() - start_time)
                if remaining_timeout <= 0:
                    logger.warning(
                        f"⚠️ 等待超时，线程 {i}/{len(active_threads)} 仍在运行"
                    )
                    all_completed = False
                    continue

                logger.info(f"等待保存线程 {i}/{len(active_threads)} 完成...")
                thread.join(timeout=remaining_timeout)

                if thread.is_alive():
                    logger.warning(
                        f"⚠️ 保存线程 {i}/{len(active_threads)} 未能在超时前完成"
                    )
                    all_completed = False
                else:
                    logger.info(f"✅ 保存线程 {i}/{len(active_threads)} 已完成")

        # 清空线程列表
        with self._save_threads_lock:
            self._active_save_threads.clear()

        if all_completed:
            logger.info("✅ 所有视频保存线程已完成")
        else:
            logger.warning("⚠️ 部分视频保存线程未能完成，文件可能不完整")

        return all_completed


class BufferManager:
    """缓冲管理器"""

    def __init__(
        self,
        buffer_duration: int,
        fps: float,
        output_path: str,
        video_codec: str = "H264",
        video_quality: int = 23,
        max_buffer_size_mb: int = 500,
        enable_ai_analysis: bool = True,
    ):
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
        self.video_saver = VideoSaver(
            output_path, video_codec, video_quality, enable_ai_analysis
        )
        self.fps = fps

    def add_frame(self, frame: np.ndarray, timestamp: float) -> None:
        """
        添加帧到缓冲区

        Args:
            frame: 视频帧
            timestamp: 时间戳
        """
        self.video_buffer.add_frame(frame, timestamp)

    def save_violation(
        self, violation_type: str, door_id: Optional[str] = None
    ) -> Optional[str]:
        """
        保存违规视频

        Args:
            violation_type: 违规类型
            door_id: 门编号（可选，用于文件名标识）

        Returns:
            保存的文件路径
        """
        frames = self.video_buffer.get_buffer_frames()
        return self.video_saver.save_violation_video(
            frames, violation_type, self.fps, door_id
        )

    def save_violation_async(
        self, violation_type: str, door_id: Optional[str] = None
    ) -> Optional[str]:
        """
        异步保存违规视频

        Args:
            violation_type: 违规类型
            door_id: 门编号（可选，用于文件名标识）

        Returns:
            预生成的文件名
        """
        frames = self.video_buffer.get_buffer_frames()
        return self.video_saver.save_violation_video_async(
            frames, violation_type, self.fps, door_id
        )

    def save_violation_with_timestamp(
        self,
        violation_type: str,
        target_timestamp: float,
        pre_seconds: float,
        post_seconds: float,
        door_id: Optional[str] = None,
    ) -> Optional[str]:
        """
        根据时间戳保存违规视频（保存指定时间范围内的帧）

        Args:
            violation_type: 违规类型
            target_timestamp: 目标时间戳
            pre_seconds: 目标时间之前的秒数
            post_seconds: 目标时间之后的秒数
            door_id: 门编号（可选，用于文件名标识）

        Returns:
            保存的文件路径，失败返回None
        """
        frames = self.video_buffer.get_frames_around_timestamp(
            target_timestamp, pre_seconds, post_seconds
        )
        return self.video_saver.save_violation_video(
            frames, violation_type, self.fps, door_id
        )

    def save_violation_with_timestamp_async(
        self,
        violation_type: str,
        target_timestamp: float,
        pre_seconds: float,
        post_seconds: float,
        door_id: Optional[str] = None,
    ) -> Optional[str]:
        """
        根据时间戳异步保存违规视频

        Args:
            violation_type: 违规类型
            target_timestamp: 目标时间戳
            pre_seconds: 目标时间之前的秒数
            post_seconds: 目标时间之后的秒数
            door_id: 门编号（可选，用于文件名标识）

        Returns:
            预生成的文件名
        """
        frames = self.video_buffer.get_frames_around_timestamp(
            target_timestamp, pre_seconds, post_seconds
        )
        return self.video_saver.save_violation_video_async(
            frames, violation_type, self.fps, door_id
        )

    def get_frames_around_timestamp(
        self, target_timestamp: float, pre_seconds: float, post_seconds: float
    ) -> list:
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
            "frame_count": frame_count,
            "size_mb": round(size_mb, 2),
            "max_frames": self.video_buffer.max_frames,
            "max_size_mb": self.video_buffer.max_buffer_size_mb,
        }

    def wait_for_all_saves_complete(self, timeout: float = 60.0) -> bool:
        """
        等待所有视频保存完成

        在系统关闭时调用，确保所有视频文件都完整写入（包括moov box）

        Args:
            timeout: 最大等待时间（秒）

        Returns:
            是否所有保存都已完成
        """
        return self.video_saver.wait_for_all_saves_complete(timeout)
