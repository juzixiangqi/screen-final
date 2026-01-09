"""
WebRTC视频流Track
实现aiortc的VideoStreamTrack,用于YOLO检测视频流推流
"""

import asyncio
import logging
import time
from typing import Optional
import numpy as np
import cv2
from av import VideoFrame
from aiortc import MediaStreamTrack


logger = logging.getLogger(__name__)


class AsyncFrameSource:
    """
    异步帧数据源

    连接视频处理(同步)和WebRTC推流(异步)
    使用asyncio.Queue实现线程安全的帧传递
    """

    def __init__(self, max_size: int = 1):
        """
        初始化异步帧源

        Args:
            max_size: 队列大小(默认1,只保留最新帧)
        """
        self.queue = asyncio.Queue(maxsize=max_size)
        self.frame_count = 0
        self.dropped_frames = 0

    async def put_frame(self, frame: np.ndarray):
        """
        放入新帧(异步)

        如果队列已满,丢弃最老的帧

        Args:
            frame: OpenCV帧(BGR格式)
        """
        if self.queue.full():
            # 丢弃旧帧
            try:
                self.queue.get_nowait()
                self.dropped_frames += 1
            except asyncio.QueueEmpty:
                pass

        await self.queue.put(frame)
        self.frame_count += 1

    async def get_frame(self) -> Optional[np.ndarray]:
        """
        获取最新帧(异步)

        Returns:
            最新帧,或None(队列为空)
        """
        try:
            return await asyncio.wait_for(self.queue.get(), timeout=0.1)
        except asyncio.TimeoutError:
            return None

    def get_stats(self) -> dict:
        """获取统计信息"""
        return {
            'queue_size': self.queue.qsize(),
            'frame_count': self.frame_count,
            'dropped_frames': self.dropped_frames
        }

    def reset_stats(self):
        """重置统计"""
        self.frame_count = 0
        self.dropped_frames = 0


class YOLOVideoStreamTrack(MediaStreamTrack):
    """
    YOLO检测视频流Track - WebRTC

    功能:
    - 实现aiortc.MediaStreamTrack接口
    - 从AsyncFrameSource获取标注后的帧
    - 转换为VideoFrame格式
    - 自动管理pts(显示时间戳)
    - 支持动态帧率(WebRTC会根据pts自动调整)

    使用示例:
        frame_source = AsyncFrameSource()
        track = YOLOVideoStreamTrack(channel_id="channel_1", frame_source=frame_source)

        # 在视频处理循环中
        while True:
            frame = process_frame()  # YOLO检测+标注
            await frame_source.put_frame(frame)

        # WebRTC会自动调用track.recv()获取帧
    """

    kind = "video"

    def __init__(self, channel_id: str, frame_source: AsyncFrameSource, fps: float = 30.0):
        """
        初始化VideoStreamTrack

        Args:
            channel_id: 通道ID
            frame_source: 异步帧数据源
            fps: 目标帧率(用于计算pts)
        """
        super().__init__()
        self.channel_id = channel_id
        self.frame_source = frame_source
        self.fps = fps

        # PTS管理
        self._pts = 0
        self._timestamp_base = 0
        self._start_time = time.time()
        self._frame_count = 0

        # 时间基: 通常为1/90000(90kHz时钟)
        self._time_base = fractions.Fraction(1, 90000)

        logger.info(f"YOLOVideoStreamTrack初始化: channel={channel_id}, fps={fps}")

    async def recv(self) -> VideoFrame:
        """
        WebRTC接收帧的回调(协程)

        aiortc会在适当时机调用此方法获取下一帧

        Returns:
            VideoFrame对象,包含BGR24格式的视频帧和pts

        Raises:
            MediaStreamError: 如果无法获取帧
        """
        self._timestamp_base = self._timestamp_base + int(90000 / self.fps)

        # 从帧源获取最新帧
        frame = await self.frame_source.get_frame()

        if frame is None:
            # 没有新帧,返回黑屏
            logger.warning(f"Channel {self.channel_id}: 无可用帧,返回黑屏")
            frame = np.zeros((480, 640, 3), dtype=np.uint8)

        # 转换为VideoFrame
        video_frame = VideoFrame.from_ndarray(frame, format="bgr24")
        video_frame.pts = self._pts
        video_frame.time_base = self._time_base

        # 更新PTS
        self._pts += 90000 // self.fps  # 假设90kHz时钟
        self._frame_count += 1

        # 定期输出统计
        if self._frame_count % 100 == 0:
            elapsed = time.time() - self._start_time
            actual_fps = self._frame_count / elapsed
            stats = self.frame_source.get_stats()
            logger.info(
                f"Channel {self.channel_id}: "
                f"已发送{self._frame_count}帧, "
                f"实际fps={actual_fps:.2f}, "
                f"队列={stats['queue_size']}, "
                f"丢帧={stats['dropped_frames']}"
            )

        return video_frame

    def get_stats(self) -> dict:
        """获取Track统计信息"""
        elapsed = time.time() - self._start_time
        return {
            'channel_id': self.channel_id,
            'fps': self.fps,
            'frame_count': self._frame_count,
            'elapsed_seconds': elapsed,
            'actual_fps': self._frame_count / elapsed if elapsed > 0 else 0,
            'pts': self._pts
        }


import fractions


class FrameRateConverter:
    """
    帧率转换器

    用于将视频从原始帧率转换为目标帧率
    通过跳帧或重复帧实现
    """

    def __init__(self, source_fps: float, target_fps: float):
        """
        初始化帧率转换器

        Args:
            source_fps: 源帧率
            target_fps: 目标帧率
        """
        self.source_fps = source_fps
        self.target_fps = target_fps
        self.ratio = target_fps / source_fps
        self.frame_counter = 0

    def should_skip_frame(self) -> bool:
        """
        判断是否应该跳过当前帧

        Returns:
            True表示跳过,False表示保留
        """
        if self.ratio >= 1.0:
            # 需要插帧(目标帧率>源帧率)
            # 这里简单处理:每帧都发送,由接收端处理
            return False
        else:
            # 需要跳帧(目标帧率<源帧率)
            # 例如: 57fps -> 30fps, ratio=0.526, 约每2帧跳1帧
            threshold = int(1.0 / self.ratio)
            should_skip = (self.frame_counter % threshold) != 0
            self.frame_counter += 1
            return should_skip

    def reset(self):
        """重置计数器"""
        self.frame_counter = 0


# 测试代码
if __name__ == "__main__":
    import logging

    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    async def test_frame_source():
        """测试AsyncFrameSource"""
        print("\n=== 测试AsyncFrameSource ===")

        frame_source = AsyncFrameSource()

        # 模拟生产者
        async def producer():
            for i in range(10):
                frame = np.zeros((480, 640, 3), dtype=np.uint8)
                cv2.putText(frame, f"Frame {i}", (50, 240), cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 3)
                await frame_source.put_frame(frame)
                await asyncio.sleep(0.033)  # 30fps
            print("✅ 生产者完成")

        # 模拟消费者
        async def consumer():
            for i in range(10):
                frame = await frame_source.get_frame()
                if frame is not None:
                    print(f"消费者收到帧 {i+1}")
                await asyncio.sleep(0.05)  # 稍慢一点
            print("✅ 消费者完成")

        # 并发运行
        await asyncio.gather(producer(), consumer())

        stats = frame_source.get_stats()
        print(f"统计: {stats}")

    async def test_video_track():
        """测试YOLOVideoStreamTrack"""
        print("\n=== 测试YOLOVideoStreamTrack ===")

        frame_source = AsyncFrameSource()
        track = YOLOVideoStreamTrack(channel_id="test", frame_source=frame_source, fps=30)

        # 模拟帧生产
        async def produce_frames():
            for i in range(30):  # 1秒@30fps
                frame = np.zeros((480, 640, 3), dtype=np.uint8)
                cv2.putText(frame, f"Frame {i}", (50, 240), cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 3)
                await frame_source.put_frame(frame)
                await asyncio.sleep(0.033)

        # 模拟WebRTC消费
        async def consume_frames():
            start_time = time.time()
            for i in range(30):
                video_frame = await track.recv()
                elapsed = time.time() - start_time
                print(f"收到帧 {i+1}, pts={video_frame.pts}, elapsed={elapsed:.3f}s")

        await asyncio.gather(produce_frames(), consume_frames())

        stats = track.get_stats()
        print(f"✅ Track统计: {stats}")

    # 运行测试
    asyncio.run(test_frame_source())
    asyncio.run(test_video_track())
