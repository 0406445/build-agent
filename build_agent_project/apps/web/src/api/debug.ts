import { apiGet } from './client'
import { openEventStream, type RunStream } from './threads'

export interface DebugRunBody {
  input: { messages: Array<{ role: 'user'; content: string }> }
  thread_id?: string
  version_id?: string
}

export interface RawDebugFrame {
  at?: number
  event: string
  data: unknown
}

export interface SelfTestRun {
  id: string
  agent_id: string
  input: string
  version_id: string | null
  status: string
  thread_id: string | null
  interrupted: boolean
  error: string | null
  started_at: string
  updated_at: string
  events: RawDebugFrame[]
}

export interface LatestSelfTestResponse {
  run: SelfTestRun | null
}

export function getLatestSelfTest(
  agentId: string,
  init?: Omit<RequestInit, 'method' | 'body'>,
): Promise<LatestSelfTestResponse> {
  return apiGet<LatestSelfTestResponse>(
    `/agents/${encodeURIComponent(agentId)}/debug/selftest/latest`,
    init,
  )
}

export function streamDebug(agentId: string, body: DebugRunBody): RunStream {
  const controller = new AbortController()
  return {
    cancel: () => controller.abort(),
    events: openEventStream(
      `/agents/${encodeURIComponent(agentId)}/debug/runs/stream`,
      body,
      controller.signal,
    ),
  }
}

export function resumeDebug(
  agentId: string,
  threadId: string,
  resume: unknown,
  versionId?: string,
): RunStream {
  const controller = new AbortController()
  return {
    cancel: () => controller.abort(),
    events: openEventStream(
      `/agents/${encodeURIComponent(agentId)}/debug/threads/${encodeURIComponent(threadId)}/resume/stream`,
      { resume, version_id: versionId },
      controller.signal,
    ),
  }
}
