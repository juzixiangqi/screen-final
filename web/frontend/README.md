# YOLO安防监控平台 - 前端

基于 Vue3 + TypeScript + Element Plus + Pinia

## 开发
```bash
cd web/frontend
npm install
npm run dev
```
开发服务器运行在 http://localhost:5173

## 构建
```bash
npm run build
```
构建产物输出到 web/static/frontend/

## 部署
1. 构建前端: npm run build
2. 启动后端: uv run python -m web.app
3. 访问 http://localhost:8080/init
