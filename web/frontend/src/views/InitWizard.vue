<template>
  <div class="init-wizard">
    <div class="header">
      <h1>多通道系统初始化配置</h1>
      <p class="subtitle">请按照向导完成系统初始化设置</p>
    </div>

    <el-card class="wizard-card">
      <el-steps :active="currentStep - 1" finish-status="success" class="wizard-steps">
        <el-step title="公共配置">
          <template #icon>
            <el-icon><Setting /></el-icon>
          </template>
        </el-step>
        <el-step title="通道配置">
          <template #icon>
            <el-icon><VideoCamera /></el-icon>
          </template>
        </el-step>
        <el-step title="区域标注">
          <template #icon>
            <el-icon><Crop /></el-icon>
          </template>
        </el-step>
        <el-step title="确认保存">
          <template #icon>
            <el-icon><Check /></el-icon>
          </template>
        </el-step>
      </el-steps>

      <div class="step-content">
        <StepCommon v-if="currentStep === 1" />
        <StepChannels v-else-if="currentStep === 2" />
        <StepAnnotation v-else-if="currentStep === 3" />
        <StepSummary v-else-if="currentStep === 4" />
      </div>

      <div class="actions">
        <el-button
          v-if="currentStep > 1"
          size="large"
          @click="prevStep"
        >
          <el-icon><ArrowLeft /></el-icon>
          上一步
        </el-button>
        <el-button
          v-if="currentStep < 4"
          type="primary"
          size="large"
          @click="nextStep"
        >
          下一步
          <el-icon><ArrowRight /></el-icon>
        </el-button>
        <el-button
          v-if="currentStep === 4"
          type="success"
          size="large"
          :loading="saving"
          @click="save"
        >
          <el-icon><CircleCheck /></el-icon>
          保存配置
        </el-button>
      </div>
    </el-card>

    <el-dialog
      v-model="showSuccess"
      title="配置成功"
      width="400px"
      :show-close="false"
      :close-on-click-modal="false"
      :close-on-press-escape="false"
      align-center
    >
      <div class="success-content">
        <el-icon class="success-icon"><CircleCheck /></el-icon>
        <p class="success-text">系统配置已成功保存！</p>
        <p class="redirect-text">{{ redirectCountdown }}秒后自动跳转到主页面...</p>
      </div>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { storeToRefs } from 'pinia'
import {
  Setting,
  VideoCamera,
  Crop,
  Check,
  ArrowLeft,
  ArrowRight,
  CircleCheck
} from '@element-plus/icons-vue'
import { useConfigStore } from '@/stores/config'

import StepCommon from '@/components/init-wizard/StepCommon.vue'
import StepChannels from '@/components/init-wizard/StepChannels.vue'
import StepAnnotation from '@/components/init-wizard/StepAnnotation.vue'
import StepSummary from '@/components/init-wizard/StepSummary.vue'

const router = useRouter()
const configStore = useConfigStore()
const { currentStep } = storeToRefs(configStore)

const saving = ref(false)
const showSuccess = ref(false)
const redirectCountdown = ref(3)
let countdownTimer: ReturnType<typeof setInterval> | null = null

const nextStep = () => {
  if (currentStep.value < 4) {
    configStore.nextStep()
  }
}

const prevStep = () => {
  if (currentStep.value > 1) {
    configStore.prevStep()
  }
}

const save = async () => {
  saving.value = true
  try {
    await configStore.saveConfig()
    showSuccess.value = true
    startRedirectCountdown()
  } catch (error) {
    console.error('保存配置失败:', error)
  } finally {
    saving.value = false
  }
}

const startRedirectCountdown = () => {
  redirectCountdown.value = 3
  countdownTimer = setInterval(() => {
    redirectCountdown.value--
    if (redirectCountdown.value <= 0) {
      if (countdownTimer) {
        clearInterval(countdownTimer)
      }
      router.push('/')
    }
  }, 1000)
}

onMounted(async () => {
  await configStore.fetchModels()
  await configStore.fetchVideos()
})

onUnmounted(() => {
  if (countdownTimer) {
    clearInterval(countdownTimer)
  }
})
</script>

<style scoped>
.init-wizard {
  width: 100%;
  min-height: 100%;
  padding: 40px 20px;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
  display: flex;
  flex-direction: column;
  align-items: center;
}

.header {
  text-align: center;
  margin-bottom: 30px;
  color: #ffffff;
}

.header h1 {
  font-size: 32px;
  font-weight: 600;
  margin: 0 0 8px 0;
  text-shadow: 0 2px 4px rgba(0, 0, 0, 0.1);
}

.subtitle {
  font-size: 16px;
  opacity: 0.9;
  margin: 0;
}

.wizard-card {
  width: 100%;
  max-width: 1400px;
  border-radius: 12px;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.1);
}

.wizard-steps {
  margin-bottom: 40px;
  padding: 20px 40px;
}

.step-content {
  min-height: 400px;
  padding: 0 40px;
}

.actions {
  display: flex;
  justify-content: center;
  gap: 16px;
  padding: 30px 40px;
  border-top: 1px solid #e4e7ed;
  margin-top: 20px;
}

.actions .el-button {
  min-width: 120px;
  display: flex;
  align-items: center;
  gap: 6px;
}

.success-content {
  text-align: center;
  padding: 20px 0;
}

.success-icon {
  font-size: 64px;
  color: #67c23a;
  margin-bottom: 16px;
}

.success-text {
  font-size: 18px;
  color: #303133;
  margin: 0 0 8px 0;
  font-weight: 500;
}

.redirect-text {
  font-size: 14px;
  color: #909399;
  margin: 0;
}

:deep(.el-step__title) {
  font-size: 15px;
  font-weight: 500;
}

:deep(.el-step__icon) {
  width: 32px;
  height: 32px;
  font-size: 16px;
}

:deep(.el-step__line) {
  top: 16px !important;
}
</style>
