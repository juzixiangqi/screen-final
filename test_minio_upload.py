"""
测试MinIO连接和上传功能
用于验证MinIO配置是否正确
"""

import os
import sys
import logging
import numpy as np
import cv2
from pathlib import Path

# 添加项目根目录到Python路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def create_test_video(output_path: str, duration_sec: float = 2.0, fps: int = 30) -> bool:
    """创建测试视频文件"""
    try:
        width, height = 640, 480
        fourcc = cv2.VideoWriter_fourcc(*'mp4v')

        out = cv2.VideoCapture(output_path, fourcc, fps, (width, height))

        # 如果VideoWriter构造失败，尝试使用imageio
        if not out.isOpened():
            logger.info("OpenCV VideoWriter失败，尝试使用imageio...")
            import imageio.v3 as iio

            frames = []
            for i in range(int(duration_sec * fps)):
                # 创建彩色渐变帧
                frame = np.zeros((height, width, 3), dtype=np.uint8)
                frame[:, :] = (i * 5 % 256, (255 - i * 5) % 256, 128)
                cv2.putText(frame, f"Test Frame {i}", (50, 240),
                           cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
                frames.append(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))

            # BGR转RGB
            iio.imwrite(output_path, frames, fps=fps, codec='libx264', plugin='pyav')
            logger.info(f"✅ 测试视频已创建(imageio): {output_path}")
            return True

        # 使用OpenCV创建视频
        for i in range(int(duration_sec * fps)):
            frame = np.zeros((height, width, 3), dtype=np.uint8)
            frame[:, :] = (i * 5 % 256, (255 - i * 5) % 256, 128)
            cv2.putText(frame, f"Test Frame {i}", (50, 240),
                       cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
            out.write(frame)

        out.release()
        logger.info(f"✅ 测试视频已创建(OpenCV): {output_path}")
        return True

    except Exception as e:
        logger.error(f"❌ 创建测试视频失败: {e}", exc_info=True)
        return False


def test_minio_connection():
    """测试MinIO连接"""
    try:
        from config.multi_channel_config_manager import MultiChannelConfigManager
        from storage.minio_storage import MinIOStorageManager

        # 加载配置
        config_manager = MultiChannelConfigManager()
        config = config_manager.load_config()

        # 获取MinIO配置
        endpoint = config.common.minio_endpoint
        access_key = config.common.minio_access_key
        secret_key = config.common.minio_secret_key
        bucket_name = config.common.minio_bucket_name
        secure = config.common.minio_secure

        logger.info(f"MinIO配置:")
        logger.info(f"  Endpoint: {endpoint}")
        logger.info(f"  Access Key: {access_key}")
        logger.info(f"  Bucket: {bucket_name}")
        logger.info(f"  Secure: {secure}")

        # 创建MinIO管理器
        minio_manager = MinIOStorageManager(
            endpoint=endpoint,
            access_key=access_key,
            secret_key=secret_key,
            bucket_name=bucket_name,
            secure=secure
        )

        # 连接MinIO
        logger.info("\n" + "="*60)
        logger.info("测试MinIO连接...")
        logger.info("="*60)

        if not minio_manager.connect():
            logger.error("❌ MinIO连接失败!")
            logger.error("\n请检查:")
            logger.error("1. MinIO服务是否已启动")
            logger.error("2. endpoint配置是否正确")
            logger.error("3. access_key和secret_key是否正确")
            return False

        logger.info("✅ MinIO连接成功!")

        # 创建测试视频
        logger.info("\n" + "="*60)
        logger.info("创建测试视频...")
        logger.info("="*60)

        test_video_path = "test_violation_video.mp4"
        if not create_test_video(test_video_path):
            logger.error("❌ 创建测试视频失败")
            return False

        # 上传测试视频
        logger.info("\n" + "="*60)
        logger.info("测试MinIO上传...")
        logger.info("="*60)

        # 读取视频帧
        cap = cv2.VideoCapture(test_video_path)
        frames = []
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            frames.append(frame)
        cap.release()

        logger.info(f"从测试视频读取到 {len(frames)} 帧")

        # 上传到MinIO
        metadata = {
            'channel_id': 'test_channel',
            'door_id': 'test_door',
            'violation_type': 'test'
        }

        object_name = minio_manager.upload_violation_video(
            frames=frames,
            fps=30.0,
            metadata=metadata
        )

        if not object_name:
            logger.error("❌ 上传到MinIO失败!")
            return False

        logger.info(f"✅ 上传成功! 对象名: {object_name}")

        # 生成预签名URL
        logger.info("\n" + "="*60)
        logger.info("生成预签名URL...")
        logger.info("="*60)

        presigned_url = minio_manager.get_presigned_url(object_name, expires=3600)
        if presigned_url:
            logger.info(f"✅ 预签名URL(1小时有效期):")
            logger.info(f"   {presigned_url}")
        else:
            logger.warning("⚠️ 生成预签名URL失败")

        # 清理测试文件
        try:
            os.unlink(test_video_path)
            logger.info(f"\n✅ 测试文件已清理: {test_video_path}")
        except Exception as e:
            logger.warning(f"⚠️ 清理测试文件失败: {e}")

        logger.info("\n" + "="*60)
        logger.info("🎉 所有测试通过!")
        logger.info("="*60)

        return True

    except Exception as e:
        logger.error(f"❌ 测试失败: {e}", exc_info=True)
        return False


if __name__ == "__main__":
    print("="*60)
    print("MinIO连接和上传测试")
    print("="*60)
    print()

    success = test_minio_connection()

    sys.exit(0 if success else 1)
