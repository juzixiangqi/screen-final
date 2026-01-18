# -*- coding: utf-8 -*-
"""
视频违规分析脚本 - 独立版本
功能：输入视频文件 → 拆分成图片 → 调用大模型分析 → 输出违规信息

使用方法：
    python video_analyzer.py "视频路径.mp4"
    python video_analyzer.py "视频路径.mp4" --frames 5
    python video_analyzer.py "视频路径.mp4" --save_frames

作者：从aiWatchdog项目提取的核心功能
"""

import os
import sys
import cv2
import base64
import httpx
import asyncio
import argparse
import json
from datetime import datetime


# ==================== 配置区域 ====================
class Config:
    """
    API配置类
    使用前请修改API_KEY为你自己的密钥
    """
    # API配置（使用SiliconFlow的Qwen-VL视觉模型）
    API_KEY = "Bearer sk-tpdwhmxoufmnnjzgwtmnrrbbgxhqaksjrfovifyrrfrjkkpr"  # 替换成你的API密钥
    API_URL = "https://api.siliconflow.cn/v1/chat/completions"
    MODEL = "Qwen/Qwen3-VL-235B-A22B-Instruct"  # Qwen-VL视觉大模型
    
    # 请求参数
    TIMEOUT = 120.0  # 超时时间（秒）
    TEMPERATURE = 0.7
    TOP_P = 0.7
    TOP_K = 50
    MAX_TOKENS = 4096
    
    # 输出目录
    OUTPUT_DIR = "analysis_output"  # 保存提取的帧和结果


# ==================== 提示词配置 ====================
# 系统提示词：告诉AI它的角色
SYSTEM_PROMPT = """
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

# 用户提示词：具体的分析要求（可根据场景修改）
USER_PROMPT = """
你是一个安全监控人员，正在分析最新的监控画面，

[分析要求]
异常情况：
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


# ==================== 核心功能函数 ====================

def extract_frames(video_path: str, num_frames: int = 5, save_frames: bool = False) -> list:
    """
    从视频中提取关键帧
    
    工作原理：
    1. 打开视频文件
    2. 获取视频总帧数和帧率
    3. 均匀采样指定数量的帧
    4. 返回帧列表
    
    参数：
        video_path: 视频文件路径
        num_frames: 要提取的帧数量（默认5帧）
        save_frames: 是否保存提取的帧到本地
    
    返回：
        帧列表（每帧为numpy数组，BGR格式）
    """
    print(f"\n📹 正在读取视频: {video_path}")
    
    # 检查文件是否存在
    if not os.path.exists(video_path):
        raise FileNotFoundError(f"视频文件不存在: {video_path}")
    
    # 打开视频
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise Exception(f"无法打开视频文件: {video_path}")
    
    # 获取视频信息
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = cap.get(cv2.CAP_PROP_FPS)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    duration = total_frames / fps if fps > 0 else 0
    
    print(f"   视频信息:")
    print(f"   - 分辨率: {width}x{height}")
    print(f"   - 总帧数: {total_frames}")
    print(f"   - 帧率: {fps:.2f} fps")
    print(f"   - 时长: {duration:.2f} 秒")
    
    # 计算采样间隔（均匀采样）
    if total_frames <= num_frames:
        frame_indices = list(range(total_frames))
    else:
        step = total_frames // num_frames
        frame_indices = [i * step for i in range(num_frames)]
    
    print(f"   采样帧索引: {frame_indices}")
    
    # 提取帧
    frames = []
    for idx in frame_indices:
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ret, frame = cap.read()
        if ret:
            frames.append(frame)
            
            # 可选：保存帧到本地
            if save_frames:
                os.makedirs(Config.OUTPUT_DIR, exist_ok=True)
                frame_path = os.path.join(Config.OUTPUT_DIR, f"frame_{idx:05d}.jpg")
                cv2.imwrite(frame_path, frame)
                print(f"   已保存帧: {frame_path}")
    
    cap.release()
    print(f"✅ 成功提取 {len(frames)} 帧")
    
    return frames


def frames_to_base64(frames: list, quality: int = 85) -> list:
    """
    将帧列表转换为base64编码的图片列表
    
    工作原理：
    1. 将每帧图片编码为JPEG格式
    2. 将JPEG二进制数据转换为base64字符串
    3. 添加data URI前缀，供API使用
    
    参数：
        frames: 帧列表（numpy数组）
        quality: JPEG压缩质量（1-100，默认85）
    
    返回：
        base64编码的图片列表（带data URI前缀）
    """
    print(f"\n🔄 正在编码 {len(frames)} 帧为Base64...")
    
    base64_images = []
    for i, frame in enumerate(frames):
        # 编码为JPEG（控制质量以平衡大小和清晰度）
        encode_params = [cv2.IMWRITE_JPEG_QUALITY, quality]
        _, buffer = cv2.imencode('.jpg', frame, encode_params)
        
        # 转换为base64
        b64_str = base64.b64encode(buffer).decode('utf-8')
        
        # 添加data URI前缀（这是API要求的格式）
        data_uri = f"data:image/jpeg;base64,{b64_str}"
        base64_images.append(data_uri)
        
        # 计算图片大小
        size_kb = len(b64_str) * 3 / 4 / 1024  # base64大小约为原始的4/3
        print(f"   帧 {i+1}/{len(frames)} 编码完成 (约 {size_kb:.1f} KB)")
    
    print(f"✅ 编码完成")
    return base64_images


async def analyze_with_ai(images_base64: list, user_prompt: str = USER_PROMPT, 
                          system_prompt: str = SYSTEM_PROMPT) -> str:
    """
    调用大模型分析图片
    
    工作原理：
    1. 构建包含多张图片的消息内容
    2. 发送POST请求到API
    3. 解析返回的分析结果
    
    参数：
        images_base64: base64编码的图片列表
        user_prompt: 用户提示词（分析要求）
        system_prompt: 系统提示词（AI角色设定）
    
    返回：
        大模型的分析结果文本
    """
    print(f"\n🤖 正在调用AI模型分析...")
    print(f"   模型: {Config.MODEL}")
    print(f"   图片数量: {len(images_base64)}")
    
    # 构建消息内容：文本 + 多张图片
    # API要求的格式：[{type: text}, {type: image_url}, {type: image_url}, ...]
    content = [{"type": "text", "text": user_prompt}]
    for img_b64 in images_base64:
        content.append({
            "type": "image_url",
            "image_url": {"url": img_b64}
        })
    
    # 构建完整的消息列表
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": content}
    ]
    
    # 构建请求体
    data = {
        "model": Config.MODEL,
        "messages": messages,
        "stream": False,
        "max_tokens": Config.MAX_TOKENS,
        "temperature": Config.TEMPERATURE,
        "top_p": Config.TOP_P,
        "top_k": Config.TOP_K,
    }
    
    # 构建请求头
    headers = {
        "Content-Type": "application/json",
        "Authorization": Config.API_KEY
    }
    
    # 发送请求（带重试机制）
    start_time = datetime.now()
    max_retries = 3
    
    for attempt in range(max_retries):
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(Config.TIMEOUT)) as client:
                response = await client.post(Config.API_URL, headers=headers, json=data)
                response_data = response.json()
                
                # 检查错误
                if response.status_code != 200:
                    error_msg = response_data.get('error', {}).get('message', str(response_data))
                    
                    # 429 错误(限流),等待后重试
                    if response.status_code == 429 and attempt < max_retries - 1:
                        wait_time = (attempt + 1) * 5
                        print(f"   ⚠️ API限流, {wait_time}秒后重试... (第{attempt + 1}/{max_retries}次)")
                        await asyncio.sleep(wait_time)
                        continue
                    
                    print(f"\n❌ API调用失败!")
                    print(f"   状态码: {response.status_code}")
                    print(f"   错误信息: {error_msg}")
                    raise Exception(f"API请求失败: {error_msg}")
                
                # 提取结果
                result = response_data['choices'][0]['message']['content']
                elapsed = (datetime.now() - start_time).total_seconds()
                
                print(f"✅ 分析完成 (耗时: {elapsed:.2f}秒)")
                
                return result
                
        except httpx.TimeoutException:
            if attempt < max_retries - 1:
                print(f"   ⚠️ 请求超时, 重试中... (第{attempt + 1}/{max_retries}次)")
                await asyncio.sleep(3)
            else:
                raise Exception("API请求超时，请检查网络连接")
        except httpx.ConnectError as e:
            raise Exception(f"无法连接到API服务器: {e}")
    
    raise Exception("所有重试均失败")


async def analyze_video(video_path: str, num_frames: int = 5, 
                        save_frames: bool = False, 
                        custom_prompt: str = None,
                        save_result: bool = True) -> dict:
    """
    完整的视频分析流程（主函数）
    
    工作流程：
    1. 从视频中提取关键帧
    2. 将帧编码为Base64格式
    3. 调用AI大模型进行分析
    4. 返回并保存分析结果
    
    参数：
        video_path: 视频文件路径
        num_frames: 提取的帧数量（默认5帧，建议3-10帧）
        save_frames: 是否保存提取的帧到本地
        custom_prompt: 自定义提示词（可选）
        save_result: 是否保存分析结果到JSON文件
    
    返回：
        分析结果字典，包含：
        - video_path: 视频路径
        - video_name: 视频文件名
        - frames_analyzed: 分析的帧数
        - analysis_result: AI分析结果
        - timestamp: 分析时间
    """
    print("\n" + "="*60)
    print("🎬 视频违规分析器")
    print("="*60)
    
    # 步骤1：提取关键帧
    frames = extract_frames(video_path, num_frames, save_frames)
    
    if len(frames) == 0:
        raise Exception("未能从视频中提取任何帧")
    
    # 步骤2：编码为Base64
    images_base64 = frames_to_base64(frames)
    
    # 步骤3：调用AI分析
    prompt = custom_prompt if custom_prompt else USER_PROMPT
    result = await analyze_with_ai(images_base64, prompt)
    
    # 整理输出
    video_name = os.path.basename(video_path)
    output = {
        "video_path": video_path,
        "video_name": video_name,
        "frames_analyzed": len(frames),
        "analysis_result": result,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "model": Config.MODEL
    }
    
    # 打印结果
    print("\n" + "="*60)
    print("📊 分析结果")
    print("="*60)
    print(f"\n{result}\n")
    print("="*60)
    
    # 保存结果到JSON文件
    if save_result:
        os.makedirs(Config.OUTPUT_DIR, exist_ok=True)
        result_file = os.path.join(
            Config.OUTPUT_DIR, 
            f"result_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        with open(result_file, 'w', encoding='utf-8') as f:
            json.dump(output, f, ensure_ascii=False, indent=2)
        print(f"\n📁 结果已保存到: {result_file}")
    
    return output


def analyze_video_sync(video_path: str, num_frames: int = 5, 
                       save_frames: bool = False, 
                       custom_prompt: str = None,
                       save_result: bool = False) -> dict:
    """
    同步版本的视频分析函数（供其他模块调用）
    
    使用示例：
        from video_analyzer import analyze_video_sync
        result = analyze_video_sync("video.mp4", num_frames=5)
        print(result["analysis_result"])
    """
    return asyncio.run(analyze_video(
        video_path=video_path,
        num_frames=num_frames,
        save_frames=save_frames,
        custom_prompt=custom_prompt,
        save_result=save_result
    ))


# ==================== 命令行入口 ====================

def main():
    """命令行入口函数"""
    parser = argparse.ArgumentParser(
        description='视频违规分析脚本 - 输入视频，输出AI分析结果',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例：
  python video_analyzer.py "监控视频.mp4"
  python video_analyzer.py "监控视频.mp4" --frames 10
  python video_analyzer.py "监控视频.mp4" --save_frames
  python video_analyzer.py "监控视频.mp4" --prompt "检查是否有人抽烟"

提示词示例：
  工厂安全: "检查是否有人未佩戴安全帽或反光背心"
  交通监控: "检查是否有闯红灯、违规停车、逆行等行为"
  商场安保: "检查是否有可疑人员徘徊或偷窃行为"
        """
    )
    
    parser.add_argument('video', type=str, help='视频文件路径')
    parser.add_argument('--frames', '-f', type=int, default=5, 
                        help='提取的帧数量（默认5帧，建议3-10帧）')
    parser.add_argument('--save_frames', '-s', action='store_true',
                        help='保存提取的帧到本地')
    parser.add_argument('--prompt', '-p', type=str, default=None,
                        help='自定义分析提示词')
    parser.add_argument('--no_save', action='store_true',
                        help='不保存分析结果到文件')
    
    args = parser.parse_args()
    
    # 运行分析
    try:
        result = asyncio.run(analyze_video(
            video_path=args.video,
            num_frames=args.frames,
            save_frames=args.save_frames,
            custom_prompt=args.prompt,
            save_result=not args.no_save
        ))
        
        # 返回状态码
        if "无异常" in result["analysis_result"]:
            sys.exit(0)  # 无异常
        else:
            sys.exit(1)  # 发现异常
        
    except FileNotFoundError as e:
        print(f"\n❌ 文件错误: {e}")
        sys.exit(2)
    except Exception as e:
        print(f"\n❌ 发生错误: {e}")
        sys.exit(3)


# ==================== 程序入口 ====================
if __name__ == "__main__":
    main()
