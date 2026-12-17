import type {
  Agent,
  AgentVersion,
  CreateAgentRequest,
  Paginated,
  UpdateAgentRequest,
  VersionStatus,
} from '@shared/types'
import { apiDelete, apiGet, apiPatch, apiPost } from './client'
import { toQuery, type ListQuery } from './query'

export interface ListVersionsQuery extends ListQuery {
  status?: VersionStatus | null
}

export function listAgents(
  params?: ListQuery,
  init?: Omit<RequestInit, 'method' | 'body'>,
): Promise<Paginated<Agent>> {
  return apiGet<Paginated<Agent>>(`/agents${toQuery(params)}`, init)
}

export function createAgent(body: CreateAgentRequest): Promise<Agent> {
  return apiPost<Agent, CreateAgentRequest>('/agents', body)
}

export function getAgent(
  agentId: string,
  init?: Omit<RequestInit, 'method' | 'body'>,
): Promise<Agent> {
  return apiGet<Agent>(`/agents/${encodeURIComponent(agentId)}`, init)
}

export function updateAgent(
  agentId: string,
  body: UpdateAgentRequest,
): Promise<Agent> {
  return apiPatch<Agent, UpdateAgentRequest>(
    `/agents/${encodeURIComponent(agentId)}`,
    body,
  )
}

export function listAgentVersions(
  agentId: string,
  params?: ListVersionsQuery,
  init?: Omit<RequestInit, 'method' | 'body'>,
): Promise<Paginated<AgentVersion>> {
  return apiGet<Paginated<AgentVersion>>(
    `/agents/${encodeURIComponent(agentId)}/versions${toQuery(params)}`,
    init,
  )
}

export function getVersion(
  versionId: string,
  init?: Omit<RequestInit, 'method' | 'body'>,
): Promise<AgentVersion> {
  return apiGet<AgentVersion>(`/versions/${encodeURIComponent(versionId)}`, init)
}


export function deleteAgent(agentId: string): Promise<void> {
  return apiDelete<void>(`/agents/${encodeURIComponent(agentId)}`)
}
