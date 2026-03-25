<template>
  <div class="step-common">
    <!-- AI分析配置 -->
    <el-card class="config-card" shadow="never">
      <template #header>
        <div class="card-header">
          <span>🤖 AI 分析配置</span>
        </div>
      </template>
      
      <el-form :model="common" label-width="140px">
        <el-form-item label="启用AI智能分析">
          <el-switch v-model="common.enable_ai_analysis" />
          <div class="form-tip">
            使用GLM-4大模型对违规视频进行二次分析，需要配置GLM_API_KEY环境变量
          </div>
        </el-form-item>
        
        <el-form-item label="AI分析帧数" v-if="common.enable_ai_analysis">
          <el-select v-model="common.ai_analysis_frames" style="width: 200px">
            <el-option label="3帧 (快速)" :value="3" />
            <el-option label="5帧 (推荐)" :value="5" />
            <el-option label="10帧 (详细)" :value="10" />
          </el-select>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 模型配置 -->
    <el-card class="config-card" shadow="never">
      <template #header>
        <div class="card-header">
          <span>🎯 模型配置</span>
        </div>
      </template>
      
      <el-form :model="common" label-width="140px">
        <el-form-item label="YOLO模型">
          <el-select 
            v-model="common.model_path" 
            placeholder="选择模型文件"
            style="width: 400px"
            filterable
          >
            <el-option
              v-for="model in availableModels"
              :key="model"
              :label="getFilename(model)"
              :value="model"
            />
          </el-select>
          <div class="form-tip">从 models/ 目录加载的可用模型文件</div>
        </el-form-item>
        
        <el-form-item label="输入图像尺寸">
          <el-select v-model="common.yolo_imgsz" style="width: 200px">
            <el-option label="320 (最快)" :value="320" />
            <el-option label="480 (平衡)" :value="480" />
            <el-option label="640 (推荐)" :value="640" />
            <el-option label="800 (高精度)" :value="800" />
          </el-select>
        </el-form-item>
        
        <el-form-item label="强制使用CPU">
          <el-switch v-model="common.force_cpu" />
          <div class="form-tip">禁用GPU计算，仅使用CPU进行推理</div>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 类别检测配置 -->
    <el-card class="config-card" shadow="never">
      <template #header>
        <div class="card-header">
          <span>📋 类别检测配置</span>
          <el-button type="primary" size="small" @click="addClass">
            <el-icon><Plus /></el-icon>添加类别
          </el-button>
        </div>
      </template>
      
      <el-alert
        title="为每个YOLO检测类别配置独立的置信度阈值，系统只会检测启用的类别"
        type="info"
        :closable="false"
        style="margin-bottom: 16px"
      />
      
      <el-table :data="common.class_configs" style="width: 100%">
        <el-table-column label="类别ID" width="100">
          <template #default="{ row, $index }">
            <el-input-number 
              v-model="row.class_id" 
              :min="0" 
              :max="999"
              size="small"
              @change="updateClass($index, 'class_id', $event)"
            />
          </template>
        </el-table-column>
        
        <el-table-column label="类别名称" min-width="150">
          <template #default="{ row, $index }">
            <el-input 
              v-model="row.name" 
              size="small"
              @change="updateClass($index, 'name', $event)"
            />
          </template>
        </el-table-column>
        
        <el-table-column label="置信度阈值" width="150">
          <template #default="{ row, $index }">
            <el-input-number 
              v-model="row.confidence" 
              :min="0.1" 
              :max="1.0" 
              :step="0.05"
              size="small"
              @change="updateClass($index, 'confidence', $event)"
            />
          </template>
        </el-table-column>
        
        <el-table-column label="启用" width="80" align="center">
          <template #default="{ row, $index }">
            <el-switch 
              v-model="row.enabled"
              @change="updateClass($index, 'enabled', $event)"
            />
          </template>
        </el-table-column>
        
        <el-table-column label="操作" width="80" align="center">
          <template #default="{ $index }">
            <el-button 
              type="danger" 
              size="small" 
              circle
              :disabled="common.class_configs.length <= 1"
              @click="removeClass($index)"
            >
              <el-icon><Delete /></el-icon>
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      
      <div v-if="enabledClassCount === 0" class="warning-text">
        <el-icon><Warning /></el-icon>
        请至少启用一个检测类别
      </div>
    </el-card>

    <!-- 违规规则配置 -->
    <el-card class="config-card" shadow="never">
      <template #header>
        <div class="card-header">
          <span>⚠️ 违规检测规则</span>
        </div>
      </template>
      
      <div class="rule-list">
        <div 
          v-for="(rule, index) in common.violation_rules" 
          :key="rule.rule_name"
          class="rule-item"
          :class="{ active: rule.enabled }"
        >
          <div class="rule-header">
            <el-checkbox v-model="rule.enabled">
              {{ getRuleLabel(rule.rule_name) }}
            </el-checkbox>
          </div>
          <div class="rule-desc">{{ getRuleDesc(rule.rule_name) }}</div>
        </div>
      </div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { storeToRefs } from 'pinia'
import { useConfigStore } from '@/stores/config'
import type { ClassConfig } from '@/types/config'

const store = useConfigStore()
const { common, availableModels } = storeToRefs(store)

const enabledClassCount = computed(() => 
  common.value.class_configs.filter(c => c.enabled).length
)

function getFilename(path: string): string {
  return path.split('/').pop() || path
}

function addClass() {
  store.addClassConfig()
}

function removeClass(index: number) {
  try {
    store.removeClassConfig(index)
  } catch (err) {
    // 错误已在store中处理
  }
}

function updateClass(index: number, field: keyof ClassConfig, value: any) {
  store.updateClassConfig(index, field, value)
}

function getRuleLabel(ruleName: string): string {
  const labels: Record<string, string> = {
    warning_light: '警示灯违规',
    multi_person: '多人通行违规',
    person_in_area: '区域入侵违规',
    squat: '违规动作检测',
    reverse_entry: '逆向闯入违规',
    prohibited_label: '通用标签检测'
  }
  return labels[ruleName] || ruleName
}

function getRuleDesc(ruleName: string): string {
  const descs: Record<string, string> = {
    warning_light: '检测警示灯开启状态',
    multi_person: '检测门区域通过人数超过阈值',
    person_in_area: '检测人员进入指定区域',
    squat: '检测蹲下等违规动作',
    reverse_entry: '检测人员是否通过与门状态相反的方向进出',
    prohibited_label: '自定义检测YOLO标签，检测到指定标签即触发违规'
  }
  return descs[ruleName] || ''
}
</script>

<style scoped>
.step-common {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.config-card {
  margin-bottom: 8px;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 16px;
  font-weight: 500;
}

.form-tip {
  font-size: 12px;
  color: #909399;
  margin-top: 4px;
}

.warning-text {
  color: #e6a23c;
  margin-top: 12px;
  display: flex;
  align-items: center;
  gap: 8px;
}

.rule-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.rule-item {
  padding: 16px;
  border: 1px solid #dcdfe6;
  border-radius: 4px;
  background: #f5f7fa;
  transition: all 0.3s;
}

.rule-item.active {
  border-color: #67c23a;
  background: #f0f9eb;
}

.rule-header {
  margin-bottom: 8px;
}

.rule-desc {
  font-size: 13px;
  color: #606266;
}
</style>
