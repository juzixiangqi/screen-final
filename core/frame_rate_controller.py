"""
帧率控制器
支持两种场景:
1. 本地视频文件: 高精度帧率控制,严格按照原始fps播放
2. 实时摄像头: 最新帧优先,低延迟优先
"""

import time
import sys
import ctypes
import logging
from typing import Optional
from queue import Queue, Empty
import cv2


logger = logging.getLogger(__name__)


class HighPrecisionFrameController:
    """
    高精度帧率控制器 - 用于本地视频文件

    特性:
    - 使用time.perf_counter()获取高精度时间
    - Windows: 设置系统计时器精度为1ms(timeBeginPeriod)
    - 休眠+忙等待组合,消除sleep误差
    - 严格保证帧率稳定性

    使用场景:
    - 本地MP4/AVI等视频文件
    - 原始帧率>30fps的高帧率视频
    - 需要精确控制播放速度的场景
    """

    def __init__(self, target_fps: float):
        """
        初始化帧率控制器

        Args:
            target_fps: 目标帧率(如57fps)
        """
        if target_fps <= 0:
            raise ValueError(f"无效的帧率: {target_fps}")

        self.target_fps = target_fps
        self.frame_interval = 1.0 / target_fps
        self.next_frame_time: Optional[float] = None
        self.frame_count = 0

        # Windows: 设置系统计时器精度为1ms
        # 这将提高time.sleep()的精度,从默认15ms降到1ms
        self.windows_timer_enabled = False
        if sys.platform == "win32":
            try:
                # timeBeginPeriod(1) 设置最小定时器分辨率为1ms
                ctypes.windll.winmm.timeBeginPeriod(1)
                self.windows_timer_enabled = True
                logger.info("Windows计时器精度已设置为1ms")
            except Exception as e:
                logger.warning(f"设置Windows计时器精度失败: {e}")

    def start(self):
        """开始帧率控制"""
        self.next_frame_time = time.perf_counter()
        self.frame_count = 0
        logger.debug(f"高精度帧率控制已启动,目标fps: {self.target_fps}")

    def wait_for_next_frame(self):
        """
        等待到下一帧应该发送的时间

        算法:
        1. 计算剩余时间 = next_frame_time - now
        2. Windows优化:
           - 若 remaining > 2ms: 先sleep(remaining - 1ms)
           - 最后2ms使用忙等待(while循环),消除sleep误差
        3. Linux/macOS: 直接sleep(remaining)
        4. 更新next_frame_time += frame_interval
        """
        if self.next_frame_time is None:
            raise RuntimeError("控制器未启动,请先调用start()")

        now = time.perf_counter()
        remaining = self.next_frame_time - now

        # 智能休眠策略: 使用分段休眠避免忙等待
        if remaining > 0:
            # 分段休眠策略:
            # - 大部分时间使用sleep(高精度计时器)
            # - 最后使用条件变量或事件等待,避免忙等待
            if remaining > 0.005:  # > 5ms
                # 休眠剩余时间的90%,留10%做微调
                sleep_time = remaining * 0.9
                time.sleep(sleep_time)
                # 使用短间隔轮询替代忙等待
                while time.perf_counter() < self.next_frame_time:
                    time.sleep(0.0001)  # 0.1ms微休眠,减少CPU占用
            else:
                # 短时间直接使用微休眠
                while time.perf_counter() < self.next_frame_time:
                    time.sleep(0.0001)

        # 更新下一帧时间
        self.next_frame_time += self.frame_interval
        self.frame_count += 1

    def get_actual_fps(self) -> float:
        """获取实际运行帧率"""
        if self.frame_count == 0 or self.next_frame_time is None:
            return 0.0

        elapsed = time.perf_counter() - (
            self.next_frame_time - self.frame_count * self.frame_interval
        )
        if elapsed > 0:
            return self.frame_count / elapsed
        return 0.0

    def reset(self):
        """重置控制器"""
        self.next_frame_time = None
        self.frame_count = 0

    def __del__(self):
        """清理: 恢复Windows计时器精度"""
        if sys.platform == "win32" and self.windows_timer_enabled:
            try:
                # timeEndPeriod(1) 恢复默认定时器分辨率
                ctypes.windll.winmm.timeEndPeriod(1)
            except Exception as e:
                logger.warning(f"恢复Windows计时器精度失败: {e}")


class RealtimeFrameHandler:
    """
    实时帧处理器 - 用于摄像头/RTSP流

    特性:
    - 最新帧优先,不使用sleep控制速度
    - 自动丢帧以降低延迟
    - 使用真实时间戳作为pts
    - 尽快处理和发送帧

    使用场景:
    - USB摄像头
    - RTSP网络摄像头
    - 实时监控场景
    """

    def __init__(self, max_queue_size: int = 1):
        """
        初始化实时帧处理器

        Args:
            max_queue_size: 帧队列大小(默认1,只保留最新帧)
        """
        self.frame_queue = Queue(maxsize=max_queue_size)
        self.last_frame_time: Optional[float] = None
        self.dropped_frames = 0

    def add_frame(self, frame: cv2.Mat) -> bool:
        """
        添加新帧到队列(非阻塞)

        如果队列已满,丢弃最老的帧

        Args:
            frame: OpenCV帧(BGR格式)

        Returns:
            是否成功添加(队列未满)
        """
        if self.frame_queue.full():
            # 丢弃旧帧
            try:
                self.frame_queue.get_nowait()
                self.dropped_frames += 1
            except Empty:
                pass

        try:
            self.frame_queue.put_nowait(frame)
            return True
        except Exception as e:
            logger.warning(f"添加帧失败: {e}")
            return False

    def get_latest_frame(self, timeout: float = 0.1) -> Optional[cv2.Mat]:
        """
        获取最新帧(阻塞,带超时)

        Args:
            timeout: 超时时间(秒)

        Returns:
            最新帧,或None(超时)
        """
        try:
            return self.frame_queue.get(timeout=timeout)
        except Empty:
            return None

    def get_frame_timestamp(self) -> float:
        """
        获取当前帧的时间戳(pts)

        使用time.time()作为真实时间戳

        Returns:
            当前Unix时间戳
        """
        return time.time()

    def get_stats(self) -> dict:
        """获取统计信息"""
        return {
            "queue_size": self.frame_queue.qsize(),
            "dropped_frames": self.dropped_frames,
            "last_frame_time": self.last_frame_time,
        }

    def reset_stats(self):
        """重置统计"""
        self.dropped_frames = 0


class FrameRateControllerFactory:
    """
    帧率控制器工厂

    根据视频源类型自动创建合适的控制器:
    - file类型 → HighPrecisionFrameController
    - camera类型 → RealtimeFrameHandler
    """

    @staticmethod
    def create(source_type: str, source_fps: Optional[float] = None):
        """
        创建帧率控制器

        Args:
            source_type: 视频源类型('file'或'camera')
            source_fps: 视频源帧率(仅file类型需要)

        Returns:
            HighPrecisionFrameController 或 RealtimeFrameHandler
        """
        if source_type == "file":
            if source_fps is None or source_fps <= 0:
                raise ValueError(f"本地视频文件需要提供有效fps: {source_fps}")

            logger.info(f"创建高精度帧率控制器,目标fps: {source_fps}")
            return HighPrecisionFrameController(target_fps=source_fps)

        elif source_type == "camera":
            logger.info("创建实时帧处理器(最新帧优先模式)")
            return RealtimeFrameHandler()

        else:
            raise ValueError(f"不支持的视频源类型: {source_type}")


# 测试代码
if __name__ == "__main__":
    import logging

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    # 测试1: 高精度帧率控制器
    print("\n=== 测试1: 高精度帧率控制器(57fps) ===")
    controller = HighPrecisionFrameController(target_fps=57.0)
    controller.start()

    start_time = time.time()
    for i in range(57):  # 运行1秒
        controller.wait_for_next_frame()
        if (i + 1) % 10 == 0:
            actual_fps = controller.get_actual_fps()
            print(f"已处理 {i + 1} 帧, 实际fps: {actual_fps:.2f}")

    elapsed = time.time() - start_time
    actual_fps = 57 / elapsed
    print(
        f"✅ 完成! 耗时: {elapsed:.3f}秒, 实际fps: {actual_fps:.2f}, 误差: {abs(actual_fps - 57.0):.2f}fps"
    )

    # 测试2: 实时帧处理器
    print("\n=== 测试2: 实时帧处理器 ===")
    handler = RealtimeFrameHandler()

    # 模拟添加帧
    import numpy as np

    for i in range(10):
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        handler.add_frame(frame)

    stats = handler.get_stats()
    print(f"✅ 队列大小: {stats['queue_size']}, 丢帧数: {stats['dropped_frames']}")
