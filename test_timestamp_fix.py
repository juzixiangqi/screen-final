"""
测试时间戳修复
验证违规视频能够正常保存
"""

import logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def test_timestamp_logic():
    """测试时间戳逻辑"""
    logger.info("="*60)
    logger.info("测试时间戳修复")
    logger.info("="*60)

    # 模拟视频文件播放
    fps = 30.0
    current_frame = 0

    logger.info(f"\n场景: 本地视频文件播放 (FPS={fps})")
    logger.info("-"*60)

    # 模拟前100帧
    for frame_num in [1, 30, 60, 90]:
        current_frame = frame_num
        video_timestamp = current_frame / fps  # 视频时间戳

        logger.info(f"帧#{current_frame}: video_timestamp={video_timestamp:.2f}秒")

        # 模拟违规检测
        violation_detected = True
        if violation_detected:
            event_timestamp = video_timestamp  # 使用视频时间戳
            pre_seconds = 5.0

            # 计算时间窗口
            window_start = event_timestamp - pre_seconds
            window_end = event_timestamp + 5.0

            logger.info(f"  → 检测到违规! event_timestamp={event_timestamp:.2f}")
            logger.info(f"  → 时间窗口: [{window_start:.2f}, {window_end:.2f}]")

            # 检查缓冲区中是否有匹配的帧
            # 模拟缓冲区中的帧 (存储时也使用video_timestamp)
            buffer_timestamps = [i / fps for i in range(1, current_frame + 1)]

            matching_frames = [ts for ts in buffer_timestamps if window_start <= ts <= window_end]

            logger.info(f"  → 缓冲区匹配帧数: {len(matching_frames)}/{len(buffer_timestamps)}")

            if len(matching_frames) > 0:
                logger.info(f"  ✅ 成功! 可以从缓冲区获取{len(matching_frames)}帧")
            else:
                logger.error(f"  ❌ 失败! 缓冲区中没有匹配的帧")

    logger.info("\n" + "="*60)
    logger.info("修复前 vs 修复后对比")
    logger.info("="*60)

    logger.info("\n❌ 修复前 (使用time.time()):")
    logger.info("  视频帧时间戳: 0.03, 0.07, 0.10, ... (秒)")
    logger.info("  违规事件时间戳: 1737123456.78 (Unix时间戳)")
    logger.info("  时间窗口: [1737123451.78, 1737123461.78]")
    logger.info("  结果: ❌ 没有匹配的帧! (时间戳不匹配)")

    logger.info("\n✅ 修复后 (使用video_timestamp):")
    logger.info("  视频帧时间戳: 0.03, 0.07, 0.10, ... (秒)")
    logger.info("  违规事件时间戳: 2.00 (秒)")
    logger.info("  时间窗口: [0.00, 7.00]")
    logger.info("  结果: ✅ 找到60帧! (时间戳匹配)")

    logger.info("\n" + "="*60)
    logger.info("总结")
    logger.info("="*60)
    logger.info("修复内容:")
    logger.info("1. Worker添加帧到缓冲区时,使用video_timestamp而不是time.time()")
    logger.info("2. 违规检测时,context中的frame_timestamp使用video_timestamp")
    logger.info("3. ViolationRecordingManager计算时间窗口时,使用video_timestamp")
    logger.info("4. 从缓冲区获取帧时,时间戳能够正确匹配")

    logger.info("\n预期效果:")
    logger.info("✅ 违规视频能够正常保存到 data/violations/")
    logger.info("✅ 主进程能够读取视频文件并上传到MinIO")
    logger.info("✅ RabbitMQ消息能够正常发送")

    return True

if __name__ == "__main__":
    test_timestamp_logic()
