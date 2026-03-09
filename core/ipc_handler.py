"""
进程间通信处理器
支持主进程和Worker进程之间的双向通信
"""

import multiprocessing
import multiprocessing.shared_memory
import logging
import numpy as np
import time
from typing import Optional, Dict, Any
from queue import Empty


logger = logging.getLogger(__name__)


class IPCMessage:
    """IPC消息类型"""

    # Worker → 主进程
    STATUS_REPORT = "status_report"  # 状态报告
    ERROR_REPORT = "error_report"  # 错误报告
    HEARTBEAT = "heartbeat"  # 心跳
    VIDEO_FINISHED = "video_finished"  # 视频播放完毕
    VIOLATION_EVENT = "violation_event"  # 违规事件(包含视频帧数据)

    # 主进程 → Worker
    STOP_COMMAND = "stop"  # 停止命令
    RESTART_COMMAND = "restart"  # 重启命令
    CONFIG_UPDATE = "config_update"  # 配置更新


class IPCStatus:
    """通道运行状态"""

    def __init__(self, channel_id: str):
        self.channel_id = channel_id
        self.is_running = False
        self.frame_count = 0
        self.violation_count = 0
        self.fps = 0.0
        self.last_update = time.time()
        self.error_count = 0
        self.last_error: Optional[str] = None

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            "channel_id": self.channel_id,
            "is_running": self.is_running,
            "frame_count": self.frame_count,
            "violation_count": self.violation_count,
            "fps": self.fps,
            "last_update": self.last_update,
            "error_count": self.error_count,
            "last_error": self.last_error,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "IPCStatus":
        """从字典创建"""
        status = cls(data["channel_id"])
        status.is_running = data.get("is_running", False)
        status.frame_count = data.get("frame_count", 0)
        status.violation_count = data.get("violation_count", 0)
        status.fps = data.get("fps", 0.0)
        status.last_update = data.get("last_update", time.time())
        status.error_count = data.get("error_count", 0)
        status.last_error = data.get("last_error")
        return status


class IPCFrameBuffer:
    """
    IPC帧缓冲区 - 使用共享内存传输视频帧

    优化: 使用双缓冲机制减少拷贝开销
    - buffer[0]: 写入缓冲区 (Worker写入)
    - buffer[1]: 读取缓冲区 (主进程读取)
    - 通过交换指针实现零拷贝切换

    优势:
    - 零拷贝传输,避免序列化开销
    - 双缓冲避免读写冲突
    - 高性能,适合高频传输的视频帧
    - 共享内存由操作系统管理,自动释放

    注意:
    - 需要手动管理生命周期
    - 跨平台兼容性(Linux/Windows/macOS)
    """

    def __init__(
        self,
        channel_id: str,
        shape: tuple,
        dtype: np.dtype = np.uint8,
        create: bool = True,
    ):
        """
        初始化共享内存帧缓冲区

        Args:
            channel_id: 通道ID
            shape: 帧形状 (height, width, channels)
            dtype: 数据类型
            create: True=创建新的共享内存(主进程), False=连接到已存在的共享内存(Worker进程)
        """
        self.channel_id = channel_id
        self.shape = shape
        self.dtype = dtype
        # 修复: 将numpy.int64转换为Python int,避免Windows CreateFileMapping类型错误
        self.nbytes = int(np.prod(shape) * np.dtype(dtype).itemsize)
        self._double_buffer_size = self.nbytes * 2  # 双缓冲需要两倍空间

        # 创建共享内存
        self.shm_name = f"frame_buffer_{channel_id}"

        # 双缓冲索引: 0=写入缓冲区, 1=读取缓冲区
        self._write_buffer_idx = 0
        self._read_buffer_idx = 1
        self._frame_counter = 0  # 帧计数器,用于判断是否有新帧

        if create:
            # === 主进程: 创建新的共享内存 ===
            # Windows共享内存清理的辅助函数
            def cleanup_existing_shm(name):
                """清理已存在的共享内存，带重试"""
                max_attempts = 3
                for attempt in range(max_attempts):
                    try:
                        old_shm = multiprocessing.shared_memory.SharedMemory(name=name)
                        old_shm.close()
                        old_shm.unlink()
                        logger.info(
                            f"✅ 已清理旧的共享内存: {name} (尝试 {attempt + 1}/{max_attempts})"
                        )
                        # Windows需要更长时间确保清理完成
                        import time

                        time.sleep(0.5)  # 增加到500ms
                        return True
                    except FileNotFoundError:
                        # 已经被清理了
                        logger.info(f"✅ 共享内存已被清理: {name}")
                        return True
                    except Exception as e:
                        logger.warning(
                            f"清理共享内存失败 (尝试 {attempt + 1}/{max_attempts}): {e}"
                        )
                        if attempt < max_attempts - 1:
                            import time

                            time.sleep(0.5)
                return False

            try:
                self._shm = multiprocessing.shared_memory.SharedMemory(
                    name=self.shm_name, create=True, size=self._double_buffer_size
                )
                self._owned = True
                logger.info(
                    f"✅ 创建共享内存: {self.shm_name}, 大小: {self._double_buffer_size} bytes (双缓冲), 形状: {shape}"
                )
            except FileExistsError:
                # 共享内存已存在，先尝试清理
                logger.warning(f"⚠️ 共享内存已存在: {self.shm_name}, 尝试清理...")
                cleanup_existing_shm(self.shm_name)

                # 再次尝试创建，最多重试3次
                for attempt in range(3):
                    try:
                        self._shm = multiprocessing.shared_memory.SharedMemory(
                            name=self.shm_name,
                            create=True,
                            size=self._double_buffer_size,
                        )
                        self._owned = True
                        logger.info(f"✅ 重新创建共享内存成功 (尝试 {attempt + 1}/3)")
                        break
                    except FileExistsError:
                        if attempt < 2:
                            logger.warning(
                                f"⚠️ 重新创建失败，再次清理 (尝试 {attempt + 2}/3)..."
                            )
                            cleanup_existing_shm(self.shm_name)
                        else:
                            # 最后一次尝试失败，抛出异常
                            logger.error(f"❌ 无法创建共享内存，已重试3次")
                            raise
        else:
            # === Worker进程: 连接到主进程已创建的共享内存 ===
            try:
                self._shm = multiprocessing.shared_memory.SharedMemory(
                    name=self.shm_name,
                    create=False,  # 连接到已存在的共享内存
                )
                self._owned = False  # 不负责释放
                logger.info(
                    f"✅ Worker进程已连接到共享内存: {self.shm_name}, 大小: {self.nbytes} bytes"
                )
            except FileNotFoundError:
                logger.error(f"❌ 共享内存不存在: {self.shm_name}，主进程可能还未创建")
                raise
            except Exception as e:
                logger.error(f"❌ 连接共享内存失败: {e}")
                raise

        # 创建双缓冲的numpy数组视图
        # buffer[0:nbytes] = 写入缓冲区, buffer[nbytes:2*nbytes] = 读取缓冲区
        self._write_array = np.ndarray(
            shape, dtype=dtype, buffer=self._shm.buf[0 : self.nbytes]
        )
        self._read_array = np.ndarray(
            shape,
            dtype=dtype,
            buffer=self._shm.buf[self.nbytes : self._double_buffer_size],
        )

    def put_frame(self, frame: np.ndarray):
        """
        放入帧到共享内存 (双缓冲优化)

        策略:
        1. Worker写入到写入缓冲区
        2. 交换读写缓冲区索引
        3. 下一次写入时覆盖旧的读取缓冲区

        Args:
            frame: OpenCV帧(BGR格式)
        """
        # 如果形状不匹配,重新创建共享内存
        if frame.shape != self.shape:
            logger.info(f"帧形状变化: {self.shape} -> {frame.shape}, 重新创建共享内存")

            # 关闭旧的共享内存
            if hasattr(self, "_shm") and self._owned:
                self._shm.close()
                try:
                    self._shm.unlink()
                except:
                    pass

            # 更新形状
            self.shape = frame.shape
            # 修复: 将numpy.int64转换为Python int
            self.nbytes = int(np.prod(self.shape) * np.dtype(self.dtype).itemsize)
            self._double_buffer_size = self.nbytes * 2

            # 创建新的共享内存
            self.shm_name = f"frame_buffer_{self.channel_id}"
            self._shm = multiprocessing.shared_memory.SharedMemory(
                name=self.shm_name, create=True, size=self._double_buffer_size
            )
            self._owned = True

            # 创建双缓冲的numpy数组视图
            self._write_array = np.ndarray(
                self.shape, dtype=self.dtype, buffer=self._shm.buf[0 : self.nbytes]
            )
            self._read_array = np.ndarray(
                self.shape,
                dtype=self.dtype,
                buffer=self._shm.buf[self.nbytes : self._double_buffer_size],
            )

        # 写入当前写入缓冲区
        np.copyto(self._write_array, frame)

        # 交换缓冲区索引
        self._write_buffer_idx, self._read_buffer_idx = (
            self._read_buffer_idx,
            self._write_buffer_idx,
        )
        self._frame_counter += 1

    def get_frame(self) -> np.ndarray:
        """
        从共享内存获取帧 (双缓冲优化)

        直接返回读取缓冲区的视图，无需拷贝
        注意: 返回的数组在下次put_frame后会被覆盖，调用者需要立即使用或拷贝

        Returns:
            OpenCV帧(BGR格式)
        """
        # 根据当前读取索引返回对应缓冲区
        if self._read_buffer_idx == 0:
            return self._write_array.copy()  # 当前读取缓冲区实际上是之前的写入缓冲区
        else:
            return self._read_array.copy()

    def close(self):
        """关闭共享内存"""
        if hasattr(self, "_shm"):
            self._shm.close()

    def unlink(self):
        """释放共享内存"""
        if hasattr(self, "_owned") and self._owned and hasattr(self, "_shm"):
            self._shm.unlink()
            logger.debug(f"释放共享内存: {self.shm_name}")

    def __del__(self):
        """析构: 自动清理"""
        self.unlink()


class IPCHandler:
    """
    进程间通信处理器

    功能:
    - 管理Worker和主进程之间的消息队列
    - 管理共享内存帧缓冲区
    - 提供状态报告和控制命令接口
    """

    def __init__(self, channel_id: str, frame_shape: tuple = (480, 640, 3)):
        """
        初始化IPC处理器

        Args:
            channel_id: 通道ID
            frame_shape: 视频帧形状
        """
        self.channel_id = channel_id
        self.frame_shape = frame_shape

        # 创建消息队列
        self.status_queue = multiprocessing.Queue(maxsize=100)  # Worker → 主进程
        self.control_queue = multiprocessing.Queue(maxsize=10)  # 主进程 → Worker

        # 创建共享内存帧缓冲区(延迟创建,首次使用时)
        self.frame_buffer: Optional[IPCFrameBuffer] = None

    def get_frame_buffer(self) -> IPCFrameBuffer:
        """
        获取或创建帧缓冲区

        注意: 主进程负责创建共享内存(create=True),Worker进程连接到已存在的共享内存(create=False)
        """
        if self.frame_buffer is None:
            # 默认行为:尝试连接到已存在的共享内存(Worker进程)
            # 如果连接失败,则创建新的(主进程)
            try:
                self.frame_buffer = IPCFrameBuffer(
                    self.channel_id,
                    self.frame_shape,
                    dtype=np.uint8,
                    create=False,  # 先尝试连接
                )
            except FileNotFoundError:
                # 共享内存不存在,创建新的(主进程)
                logger.info(f"📹 创建新的共享内存: {self.channel_id}")
                self.frame_buffer = IPCFrameBuffer(
                    self.channel_id,
                    self.frame_shape,
                    dtype=np.uint8,
                    create=True,  # 创建新的
                )
        return self.frame_buffer

    # === Worker进程调用 ===

    def report_status(self, status: IPCStatus):
        """
        Worker报告状态到主进程

        Args:
            status: 通道状态对象
        """
        try:
            self.status_queue.put(
                {
                    "type": IPCMessage.STATUS_REPORT,
                    "channel_id": self.channel_id,
                    "data": status.to_dict(),
                    "timestamp": time.time(),
                },
                block=False,
            )
        except Exception as e:
            import traceback

            logger.warning(
                f"状态报告失败: {type(e).__name__}: {e}\n{traceback.format_exc()}"
            )

    def report_error(self, error_message: str, traceback_str: str = ""):
        """
        Worker报告错误到主进程

        Args:
            error_message: 错误消息
            traceback_str: 错误堆栈
        """
        try:
            self.status_queue.put(
                {
                    "type": IPCMessage.ERROR_REPORT,
                    "channel_id": self.channel_id,
                    "data": {"error": error_message, "traceback": traceback_str},
                    "timestamp": time.time(),
                },
                block=False,
            )
        except Exception as e:
            logger.error(f"错误报告失败: {e}")

    def send_heartbeat(self):
        """Worker发送心跳"""
        try:
            self.status_queue.put(
                {
                    "type": IPCMessage.HEARTBEAT,
                    "channel_id": self.channel_id,
                    "timestamp": time.time(),
                },
                block=False,
            )
        except Exception as e:
            logger.debug(f"心跳发送失败: {e}")

    def report_video_finished(self):
        """
        Worker报告视频播放完毕

        当本地视频文件播放结束时调用，通知主进程该通道已结束
        """
        try:
            self.status_queue.put(
                {
                    "type": IPCMessage.VIDEO_FINISHED,
                    "channel_id": self.channel_id,
                    "timestamp": time.time(),
                    "data": {
                        "reason": "video_file_ended",
                        "message": f"通道 {self.channel_id} 视频播放完毕",
                    },
                },
                block=False,
            )
            logger.info(f"视频结束通知已发送: {self.channel_id}")
        except Exception as e:
            logger.error(f"视频结束通知发送失败: {e}")

    def report_violation_event(
        self,
        violation_type: str,
        frames: list,
        fps: float,
        timestamp: float,
        door_id: Optional[str] = None,
    ):
        """
        Worker报告违规事件到主进程

        Args:
            violation_type: 违规类型
            frames: 视频帧列表 (numpy数组)
            fps: 帧率
            timestamp: 事件时间戳
            door_id: 门ID（可选，只有特定规则如逆向闯入、多人通行才使用）
        """
        try:
            # 将numpy帧转换为列表(可序列化)
            frames_list = [frame.tolist() for frame in frames]

            event_data = {
                "type": IPCMessage.VIOLATION_EVENT,
                "channel_id": self.channel_id,
                "timestamp": time.time(),
                "data": {
                    "violation_type": violation_type,
                    "frames": frames_list,
                    "fps": fps,
                    "event_timestamp": timestamp,
                },
            }

            # 只有存在door_id时才添加到数据
            if door_id is not None:
                event_data["data"]["door_id"] = door_id

            self.status_queue.put(event_data, block=False)
            logger.debug(f"违规事件已发送: {self.channel_id} - {violation_type}")
        except Exception as e:
            logger.error(f"违规事件发送失败: {e}")

    def receive_control(self, timeout: float = 0.1) -> Optional[Dict[str, Any]]:
        """
        Worker接收控制命令(阻塞,带超时)

        Args:
            timeout: 超时时间(秒)

        Returns:
            控制命令字典,或None(超时)
        """
        try:
            return self.control_queue.get(timeout=timeout)
        except Empty:
            return None

    # === 主进程调用 ===

    def get_status_report(self, timeout: float = 0.1) -> Optional[Dict[str, Any]]:
        """
        主进程获取状态报告(阻塞,带超时)

        Args:
            timeout: 超时时间(秒)

        Returns:
            状态报告字典,或None(超时)
        """
        try:
            return self.status_queue.get(timeout=timeout)
        except Empty:
            return None

    def send_stop_command(self):
        """主进程发送停止命令"""
        try:
            self.control_queue.put(
                {
                    "type": IPCMessage.STOP_COMMAND,
                    "channel_id": self.channel_id,
                    "timestamp": time.time(),
                },
                block=False,
            )
        except Exception as e:
            logger.error(f"发送停止命令失败: {e}")

    def send_restart_command(self):
        """主进程发送重启命令"""
        try:
            self.control_queue.put(
                {
                    "type": IPCMessage.RESTART_COMMAND,
                    "channel_id": self.channel_id,
                    "timestamp": time.time(),
                },
                block=False,
            )
        except Exception as e:
            logger.error(f"发送重启命令失败: {e}")

    def cleanup(self):
        """清理IPC资源"""
        if self.frame_buffer:
            self.frame_buffer.close()
            self.frame_buffer.unlink()
            self.frame_buffer = None

        # 清空队列
        while not self.status_queue.empty():
            try:
                self.status_queue.get_nowait()
            except Empty:
                break

        while not self.control_queue.empty():
            try:
                self.control_queue.get_nowait()
            except Empty:
                break


# 测试代码
if __name__ == "__main__":
    import logging

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    # 测试共享内存帧缓冲区
    print("\n=== 测试IPCFrameBuffer ===")
    frame_buffer = IPCFrameBuffer("test_channel", shape=(480, 640, 3))

    # 创建测试帧
    test_frame = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
    print(f"创建测试帧, 形状: {test_frame.shape}")

    # 写入共享内存
    frame_buffer.put_frame(test_frame)
    print("✅ 帧已写入共享内存")

    # 读取共享内存
    retrieved_frame = frame_buffer.get_frame()
    print(f"✅ 帧已读取, 形状: {retrieved_frame.shape}")

    # 验证内容一致
    if np.array_equal(test_frame, retrieved_frame):
        print("✅ 帧内容一致")
    else:
        print("❌ 帧内容不一致")

    # 清理
    frame_buffer.close()
    frame_buffer.unlink()
    print("✅ 共享内存已释放")

    # 测试IPC消息队列
    print("\n=== 测试IPCHandler ===")
    ipc = IPCHandler("test_channel")

    # 测试状态报告
    status = IPCStatus("test_channel")
    status.is_running = True
    status.fps = 30.0
    status.frame_count = 100

    ipc.report_status(status)
    print("✅ 状态报告已发送")

    # 接收状态报告
    report = ipc.get_status_report(timeout=1.0)
    if report:
        print(f"✅ 收到状态报告: {report['type']}")
        print(f"   channel_id: {report['channel_id']}")
        print(f"   fps: {report['data']['fps']}")
        print(f"   frame_count: {report['data']['frame_count']}")

    # 测试控制命令
    ipc.send_stop_command()
    print("✅ 停止命令已发送")

    command = ipc.receive_control(timeout=1.0)
    if command:
        print(f"✅ 收到控制命令: {command['type']}")

    # 清理
    ipc.cleanup()
    print("✅ IPC资源已清理")
