# 手动测试指南 - Person违规检测

> **测试目标**: 验证通用标签检测规则(prohibited_label)能够正确检测到person并触发违规事件
> 
> **测试视频**: `E:\aiCode\screenFinal\data\video\666.mp4` (约10秒)
> 
> **预计用时**: 3-5分钟

---

## 测试前检查清单

### 1. 依赖服务状态

| 服务 | 地址 | 状态检查 | 要求 |
|------|------|----------|------|
| MinIO | http://localhost:9001 | 能访问登录页面 | 必须 |
| RabbitMQ | http://localhost:15672 | 能访问管理界面 | 必须 |

**检查命令**:
```bash
# 检查端口是否监听
netstat -an | findstr "9000"
netstat -an | findstr "5672"
```


### 3. 清理历史数据

**操作**: 清理之前的测试数据，避免干扰

```bash
# 清理本地违规视频（可选）
rd /s /q data\violations 2>nul
mkdir data\violations



## 测试步骤

### 步骤 1: 停止现有系统

**目的**: 确保没有冲突的进程在运行

**操作**:
```bash
# 查找Python进程
tasklist | findstr "python"

# 如果存在，停止它们
taskkill /F /IM python.exe
```

**验证**: 再次运行 `tasklist | findstr "python"` 应无输出

---

### 步骤 2: 修改配置文件

**目的**: 启用prohibited_label规则检测person


### 步骤 3: 启动系统

**目的**: 启动多通道监控系统

**操作**:
```bash
uv run python -m web.app
```

**预期输出**:
```
INFO:     Started server process [xxxxx]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8080
```



### 步骤 4: 等待视频播放完成

**目的**: 确保视频完整处理

**等待时间**: 15秒

**期间观察**:
- Web界面是否正常显示视频
- 控制台是否有检测日志输出
- 是否有违规检测相关日志

**预期日志**（示例）:
```
[ProhibitedLabelRule] 检测到违规标签: person
检测到违规: person_detected
违规视频已保存...
```

---

### 步骤 5: 验证RabbitMQ消息

**目的**: 确认违规事件已发送到消息队列

**操作**:

1. 访问 RabbitMQ 管理界面: http://localhost:15672
2. 登录（用户名: admin, 密码: adminpassword）
3. 进入 "Exchanges" 标签页
4. 点击 `vision.test` 交换机
5. 查看 "Message rates" 或 "Bindings"

**验证要点**:
- [ ] 交换机 `vision.test` 存在
- [ ] 有消息发布记录（Published messages）
- [ ] 消息内容包含 `violation_type: person_detected`



### 步骤 6: 验证MinIO文件

**目的**: 确认违规视频已上传到对象存储

**操作**:

1. 访问 MinIO 控制台: http://localhost:9001
2. 登录（用户名: admin, 密码: adminpassword）
3. 进入 `violations` 存储桶
4. 查看文件列表

**验证要点**:
- [ ] 存储桶 `violations` 存在
- [ ] 有新上传的视频文件（文件名包含时间戳）
- [ ] 文件大小合理（通常 > 1MB）


**预期结果**:
```

```

---

### 步骤 7: 验证本地视频文件

**目的**: 确认违规视频已保存到本地

**检查路径**: `data\violations\`

**操作**:
```bash
dir data\violations\*.mp4 /o-d
```

**验证要点**:
- [ ] 目录存在
- [ ] 有 `.mp4` 文件生成
- [ ] 文件修改时间为最近几分钟
- [ ] 文件大小 > 0

**或使用验证脚本**:
```bash
uv run python verification_scripts/check_local_videos.py
```

**预期结果**:
```
[OK] 发现 X 个本地视频
视频示例:
  - PD_20260130_xxxxxx.mp4 (X.XX MB)
```



## 故障排查

### 问题1: 系统无法启动

**症状**: 运行 `uv run python -m web.app` 后报错

**排查步骤**:
1. 检查依赖是否安装: `uv sync`
2. 检查配置文件JSON格式: 使用JSON验证工具
3. 检查端口占用: `netstat -an | findstr "8080"`
4. 查看详细错误日志

### 问题2: 未检测到违规

**症状**: 视频播放完成但没有违规记录

**排查步骤**:
1. 检查视频是否包含person目标
2. 检查检测区域配置是否正确
3. 检查YOLO模型是否正确加载
4. 查看控制台日志是否有检测输出

### 问题3: RabbitMQ无消息

**症状**: RabbitMQ管理界面无消息记录

**排查步骤**:
1. 检查RabbitMQ服务是否运行
2. 检查 `.env` 配置是否正确
3. 检查交换机 `vision.test` 是否存在
4. 检查网络连接: `telnet localhost 5672`

### 问题4: MinIO无文件

**症状**: MinIO控制台无新文件

**排查步骤**:
1. 检查MinIO服务是否运行
2. 检查 `.env` 配置是否正确
3. 检查存储桶 `violations` 是否存在
4. 检查网络连接: `telnet localhost 9000`

---

## 测试后清理

### 1. 停止系统

```bash
taskkill /F /IM python.exe
```


### 3. 清理测试数据（可选）

```bash
# 清理本地视频
rd /s /q data\violations 2>nul

# 清理MinIO文件（通过控制台手动删除）
```

---

## 附录

### A. 配置文件模板



### B. 环境变量配置

**`.env` 文件关键配置**:
```env
# MinIO
SCREEN_MINIO_ENDPOINT=localhost:9000
SCREEN_MINIO_ACCESS_KEY=admin
SCREEN_MINIO_SECRET_KEY=adminpassword
SCREEN_MINIO_BUCKET_NAME=violations

# RabbitMQ
SCREEN_RABBITMQ_HOST=localhost
SCREEN_RABBITMQ_PORT=5672
SCREEN_RABBITMQ_USERNAME=admin
SCREEN_RABBITMQ_PASSWORD=adminpassword
SCREEN_RABBITMQ_EXCHANGE=vision.test
SCREEN_RABBITMQ_VIRTUAL_HOST=test
```

### C. 常用命令速查

```bash
# 启动服务
uv run python -m web.app

# 检查进程
tasklist | findstr "python"

# 停止进程
taskkill /F /IM python.exe


# 查看本地视频
dir data\violations\*.mp4 /o-d
```

---

**文档版本**: v1.0  
**最后更新**: 2026-01-30  
**适用系统**: Windows 10/11
