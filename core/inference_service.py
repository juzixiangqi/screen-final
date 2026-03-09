"""
中央推理服务
所有通道发送帧到中央推理服务进行批量YOLO检测
"""

import multiprocessing
import logging
import time
import threading
import queue
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass
import numpy as np
from collections import defaultdict

from core.detector import YOLODetector, DetectionResult


logger = logging.getLogger(__name__)


@dataclass
class InferenceRequest:
    """推理请求数据类"""

    channel_id: str
    frame: np.ndarray
    timestamp: float
    detection_area: Optional[Tuple[int, int, int, int]] = None
    request_id: str = ""

    def __post_init__(self):
        if not self.request_id:
            self.request_id = f"{self.channel_id}_{self.timestamp}_{id(self)}"


@dataclass
class InferenceResponse:
    """推理响应数据类"""

    request_id: str
    channel_id: str
    detections: List[DetectionResult]
    inference_time_ms: float
    timestamp: float


class InferenceService(multiprocessing.Process):
    """
    中央推理服务进程

    职责:
    - 统一管理YOLO模型实例(单例)
    - 接收来自所有通道的推理请求
    - 批量处理检测任务
    - 返回检测结果到各通道

    优势:
    - 减少GPU内存占用(只加载一次模型)
    - 提高GPU利用率(批量推理)
    - 简化模型更新和维护
    """

    def __init__(
        self,
        model_path: str,
        confidence_threshold: float = 0.5,
        class_configs: Optional[List[Dict[str, Any]]] = None,
        imgsz: int = 640,
        batch_size: int = 4,
        max_queue_size: int = 100,
        inference_fps: int = 30,
    ):
        """
        初始化中央推理服务

        Args:
            model_path: YOLO模型路径
            confidence_threshold: 全局置信度阈值
            class_configs: 类别配置列表
            imgsz: 输入图像尺寸
            batch_size: 批处理大小
            max_queue_size: 请求队列最大长度
            inference_fps: 目标推理帧率
        """
        super().__init__()

        self.model_path = model_path
        self.confidence_threshold = confidence_threshold
        self.class_configs = class_configs
        self.imgsz = imgsz
        self.batch_size = batch_size
        self.inference_fps = inference_fps
        self.inference_interval = 1.0 / inference_fps

        # 进程控制
        self.is_running = multiprocessing.Event()
        self.should_stop = multiprocessing.Event()
        self.daemon = True

        # 请求队列(多进程安全)
        self.request_queue = multiprocessing.Queue(maxsize=max_queue_size)

        # 响应队列字典 {channel_id: Queue}
        self.response_queues: Dict[str, multiprocessing.Queue] = {}

        # 组件
        self.detector: Optional[YOLODetector] = None

        # 统计
        self.stats = {
            "total_requests": 0,
            "total_batches": 0,
            "total_inference_time": 0.0,
            "dropped_requests": 0,
        }

        logger.info(
            f"中央推理服务初始化完成: batch_size={batch_size}, max_queue={max_queue_size}"
        )

    def run(self):
        """推理服务主循环"""
        process_name = "InferenceService"
        multiprocessing.current_process().name = process_name

        self._setup_logging()

        logger.info(f"{'=' * 60}")
        logger.info(f"中央推理服务启动")
        logger.info(f"模型: {self.model_path}")
        logger.info(f"批处理大小: {self.batch_size}")
        logger.info(f"目标帧率: {self.inference_fps} FPS")
        logger.info(f"{'=' * 60}")

        try:
            # 初始化检测器
            if not self._initialize_detector():
                logger.error("检测器初始化失败")
                return

            self.is_running.set()

            # 启动批处理循环
            self._batch_inference_loop()

        except Exception as e:
            logger.error(f"推理服务异常: {e}", exc_info=True)
        finally:
            self._cleanup()
            logger.info("中央推理服务已退出")

    def _setup_logging(self):
        """配置日志"""
        from utils.logging_config import setup_worker_logging

        setup_worker_logging("inference_service")

    def _initialize_detector(self) -> bool:
        """初始化YOLO检测器"""
        try:
            logger.info("加载YOLO模型...")
            # 初始化检测器，传递类别配置
            self.detector = YOLODetector(
                model_path=self.model_path,
                confidence_threshold=self.confidence_threshold,
                class_configs=self.class_configs,
                imgsz=self.imgsz,
                enable_performance_logging=False,  # 中央服务不记录详细性能日志
            )

            if not self.detector.load_model():
                logger.error("模型加载失败")
                return False

            logger.info("✅ YOLO模型加载成功")
            return True

        except Exception as e:
            logger.error(f"初始化检测器失败: {e}", exc_info=True)
            return False

    def _batch_inference_loop(self):
        """批处理推理循环"""
        logger.info("启动批处理推理循环")

        batch_buffer: List[InferenceRequest] = []
        last_batch_time = time.time()

        while self.is_running.is_set() and not self.should_stop.is_set():
            loop_start = time.time()

            # 1. 收集请求(非阻塞)
            try:
                while len(batch_buffer) < self.batch_size:
                    timeout = 0.001 if batch_buffer else 0.01
                    request = self.request_queue.get(timeout=timeout)

                    if request is None:  # 停止信号
                        logger.info("收到停止信号")
                        return

                    batch_buffer.append(request)
                    self.stats["total_requests"] += 1

            except queue.Empty:
                pass

            # 2. 检查是否需要处理批次
            should_process = (
                len(batch_buffer) >= self.batch_size  # 批次已满
                or (
                    batch_buffer
                    and time.time() - last_batch_time >= self.inference_interval
                )  # 超时
            )

            if should_process and batch_buffer:
                self._process_batch(batch_buffer)
                batch_buffer = []
                last_batch_time = time.time()

            # 3. 帧率控制
            elapsed = time.time() - loop_start
            sleep_time = max(0, self.inference_interval - elapsed)
            if sleep_time > 0:
                time.sleep(sleep_time)

        # 处理剩余请求
        if batch_buffer:
            self._process_batch(batch_buffer)

    def _process_batch(self, requests: List[InferenceRequest]):
        """处理一批推理请求"""
        if not requests or not self.detector:
            return

        batch_start = time.time()

        try:
            # 目前YOLOv8不支持真正的批量推理,我们逐个处理但统一管理
            # 未来可以优化为真正的批量推理
            for request in requests:
                # 执行检测
                detections = self.detector.detect(
                    frame=request.frame,
                    detection_area=request.detection_area,
                    timestamp=request.timestamp,
                )

                # 创建响应
                response = InferenceResponse(
                    request_id=request.request_id,
                    channel_id=request.channel_id,
                    detections=detections,
                    inference_time_ms=(time.time() - batch_start)
                    * 1000
                    / len(requests),
                    timestamp=time.time(),
                )

                # 发送到对应通道的响应队列
                if request.channel_id in self.response_queues:
                    try:
                        self.response_queues[request.channel_id].put_nowait(response)
                    except queue.Full:
                        logger.warning(f"响应队列已满,丢弃结果: {request.channel_id}")
                else:
                    logger.debug(f"通道响应队列不存在: {request.channel_id}")

            # 更新统计
            batch_time = time.time() - batch_start
            self.stats["total_batches"] += 1
            self.stats["total_inference_time"] += batch_time

            # 定期输出统计
            if self.stats["total_batches"] % 100 == 0:
                avg_time = (
                    self.stats["total_inference_time"] / self.stats["total_batches"]
                )
                logger.info(
                    f"[推理统计] 批次: {self.stats['total_batches']}, "
                    f"请求: {self.stats['total_requests']}, "
                    f"平均批次耗时: {avg_time * 1000:.1f}ms, "
                    f"当前批次: {len(requests)}个请求, {batch_time * 1000:.1f}ms"
                )

        except Exception as e:
            logger.error(f"批处理异常: {e}", exc_info=True)

    def submit_request(self, request: InferenceRequest) -> bool:
        """
        提交推理请求(从Worker进程调用)

        Args:
            request: 推理请求

        Returns:
            是否成功提交
        """
        try:
            self.request_queue.put_nowait(request)
            return True
        except queue.Full:
            self.stats["dropped_requests"] += 1
            logger.warning(f"请求队列已满,丢弃请求: {request.channel_id}")
            return False

    def register_channel(self, channel_id: str, response_queue: multiprocessing.Queue):
        """
        注册通道响应队列

        Args:
            channel_id: 通道ID
            response_queue: 响应队列
        """
        self.response_queues[channel_id] = response_queue
        logger.info(f"通道已注册: {channel_id}")

    def unregister_channel(self, channel_id: str):
        """注销通道"""
        if channel_id in self.response_queues:
            del self.response_queues[channel_id]
            logger.info(f"通道已注销: {channel_id}")

    def get_response_queue(self, channel_id: str) -> Optional[multiprocessing.Queue]:
        """获取通道响应队列"""
        return self.response_queues.get(channel_id)

    def stop(self):
        """停止推理服务"""
        logger.info("停止中央推理服务...")
        self.should_stop.set()
        self.is_running.clear()

        # 发送停止信号
        try:
            self.request_queue.put_nowait(None)
        except:
            pass

    def _cleanup(self):
        """清理资源"""
        logger.info("清理推理服务资源...")

        # 清空队列
        try:
            while not self.request_queue.empty():
                try:
                    self.request_queue.get_nowait()
                except:
                    break
        except:
            pass

        # 输出最终统计
        if self.stats["total_batches"] > 0:
            avg_time = self.stats["total_inference_time"] / self.stats["total_batches"]
            logger.info(
                f"[最终统计] 总批次: {self.stats['total_batches']}, "
                f"总请求: {self.stats['total_requests']}, "
                f"平均批次耗时: {avg_time * 1000:.1f}ms, "
                f"丢弃请求: {self.stats['dropped_requests']}"
            )


class InferenceClient:
    """
    推理客户端(用于Worker进程)

    每个Worker拥有一个客户端实例,用于:
    - 发送推理请求到中央服务
    - 接收检测结果
    """

    def __init__(
        self,
        channel_id: str,
        request_queue: multiprocessing.Queue,
        response_queue: multiprocessing.Queue,
        timeout: float = 5.0,
    ):
        """
        初始化推理客户端

        Args:
            channel_id: 通道ID
            request_queue: 中央服务的请求队列
            response_queue: 本通道的响应队列
            timeout: 等待超时时间(秒)
        """
        self.channel_id = channel_id
        self.request_queue = request_queue
        self.response_queue = response_queue
        self.timeout = timeout

        # 统计
        self.request_count = 0
        self.response_count = 0
        self.timeout_count = 0

    def detect(
        self,
        frame: np.ndarray,
        timestamp: float,
        detection_area: Optional[Tuple[int, int, int, int]] = None,
    ) -> List[DetectionResult]:
        """
        执行检测(同步接口)

        Args:
            frame: 视频帧
            timestamp: 时间戳
            detection_area: 检测区域

        Returns:
            检测结果列表
        """
        # 创建请求
        request = InferenceRequest(
            channel_id=self.channel_id,
            frame=frame,
            timestamp=timestamp,
            detection_area=detection_area,
        )

        # 发送请求
        try:
            self.request_queue.put_nowait(request)
            self.request_count += 1
        except queue.Full:
            logger.warning(f"请求队列已满,跳过检测: {self.channel_id}")
            return []

        # 等待响应
        try:
            response = self.response_queue.get(timeout=self.timeout)

            if response and response.request_id == request.request_id:
                self.response_count += 1
                return response.detections
            else:
                logger.warning(f"响应ID不匹配: {self.channel_id}")
                return []

        except queue.Empty:
            self.timeout_count += 1
            if self.timeout_count % 10 == 1:  # 减少日志频率
                logger.warning(f"检测超时({self.timeout}s): {self.channel_id}")
            return []

    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "channel_id": self.channel_id,
            "request_count": self.request_count,
            "response_count": self.response_count,
            "timeout_count": self.timeout_count,
            "success_rate": (self.response_count / max(self.request_count, 1) * 100),
        }


# 测试代码
if __name__ == "__main__":
    import logging

    logging.basicConfig(level=logging.INFO)

    # 创建推理服务
    service = InferenceService(
        model_path="models/yolov8s.pt", batch_size=4, inference_fps=30
    )

    # 启动服务
    service.start()

    # 模拟客户端
    import time

    time.sleep(2)

    # 停止服务
    service.stop()
    service.join(timeout=5)

    if service.is_alive():
        service.terminate()

    print("测试完成")
