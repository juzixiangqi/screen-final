# 前端重构 Vue3 + Element Plus 实施计划

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 将现有的多通道初始化页面从原生 HTML/JS 重构为 Vue3 + TypeScript + Element Plus + Pinia 的现代前端架构，实现模型下拉框和视频文件选择功能，使用相对路径存储配置。

**Architecture:** 在 `web/frontend/` 创建独立的 Vite + Vue3 项目，通过 Pinia 管理配置状态，使用 Element Plus 组件库构建表单界面，新增后端 API 提供模型和视频文件列表，构建产物输出到 `web/static/frontend/` 供 FastAPI 服务。

**Tech Stack:** Vue3 + TypeScript + Vite + Element Plus + Pinia + Axios

---

## 阶段一：项目初始化与基础设施

### Task 1: 创建 Vite Vue3 项目结构

**Files:**
- Create: `web/frontend/package.json`
- Create: `web/frontend/vite.config.ts`
- Create: `web/frontend/tsconfig.json`
- Create: `web/frontend/index.html`
- Create: `web/frontend/.gitignore`

**Step 1: 创建 package.json**

```json
{
  "name": "screen-frontend",
  "private": true,
  "version": "1.0.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "vue-tsc && vite build",
    "preview": "vite preview"
  },
  "dependencies": {
    "vue": "^3.4.0",
    "vue-router": "^4.2.0",
    "pinia": "^2.1.0",
    "element-plus": "^2.5.0",
    "axios": "^1.6.0",
    "@element-plus/icons-vue": "^2.3.0"
  },
  "devDependencies": {
    "@vitejs/plugin-vue": "^5.0.0",
    "typescript": "^5.3.0",
    "vite": "^5.0.0",
    "vue-tsc": "^1.8.0"
  }
}
```

**Step 2: 创建 vite.config.ts**

```typescript
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { resolve } from 'path'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': resolve(__dirname, 'src')
    }
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://localhost:8080',
        changeOrigin: true
      }
    }
  },
  build: {
    outDir: '../static/frontend',
    emptyOutDir: true
  }
})
```

**Step 3: 创建 tsconfig.json**

```json
{
  "compilerOptions": {
    "target": "ES2020",
    "useDefineForClassFields": true,
    "module": "ESNext",
    "lib": ["ES2020", "DOM", "DOM.Iterable"],
    "skipLibCheck": true,
    "moduleResolution": "bundler",
    "allowImportingTsExtensions": true,
    "resolveJsonModule": true,
    "isolatedModules": true,
    "noEmit": true,
    "jsx": "preserve",
    "strict": true,
    "noUnusedLocals": true,
    "noUnusedParameters": true,
    "noFallthroughCasesInSwitch": true,
    "baseUrl": ".",
    "paths": {
      "@/*": ["src/*"]
    }
  },
  "include": ["src/**/*.ts", "src/**/*.tsx", "src/**/*.vue"],
  "references": [{ "path": "./tsconfig.node.json" }]
}
```

**Step 4: 创建 tsconfig.node.json**

```json
{
  "compilerOptions": {
    "composite": true,
    "skipLibCheck": true,
    "module": "ESNext",
    "moduleResolution": "bundler",
    "allowSyntheticDefaultImports": true
  },
  "include": ["vite.config.ts"]
}
```

**Step 5: 创建 index.html**

```html
<!DOCTYPE html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <link rel="icon" type="image/svg+xml" href="/vite.svg" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>YOLO安防违规监控平台 - 初始化配置</title>
  </head>
  <body>
    <div id="app"></div>
    <script type="module" src="/src/main.ts"></script>
  </body>
</html>
```

**Step 6: 创建 .gitignore**

```
node_modules
.DS_Store
dist
*.local
```

---

### Task 2: 创建入口文件和主应用

**Files:**
- Create: `web/frontend/src/main.ts`
- Create: `web/frontend/src/App.vue`
- Create: `web/frontend/src/style.css`

**Step 1: 创建 main.ts**

```typescript
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import * as ElementPlusIconsVue from '@element-plus/icons-vue'

import App from './App.vue'
import './style.css'

const app = createApp(App)
const pinia = createPinia()

// 注册所有图标
for (const [key, component] of Object.entries(ElementPlusIconsVue)) {
  app.component(key, component)
}

app.use(pinia)
app.use(ElementPlus)
app.mount('#app')
```

**Step 2: 创建 App.vue**

```vue
<template>
  <div id="app">
    <InitWizard />
  </div>
</template>

<script setup lang="ts">
import InitWizard from './views/InitWizard.vue'
</script>

<style>
#app {
  font-family: 'Microsoft YaHei', Arial, sans-serif;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}
</style>
```

**Step 3: 创建 style.css**

```css
* {
  box-sizing: border-box;
  margin: 0;
  padding: 0;
}

body {
  background-color: #f0f2f5;
}
```

---

### Task 3: 创建 TypeScript 类型定义

**Files:**
- Create: `web/frontend/src/types/config.ts`

**Step 1: 创建类型定义文件**

```typescript
// 类别配置
export interface ClassConfig {
  class_id: number
  name: string
  confidence: number
  enabled: boolean
}

// 检测区域
export interface Area {
  x1: number
  y1: number
  x2: number
  y2: number
}

// 门配置
export interface DoorConfig {
  door_id: string
  door_name: string
  door_area: Area
  warning_light_area?: Area
}

// 视频源
export interface VideoSource {
  type: 'camera' | 'file'
  path: string
}

// 通道配置
export interface ChannelConfig {
  channel_id: string
  channel_name: string
  video_source: VideoSource
  detection_area: Area | null
  doors: DoorConfig[]
  enabled: boolean
  stream_active: boolean
}

// 违规规则
export interface ViolationRule {
  rule_name: string
  enabled: boolean
  parameters: Record<string, any>
}

// 公共配置
export interface CommonConfig {
  model_path: string
  force_cpu: boolean
  class_configs: ClassConfig[]
  detection_fps: number
  yolo_imgsz: number
  enable_performance_logging: boolean
  tracking_max_age: number
  tracking_min_hits: number
  buffer_duration: number
  max_buffer_size_mb: number
  violation_retention_days: number
  video_codec: string
  video_quality: number
  multi_person_threshold: number
  warning_light_min_frames: number
  web_port: number
  web_host: string
  enable_ai_analysis: boolean
  ai_analysis_frames: number
  violation_rules: ViolationRule[]
}

// 完整配置
export interface SystemConfig {
  common: CommonConfig
  channels: ChannelConfig[]
}

// 画布标注数据
export interface AnnotationData {
  detection_area: Area | null
  doors: DoorConfig[]
}
```

---

## 阶段二：后端 API 开发

### Task 4: 创建文件浏览 API

**Files:**
- Modify: `web/app.py` - 添加新的路由

**Step 1: 添加文件列表 API**

在 `web/app.py` 中添加以下代码（放在文件末尾的路由部分）：

```python
import os
from pathlib import Path

# 支持的文件扩展名
SUPPORTED_MODEL_EXTENSIONS = ('.pt', '.onnx', '.engine', '.weights')
SUPPORTED_VIDEO_EXTENSIONS = ('.mp4', '.avi', '.mov', '.mkv', '.flv', '.wmv', '.webm', '.m4v')

@app.get('/api/files/models')
async def get_available_models():
    """获取可用的YOLO模型文件列表"""
    try:
        models_dir = Path('models')
        if not models_dir.exists():
            return {'models': [], 'error': 'models目录不存在'}
        
        models = []
        for file in models_dir.iterdir():
            if file.is_file() and file.suffix.lower() in SUPPORTED_MODEL_EXTENSIONS:
                # 返回相对路径: models/filename
                models.append(f"models/{file.name}")
        
        models.sort()
        return {'models': models}
    except Exception as e:
        logger.error(f"获取模型列表失败: {e}")
        return {'models': [], 'error': str(e)}

@app.get('/api/files/videos')
async def get_available_videos():
    """获取可用的视频文件列表"""
    try:
        videos_dir = Path('data/video')
        if not videos_dir.exists():
            return {'videos': [], 'error': 'data/video目录不存在'}
        
        videos = []
        for file in videos_dir.iterdir():
            if file.is_file() and file.suffix.lower() in SUPPORTED_VIDEO_EXTENSIONS:
                # 返回相对路径: data/video/filename
                videos.append(f"data/video/{file.name}")
        
        videos.sort()
        return {'videos': videos}
    except Exception as e:
        logger.error(f"获取视频列表失败: {e}")
        return {'videos': [], 'error': str(e)}
```

---

## 后续任务概述

由于篇幅限制，剩余任务将在执行阶段逐步完成：

### Task 5-6: API 客户端和 Pinia Store
- 创建 `web/frontend/src/api/config.ts` 和 `files.ts`
- 创建 `web/frontend/src/stores/config.ts` 状态管理

### Task 7-10: Vue 组件开发
- `InitWizard.vue` - 向导主页面
- `StepCommon.vue` - 公共配置步骤
- `StepChannels.vue` - 通道配置步骤
- `StepAnnotation.vue` - 区域标注步骤
- `StepSummary.vue` - 配置确认步骤

### Task 11: 构建和部署
- 配置 FastAPI 服务前端文件
- 构建并测试

---

**计划完成！** 是否开始执行？建议使用 subagent-driven-development 分步骤完成。
