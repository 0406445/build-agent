import { apiGet, apiPost } from './client'
import type { JobRecord, JobStatus } from './types'

export interface JobListParams {
  status?: JobStatus
  type?: string
  target_id?: string
  limit?: number
}

export async function listJobs(
  params: JobListParams = {},
  signal?: AbortSignal,
): Promise<JobRecord[]> {
  const search = new URLSearchParams()
  if (params.status) search.set('status', params.status)
  if (params.type) search.set('type', params.type)
  if (params.target_id) search.set('target_id', params.target_id)
  if (typeof params.limit === 'number') search.set('limit', String(params.limit))
  const query = search.toString()
  return apiGet<JobRecord[]>(`/jobs${query ? `?${query}` : ''}`, signal)
}

export async function getJob(jobId: string, signal?: AbortSignal): Promise<JobRecord> {
  return apiGet<JobRecord>(`/jobs/${jobId}`, signal)
}

export async function cancelJob(jobId: string): Promise<JobRecord> {
  return apiPost<JobRecord>(`/jobs/${jobId}/cancel`)
}
