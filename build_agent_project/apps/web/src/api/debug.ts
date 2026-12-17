import { openEventStream, type RunStream } from './threads'

export interface DebugRunBody {
  input: { messages: Array<{ role: 'user'; content: string }> }
  thread_id?: string
  version_id?: string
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
