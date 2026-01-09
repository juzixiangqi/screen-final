#!/bin/bash
# 多进程架构启动脚本 (Linux/macOS)
# 使用多进程替代线程池,绕过GIL限制

echo "============================================================"
echo "YOLO安防违规检测系统 - 多进程版本"
echo "============================================================"
echo ""

# 检查Python版本
if ! command -v python3 &> /dev/null; then
    echo "错误: 未找到Python3"
    exit 1
fi

python3 --version

# 检查配置文件
if [ ! -f "config_multi.json" ]; then
    echo "错误: 配置文件不存在"
    echo "请先运行初始化: python3 main_multi.py init"
    exit 1
fi

# 创建日志目录
mkdir -p logs

# 检查依赖
echo "检查依赖..."
python3 -c "import aiortc" 2>/dev/null
if [ $? -ne 0 ]; then
    echo "正在安装依赖..."
    pip3 install aiortc av psutil
    if [ $? -ne 0 ]; then
        echo "错误: 依赖安装失败"
        exit 1
    fi
fi

echo ""
echo "启动多进程监控引擎..."
echo ""

# 启动主程序
python3 main_process.py

# 捕获退出码
EXIT_CODE=$?
if [ $EXIT_CODE -ne 0 ]; then
    echo ""
    echo "程序异常退出,错误代码: $EXIT_CODE"
fi

exit $EXIT_CODE
