@echo off
REM 多通道系统快速启动脚本 (Windows)

echo =========================================
echo YOLO安防监控 - 多通道系统
echo =========================================
echo.

REM 检查Python环境
where python >nul 2>nul
if %errorlevel% neq 0 (
    echo 错误: 未找到Python环境
    pause
    exit /b 1
)

REM 安装依赖
echo 1. 安装依赖包...
call uv sync
if %errorlevel% neq 0 (
    echo 错误: 依赖安装失败
    pause
    exit /b 1
)

REM 检查配置文件
if not exist "config_multi.json" (
    echo.
    echo 2. 未找到多通道配置文件,正在创建示例配置...
    python -m utils.config_migrator

    echo.
    echo ⚠️  重要提示:
    echo    - 示例配置已创建: config_multi_example.json
    echo    - 请根据实际情况修改配置文件:
    echo      1. 修改视频源地址(video_source.path)
    echo      2. 修改MinIO连接信息(common.minio_*)
    echo      3. 修改RabbitMQ连接信息(common.rabbitmq_*)
    echo      4. 配置检测区域和门区域
    echo.
    pause
)

REM 启动MinIO (Docker)
echo.
echo 3. 检查MinIO服务...
docker ps | findstr minio >nul
if %errorlevel% neq 0 (
    echo 启动MinIO服务...
    docker run -d ^
        --name minio ^
        -p 9000:9000 ^
        -p 9001:9001 ^
        -e "MINIO_ROOT_USER=admin" ^
        -e "MINIO_ROOT_PASSWORD=adminpassword" ^
        quay.io/minio/minio server /data --console-address ":9001"
    echo MinIO已启动: http://localhost:9001
) else (
    echo MinIO已在运行
)

REM 启动RabbitMQ (Docker)
echo.
echo 4. 检查RabbitMQ服务...
docker ps | findstr rabbitmq >nul
if %errorlevel% neq 0 (
    echo 启动RabbitMQ服务...
    docker run -d ^
        --name rabbitmq ^
        -p 5672:5672 ^
        -p 15672:15672 ^
        -e "RABBITMQ_DEFAULT_USER=admin" ^
        -e "RABBITMQ_DEFAULT_PASS=adminpassword" ^
        rabbitmq:3-management
    echo RabbitMQ已启动: http://localhost:15672 (admin/adminpassword)
) else (
    echo RabbitMQ已在运行
)

REM 等待服务启动
echo.
echo 5. 等待服务启动...
timeout /t 5 /nobreak

REM 启动监控系统
echo.
echo 6. 启动监控系统...
echo =========================================
echo.
python -m web.app
