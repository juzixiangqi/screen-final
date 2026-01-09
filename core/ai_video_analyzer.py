# -*- coding: utf-8 -*-
"""
多通道AI视频分析服务
适配多通道系统,支持MinIO视频和GLM-4模型

主要功能:
1. 从MinIO下载违规视频
2. 调用GLM-4大模型API分析视频
3. 判断是否真的违规还是误报
4. 异步处理,不阻塞主流程
"""

import os
import cv2
import base64
import httpx
import asyncio
import logging
import tempfile
from pathlib import Path
from typing import Optional, Dict, Any
from datetime import datetime


logger = logging.getLogger(__name__)


class GLMVideoAnalyzer:
    """
    基于GLM-4的视频分析器

    使用远程API调用GLM-4模型分析视频内容
    """

    def __init__(self,
                 api_key: str,
                 api_url: str = "https://open.bigmodel.cn/api/paas/v4/chat/completions",
                 model: str = "glm-4v-plus",
                 timeout: float = 120.0,
                 max_retries: int = 3):
        """
        初始化GLM-4视频分析器

        Args:
            api_key: GLM-4 API密钥
            api_url: API地址
            model: 模型名称(glm-4v-plus或glm-4v)
            timeout: 请求超时时间(秒)
            max_retries: 最大重试次数
        """
        self.api_key = api_key
        self.api_url = api_url
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries

        logger.info(f"初始化GLM-4视频分析器: {model}")

    def _get_system_prompt(self) -> str:
        """获取系统提示词"""
        return """
你是一个专业的智能监控系统AI助手。
你的任务是分析监控视频画面，识别异常情况并及时报警。

核心职责：
1. 仔细观察每一帧画面的细节
2. 识别预定义的异常行为
3. 用简洁清晰的语言描述发现的问题
4. 只在确实发现异常时才报警，避免误报

工作原则：
- 准确性优先：宁可漏报也不要误报
- 描述简洁：用最少的字说清楚问题
- 关注重点：只报告真正需要人工介入的异常
"""

    def _get_user_prompt(self, violation_type: str = "unknown") -> str:
        """
        获取用户提示词

        Args:
            violation_type: 违规类型

        Returns:
            提示词字符串
        """
        base_prompt = """
你是一个安全监控人员，正在分析最新的监控画面，

[分析要求]
异常情况：
   - 有人在画面中
   - 打架斗殴
   - 摔倒
   - 火灾/烟雾
   - 人员闯入禁区
   - 异常聚集
   - 可疑行为

[输出格式要求]
如果没有明显异常情况，请直接输出：无异常状况。
如果发现异常行为，请输出：请注意，出现了xx的情况，需要即时处理或知晓。（xx为具体的异常情况）
输出要简洁，直接描述发现的问题。
"""

        # 根据违规类型调整提示词
        if violation_type == "person_in_area":
            return base_prompt + "\n\n特别注意：请重点检查是否有人在画面中。"

        return base_prompt

    def _extract_frames_from_video(self, video_path: str, num_frames: int = 5) -> list:
        """
        从视频中提取关键帧

        Args:
            video_path: 视频文件路径
            num_frames: 提取的帧数

        Returns:
            帧列表(numpy数组)
        """
        logger.info(f"从视频中提取帧: {video_path}")

        if not os.path.exists(video_path):
            raise FileNotFoundError(f"视频文件不存在: {video_path}")

        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            raise Exception(f"无法打开视频文件: {video_path}")

        # 获取视频信息
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

        # 计算采样间隔(均匀采样)
        if total_frames <= num_frames:
            frame_indices = list(range(total_frames))
        else:
            step = total_frames // num_frames
            frame_indices = [i * step for i in range(num_frames)]

        logger.debug(f"视频总帧数: {total_frames}, 采样索引: {frame_indices}")

        # 提取帧
        frames = []
        for idx in frame_indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ret, frame = cap.read()
            if ret:
                frames.append(frame)

        cap.release()
        logger.info(f"成功提取 {len(frames)} 帧")

        return frames

    def _frames_to_base64(self, frames: list, quality: int = 85) -> list:
        """
        将帧列表转换为base64编码

        Args:
            frames: 帧列表
            quality: JPEG压缩质量

        Returns:
            base64编码的图片列表(带data URI前缀)
        """
        logger.debug(f"编码 {len(frames)} 帧为Base64")

        base64_images = []
        for i, frame in enumerate(frames):
            # 编码为JPEG
            encode_params = [cv2.IMWRITE_JPEG_QUALITY, quality]
            _, buffer = cv2.imencode('.jpg', frame, encode_params)

            # 转换为base64
            b64_str = base64.b64encode(buffer).decode('utf-8')

            # 添加data URI前缀
            data_uri = f"data:image/jpeg;base64,{b64_str}"
            base64_images.append(data_uri)

            logger.debug(f"帧 {i+1}/{len(frames)} 编码完成")

        return base64_images

    async def _analyze_with_api(self, images_base64: list, user_prompt: str,
                                system_prompt: str) -> str:
        """
        调用GLM-4 API分析图片

        Args:
            images_base64: base64编码的图片列表
            user_prompt: 用户提示词
            system_prompt: 系统提示词

        Returns:
            AI分析结果文本
        """
        logger.info(f"调用GLM-4 API分析, 图片数量: {len(images_base64)}")

        # 构建消息内容
        content = [{"type": "text", "text": user_prompt}]
        for img_b64 in images_base64:
            content.append({
                "type": "image_url",
                "image_url": {"url": img_b64}
            })

        # 构建消息列表
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": content}
        ]

        # 构建请求体
        data = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "max_tokens": 4096,
            "temperature": 0.7,
            "top_p": 0.7,
        }

        # 构建请求头
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}"
        }

        # 发送请求(带重试机制)
        start_time = datetime.now()

        for attempt in range(self.max_retries):
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(self.timeout)) as client:
                    response = await client.post(self.api_url, headers=headers, json=data)
                    response_data = response.json()

                    # 检查错误
                    if response.status_code != 200:
                        error_msg = response_data.get('error', {}).get('message', str(response_data))

                        # 429错误(限流),等待后重试
                        if response.status_code == 429 and attempt < self.max_retries - 1:
                            wait_time = (attempt + 1) * 5
                            logger.warning(f"API限流, {wait_time}秒后重试... (第{attempt + 1}/{self.max_retries}次)")
                            await asyncio.sleep(wait_time)
                            continue

                        raise Exception(f"API请求失败: {error_msg}")

                    # 提取结果
                    result = response_data['choices'][0]['message']['content']
                    elapsed = (datetime.now() - start_time).total_seconds()

                    logger.info(f"GLM-4分析完成 (耗时: {elapsed:.2f}秒)")

                    return result

            except httpx.TimeoutException:
                if attempt < self.max_retries - 1:
                    logger.warning(f"请求超时, 重试中... (第{attempt + 1}/{self.max_retries}次)")
                    await asyncio.sleep(3)
                else:
                    raise Exception("API请求超时")
            except httpx.ConnectError as e:
                raise Exception(f"无法连接到API服务器: {e}")

        raise Exception("所有重试均失败")

    async def analyze_video(self, video_path: str, violation_type: str = "unknown",
                           num_frames: int = 5) -> Dict[str, Any]:
        """
        分析视频是否真的违规

        Args:
            video_path: 视频文件路径
            violation_type: 违规类型
            num_frames: 提取的帧数

        Returns:
            分析结果字典:
            {
                'is_violation': bool,  # 是否真的违规
                'analysis_result': str,  # AI分析结果文本
                'confidence': str,  # 置信度
                'model': str,  # 使用的模型
                'timestamp': str  # 分析时间
            }
        """
        logger.info(f"开始分析视频: {video_path}, 违规类型: {violation_type}")

        try:
            # 步骤1: 提取关键帧
            frames = self._extract_frames_from_video(video_path, num_frames)

            if len(frames) == 0:
                raise Exception("未能从视频中提取任何帧")

            # 步骤2: 编码为Base64
            images_base64 = self._frames_to_base64(frames)

            # 步骤3: 调用GLM-4分析
            system_prompt = self._get_system_prompt()
            user_prompt = self._get_user_prompt(violation_type)
            result_text = await self._analyze_with_api(images_base64, user_prompt, system_prompt)

            # 步骤4: 判断是否违规
            # 如果包含"无异常"则认为是误报
            is_violation = "无异常" not in result_text

            # 步骤5: 计算置信度
            if is_violation:
                confidence = "高" if "请注意" in result_text else "中"
            else:
                confidence = "高"  # 对无异常的判断也很有信心

            output = {
                'is_violation': is_violation,
                'analysis_result': result_text,
                'confidence': confidence,
                'model': self.model,
                'timestamp': datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                'frames_analyzed': len(frames),
                'violation_type': violation_type
            }

            logger.info(f"视频分析完成: is_violation={is_violation}, confidence={confidence}")
            logger.debug(f"分析结果: {result_text}")

            return output

        except Exception as e:
            logger.error(f"视频分析失败: {e}", exc_info=True)
            # 分析失败时默认保留为违规
            return {
                'is_violation': True,
                'analysis_result': f"分析失败: {str(e)}",
                'confidence': "低",
                'model': self.model,
                'timestamp': datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                'error': str(e)
            }

    def analyze_video_sync(self, video_path: str, violation_type: str = "unknown",
                          num_frames: int = 5) -> Dict[str, Any]:
        """
        同步版本的视频分析函数

        Args:
            video_path: 视频文件路径
            violation_type: 违规类型
            num_frames: 提取的帧数

        Returns:
            分析结果字典
        """
        return asyncio.run(self.analyze_video(video_path, violation_type, num_frames))


class MinIOVideoAnalyzer:
    """
    MinIO视频分析器

    从MinIO下载视频并分析
    """

    def __init__(self, minio_endpoint: str, minio_access_key: str,
                 minio_secret_key: str, minio_bucket_name: str,
                 glm_analyzer: GLMVideoAnalyzer):
        """
        初始化MinIO视频分析器

        Args:
            minio_endpoint: MinIO服务地址
            minio_access_key: MinIO访问密钥
            minio_secret_key: MinIO密钥
            minio_bucket_name: MinIO存储桶名称
            glm_analyzer: GLM-4分析器实例
        """
        self.minio_endpoint = minio_endpoint
        self.minio_access_key = minio_access_key
        self.minio_secret_key = minio_secret_key
        self.minio_bucket_name = minio_bucket_name
        self.glm_analyzer = glm_analyzer

        self._client = None
        self._connected = False

    def connect(self) -> bool:
        """连接到MinIO"""
        try:
            from minio import Minio

            self._client = Minio(
                self.minio_endpoint,
                access_key=self.minio_access_key,
                secret_key=self.minio_secret_key,
                secure=False
            )

            self._connected = True
            logger.info(f"MinIO分析器连接成功: {self.minio_endpoint}")
            return True

        except Exception as e:
            logger.error(f"MinIO连接失败: {e}")
            return False

    async def analyze_video_from_minio(self, object_name: str, violation_type: str = "unknown",
                                      num_frames: int = 5) -> Dict[str, Any]:
        """
        从MinIO下载视频并分析

        Args:
            object_name: MinIO对象名称
            violation_type: 违规类型
            num_frames: 提取的帧数

        Returns:
            分析结果字典
        """
        if not self._connected:
            logger.error("MinIO未连接")
            return {
                'is_violation': True,
                'analysis_result': "MinIO未连接",
                'confidence': "低",
                'error': 'MinIO未连接'
            }

        # 下载视频到临时文件
        with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as tmp_file:
            temp_path = tmp_file.name

        try:
            logger.info(f"从MinIO下载视频: {object_name}")

            # 下载视频
            self._client.fget_object(
                bucket_name=self.minio_bucket_name,
                object_name=object_name,
                file_path=temp_path
            )

            logger.info(f"视频下载完成: {temp_path}")

            # 分析视频
            result = await self.glm_analyzer.analyze_video(temp_path, violation_type, num_frames)

            # 添加MinIO信息
            result['minio_object'] = object_name
            result['minio_bucket'] = self.minio_bucket_name

            return result

        except Exception as e:
            logger.error(f"从MinIO分析视频失败: {e}", exc_info=True)
            return {
                'is_violation': True,
                'analysis_result': f"分析失败: {str(e)}",
                'confidence': "低",
                'minio_object': object_name,
                'error': str(e)
            }
        finally:
            # 删除临时文件
            try:
                Path(temp_path).unlink(missing_ok=True)
            except Exception as e:
                logger.warning(f"删除临时文件失败: {e}")

    def analyze_video_from_minio_sync(self, object_name: str, violation_type: str = "unknown",
                                      num_frames: int = 5) -> Dict[str, Any]:
        """同步版本"""
        return asyncio.run(self.analyze_video_from_minio(object_name, violation_type, num_frames))


def analyze_video_sync(video_path: str, violation_type: str = "unknown",
                       num_frames: int = 5) -> Dict[str, Any]:
    """
    便捷函数:分析本地视频文件

    Args:
        video_path: 视频文件路径
        violation_type: 违规类型
        num_frames: 提取的帧数

    Returns:
        分析结果字典
    """
    # 从配置文件读取API密钥
    try:
        from config.multi_channel_config_manager import MultiChannelConfigManager
        config_manager = MultiChannelConfigManager()
        config = config_manager.load_config()

        api_key = config.common.glm_api_key
        model = config.common.glm_model
    except Exception as e:
        logger.error(f"读取配置失败: {e}")
        raise Exception("无法读取GLM-4配置,请检查配置文件")

    # 创建分析器
    analyzer = GLMVideoAnalyzer(api_key=api_key, model=model)

    # 分析视频
    return analyzer.analyze_video_sync(video_path, violation_type, num_frames)
