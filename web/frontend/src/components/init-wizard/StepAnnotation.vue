<template>
  <div class="step-annotation">
    <el-alert
      title="为每个启用的通道标注YOLO检测区域和门区域。多人通行违规、逆向闯入违规等规则需要配置门区域。"
      type="info"
      :closable="false"
      style="margin-bottom: 20px"
    />
    
    <div class="annotation-container">
      <!-- 左侧通道选择 -->
      <div class="channel-sidebar">
        <h4>选择通道</h4>
        <el-menu
          :default-active="selectedChannelId"
          @select="selectChannel"
        >
          <el-menu-item
            v-for="channel in enabledChannels"
            :key="channel.channel_id"
            :index="channel.channel_id"
          >
            <el-icon><VideoCamera /></el-icon>
            <span>{{ channel.channel_name }}</span>
            <el-tag 
              v-if="!hasAnnotation(channel.channel_id)" 
              type="warning" 
              size="small"
              style="margin-left: 8px"
            >
              未标注
            </el-tag>
          </el-menu-item>
        </el-menu>
      </div>
      
      <!-- 右侧标注区域 -->
      <div class="annotation-main">
        <div v-if="selectedChannel" class="annotation-workspace">
          <!-- 工具栏 -->
          <div class="toolbar">
            <el-button 
              :type="currentTool === 'detection' ? 'primary' : 'default'"
              @click="setTool('detection')"
            >
              <el-icon><Crop /></el-icon>
              检测区域
            </el-button>
            
            <el-button 
              :type="currentTool === 'door' ? 'primary' : 'default'"
              @click="setTool('door')"
            >
              <el-icon><DoorOpen /></el-icon>
              门区域
            </el-button>
            
            <el-button @click="clearAnnotation">
              <el-icon><Delete /></el-icon>
              清除
            </el-button>
          </div>
          
          <!-- 画布 -->
          <div class="canvas-wrapper">
            <canvas
              ref="canvasRef"
              class="annotation-canvas"
              @mousedown="onMouseDown"
              @mousemove="onMouseMove"
              @mouseup="onMouseUp"
              @mouseleave="onMouseUp"
            />
            
            <div v-if="!frameLoaded" class="canvas-placeholder">
              <el-icon :size="48" color="#909399"><Picture /></el-icon>
              <p>请先配置视频源并启动通道以获取视频帧</p>
            </div>
          </div>
          
          <!-- 标注信息 -->
          <div class="annotation-info">
            <h4>已标注区域</h4>
            
            <div v-if="currentAnnotation?.detection_area" class="info-item">
              <strong>检测区域:</strong>
              <span>
                ({{ currentAnnotation.detection_area.x1 }}, {{ currentAnnotation.detection_area.y1 }}) -
                ({{ currentAnnotation.detection_area.x2 }}, {{ currentAnnotation.detection_area.y2 }})
              </span>
            </div>
            
            <div v-if="currentAnnotation?.doors?.length" class="info-item">
              <strong>门区域 ({{ currentAnnotation.doors.length }}个):</strong>
              <ul>
                <li v-for="(door, idx) in currentAnnotation.doors" :key="idx">
                  {{ door.door_name || door.door_id }}: 
                  ({{ door.door_area.x1 }}, {{ door.door_area.y1 }}) -
                  ({{ door.door_area.x2 }}, {{ door.door_area.y2 }})
                </li>
              </ul>
            </div>
            
            <el-alert
              v-if="!currentAnnotation?.detection_area"
              title="请先标注检测区域"
              type="warning"
              :closable="false"
            />
          </div>
        </div>
        
        <div v-else class="no-channel">
          <el-empty description="请从左侧选择一个通道" />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted } from 'vue'
import { storeToRefs } from 'pinia'
import { useConfigStore } from '@/stores/config'
import type { Area, DoorConfig, AnnotationData } from '@/types/config'

const store = useConfigStore()
const { enabledChannels, annotations } = storeToRefs(store)

// 画布相关
const canvasRef = ref<HTMLCanvasElement | null>(null)
const frameLoaded = ref(false)
const currentTool = ref<'detection' | 'door'>('detection')

// 当前选中的通道
const selectedChannelId = ref('')

const selectedChannel = computed(() => 
  enabledChannels.value.find(ch => ch.channel_id === selectedChannelId.value)
)

const currentAnnotation = computed(() => 
  selectedChannelId.value ? annotations.value[selectedChannelId.value] : null
)

// 绘制状态
const isDrawing = ref(false)
const startPos = ref({ x: 0, y: 0 })
const currentRect = ref<Area | null>(null)

// 选择通道
function selectChannel(channelId: string) {
  selectedChannelId.value = channelId
  loadFrame()
}

// 检查是否已标注
function hasAnnotation(channelId: string): boolean {
  const anno = annotations.value[channelId]
  return !!anno?.detection_area
}

// 设置工具
function setTool(tool: 'detection' | 'door') {
  currentTool.value = tool
}

// 清除标注
function clearAnnotation() {
  if (!selectedChannelId.value) return
  
  store.setAnnotation(selectedChannelId.value, {
    detection_area: null,
    doors: []
  })
  
  drawAnnotations()
}

// 加载视频帧（模拟）
function loadFrame() {
  // 实际项目中这里应该从后端获取视频帧
  // 现在使用灰色背景模拟
  frameLoaded.value = false
  
  setTimeout(() => {
    frameLoaded.value = true
    initCanvas()
  }, 100)
}

// 初始化画布
function initCanvas() {
  const canvas = canvasRef.value
  if (!canvas) return
  
  // 设置画布大小（模拟 640x480 视频）
  canvas.width = 640
  canvas.height = 480
  
  drawAnnotations()
}

// 绘制背景和标注
function drawAnnotations() {
  const canvas = canvasRef.value
  if (!canvas) return
  
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  
  // 清空画布
  ctx.clearRect(0, 0, canvas.width, canvas.height)
  
  // 绘制背景（模拟视频帧）
  ctx.fillStyle = '#f0f0f0'
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  
  // 绘制网格
  ctx.strokeStyle = '#ddd'
  ctx.lineWidth = 1
  for (let i = 0; i < canvas.width; i += 40) {
    ctx.beginPath()
    ctx.moveTo(i, 0)
    ctx.lineTo(i, canvas.height)
    ctx.stroke()
  }
  for (let i = 0; i < canvas.height; i += 40) {
    ctx.beginPath()
    ctx.moveTo(0, i)
    ctx.lineTo(canvas.width, i)
    ctx.stroke()
  }
  
  // 绘制已保存的标注
  const anno = currentAnnotation.value
  if (anno) {
    // 绘制检测区域
    if (anno.detection_area) {
      ctx.strokeStyle = '#409eff'
      ctx.lineWidth = 3
      ctx.strokeRect(
        anno.detection_area.x1,
        anno.detection_area.y1,
        anno.detection_area.x2 - anno.detection_area.x1,
        anno.detection_area.y2 - anno.detection_area.y1
      )
      
      // 标签
      ctx.fillStyle = '#409eff'
      ctx.font = '14px Microsoft YaHei'
      ctx.fillText('检测区域', anno.detection_area.x1, anno.detection_area.y1 - 5)
    }
    
    // 绘制门区域
    anno.doors.forEach((door, index) => {
      ctx.strokeStyle = '#67c23a'
      ctx.lineWidth = 3
      ctx.strokeRect(
        door.door_area.x1,
        door.door_area.y1,
        door.door_area.x2 - door.door_area.x1,
        door.door_area.y2 - door.door_area.y1
      )
      
      ctx.fillStyle = '#67c23a'
      ctx.font = '14px Microsoft YaHei'
      ctx.fillText(`门${index + 1}`, door.door_area.x1, door.door_area.y1 - 5)
    })
  }
  
  // 绘制当前正在绘制的矩形
  if (currentRect.value) {
    ctx.strokeStyle = currentTool.value === 'detection' ? '#409eff' : '#67c23a'
    ctx.lineWidth = 2
    ctx.setLineDash([5, 5])
    ctx.strokeRect(
      currentRect.value.x1,
      currentRect.value.y1,
      currentRect.value.x2 - currentRect.value.x1,
      currentRect.value.y2 - currentRect.value.y1
    )
    ctx.setLineDash([])
  }
}

// 鼠标事件处理
function onMouseDown(e: MouseEvent) {
  if (!frameLoaded.value) return
  
  const canvas = canvasRef.value
  if (!canvas) return
  
  const rect = canvas.getBoundingClientRect()
  const x = e.clientX - rect.left
  const y = e.clientY - rect.top
  
  isDrawing.value = true
  startPos.value = { x, y }
  currentRect.value = { x1: x, y1: y, x2: x, y2: y }
}

function onMouseMove(e: MouseEvent) {
  if (!isDrawing.value || !currentRect.value) return
  
  const canvas = canvasRef.value
  if (!canvas) return
  
  const rect = canvas.getBoundingClientRect()
  const x = e.clientX - rect.left
  const y = e.clientY - rect.top
  
  currentRect.value = {
    x1: Math.min(startPos.value.x, x),
    y1: Math.min(startPos.value.y, y),
    x2: Math.max(startPos.value.x, x),
    y2: Math.max(startPos.value.y, y)
  }
  
  drawAnnotations()
}

function onMouseUp() {
  if (!isDrawing.value || !currentRect.value) return
  
  isDrawing.value = false
  
  // 检查矩形是否有效（最小尺寸）
  const minSize = 20
  const width = currentRect.value.x2 - currentRect.value.x1
  const height = currentRect.value.y2 - currentRect.value.y1
  
  if (width < minSize || height < minSize) {
    currentRect.value = null
    drawAnnotations()
    return
  }
  
  // 保存标注
  if (selectedChannelId.value) {
    const existingAnno = currentAnnotation.value || { detection_area: null, doors: [] }
    
    if (currentTool.value === 'detection') {
      store.setAnnotation(selectedChannelId.value, {
        ...existingAnno,
        detection_area: currentRect.value
      })
    } else {
      const newDoor: DoorConfig = {
        door_id: `door_${(existingAnno.doors?.length || 0) + 1}`,
        door_name: `门${(existingAnno.doors?.length || 0) + 1}`,
        door_area: currentRect.value
      }
      store.setAnnotation(selectedChannelId.value, {
        ...existingAnno,
        doors: [...(existingAnno.doors || []), newDoor]
      })
    }
  }
  
  currentRect.value = null
  drawAnnotations()
}

// 监听标注变化
watch(() => currentAnnotation.value, () => {
  drawAnnotations()
}, { deep: true })

// 初始化
onMounted(() => {
  if (enabledChannels.value.length > 0) {
    selectChannel(enabledChannels.value[0].channel_id)
  }
})
</script>

<style scoped>
.step-annotation {
  padding: 10px 0;
}

.annotation-container {
  display: flex;
  gap: 20px;
  height: 600px;
}

.channel-sidebar {
  width: 250px;
  flex-shrink: 0;
}

.channel-sidebar h4 {
  margin-bottom: 12px;
  color: #303133;
}

.annotation-main {
  flex: 1;
  display: flex;
  flex-direction: column;
}

.annotation-workspace {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.toolbar {
  display: flex;
  gap: 12px;
}

.canvas-wrapper {
  position: relative;
  background: #f5f7fa;
  border: 2px dashed #dcdfe6;
  border-radius: 4px;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 400px;
}

.annotation-canvas {
  cursor: crosshair;
  max-width: 100%;
  max-height: 480px;
}

.canvas-placeholder {
  position: absolute;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  color: #909399;
}

.annotation-info {
  padding: 16px;
  background: #f5f7fa;
  border-radius: 4px;
}

.annotation-info h4 {
  margin-bottom: 12px;
  color: #303133;
}

.info-item {
  margin-bottom: 8px;
  font-size: 14px;
}

.info-item ul {
  margin-top: 4px;
  padding-left: 20px;
}

.no-channel {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
}
</style>
