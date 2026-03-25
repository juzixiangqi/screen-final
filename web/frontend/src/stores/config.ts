import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { 
  SystemConfig, 
  CommonConfig, 
  ChannelConfig, 
  ClassConfig,
  AnnotationData 
} from '@/types/config'
import { configApi } from '@/api/config'
import { filesApi } from '@/api/files'

// 默认类别配置
const DEFAULT_CLASS_CONFIGS: ClassConfig[] = [
  { class_id: 0, name: 'person', confidence: 0.5, enabled: true },
  { class_id: 1, name: 'door_open', confidence: 0.5, enabled: true },
  { class_id: 2, name: 'door_closed', confidence: 0.5, enabled: true },
  { class_id: 3, name: 'warning_light', confidence: 0.5, enabled: true },
  { class_id: 4, name: 'bottle', confidence: 0.5, enabled: false },
  { class_id: 5, name: 'safety_vest', confidence: 0.5, enabled: false }
]

// 默认公共配置
const DEFAULT_COMMON_CONFIG: CommonConfig = {
  model_path: 'models/yolov8s.pt',
  force_cpu: false,
  class_configs: JSON.parse(JSON.stringify(DEFAULT_CLASS_CONFIGS)),
  detection_fps: -1,
  yolo_imgsz: 640,
  enable_performance_logging: false,
  tracking_max_age: 30,
  tracking_min_hits: 3,
  buffer_duration: 10,
  max_buffer_size_mb: 500,
  violation_retention_days: 30,
  video_codec: 'H264',
  video_quality: 23,
  multi_person_threshold: 1,
  warning_light_min_frames: 3,
  web_port: 8080,
  web_host: '127.0.0.1',
  enable_ai_analysis: true,
  ai_analysis_frames: 5,
  violation_rules: [
    { rule_name: 'warning_light', enabled: true, parameters: { min_frames: 3 } },
    { rule_name: 'multi_person', enabled: false, parameters: { threshold: 1 } }
  ]
}

// 创建默认通道
function createDefaultChannel(index: number): ChannelConfig {
  return {
    channel_id: `channel_${index + 1}`,
    channel_name: `通道${index + 1}`,
    video_source: { type: 'camera', path: '' },
    detection_area: null,
    doors: [],
    enabled: index < 4,
    stream_active: true
  }
}

export const useConfigStore = defineStore('config', () => {
  // ============ State ============
  const currentStep = ref(1)
  const common = ref<CommonConfig>(JSON.parse(JSON.stringify(DEFAULT_COMMON_CONFIG)))
  const channels = ref<ChannelConfig[]>(Array.from({ length: 8 }, (_, i) => createDefaultChannel(i)))
  const annotations = ref<Record<string, AnnotationData>>({})
  
  // 文件列表
  const availableModels = ref<string[]>([])
  const availableVideos = ref<string[]>([])
  
  // 加载状态
  const isLoading = ref(false)
  const error = ref<string | null>(null)

  // ============ Getters ============
  const enabledChannels = computed(() => channels.value.filter(ch => ch.enabled))
  
  const canProceed = computed(() => {
    switch (currentStep.value) {
      case 1:
        return common.value.class_configs.some(c => c.enabled)
      case 2:
        return enabledChannels.value.length > 0
      case 3:
        return enabledChannels.value.every(ch => annotations.value[ch.channel_id]?.detection_area)
      default:
        return true
    }
  })

  // ============ Actions ============
  
  // 设置当前步骤
  function setStep(step: number) {
    currentStep.value = step
  }

  // 加载可用模型列表
  async function loadAvailableModels() {
    try {
      availableModels.value = await filesApi.getModels()
      // 如果当前选择的模型不在列表中，选择第一个
      if (availableModels.value.length > 0 && !availableModels.value.includes(common.value.model_path)) {
        common.value.model_path = availableModels.value[0]
      }
    } catch (err) {
      console.error('加载模型列表失败:', err)
      error.value = '加载模型列表失败'
    }
  }

  // 加载可用视频列表
  async function loadAvailableVideos() {
    try {
      availableVideos.value = await filesApi.getVideos()
    } catch (err) {
      console.error('加载视频列表失败:', err)
      error.value = '加载视频列表失败'
    }
  }

  // 切换通道启用状态
  function toggleChannel(index: number) {
    channels.value[index].enabled = !channels.value[index].enabled
  }

  // 更新通道视频源
  function updateChannelVideoSource(index: number, type: 'camera' | 'file', path: string) {
    channels.value[index].video_source = { type, path }
  }

  // 更新通道名称
  function updateChannelName(index: number, name: string) {
    channels.value[index].channel_name = name
  }

  // 添加类别配置
  function addClassConfig() {
    const newId = Math.max(...common.value.class_configs.map(c => c.class_id), -1) + 1
    common.value.class_configs.push({
      class_id: newId,
      name: `class_${newId}`,
      confidence: 0.5,
      enabled: true
    })
  }

  // 删除类别配置
  function removeClassConfig(index: number) {
    if (common.value.class_configs.length <= 1) {
      throw new Error('至少需要保留一个类别配置')
    }
    common.value.class_configs.splice(index, 1)
  }

  // 更新类别配置
  function updateClassConfig(index: number, field: keyof ClassConfig, value: any) {
    common.value.class_configs[index] = {
      ...common.value.class_configs[index],
      [field]: value
    }
  }

  // 设置标注数据
  function setAnnotation(channelId: string, data: AnnotationData) {
    annotations.value[channelId] = data
    // 同步更新通道配置
    const channel = channels.value.find(ch => ch.channel_id === channelId)
    if (channel) {
      channel.detection_area = data.detection_area
      channel.doors = data.doors
    }
  }

  // 保存配置
  async function saveConfiguration(): Promise<boolean> {
    try {
      isLoading.value = true
      error.value = null
      
      const config: SystemConfig = {
        common: common.value,
        channels: enabledChannels.value
      }
      
      const result = await configApi.saveConfig(config)
      return result.success
    } catch (err) {
      error.value = err instanceof Error ? err.message : '保存配置失败'
      return false
    } finally {
      isLoading.value = false
    }
  }

  // 重置配置
  function resetConfig() {
    common.value = JSON.parse(JSON.stringify(DEFAULT_COMMON_CONFIG))
    channels.value = Array.from({ length: 8 }, (_, i) => createDefaultChannel(i))
    annotations.value = {}
    currentStep.value = 1
  }

  return {
    // State
    currentStep,
    common,
    channels,
    annotations,
    availableModels,
    availableVideos,
    isLoading,
    error,
    
    // Getters
    enabledChannels,
    canProceed,
    
    // Actions
    setStep,
    loadAvailableModels,
    loadAvailableVideos,
    toggleChannel,
    updateChannelVideoSource,
    updateChannelName,
    addClassConfig,
    removeClassConfig,
    updateClassConfig,
    setAnnotation,
    saveConfiguration,
    resetConfig
  }
})
