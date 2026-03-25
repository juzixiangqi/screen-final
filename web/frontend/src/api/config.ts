import { apiClient } from './client'
import type { SystemConfig } from '@/types/config'

export const configApi = {
  // 保存多通道配置
  async saveConfig(config: SystemConfig): Promise<{ success: boolean; message: string }> {
    try {
      const response = await apiClient.post('/init/save_multi_config', config)
      return response.data
    } catch (error) {
      console.error('保存配置失败:', error)
      throw error
    }
  }
}
