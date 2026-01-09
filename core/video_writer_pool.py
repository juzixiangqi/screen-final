"""
视频写入线程池管理器
实现线程池预热机制,避免首次保存视频时的卡顿
"""

import logging
import threading
import time
import cv2
import numpy as np
from concurrent.futures import ThreadPoolExecutor


logger = logging.getLogger(__name__)


class VideoWriterPool:
    """视频写入线程池管理器"""

    def __init__(self, max_workers: int = 4):
        """
        初始化视频写入线程池

        Args:
            max_workers: 线程池最大工作线程数
        """
        self.executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="video_writer")
        self._warmed_up = False
        self._lock = threading.Lock()

    def warm_up(self, test_frames: int = 3) -> bool:
        """
        预热线程池 - 提前触发OpenCV/FFmpeg初始化

        Args:
            test_frames: 测试帧数量

        Returns:
            是否预热成功
        """
        with self._lock:
            if self._warmed_up:
                logger.info("线程池已经预热过,跳过")
                return True

            logger.info("开始预热视频写入线程池...")

            def _warmup_task():
                """内部预热任务"""
                try:
                    # 创建临时测试帧
                    test_frame = np.zeros((480, 640, 3), dtype=np.uint8)

                    # 创建临时文件
                    import tempfile
                    with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as tmp:
                        tmp_path = tmp.name

                    # 实例化VideoWriter并写入少量帧
                    fourcc = cv2.VideoWriter_fourcc(*'avc1')
                    writer = cv2.VideoWriter(tmp_path, fourcc, 10.0, (640, 480))

                    for i in range(test_frames):
                        # 在帧上写入帧号
                        frame = test_frame.copy()
                        cv2.putText(frame, f"Warmup {i+1}", (10, 50),
                                   cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
                        writer.write(frame)

                    writer.release()

                    # 删除临时文件
                    import os
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)

                    logger.info(f"预热任务完成,已写入 {test_frames} 个测试帧")
                    return True

                except Exception as e:
                    logger.error(f"预热任务失败: {e}")
                    return False

            try:
                # 提交预热任务并等待完成
                future = self.executor.submit(_warmup_task)
                success = future.result(timeout=10)  # 10秒超时

                if success:
                    self._warmed_up = True
                    logger.info("视频写入线程池预热成功 ✓")
                else:
                    logger.warning("视频写入线程池预热失败")

                return success

            except Exception as e:
                logger.error(f"线程池预热异常: {e}")
                return False

    def submit_save_task(self, save_func, *args, **kwargs):
        """
        提交视频保存任务到线程池

        Args:
            save_func: 保存函数
            *args: 位置参数
            **kwargs: 关键字参数

        Returns:
            Future对象
        """
        if not self._warmed_up:
            logger.warning("线程池尚未预热,可能导致首次保存卡顿")

        return self.executor.submit(save_func, *args, **kwargs)

    def is_warmed_up(self) -> bool:
        """检查是否已预热"""
        return self._warmed_up

    def shutdown(self, wait: bool = True) -> None:
        """
        关闭线程池

        Args:
            wait: 是否等待所有任务完成
        """
        logger.info("关闭视频写入线程池...")
        self.executor.shutdown(wait=wait)
