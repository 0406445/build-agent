import type {
  AgentVersion,
  Paginated,
  PublishRequest,
  Release,
  RollbackRequest,
  VersionStatus,
} from '@shared/types'
import { apiGet, apiPost } from './client'
import { toQuery, type ListQuery } from './query'

export interface ListVersionsQuery extends ListQuery {
  status?: VersionStatus | null
}

export function listVersions(
  agentId: string,
  params?: ListVersionsQuery,
): Promise<Paginated<AgentVersion>> {
  return apiGet<Paginated<AgentVersion>>(
    `/agents/${encodeURIComponent(agentId)}/versions${toQuery(params)}`,
  )
}

export function listReleases(
  agentId: string,
  params?: ListQuery,
): Promise<Paginated<Release>> {
  return apiGet<Paginated<Release>>(
    `/agents/${encodeURIComponent(agentId)}/releases${toQuery(params)}`,
  )
}

export function getActiveRelease(agentId: string): Promise<Release> {
  return apiGet<Release>(
    `/agents/${encodeURIComponent(agentId)}/releases/active`,
  )
}

export function publish(
  agentId: string,
  body: PublishRequest,
): Promise<Release> {
  return apiPost<Release, PublishRequest>(
    `/agents/${encodeURIComponent(agentId)}/publish`,
    body,
  )
}

export function rollback(
  agentId: string,
  body: RollbackRequest,
): Promise<Release> {
  return apiPost<Release, RollbackRequest>(
    `/agents/${encodeURIComponent(agentId)}/rollback`,
    body,
  )
}
