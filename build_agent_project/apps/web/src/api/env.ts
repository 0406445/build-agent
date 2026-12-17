import { apiDelete, apiGet, apiPost } from './client'

export interface AgentEnvInfo {
  name: string
  masked: string
  updated_at: string
}

export interface CreateAgentEnvRequest {
  name: string
  value: string
}

export function listAgentEnv(agentId: string): Promise<AgentEnvInfo[]> {
  return apiGet<AgentEnvInfo[]>(
    `/agents/${encodeURIComponent(agentId)}/env`,
  )
}

export function createAgentEnv(
  agentId: string,
  body: CreateAgentEnvRequest,
): Promise<AgentEnvInfo> {
  return apiPost<AgentEnvInfo, CreateAgentEnvRequest>(
    `/agents/${encodeURIComponent(agentId)}/env`,
    body,
  )
}

export function deleteAgentEnv(agentId: string, name: string): Promise<void> {
  return apiDelete<void>(
    `/agents/${encodeURIComponent(agentId)}/env/${encodeURIComponent(name)}`,
  )
}
