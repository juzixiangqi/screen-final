"""
YOLO检测层
加载YOLO模型并进行目标检测
"""

import logging
import time
from typing import List, Dict, Any, Optional, Tuple
import numpy as np
from ultralytics import YOLO
import torch


logger = logging.getLogger(__name__)


class DetectionResult:
    """检测结果数据类"""

    def __init__(
        self,
        class_id: int,
        class_name: str,
        bbox: Tuple[int, int, int, int],
        confidence: float,
        frame_timestamp: float,
        track_id: Optional[int] = None,
    ):
        """
        初始化检测结果

        Args:
            class_id: 类别ID
            class_name: 类别名称
            bbox: 边界框坐标(x1, y1, x2, y2)
            confidence: 置信度
            frame_timestamp: 帧时间戳
            track_id: 跟踪ID(由跟踪器分配)
        """
        self.class_id = class_id
        self.class_name = class_name
        self.bbox = bbox
        self.confidence = confidence
        self.frame_timestamp = frame_timestamp
        self.track_id = track_id  # 跟踪ID,初始为None,由tracker分配

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "class_id": self.class_id,
            "class_name": self.class_name,
            "bbox": self.bbox,
            "confidence": self.confidence,
            "frame_timestamp": self.frame_timestamp,
            "track_id": self.track_id,
        }

    def get_center(self) -> Tuple[int, int]:
        """获取边界框中心点"""
        x1, y1, x2, y2 = self.bbox
        return ((x1 + x2) // 2, (y1 + y2) // 2)


class YOLODetector:
    """YOLO检测器"""

    def __init__(
        self,
        model_path: str,
        class_configs: Optional[List[Dict[str, Any]]] = None,
        confidence_threshold: float = 0.5,
        default_class_confidence: float = 0.2,
        device: Optional[str] = None,
        imgsz: int = 640,
        enable_performance_logging: bool = False,
    ):
        """
        初始化YOLO检测器

        Args:
            model_path: 模型文件路径
            class_configs: 类别配置列表（可选，为空时自动从模型读取）
            confidence_threshold: 全局置信度阈值
            default_class_confidence: 默认类别置信度（自动识别时使用）
            device: 计算设备，None表示自动选择
            imgsz: 输入图像尺寸
            enable_performance_logging: 是否启用性能日志
        """
        self.model_path = model_path
        self.confidence_threshold = confidence_threshold
        self.default_class_confidence = default_class_confidence
        self.imgsz = imgsz
        self.device = device
        self.enable_performance_logging = enable_performance_logging

        # 性能统计
        self.total_detect_time = 0.0
        self.detect_count = 0

        # 自动选择设备
        if device is None:
            self.device = "cuda" if torch.cuda.is_available() else "cpu"
        else:
            self.device = device

        logger.info(f"使用设备: {self.device}, 图像尺寸: {self.imgsz}")

        # 先加载模型以获取类别信息
        self.model: Optional[YOLO] = None
        if not self.load_model():
            raise RuntimeError(f"无法加载模型: {model_path}")

        # 解析类别配置
        self._class_configs: Dict[int, Dict[str, Any]] = {}
        self._enabled_classes: set = set()

        if class_configs:
            # 使用用户提供的配置
            self._parse_user_class_configs(class_configs)
            logger.info(f"使用用户提供的类别配置，共 {len(class_configs)} 个类别")
        else:
            # 自动从模型读取类别
            self._auto_detect_class_configs()
            logger.info(f"自动从模型读取类别配置，共 {len(self._class_configs)} 个类别")

    def _parse_user_class_configs(self, class_configs: List[Dict[str, Any]]) -> None:
        """
        解析用户提供的类别配置

        Args:
            class_configs: 用户提供的类别配置列表
        """
        for config in class_configs:
            class_id = config["class_id"]
            self._class_configs[class_id] = {
                "name": config.get("name", f"class_{class_id}"),
                "confidence": config.get("confidence", self.confidence_threshold),
                "enabled": config.get("enabled", True),
            }
            if config.get("enabled", True):
                self._enabled_classes.add(class_id)

    def _auto_detect_class_configs(self) -> None:
        """
        自动从YOLO模型读取类别配置
        为每个类别生成默认配置（默认启用，置信度0.2）
        """
        if not self.model or not hasattr(self.model, "names"):
            logger.warning("模型未加载或没有names属性，无法自动识别类别")
            return

        model_names = dict(self.model.names)
        logger.info(f"从模型读取到 {len(model_names)} 个类别")

        for class_id, name in model_names.items():
            self._class_configs[class_id] = {
                "name": name,
                "confidence": self.default_class_confidence,
                "enabled": True,  # 默认全部启用
            }
            self._enabled_classes.add(class_id)

        # 显示识别的类别
        enabled_names = {
            cid: self._class_configs[cid]["name"] for cid in self._enabled_classes
        }
        logger.info(f"自动识别的类别: {enabled_names}")

    def get_class_name(self, class_id: int) -> str:
        """获取类别名称"""
        if class_id in self._class_configs:
            return self._class_configs[class_id]["name"]
        raise KeyError(f"类别ID {class_id} 未在配置中定义")

    def get_class_confidence(self, class_id: int) -> float:
        """获取类别的置信度阈值"""
        if class_id in self._class_configs:
            return self._class_configs[class_id]["confidence"]
        return self.confidence_threshold

    def get_enabled_classes(self) -> List[int]:
        """获取启用的类别ID列表"""
        return list(self._enabled_classes)

    def get_class_names_dict(self) -> Dict[int, str]:
        """获取类别名称字典(兼容旧代码)"""
        return {cid: self.get_class_name(cid) for cid in self._enabled_classes}

    def load_model(self) -> bool:
        """
        加载YOLO模型

        Returns:
            是否成功加载
        """
        try:
            logger.info(f"加载YOLO模型: {self.model_path}")
            self.model = YOLO(self.model_path)

            # 移动模型到指定设备
            if self.device == "cuda":
                self.model.to("cuda")

            # 输出模型类别信息（调试用）
            if hasattr(self.model, "names") and self.model.names:
                model_names = dict(self.model.names)
                num_classes = len(self.model.names)
                logger.info(f"模型共有 {num_classes} 个类别")
                logger.info(f"模型内置类别映射: {model_names}")

            logger.info("YOLO模型加载成功")
            return True

        except Exception as e:
            logger.error(f"加载YOLO模型失败: {e}", exc_info=True)
            return False

    def detect(
        self,
        frame: np.ndarray,
        detection_area: Optional[Tuple[int, int, int, int]] = None,
        timestamp: float = 0.0,
    ) -> List[DetectionResult]:
        """
        对视频帧进行目标检测

        Args:
            frame: 视频帧
            detection_area: 检测区域(x1, y1, x2, y2)，None表示全图检测
            timestamp: 帧时间戳

        Returns:
            检测结果列表
        """
        if self.model is None:
            logger.error("模型未加载")
            return []

        try:
            detect_start = time.time()

            # 如果指定了检测区域，裁剪图像
            roi_offset_x, roi_offset_y = 0, 0
            if detection_area is not None:
                x1, y1, x2, y2 = detection_area
                logger.debug(
                    f"[检测区域] 裁剪前帧大小: {frame.shape}, 检测区域: ({x1},{y1}) -> ({x2},{y2})"
                )
                frame = frame[y1:y2, x1:x2]
                roi_offset_x, roi_offset_y = x1, y1
                logger.debug(
                    f"[检测区域] 裁剪后帧大小: {frame.shape}, 偏移量: ({roi_offset_x},{roi_offset_y})"
                )

            # 进行检测 - 使用配置的图像尺寸
            infer_start = time.time()
            # 使用最低置信度进行YOLO推理，然后在后处理中按类别过滤
            min_confidence = (
                min(config["confidence"] for config in self._class_configs.values())
                if self._class_configs
                else self.confidence_threshold
            )

            # 注意: 不传递device参数,让模型使用已经加载的设备
            # 传递device可能会覆盖模型已设置的cuda设备
            # 使用stream=True启用异步推理模式，减少GPU-CPU同步开销
            results = self.model(
                frame,
                conf=min_confidence,  # 使用最低置信度确保所有可能的目标都被检测到
                verbose=False,
                imgsz=self.imgsz,  # 使用配置的图像尺寸
                stream=True,  # 启用流式推理模式，减少内存分配
            )
            infer_time = time.time() - infer_start

            # 解析检测结果 - 批量处理减少GPU-CPU传输次数
            parse_start = time.time()
            detections = []
            raw_detections_count = 0  # 原始检测数量统计

            for result in results:
                boxes = result.boxes
                if len(boxes) == 0:
                    logger.debug(f"[YOLO检测] 当前result无检测框")
                    continue

                raw_detections_count += len(boxes)
                logger.debug(f"[YOLO检测] 原始检测到 {len(boxes)} 个目标")

                # 批量转换到CPU，减少同步次数
                xyxy_all = boxes.xyxy.cpu().numpy()
                cls_all = boxes.cls.cpu().numpy()
                conf_all = boxes.conf.cpu().numpy()

                # 输出原始类别ID分布
                unique_cls = set(cls_all.astype(int))
                logger.debug(f"[YOLO检测] 原始类别ID分布: {unique_cls}")

                for i in range(len(boxes)):
                    x1_raw, y1_raw, x2_raw, y2_raw = xyxy_all[i]
                    x1 = int(x1_raw) + roi_offset_x
                    y1 = int(y1_raw) + roi_offset_y
                    x2 = int(x2_raw) + roi_offset_x
                    y2 = int(y2_raw) + roi_offset_y

                    class_id = int(cls_all[i])
                    confidence = float(conf_all[i])

                    # 检查类别是否启用
                    if class_id not in self._enabled_classes:
                        continue

                    # 获取该类别的置信度阈值
                    class_threshold = self.get_class_confidence(class_id)

                    # 按类别置信度过滤
                    if confidence < class_threshold:
                        continue

                    class_name = self.get_class_name(class_id)

                    logger.debug(
                        f"[YOLO检测] 目标{i}: class_id={class_id}, class_name={class_name}, confidence={confidence:.2f}, threshold={class_threshold:.2f}, bbox=({x1},{y1},{x2},{y2})"
                    )

                    detection = DetectionResult(
                        class_id=class_id,
                        class_name=class_name,
                        bbox=(x1, y1, x2, y2),
                        confidence=confidence,
                        frame_timestamp=timestamp,
                    )
                    detections.append(detection)

            parse_time = time.time() - parse_start
            total_time = time.time() - detect_start

            # 统计各类别数量
            class_counts = {}
            for det in detections:
                class_counts[det.class_name] = class_counts.get(det.class_name, 0) + 1

            # 更新性能统计
            self.total_detect_time += total_time
            self.detect_count += 1

            # 调试日志：每10次检测输出一次详细信息
            if self.detect_count % 10 == 0:
                logger.info(
                    f"[YOLO统计] 第{self.detect_count}次检测: 原始{raw_detections_count}个, 有效{len(detections)}个, "
                    f"类别分布={class_counts}, 耗时={total_time * 1000:.1f}ms"
                )

            # 性能日志
            if self.enable_performance_logging:
                avg_time = self.total_detect_time / self.detect_count
                logger.info(
                    f"[PERF] YOLO检测: 推理={infer_time * 1000:.1f}ms, 解析={parse_time * 1000:.1f}ms, "
                    f"总计={total_time * 1000:.1f}ms, 平均={avg_time * 1000:.1f}ms, 检测到{len(detections)}个目标"
                )

            return detections

        except Exception as e:
            logger.error(f"检测失败: {e}")
            import traceback

            traceback.print_exc()
            return []

    def filter_by_class(
        self, detections: List[DetectionResult], class_name: str
    ) -> List[DetectionResult]:
        """
        按类别过滤检测结果

        Args:
            detections: 检测结果列表
            class_name: 类别名称

        Returns:
            过滤后的检测结果列表
        """
        return [d for d in detections if d.class_name == class_name]

    def filter_by_area(
        self, detections: List[DetectionResult], area: Tuple[int, int, int, int]
    ) -> List[DetectionResult]:
        """
        按区域过滤检测结果（检测框与区域有交集）

        Args:
            detections: 检测结果列表
            area: 区域坐标(x1, y1, x2, y2)

        Returns:
            过滤后的检测结果列表
        """
        ax1, ay1, ax2, ay2 = area
        filtered = []

        for detection in detections:
            bx1, by1, bx2, by2 = detection.bbox

            # 检查是否有交集
            if not (bx2 < ax1 or bx1 > ax2 or by2 < ay1 or by1 > ay2):
                filtered.append(detection)

        return filtered

    def is_point_in_bbox(
        self, point: Tuple[int, int], bbox: Tuple[int, int, int, int]
    ) -> bool:
        """
        判断点是否在边界框内

        Args:
            point: 点坐标(x, y)
            bbox: 边界框(x1, y1, x2, y2)

        Returns:
            是否在边界框内
        """
        px, py = point
        x1, y1, x2, y2 = bbox
        return x1 <= px <= x2 and y1 <= py <= y2

    @staticmethod
    def get_model_classes(model_path: str) -> List[Dict[str, Any]]:
        """
        静态方法：获取YOLO模型的类别信息（无需实例化检测器）

        Args:
            model_path: 模型文件路径

        Returns:
            类别列表，每个类别包含class_id, name
        """
        try:
            # 临时加载模型
            model = YOLO(model_path)

            if not hasattr(model, "names"):
                return []

            classes = []
            for class_id, name in model.names.items():
                classes.append(
                    {
                        "class_id": class_id,
                        "name": name,
                    }
                )

            # 释放模型
            del model
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

            return classes

        except Exception as e:
            logger.error(f"获取模型类别失败: {e}")
            return []
