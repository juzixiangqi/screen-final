@echo off
REM 多进程架构启动脚本 (Windows)
REM 使用多进程替代线程池,绕过GIL限制

echo ============================================================
echo YOLO安防违规检测系统 - 多进程版本
echo ============================================================
echo.

REM 检查Python版本
python --version
if %ERRORLEVEL% NEQ 0 (
    echo 错误: 未找到Python
    pause
    exit /b 1
)

REM 检查配置文件
if not exist "config_multi.json" (
    echo 错误: 配置文件不存在
    echo 请先运行初始化: python main_multi.py init
    pause
    exit /b 1
)

REM 创建日志目录
if not exist "logs" mkdir logs

REM 检查依赖
echo 检查依赖...
python -c "import aiortc" 2>nul
if %ERRORLEVEL% NEQ 0 (
    echo 正在安装依赖...
    pip install aiortc av psutil
    if %ERRORLEVEL% NEQ 0 (
        echo 错误: 依赖安装失败
        pause
        exit /b 1
    )
)

echo.
echo 启动多进程监控引擎...
echo.

REM 启动主程序
python main_process.py

REM 如果程序异常退出,暂停以查看错误
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo 程序异常退出,错误代码: %ERRORLEVEL%
    pause
)
