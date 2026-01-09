#!/bin/bash
# 多通道系统快速启动脚本

echo "========================================="
echo "YOLO安防监控 - 多通道系统"
echo "========================================="
echo ""

# 检查Python环境
if ! command -v python &> /dev/null; then
    echo "错误: 未找到Python环境"
    exit 1
fi

# 安装依赖
echo "1. 安装依赖包..."
uv sync
if [ $? -ne 0 ]; then
    echo "错误: 依赖安装失败"
    exit 1
fi

# 检查配置文件
if [ ! -f "config_multi.json" ]; then
    echo ""
    echo "2. 未找到多通道配置文件,正在创建示例配置..."
    python -m utils.config_migrator

    echo ""
    echo "⚠️  重要提示:"
    echo "   - 示例配置已创建: config_multi_example.json"
    echo "   - 请根据实际情况修改配置文件:"
    echo "     1. 修改视频源地址(video_source.path)"
    echo "     2. 修改MinIO连接信息(common.minio_*)"
    echo "     3. 修改RabbitMQ连接信息(common.rabbitmq_*)"
    echo "     4. 配置检测区域和门区域"
    echo ""
    read -p "配置完成后按回车继续..."
fi

# 启动MinIO (Docker)
echo ""
echo "3. 检查MinIO服务..."
if ! docker ps | grep -q minio; then
    echo "启动MinIO服务..."
    docker run -d \
        --name minio \
        -p 9000:9000 \
        -p 9001:9001 \
        -e "MINIO_ROOT_USER=admin" \
        -e "MINIO_ROOT_PASSWORD=adminpassword" \
        quay.io/minio/minio server /data --console-address ":9001"
    echo "MinIO已启动: http://localhost:9001"
else
    echo "MinIO已在运行"
fi

# 启动RabbitMQ (Docker)
echo ""
echo "4. 检查RabbitMQ服务..."
if ! docker ps | grep -q rabbitmq; then
    echo "启动RabbitMQ服务..."
    docker run -d \
        --name rabbitmq \
        -p 5672:5672 \
        -p 15672:15672 \
        -e "RABBITMQ_DEFAULT_USER=admin" \
        -e "RABBITMQ_DEFAULT_PASS=adminpassword" \
        rabbitmq:3-management
    echo "RabbitMQ已启动: http://localhost:15672 (admin/adminpassword)"
else
    echo "RabbitMQ已在运行"
fi

# 等待服务启动
echo ""
echo "5. 等待服务启动..."
sleep 5

# 启动监控系统
echo ""
echo "6. 启动监控系统..."
echo "========================================="
echo ""
python -m web.app
