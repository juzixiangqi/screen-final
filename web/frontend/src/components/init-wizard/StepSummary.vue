<template>
  <div class="step-summary">
    <el-alert
      title="请仔细检查以下配置信息，确认无误后保存"
      type="info"
      :closable="false"
      show-icon
      style="margin-bottom: 20px"
    />
    
    <!-- 公共配置摘要 -->
    <el-card class="summary-card" shadow="never">
      <template #header>
        <div class="card-header">
          <span>📋 公共配置</span>
          <el-button type="primary" size="small" @click="goToStep(1)">修改</el-button>
        </div>
      </template>
      
      <el-descriptions :column="2" border>
        <el-descriptions-item label="AI智能分析">
          <el-tag :type="common.enable_ai_analysis ? 'success' : 'info'">
            {{ common.enable_ai_analysis ? '启用' : '禁用' }}
          </el-tag>
        </el-descriptions-item>
        
        <el-descriptions-item label="AI分析帧数" v-if="common.enable_ai_analysis">
          {{ common.ai_analysis_frames }} 帧
        </el-descriptions-item>
        
        <el-descriptions-item label="YOLO模型">
          {{ getFilename(common.model_path) }}
        </el-descriptions-item>
        
        <el-descriptions-item label="输入图像尺寸">
          {{ common.yolo_imgsz }}
        </el-descriptions-item>
        
        <el-descriptions-item label="强制使用CPU">
          <el-tag :type="common.force_cpu ? 'warning' : 'success'">
            {{ common.force_cpu ? '是' : '否' }}
          </el-tag>
        </el-descriptions-item>
      </el-descriptions>
      
      <div class="section-title">检测类别</div>
      <el-table :data="enabledClassConfigs" size="small" style="width: 100%">
        <el-table-column label="类别ID" prop="class_id" width="80" />
        <el-table-column label="类别名称" prop="name" />
        <el-table-column label="置信度阈值" prop="confidence" width="120">
          <template #default="{ row }">
            {{ row.confidence }}
          </template>
        </el-table-column>
      </el-table>
      
      <div class="section-title">启用的违规规则</div>
      
      <el-tag
        v-for="rule in enabledRules"
        :key="rule.rule_name"
        type="danger"
        style="margin-right: 8px; margin-bottom: 8px"
      >
        {{ getRuleLabel(rule.rule_name) }}
      </el-tag>
    </el-card>
    
    <!-- 通道配置摘要 -->
    <el-card class="summary-card" shadow="never">
      <template #header>
        <div class="card-header">
          <span>📹 通道配置 ({{ enabledChannels.length }} 个已启用)</span>
          <el-button type="primary" size="small" @click="goToStep(2)">修改</el-button>
        </div>
      </template>
      
      <el-table :data="enabledChannels" style="width: 100%">
        <el-table-column label="通道" min-width="120">
          <template #default="{ row }">
            <strong>{{ row.channel_id }}</strong>
            <br />
            <span class="text-secondary">{{ row.channel_name }}</span>
          </template>
        </el-table-column>
        
        <el-table-column label="视频源" min-width="200">
          <template #default="{ row }">
            <el-tag size="small" :type="row.video_source.type === 'camera' ? 'primary' : 'success'">
              {{ row.video_source.type === 'camera' ? '摄像头' : '视频文件' }}
            </el-tag>
            <br />
            <span class="text-small text-secondary">{{ row.video_source.path || '未配置' }}</span>
          </template>
        </el-table-column>
        
        <el-table-column label="检测区域" width="100" align="center">
          <template #default="{ row }">
            <el-tag v-if="annotations[row.channel_id]?.detection_area" type="success">已标注</el-tag>
            <el-tag v-else type="warning">未标注</el-tag>
          </template>
        </el-table-column>
        
        <el-table-column label="门区域" width="100" align="center">
          <template #default="{ row }">
            <span v-if="annotations[row.channel_id]?.doors?.length">
              {{ annotations[row.channel_id].doors.length }} 个
            </span>
            <span v-else class="text-secondary">无</span>
          </template>
        </el-table-column>
        
        <el-table-column label="操作" width="80" align="center">
          <template #default="{ row }">
            <el-button type="primary" size="small" @click="editChannel(row.channel_id)">编辑</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
    
    <!-- 保存提示 -->
    <el-alert
      v-if="!allChannelsAnnotated"
      title="警告：存在未标注检测区域的通道，这些通道可能无法正常工作"
      type="warning"
      :closable="false"
      show-icon
      style="margin-top: 20px"
    />
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { storeToRefs } from 'pinia'
import { useConfigStore } from '@/stores/config'

const store = useConfigStore()
const { common, enabledChannels, annotations } = storeToRefs(store)

// 启用的类别配置
const enabledClassConfigs = computed(() =>
  common.value.class_configs.filter(c => c.enabled)
)

// 启用的违规规则
const enabledRules = computed(() =>
  common.value.violation_rules.filter(r => r.enabled)
)

// 检查是否所有通道都已标注
const allChannelsAnnotated = computed(() =>
  enabledChannels.value.every(ch => annotations.value[ch.channel_id]?.detection_area)
)

function getFilename(path: string): string {
  return path.split('/').pop() || path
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

function goToStep(step: number) {
  store.setStep(step)
}

function editChannel(channelId: string) {
  // 切换到标注步骤，并选中该通道
  store.setStep(3)
  // 这里可以通过事件或全局状态传递选中的通道ID
}
</script>

<style scoped>
.step-summary {
  padding: 10px 0;
}

.summary-card {
  margin-bottom: 20px;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 16px;
  font-weight: 500;
}

.section-title {
  font-size: 14px;
  font-weight: 500;
  color: #606266;
  margin: 16px 0 8px;
  padding-left: 8px;
  border-left: 4px solid #409eff;
}

.text-secondary {
  color: #909399;
}

.text-small {
  font-size: 12px;
}
</style>
