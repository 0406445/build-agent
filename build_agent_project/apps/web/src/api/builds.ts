import type { Build, CreateBuildRequest } from '@shared/types'
import { apiGet, apiGetText, apiPost } from './client'

export function createBuild(
  agentId: string,
  body: CreateBuildRequest = {},
): Promise<Build> {
  return apiPost<Build, CreateBuildRequest>(
    `/agents/${encodeURIComponent(agentId)}/builds`,
    body,
  )
}

export function getBuild(buildId: string): Promise<Build> {
  return apiGet<Build>(`/builds/${encodeURIComponent(buildId)}`)
}

export function getBuildLogs(buildId: string): Promise<string> {
  return apiGetText(
    `/builds/${encodeURIComponent(buildId)}/logs?follow=false`,
    { headers: { Accept: 'text/plain' } },
  )
}
