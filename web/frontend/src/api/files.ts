import { apiClient } from './client'

interface FilesResponse {
  models?: string[]
  videos?: string[]
  error?: string
}

export const filesApi = {
  // 获取可用模型列表
  async getModels(): Promise<string[]> {
    try {
      const response = await apiClient.get<FilesResponse>('/files/models')
      return response.data.models || []
    } catch (error) {
      console.error('获取模型列表失败:', error)
      return []
    }
  },

  // 获取可用视频列表
  async getVideos(): Promise<string[]> {
    try {
      const response = await apiClient.get<FilesResponse>('/files/videos')
      return response.data.videos || []
    } catch (error) {
      console.error('获取视频列表失败:', error)
      return []
    }
  }
}
