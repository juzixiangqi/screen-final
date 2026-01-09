"""
检查ffmpeg是否可用,并给出安装建议
"""

import sys
import io
import subprocess

# 修复Windows控制台编码问题
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

def check_ffmpeg():
    """检查ffmpeg是否可用"""
    print("=" * 70)
    print("检查ffmpeg安装状态")
    print("=" * 70)
    print()

    try:
        result = subprocess.run(['ffmpeg', '-version'],
                              capture_output=True, timeout=2)
        if result.returncode == 0:
            print("✅ ffmpeg已安装!")
            print()
            # 提取版本信息
            version_line = result.stdout.decode().split('\n')[0]
            print(f"版本信息: {version_line}")
            print()
            print("=" * 70)
            print("违规视频将使用ffmpeg进行编码,预期效果:")
            print("  - 视频时长: ~10秒")
            print("  - 文件大小: 2-3MB (CRF=23压缩)")
            print("  - 编码器: libx264")
            print("=" * 70)
            return True
        else:
            print("❌ ffmpeg未安装")
            return False
    except FileNotFoundError:
        print("❌ ffmpeg未安装")
        print()
        return False
    except Exception as e:
        print(f"❌ 检查ffmpeg时出错: {e}")
        return False

def show_install_instructions():
    """显示ffmpeg安装说明"""
    print()
    print("=" * 70)
    print("ffmpeg安装指南")
    print("=" * 70)
    print()

    print("当前问题:")
    print("  - ffmpeg不可用,视频编码回退到OpenCV")
    print("  - OpenCV无法设置CRF质量控制")
    print("  - 导致违规视频文件较大(7-11MB)")
    print()

    print("安装方法:")
    print()

    if sys.platform == 'win32':
        print("Windows:")
        print("  方法1 (推荐 - 使用Chocolatey):")
        print("    choco install ffmpeg")
        print()
        print("  方法2 - 手动下载:")
        print("    1. 访问: https://ffmpeg.org/download.html")
        print("    2. 下载Windows版本")
        print("    3. 解压并将bin目录添加到PATH环境变量")
        print()
        print("  方法3 - 使用scoop:")
        print("    scoop install ffmpeg")
        print()

    elif sys.platform == 'darwin':
        print("macOS:")
        print("  使用Homebrew:")
        print("    brew install ffmpeg")
        print()

    else:
        print("Linux:")
        print("  Ubuntu/Debian:")
        print("    sudo apt update")
        print("    sudo apt install ffmpeg")
        print()
        print("  CentOS/RHEL:")
        print("    sudo yum install ffmpeg")
        print()
        print("  Arch Linux:")
        print("    sudo pacman -S ffmpeg")
        print()

    print("=" * 70)
    print("安装后验证:")
    print("=" * 70)
    print()
    print("运行以下命令验证安装:")
    print("  ffmpeg -version")
    print()
    print("如果显示版本信息,说明安装成功!")
    print()

    print("=" * 70)
    print("预期效果对比:")
    print("=" * 70)
    print()
    print("未安装ffmpeg (OpenCV编码):")
    print("  - 视频时长: ~10秒 ✅")
    print("  - 文件大小: 7-11MB ❌ (太大)")
    print("  - 压缩控制: 无 ❌")
    print()
    print("安装ffmpeg后:")
    print("  - 视频时长: ~10秒 ✅")
    print("  - 文件大小: 2-3MB ✅ (压缩73%)")
    print("  - 压缩控制: CRF=23 ✅")
    print()

if __name__ == "__main__":
    ffmpeg_available = check_ffmpeg()

    if not ffmpeg_available:
        show_install_instructions()
