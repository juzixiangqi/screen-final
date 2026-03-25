<template>
  <div class="step-channels">
    <el-alert
      title="配置最多8个视频通道。只有启用的通道会在后台运行。"
      type="info"
      :closable="false"
      style="margin-bottom: 20px"
    />
    
    <div class="channels-grid">
      <el-card
        v-for="(channel, index) in channels"
        :key="channel.channel_id"
        class="channel-card"
        :class="{ active: channel.enabled }"
        shadow="hover"
      >
        <template #header>
          <div class="card-header">
            <span class="channel-title">
              {{ channel.channel_id }} - {{ channel.channel_name }}
            </span>
            <el-switch
              v-model="channel.enabled"
              @change="toggleChannel(index)"
              active-text="启用"
              inactive-text="禁用"
            />
          </div>
        </template>
        
        <div v-if="channel.enabled" class="channel-config">
          <el-form label-position="top">
            <el-form-item label="通道名称">
              <el-input
                v-model="channel.channel_name"
                @change="updateChannelName(index, channel.channel_name)"
                placeholder="输入通道名称"
              />
            </el-form-item>
            
            <el-form-item label="视频源类型">
              <el-radio-group v-model="channel.video_source.type"
                @change="onVideoTypeChange(index, channel.video_source.type)"
              >
                <el-radio label="camera">摄像头 (RTSP/USB)</el-radio>
                <el-radio label="file">本地视频文件</el-radio>
              </el-radio-group>
            </el-form-item>
            
            <el-form-item label="视频源地址">
              <!-- 摄像头输入 -->
              <el-input
                v-if="channel.video_source.type === 'camera'"
                v-model="channel.video_source.path"
                @change="updateChannelVideoSource(index, 'camera', channel.video_source.path)"
                placeholder="rtsp://... 或 摄像头索引(如0)"
              />
              
              <!-- 视频文件选择 -->
              <el-select
                v-else
                v-model="channel.video_source.path"
                @change="updateChannelVideoSource(index, 'file', channel.video_source.path)"
                placeholder="选择视频文件"
                style="width: 100%"
                filterable
              >
                <el-option
                  v-for="video in availableVideos"
                  :key="video"
                  :label="getFilename(video)"
                  :value="video"
                />
              </el-select>
              
              <div class="form-tip">
                <template v-if="channel.video_source.type === 'camera'">
                  RTSP示例: rtsp://admin:password@192.168.1.100:554/stream1 或 USB摄像头索引: 0
                </template>
                <template v-else>
                  从 data/video/ 目录选择视频文件
                </template>
              </div>
            </el-form-item>
          </el-form>
        </div>
        
        <div v-else class="disabled-hint">
          <el-icon><InfoFilled /></el-icon>
          该通道已禁用，不会在后端运行
        </div>
      </el-card>
    </div>
    
    <div class="summary">
      <el-tag type="success">已启用: {{ enabledCount }} 个通道</el-tag>
      <el-tag type="info">已禁用: {{ disabledCount }} 个通道</el-tag>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { storeToRefs } from 'pinia'
import { useConfigStore } from '@/stores/config'

const store = useConfigStore()
const { channels, availableVideos } = storeToRefs(store)

const enabledCount = computed(() => 
  channels.value.filter(ch => ch.enabled).length
)

const disabledCount = computed(() => 
  channels.value.filter(ch => !ch.enabled).length
)

function getFilename(path: string): string {
  return path.split('/').pop() || path
}

function toggleChannel(index: number) {
  store.toggleChannel(index)
}

function updateChannelName(index: number, name: string) {
  store.updateChannelName(index, name)
}

function updateChannelVideoSource(index: number, type: 'camera' | 'file', path: string) {
  store.updateChannelVideoSource(index, type, path)
}

function onVideoTypeChange(index: number, type: 'camera' | 'file') {
  // 切换类型时清空路径
  store.updateChannelVideoSource(index, type, '')
}
</script>

<style scoped>
.step-channels {
  padding: 10px 0;
}

.channels-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(400px, 1fr));
  gap: 20px;
  margin-bottom: 20px;
}

.channel-card {
  transition: all 0.3s;
}

.channel-card.active {
  border-color: #67c23a;
}

.channel-card:not(.active) {
  opacity: 0.7;
  background: #f5f7fa;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.channel-title {
  font-size: 16px;
  font-weight: 500;
}

.channel-config {
  padding-top: 10px;
}

.form-tip {
  font-size: 12px;
  color: #909399;
  margin-top: 4px;
}

.disabled-hint {
  color: #909399;
  text-align: center;
  padding: 20px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
}

.summary {
  display: flex;
  gap: 12px;
  justify-content: center;
  padding: 20px;
}
</style>
