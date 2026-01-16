"""
测试视频流是否正常工作
"""
import cv2
import numpy as np
import time

def test_video_stream():
    """测试视频流"""
    print("测试视频流读取...")

    # 尝试读取视频流
    url = "http://localhost:8080/api/channel/channel_1/video_feed"

    print(f"正在连接: {url}")

    cap = cv2.VideoCapture(url)

    if not cap.isOpened():
        print("❌ 无法打开视频流")
        return False

    print("✅ 视频流已打开")

    # 读取几帧
    frame_count = 0
    start_time = time.time()

    while frame_count < 30:
        ret, frame = cap.read()

        if not ret:
            print(f"❌ 读取第 {frame_count} 帧失败")
            break

        frame_count += 1

        if frame_count % 10 == 0:
            print(f"✅ 已读取 {frame_count} 帧, 形状: {frame.shape}")

        # 显示帧
        cv2.imshow('Test Stream', frame)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    elapsed = time.time() - start_time
    fps = frame_count / elapsed if elapsed > 0 else 0

    print(f"\n✅ 测试完成:")
    print(f"   总帧数: {frame_count}")
    print(f"   用时: {elapsed:.2f}秒")
    print(f"   FPS: {fps:.2f}")

    cap.release()
    cv2.destroyAllWindows()

    return frame_count > 0

if __name__ == "__main__":
    test_video_stream()
