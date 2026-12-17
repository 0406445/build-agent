import { apiGet } from './client'

/** 后端健康检查响应（GET /health）。 */
export interface HealthResponse {
  status: string
  [key: string]: unknown
}

export function getHealth(): Promise<HealthResponse> {
  return apiGet<HealthResponse>('/health')
}
