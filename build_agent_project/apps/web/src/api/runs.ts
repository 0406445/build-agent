import type {
  Paginated,
  RunMap,
  RunStatus,
  RunTraceResponse,
} from '@shared/types'
import { apiGet } from './client'
import { toQuery, type ListQuery } from './query'

export interface ListRunsQuery extends ListQuery {
  agent_id?: string | null
  status?: RunStatus | null
}

export function listRuns(params?: ListRunsQuery): Promise<Paginated<RunMap>> {
  return apiGet<Paginated<RunMap>>(`/runs${toQuery(params)}`)
}

export function getRun(runId: string): Promise<RunMap> {
  return apiGet<RunMap>(`/runs/${encodeURIComponent(runId)}`)
}

export function getRunTrace(runId: string): Promise<RunTraceResponse> {
  return apiGet<RunTraceResponse>(
    `/runs/${encodeURIComponent(runId)}/trace`,
  )
}
