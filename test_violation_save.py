"""
测试违规检测和保存流程
模拟Worker进程的违规检测和视频保存
"""

import sys
import os
import logging
import numpy as np
import cv2
from pathlib import Path

# 添加项目根目录到Python路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

# 配置详细日志
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def test_violation_detection_and_save():
    """测试违规检测和保存流程"""

    logger.info("="*60)
    logger.info("测试违规检测和视频保存")
    logger.info("="*60)

    # 1. 测试VideoBuffer和ViolationRecordingManager
    logger.info("\n[1/5] 初始化组件...")

    from core.video_buffer import BufferManager
    from core.violation_recording_manager import ViolationRecordingManager

    buffer_manager = BufferManager(
        buffer_duration=10,
        fps=30.0,
        output_path="data/violations",
        video_codec="H264",
        video_quality=23,
        max_buffer_size_mb=500,
        enable_ai_analysis=False
    )

    recording_manager = ViolationRecordingManager(buffer_manager=buffer_manager)

    logger.info("✅ 组件初始化完成")

    # 2. 模拟添加视频帧到缓冲区
    logger.info("\n[2/5] 添加视频帧到缓冲区...")

    fps = 30.0
    num_frames = 150  # 5秒的视频 (30fps * 5s)

    for frame_num in range(1, num_frames + 1):
        # 创建测试帧 (彩色渐变)
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        frame[:, :] = (frame_num * 2 % 256, (255 - frame_num * 2) % 256, 128)
        cv2.putText(frame, f"Frame {frame_num}", (50, 240),
                   cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)

        # 计算视频时间戳 (关键!)
        video_timestamp = frame_num / fps

        # 添加到缓冲区
        buffer_manager.add_frame(frame, video_timestamp)

        if frame_num % 30 == 0:
            logger.info(f"  已添加 {frame_num}/{num_frames} 帧 (timestamp={video_timestamp:.2f}s)")

    logger.info(f"✅ 已添加 {num_frames} 帧到缓冲区")

    # 3. 检查缓冲区状态
    logger.info("\n[3/5] 检查缓冲区状态...")
    buffer_status = buffer_manager.get_buffer_status()
    logger.info(f"  缓冲区帧数: {buffer_status.get('frame_count', 0)}")
    logger.info(f"  内存占用: {buffer_status.get('size_mb', 0):.2f} MB")
    logger.info(f"  使用率: {buffer_status.get('usage_percent', 0):.1f}%")

    # 4. 模拟违规检测
    logger.info("\n[4/5] 模拟违规检测...")

    # 在第3秒触发违规
    violation_timestamp = 3.0
    current_timestamp = 5.0

    logger.info(f"  违规时间戳: {violation_timestamp}s")
    logger.info(f"  当前时间戳: {current_timestamp}s")

    # 触发违规录制
    completed_task = recording_manager.on_violation_detected(
        door_id="test_door",
        violation_type="reverse_entry",
        event_timestamp=violation_timestamp,
        current_timestamp=current_timestamp
    )

    if completed_task:
        logger.info(f"✅ 违规录制任务完成: {completed_task.task_id}")
        logger.info(f"  输出路径: {completed_task.output_path}")
        logger.info(f"  违规次数: {completed_task.violation_count}")
    else:
        logger.info("⚠️  录制任务未完成(可能还在活跃中)")

    # 5. 检查并完成任务
    logger.info("\n[5/5] 检查并完成任务...")

    # 强制完成任务
    completed_tasks = recording_manager.check_and_complete_tasks(
        current_timestamp=current_timestamp + 10.0
    )

    logger.info(f"✅ 完成 {len(completed_tasks)} 个录制任务")

    for task in completed_tasks:
        logger.info(f"  任务ID: {task.task_id}")
        logger.info(f"  输出路径: {task.output_path}")
        logger.info(f"  违规类型: {task.get_primary_violation_type()}")
        logger.info(f"  违规次数: {task.violation_count}")

        # 等待异步保存完成(最多等待5秒)
        if task.output_path:
            import time
            max_wait = 5.0
            wait_interval = 0.5  # 增加检查间隔
            waited = 0.0
            file_ready = False

            while waited < max_wait:
                if os.path.exists(task.output_path):
                    # 检查文件大小是否稳定(确保写入完成)
                    try:
                        size1 = os.path.getsize(task.output_path)
                        if size1 > 0:  # 文件大小大于0,认为已准备好
                            time.sleep(0.5)  # 再等待0.5秒确保写入完成
                            size2 = os.path.getsize(task.output_path)
                            if size1 <= size2:  # 文件大小稳定或增加
                                file_ready = True
                                break
                    except:
                        pass
                time.sleep(wait_interval)
                waited += wait_interval

            # 检查文件是否存在
            if file_ready and os.path.exists(task.output_path):
                file_size = os.path.getsize(task.output_path) / (1024 * 1024)
                logger.info(f"  ✅ 文件已创建: {os.path.basename(task.output_path)} ({file_size:.2f} MB)")
            else:
                logger.error(f"  ❌ 文件未创建或未完成: {task.output_path} (等待{waited:.1f}秒后超时)")

    # 6. 检查最终结果
    logger.info("\n" + "="*60)
    logger.info("测试结果")
    logger.info("="*60)

    violation_files = list(Path("data/violations").glob("*.mp4"))
    if violation_files:
        logger.info(f"✅ 成功! 发现 {len(violation_files)} 个违规视频文件:")
        for f in violation_files:
            file_size = f.stat().st_size / (1024 * 1024)
            logger.info(f"  - {f.name} ({file_size:.2f} MB)")
        return True
    else:
        logger.error("❌ 失败! 没有生成违规视频文件")
        logger.error("\n可能的原因:")
        logger.error("1. 缓冲区中没有匹配时间戳的帧")
        logger.error("2. 视频保存失败(编码问题)")
        logger.error("3. 输出路径配置错误")
        return False


if __name__ == "__main__":
    try:
        success = test_violation_detection_and_save()
        sys.exit(0 if success else 1)
    except Exception as e:
        logger.error(f"❌ 测试失败: {e}", exc_info=True)
        sys.exit(1)
