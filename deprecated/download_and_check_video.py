"""
下载并验证MinIO中的视频
"""

import logging
import os

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)


def download_and_check_video():
    """下载视频并检查内容"""
    logger.info("=" * 60)
    logger.info("下载并验证MinIO中的视频")
    logger.info("=" * 60)

    try:
        from storage.minio_storage import MinIOStorageManager

        # 连接MinIO
        minio_manager = MinIOStorageManager(
            endpoint='localhost:9000',
            access_key='admin',
            secret_key='adminpassword',
            bucket_name='violations',
            secure=False
        )

        if not minio_manager.connect():
            logger.error("❌ MinIO连接失败")
            return False

        # 列出channel_1的视频
        logger.info("\n查找channel_1的视频...")
        objects = minio_manager._client.list_objects('violations', recursive=True, prefix='channel_1/')

        video_files = []
        for obj in objects:
            if obj.object_name.endswith('.mp4'):
                video_files.append(obj.object_name)
                logger.info(f"  📄 {obj.object_name} ({obj.size} bytes)")

        if not video_files:
            logger.warning("⚠️ 未找到视频文件")
            return False

        # 下载最新的视频
        latest_video = video_files[-1]
        logger.info(f"\n下载视频: {latest_video}")

        download_path = f"data/violations/{os.path.basename(latest_video)}"
        os.makedirs("data/violations", exist_ok=True)

        minio_manager._client.fget_object(
            bucket_name='violations',
            object_name=latest_video,
            file_path=download_path
        )

        logger.info(f"✅ 视频已下载: {download_path}")

        # 检查视频文件
        import cv2
        cap = cv2.VideoCapture(download_path)

        if not cap.isOpened():
            logger.error("❌ 无法打开下载的视频")
            return False

        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

        logger.info(f"\n视频信息:")
        logger.info(f"  帧数: {frame_count}")
        logger.info(f"  帧率: {fps}")
        logger.info(f"  分辨率: {width}x{height}")

        # 读取第一帧并检查
        ret, frame = cap.read()
        if ret:
            logger.info(f"  第一帧形状: {frame.shape}")
            logger.info(f"  第一帧数据类型: {frame.dtype}")

            # 检查帧是否全黑
            if frame.sum() == 0:
                logger.warning("⚠️ 第一帧全黑!")
            else:
                avg_pixel = frame.mean()
                logger.info(f"  第一帧平均像素值: {avg_pixel:.2f}")

                if avg_pixel > 10:
                    logger.info("✅ 视频内容正常!")
                else:
                    logger.warning("⚠️ 视频内容可能异常")

        cap.release()

        logger.info("\n" + "=" * 60)
        logger.info("🎉 视频验证完成!")
        logger.info("=" * 60)
        logger.info(f"\n可以使用播放器查看视频:")
        logger.info(f"  {download_path}")

        return True

    except Exception as e:
        logger.error(f"❌ 验证失败: {e}", exc_info=True)
        return False


if __name__ == "__main__":
    import sys

    success = download_and_check_video()

    if success:
        sys.exit(0)
    else:
        sys.exit(1)
