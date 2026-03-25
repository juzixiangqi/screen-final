import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import { 
  Plus, Delete, Edit, Warning, CircleCheck, 
  VideoCamera, Document, Setting, ArrowRight, ArrowLeft 
} from '@element-plus/icons-vue'

import App from './App.vue'
import './style.css'

const app = createApp(App)

// 按需注册 Element Plus 图标
app.component('Plus', Plus)
app.component('Delete', Delete)
app.component('Edit', Edit)
app.component('Warning', Warning)
app.component('CircleCheck', CircleCheck)
app.component('VideoCamera', VideoCamera)
app.component('Document', Document)
app.component('Setting', Setting)
app.component('ArrowRight', ArrowRight)
app.component('ArrowLeft', ArrowLeft)

// 使用插件
app.use(createPinia())
app.use(ElementPlus)

app.mount('#app')
