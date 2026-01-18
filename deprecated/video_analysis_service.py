"""
违规视频AI分析服务
功能：对违规视频进行二次AI分析确认，区分真实违规和误报

工作流程：
1. 监听violations目录下新增的视频
2. 调用AI视觉模型分析视频内容
3. 根据分析结果移动到对应目录：
   - violations_confirmed/: 确认的违规
   - violations_false_positive/: 误报
"""

import os
import shutil
import logging
import threading
import queue
import time
from typing import Optional, Dict, Any
from pathlib import Path

logger = logging.getLogger(__name__)


class VideoAnalysisService:
    """
    违规视频AI分析服务
    
    使用后台线程异步处理视频分析，避免阻塞主流程
    """
    
    def __init__(self, 
                 violations_dir: str = "data/violations",
                 confirmed_dir: str = "data/violations_confirmed",
                 false_positive_dir: str = "data/violations_false_positive",
                 num_frames: int = 5,
                 auto_start: bool = True):
        """
        初始化分析服务
        
        Args:
            violations_dir: 待分析的违规视频目录
            confirmed_dir: 确认违规的视频目录
            false_positive_dir: 误报视频目录
            num_frames: 分析时提取的帧数
            auto_start: 是否自动启动后台处理线程
        """
        self.violations_dir = violations_dir
        self.confirmed_dir = confirmed_dir
        self.false_positive_dir = false_positive_dir
        self.num_frames = num_frames
        
        # 创建目录
        self._ensure_directories()
        
        # 任务队列
        self._analysis_queue: queue.Queue = queue.Queue()
        
        # 后台线程控制
        self._running = False
        self._worker_thread: Optional[threading.Thread] = None
        
        # 分析统计
        self.stats = {
            'total_analyzed': 0,
            'confirmed': 0,
            'false_positive': 0,
            'failed': 0
        }
        
        if auto_start:
            self.start()
    
    def _ensure_directories(self) -> None:
        """确保所有必要的目录存在"""
        for dir_path in [self.violations_dir, self.confirmed_dir, self.false_positive_dir]:
            os.makedirs(dir_path, exist_ok=True)
            logger.debug(f"确保目录存在: {dir_path}")
    
    def start(self) -> None:
        """启动后台分析线程"""
        if self._running:
            logger.warning("分析服务已在运行")
            return
        
        self._running = True
        self._worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker_thread.start()
        logger.info("视频分析服务已启动")
    
    def stop(self) -> None:
        """停止后台分析线程"""
        self._running = False
        # 放入一个None来唤醒阻塞的线程
        self._analysis_queue.put(None)
        if self._worker_thread:
            self._worker_thread.join(timeout=5)
        logger.info("视频分析服务已停止")
    
    def submit_video(self, video_path: str, violation_type: str = "unknown") -> None:
        """
        提交视频到分析队列
        
        Args:
            video_path: 视频文件路径
            violation_type: 违规类型（用于日志记录）
        """
        if not os.path.exists(video_path):
            logger.warning(f"视频文件不存在: {video_path}")
            return
        
        task = {
            'video_path': video_path,
            'violation_type': violation_type,
            'submit_time': time.time()
        }
        self._analysis_queue.put(task)
        logger.info(f"提交视频到分析队列: {os.path.basename(video_path)}")
    
    def _worker_loop(self) -> None:
        """后台工作线程主循环"""
        logger.info("分析工作线程启动")
        
        while self._running:
            try:
                # 从队列获取任务（阻塞等待）
                task = self._analysis_queue.get(timeout=1.0)
                
                if task is None:
                    # 收到停止信号
                    break
                
                # 处理分析任务
                self._process_task(task)
                
            except queue.Empty:
                # 队列为空，继续等待
                continue
            except Exception as e:
                logger.error(f"分析线程错误: {e}")
        
        logger.info("分析工作线程退出")
    
    def _process_task(self, task: Dict[str, Any]) -> None:
        """
        处理单个分析任务
        
        Args:
            task: 任务字典，包含video_path和violation_type
        """
        video_path = task['video_path']
        violation_type = task['violation_type']
        video_name = os.path.basename(video_path)
        
        logger.info(f"开始分析视频: {video_name}")
        
        try:
            # 调用AI分析
            is_violation, analysis_result = self._analyze_video(video_path)
            
            self.stats['total_analyzed'] += 1
            
            # 根据结果移动视频
            if is_violation:
                self._move_to_confirmed(video_path, analysis_result)
                self.stats['confirmed'] += 1
                logger.info(f"视频确认违规: {video_name}")
            else:
                self._move_to_false_positive(video_path, analysis_result)
                self.stats['false_positive'] += 1
                logger.info(f"视频判定为误报: {video_name}")
                
        except Exception as e:
            logger.error(f"分析视频失败 {video_name}: {e}")
            self.stats['failed'] += 1
    
    def _analyze_video(self, video_path: str) -> tuple:
        """
        调用AI分析视频
        
        Args:
            video_path: 视频文件路径
            
        Returns:
            (is_violation: bool, analysis_result: str)
        """
        try:
            # 导入视频分析模块
            from utils.video_analyzer import analyze_video_sync
            
            # 调用分析
            result = analyze_video_sync(
                video_path=video_path,
                num_frames=self.num_frames,
                save_frames=False,
                custom_prompt=self._get_analysis_prompt()
            )
            
            analysis_text = result.get('analysis_result', '')
            
            # 判断是否为违规
            # 如果包含"无异常"则认为是误报
            is_violation = "无异常" not in analysis_text
            
            return is_violation, analysis_text
            
        except Exception as e:
            logger.error(f"AI分析失败: {e}")
            # 分析失败时默认保留为违规
            return True, f"分析失败: {e}"
    
    def _get_analysis_prompt(self) -> str:
        """获取分析提示词"""
        return """
你是一个安全监控人员，正在分析监控视频画面，

[分析要求]
请仔细观察画面中是否存在以下异常情况：
- 有人在画面中

[输出格式要求]
如果没有明显异常情况，请直接输出：无异常状况。
如果发现异常行为，请输出：请注意，发现xx情况。（xx为具体的异常情况）
输出要简洁，直接描述发现的问题。
"""
    
    def _move_to_confirmed(self, video_path: str, analysis_result: str) -> None:
        """
        将视频移动到确认违规目录
        
        Args:
            video_path: 源视频路径
            analysis_result: 分析结果文本
        """
        video_name = os.path.basename(video_path)
        dest_path = os.path.join(self.confirmed_dir, video_name)
        
        # 移动视频
        shutil.move(video_path, dest_path)
        
        # 提取违规发生时间（从文件名解析）
        violation_time = self._extract_violation_time(video_name)
        
        # 追加到统一的分析日志文件
        self._append_to_analysis_log(
            video_name=video_name,
            status="确认违规",
            violation_time=violation_time,
            analysis_result=analysis_result
        )
    
    def _move_to_false_positive(self, video_path: str, analysis_result: str) -> None:
        """
        将视频移动到误报目录
        
        Args:
            video_path: 源视频路径
            analysis_result: 分析结果文本
        """
        video_name = os.path.basename(video_path)
        dest_path = os.path.join(self.false_positive_dir, video_name)
        
        # 移动视频
        shutil.move(video_path, dest_path)
        
        # 提取违规发生时间（从文件名解析）
        violation_time = self._extract_violation_time(video_name)
        
        # 追加到统一的分析日志文件
        self._append_to_analysis_log(
            video_name=video_name,
            status="误报",
            violation_time=violation_time,
            analysis_result=analysis_result
        )
    
    def _extract_violation_time(self, video_name: str) -> str:
        """
        从视频文件名提取违规发生时间
        
        文件名格式: PA_global_20251229_173757_062.mp4
        提取结果: 2025-12-29 17:37:57
        
        Args:
            video_name: 视频文件名
            
        Returns:
            格式化的时间字符串
        """
        try:
            # 文件名格式: XX_YY_YYYYMMDD_HHMMSS_mmm.mp4
            # 例如: PA_global_20251229_173757_062.mp4
            parts = video_name.replace('.mp4', '').split('_')
            if len(parts) >= 4:
                date_str = parts[-3]  # 20251229
                time_str = parts[-2]  # 173757
                
                # 解析日期时间
                year = date_str[0:4]
                month = date_str[4:6]
                day = date_str[6:8]
                hour = time_str[0:2]
                minute = time_str[2:4]
                second = time_str[4:6]
                
                return f"{year}-{month}-{day} {hour}:{minute}:{second}"
        except Exception:
            pass
        
        return "未知"
    
    def _append_to_analysis_log(self, video_name: str, status: str, 
                                 violation_time: str, analysis_result: str) -> None:
        """
        追加分析结果到统一的日志文件
        
        Args:
            video_name: 视频文件名
            status: 分析状态（确认违规/误报）
            violation_time: 违规发生时间
            analysis_result: AI分析结果
        """
        # 日志文件保存在data目录下
        log_path = os.path.join(os.path.dirname(self.violations_dir), "analysis_log.txt")
        
        # 追加写入
        with open(log_path, 'a', encoding='utf-8') as f:
            f.write("="*60 + "\n")
            f.write(f"视频文件: {video_name}\n")
            f.write(f"违规时间: {violation_time}\n")
            f.write(f"分析状态: {status}\n")
            f.write(f"分析时间: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"分析结果: {analysis_result.strip()}\n")
            f.write("="*60 + "\n\n")
        
        logger.debug(f"分析结果已记录到: {log_path}")
    
    def get_stats(self) -> Dict[str, int]:
        """获取分析统计信息"""
        return self.stats.copy()
    
    def get_queue_size(self) -> int:
        """获取待分析队列大小"""
        return self._analysis_queue.qsize()
    
    def analyze_existing_videos(self) -> int:
        """
        分析violations目录下已存在的视频
        
        Returns:
            提交的视频数量
        """
        count = 0
        violations_path = Path(self.violations_dir)
        
        for video_file in violations_path.glob("*.mp4"):
            self.submit_video(str(video_file))
            count += 1
        
        logger.info(f"已提交 {count} 个现有视频到分析队列")
        return count


# 全局实例（延迟初始化）
_analysis_service: Optional[VideoAnalysisService] = None


def get_analysis_service(num_frames: int = None) -> VideoAnalysisService:
    """
    获取全局分析服务实例

    Args:
        num_frames: AI分析提取帧数，传入时将更新配置
    """
    global _analysis_service

    if _analysis_service is None:
        # 尝试从多通道配置文件读取参数
        frames = num_frames or 5

        try:
            from config.multi_channel_config_manager import MultiChannelConfigManager
            config_manager = MultiChannelConfigManager()
            if config_manager.config_exists():
                config = config_manager.load_config()
                frames = config.common.ai_analysis_frames if hasattr(config.common, 'ai_analysis_frames') else 5
        except Exception as e:
            logger.debug(f"读取配置失败，使用默认值: {e}")

        _analysis_service = VideoAnalysisService(
            num_frames=frames,
            auto_start=True
        )
    elif num_frames is not None:
        # 更新帧数配置
        _analysis_service.num_frames = num_frames

    return _analysis_service


def submit_video_for_analysis(video_path: str, violation_type: str = "unknown") -> None:
    """
    便捷函数：提交视频到分析队列
    
    Args:
        video_path: 视频文件路径
        violation_type: 违规类型
    """
    service = get_analysis_service()
    service.submit_video(video_path, violation_type)
