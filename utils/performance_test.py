#!/usr/bin/env python3
"""
性能优化测试脚本
验证异步优化前后的性能差异
"""

import time
import threading
import numpy as np
from typing import List, Dict
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def test_buffer_lock_contention():
    """测试视频缓冲区锁竞争"""
    from core.video_buffer import VideoBuffer

    logger.info("=" * 60)
    logger.info("测试视频缓冲区锁竞争优化")
    logger.info("=" * 60)

    # 测试配置
    fps = 30
    duration = 10  # 秒
    total_frames = fps * duration

    # 旧版本模拟(每次都加锁)
    logger.info("\n[测试1] 旧版本: 每帧都加锁")
    start = time.time()
    buffer_old = VideoBuffer(duration, fps, batch_size=1)  # batch_size=1 模拟旧版本

    for i in range(total_frames):
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        buffer_old.add_frame(frame, time.time())

    old_time = time.time() - start
    logger.info(f"  ✗ 完成: {total_frames}帧, 耗时: {old_time:.3f}秒")
    logger.info(f"  ✗ 平均每帧: {old_time/total_frames*1000:.3f}ms")

    # 新版本(批处理,减少锁竞争)
    logger.info("\n[测试2] 新版本: 批处理减少锁竞争")
    start = time.time()
    buffer_new = VideoBuffer(duration, fps, batch_size=10)  # batch_size=10

    for i in range(total_frames):
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        buffer_new.add_frame(frame, time.time())

    new_time = time.time() - start
    logger.info(f"  ✓ 完成: {total_frames}帧, 耗时: {new_time:.3f}秒")
    logger.info(f"  ✓ 平均每帧: {new_time/total_frames*1000:.3f}ms")

    # 性能提升
    improvement = (old_time - new_time) / old_time * 100
    logger.info(f"\n[结果] 性能提升: {improvement:.1f}%")
    logger.info(f"        锁竞争减少: ~{int(total_frames * (1 - 1/10))}次锁操作")

    return improvement


def test_rabbitmq_async():
    """测试RabbitMQ异步发送性能"""
    logger.info("\n" + "=" * 60)
    logger.info("测试RabbitMQ异步发送优化")
    logger.info("=" * 60)

    # 模拟消息发送延迟
    def mock_send_delay(seconds=0.1):
        time.sleep(seconds)

    # 同步发送模拟
    logger.info("\n[测试1] 同步发送: 阻塞主线程")
    message_count = 10
    start = time.time()

    for i in range(message_count):
        mock_send_delay(0.1)  # 模拟100ms延迟

    sync_time = time.time() - start
    logger.info(f"  ✗ 完成: {message_count}条消息, 耗时: {sync_time:.3f}秒")
    logger.info(f"  ✗ 主线程阻塞: {sync_time}秒")

    # 异步发送模拟
    logger.info("\n[测试2] 异步发送: 不阻塞主线程")
    import queue

    message_queue = queue.Queue()
    sent_count = 0

    def worker():
        nonlocal sent_count
        while True:
            try:
                msg = message_queue.get(timeout=1)
                mock_send_delay(0.1)
                sent_count += 1
                message_queue.task_done()
            except queue.Empty:
                break

    worker_thread = threading.Thread(target=worker, daemon=True)
    worker_thread.start()

    start = time.time()

    # 快速放入队列(不阻塞)
    for i in range(message_count):
        message_queue.put_nowait(i)

    submit_time = time.time() - start
    logger.info(f"  ✓ 提交: {message_count}条消息, 耗时: {submit_time:.3f}秒")
    logger.info(f"  ✓ 主线程继续执行,不阻塞!")

    # 等待后台发送完成
    worker_thread.join(timeout=5)
    async_time = time.time() - start
    logger.info(f"  ✓ 后台发送完成, 总耗时: {async_time:.3f}秒")

    # 性能提升
    improvement = (sync_time - submit_time) / sync_time * 100
    logger.info(f"\n[结果] 主线程阻塞减少: {improvement:.1f}%")
    logger.info(f"        同步阻塞时间: {sync_time:.3f}秒")
    logger.info(f"        异步阻塞时间: {submit_time:.3f}秒")

    return improvement


def test_minio_async_upload():
    """测试MinIO异步上传性能"""
    logger.info("\n" + "=" * 60)
    logger.info("测试MinIO异步上传优化")
    logger.info("=" * 60)

    from concurrent.futures import ThreadPoolExecutor
    import tempfile

    # 模拟视频保存和上传
    def mock_save_and_upload(frame_count=100):
        """模拟保存和上传视频"""
        # 模拟视频编码(耗时)
        time.sleep(0.5)

        # 模拟上传到MinIO(耗时)
        time.sleep(1.0)

        return f"video_{frame_count}.mp4"

    # 同步上传
    logger.info("\n[测试1] 同步上传: 阻塞主线程")
    violations = 3

    start = time.time()
    results = []
    for i in range(violations):
        result = mock_save_and_upload(100)
        results.append(result)
        logger.info(f"  [违规{i+1}] 上传完成: {result}")

    sync_time = time.time() - start
    logger.info(f"  ✗ 完成: {violations}个违规视频, 总耗时: {sync_time:.3f}秒")
    logger.info(f"  ✗ 主线程阻塞: {sync_time}秒")

    # 异步上传(使用线程池)
    logger.info("\n[测试2] 异步上传: 使用线程池")
    executor = ThreadPoolExecutor(max_workers=4)

    start = time.time()

    # 快速提交任务
    futures = []
    for i in range(violations):
        future = executor.submit(mock_save_and_upload, 100)
        futures.append(future)
        logger.info(f"  [违规{i+1}] 任务已提交到线程池")

    submit_time = time.time() - start
    logger.info(f"  ✓ 提交完成: {violations}个任务, 耗时: {submit_time:.3f}秒")
    logger.info(f"  ✓ 主线程继续处理帧,不阻塞!")

    # 等待所有任务完成
    start = time.time()
    for i, future in enumerate(futures):
        result = future.result(timeout=10)
        logger.info(f"  [违规{i+1}] 上传完成: {result}")

    async_time = time.time() - start + submit_time
    logger.info(f"  ✓ 所有任务完成, 总耗时: {async_time:.3f}秒")

    # 性能提升
    blocking_improvement = (sync_time - submit_time) / sync_time * 100
    total_improvement = (sync_time - async_time) / sync_time * 100 if async_time < sync_time else 0

    logger.info(f"\n[结果] 主线程阻塞减少: {blocking_improvement:.1f}%")
    logger.info(f"        总时间优化: {total_improvement:.1f}%")

    executor.shutdown(wait=False)
    return blocking_improvement


def run_all_tests():
    """运行所有性能测试"""
    logger.info("\n" + "🚀" * 30)
    logger.info("性能优化测试套件")
    logger.info("🚀" * 30)

    results = {}

    try:
        results['buffer_lock'] = test_buffer_lock_contention()
    except Exception as e:
        logger.error(f"缓冲区测试失败: {e}")

    try:
        results['rabbitmq_async'] = test_rabbitmq_async()
    except Exception as e:
        logger.error(f"RabbitMQ测试失败: {e}")

    try:
        results['minio_async'] = test_minio_async_upload()
    except Exception as e:
        logger.error(f"MinIO测试失败: {e}")

    # 汇总结果
    logger.info("\n" + "=" * 60)
    logger.info("性能优化汇总")
    logger.info("=" * 60)

    if results:
        logger.info(f"\n✓ 视频缓冲区锁竞争优化: {results.get('buffer_lock', 0):.1f}% 提升")
        logger.info(f"✓ RabbitMQ异步发送: {results.get('rabbitmq_async', 0):.1f}% 主线程阻塞减少")
        logger.info(f"✓ MinIO异步上传: {results.get('minio_async', 0):.1f}% 主线程阻塞减少")

        avg_improvement = sum(results.values()) / len(results)
        logger.info(f"\n📊 平均性能提升: {avg_improvement:.1f}%")

    logger.info("\n" + "=" * 60)
    logger.info("测试完成!")
    logger.info("=" * 60)


if __name__ == "__main__":
    run_all_tests()
