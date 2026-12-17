import { apiGet, apiPut } from './client'

export interface AgentRuntimeConfig {
  memory_mb: number
  cpu: number
  max_concurrency: number
  idle_minutes: number
}

export function getRuntimeConfig(agentId: string): Promise<AgentRuntimeConfig> {
  return apiGet<AgentRuntimeConfig>(`/agents/${agentId}/runtime-config`)
}

export function saveRuntimeConfig(
  agentId: string,
  config: AgentRuntimeConfig,
): Promise<AgentRuntimeConfig> {
  return apiPut<AgentRuntimeConfig, AgentRuntimeConfig>(
    `/agents/${agentId}/runtime-config`,
    config,
  )
}
