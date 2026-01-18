"""
视频流验证脚本
快速检查视频流是否正常工作
"""
import requests
import time
import json
import sys

# 设置UTF-8编码输出
if sys.platform == 'win32':
    import codecs
    sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer, 'strict')

def test_system():
    """测试系统状态"""
    print("=" * 60)
    print("视频流验证测试")
    print("=" * 60)

    base_url = "http://127.0.0.1:8080"

    # 1. 检查系统状态
    print("\n[1/5] 检查系统配置...")
    try:
        response = requests.get(f"{base_url}/api/config", timeout=5)
        if response.status_code == 200:
            config = response.json()
            if config.get('success'):
                channels = config.get('config', {}).get('channels', [])
                print(f"OK 配置加载成功, 共 {len(channels)} 个通道")
                for ch in channels:
                    if ch.get('enabled'):
                        print(f"   - {ch['channel_id']}: {ch['channel_name']} (已启用)")
            else:
                print("ERROR 配置加载失败")
                return False
        else:
            print(f"ERROR HTTP错误: {response.status_code}")
            return False
    except Exception as e:
        print(f"ERROR 连接失败: {e}")
        print("   提示: 请先启动系统 (uv run python -m web.app)")
        return False

    # 2. 检查监控状态
    print("\n[2/5] 检查监控状态...")
    try:
        response = requests.get(f"{base_url}/api/monitor/stats", timeout=5)
        if response.status_code == 200:
            stats = response.json()
            channels = stats.get('channels', [])
            if channels:
                ch = channels[0]
                status = "运行中" if ch['is_running'] else "已停止"
                print(f"OK 监控运行中:")
                print(f"   - 运行状态: {status}")
                print(f"   - 总帧数: {ch['frame_count']}")
                print(f"   - FPS: {ch['fps']:.2f}")
                print(f"   - 违规次数: {ch['violation_count']}")
                print(f"   - 错误次数: {ch['error_count']}")
            else:
                print("WARN 监控未启动")
                print("   提示: 请在前端页面点击 '启动监控' 按钮")
        else:
            print(f"ERROR HTTP错误: {response.status_code}")
    except Exception as e:
        print(f"ERROR 请求失败: {e}")

    # 3. 激活视频流
    print("\n[3/5] 激活视频流...")
    try:
        response = requests.post(f"{base_url}/api/channel/channel_1/activate", timeout=5)
        if response.status_code == 200:
            result = response.json()
            if result.get('success'):
                print("OK 视频流已激活")
            else:
                print(f"WARN 激活失败: {result.get('message')}")
        else:
            print(f"ERROR HTTP错误: {response.status_code}")
    except Exception as e:
        print(f"ERROR 请求失败: {e}")

    # 4. 检查视频流URL
    print("\n[4/5] 检查视频流URL...")
    try:
        response = requests.head(f"{base_url}/api/channel/channel_1/video_feed", timeout=5, allow_redirects=True)
        if response.status_code == 200:
            print("OK 视频流URL可访问")
            print(f"   Content-Type: {response.headers.get('Content-Type', 'N/A')}")
        elif response.status_code == 405:
            print("OK 视频流端点存在 (需要GET请求)")
        else:
            print(f"WARN HTTP状态码: {response.status_code}")
    except Exception as e:
        print(f"ERROR 请求失败: {e}")

    # 5. 访问建议
    print("\n[5/5] 访问建议...")
    print("OK 在浏览器中打开以下URL查看视频流:")
    print(f"   主页面: {base_url}/")
    print(f"   测试页: {base_url}/test_video_stream.html")
    print("\n   或者使用img标签:")
    print(f'   <img src="{base_url}/api/channel/channel_1/video_feed">')

    print("\n" + "=" * 60)
    print("OK 验证完成!")
    print("=" * 60)

    return True

if __name__ == "__main__":
    try:
        test_system()
    except KeyboardInterrupt:
        print("\n\nWARN 测试中断")
    except Exception as e:
        print(f"\n\nERROR 测试失败: {e}")
        import traceback
        traceback.print_exc()
