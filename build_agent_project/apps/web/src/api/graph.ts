import type { GraphResponse } from '@shared/types'
import { apiGet } from './client'

export function getDraftGraph(
  agentId: string,
  init?: Omit<RequestInit, 'method' | 'body'>,
): Promise<GraphResponse> {
  return apiGet<GraphResponse>(
    `/agents/${encodeURIComponent(agentId)}/draft/graph`,
    init,
  )
}

export function getVersionGraph(
  agentId: string,
  versionId: string,
  init?: Omit<RequestInit, 'method' | 'body'>,
): Promise<GraphResponse> {
  return apiGet<GraphResponse>(
    `/agents/${encodeURIComponent(agentId)}/versions/${encodeURIComponent(versionId)}/graph`,
    init,
  )
}
