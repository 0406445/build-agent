import type {
  CreateThreadRequest,
  Paginated,
  RunMap,
  RunStreamRequest,
  SSEEvent,
  ThreadMap,
} from '@shared/types'

export interface ThreadDetail {
  thread: ThreadMap
  runs: RunMap[]
}

export interface ThreadMessagesResponse {
  messages: unknown[]
}

export interface BatchDeleteThreadsResponse {
  deleted: string[]
  skipped: string[]
}
import { apiGet, apiPost, BASE, getApiToken } from './client'
import { toQuery, type ListQuery } from './query'

export type RunDoneEvent = { event: 'done'; data: unknown }
export type RunStreamEvent = SSEEvent | RunDoneEvent

export interface RunStream {
  /** 中断 fetch 并停止读取。 */
  cancel: () => void
  /** 逐条消费 SSE 事件。 */
  events: AsyncGenerator<RunStreamEvent, void, unknown>
}

export function createThread(
  agentId: string,
  body: CreateThreadRequest = {},
): Promise<ThreadMap> {
  return apiPost<ThreadMap, CreateThreadRequest>(
    `/agents/${encodeURIComponent(agentId)}/threads`,
    body,
  )
}

export function listThreads(
  agentId: string,
  params?: ListQuery,
): Promise<Paginated<ThreadMap>> {
  return apiGet<Paginated<ThreadMap>>(
    `/agents/${encodeURIComponent(agentId)}/threads${toQuery(params)}`,
  )
}

export function getThread(threadId: string): Promise<ThreadDetail> {
  return apiGet<ThreadDetail>(`/threads/${encodeURIComponent(threadId)}`)
}

export function getThreadMessages(
  threadId: string,
): Promise<ThreadMessagesResponse> {
  return apiGet<ThreadMessagesResponse>(
    `/threads/${encodeURIComponent(threadId)}/messages`,
  )
}

export function deleteThreads(
  threadIds: string[],
): Promise<BatchDeleteThreadsResponse> {
  return apiPost<BatchDeleteThreadsResponse>('/threads/batch-delete', {
    thread_ids: threadIds,
  })
}

export function cancelRun(runId: string): Promise<RunMap> {
  return apiPost<RunMap>(`/runs/${encodeURIComponent(runId)}/cancel`)
}

export function streamRun(
  threadId: string,
  body: RunStreamRequest,
): RunStream {
  const controller = new AbortController()
  return {
    cancel: () => controller.abort(),
    events: openEventStream(
      `/threads/${encodeURIComponent(threadId)}/runs/stream`,
      body,
      controller.signal,
    ),
  }
}

export function resumeRun(runId: string, resume: unknown): RunStream {
  const controller = new AbortController()
  return {
    cancel: () => controller.abort(),
    events: openEventStream(
      `/runs/${encodeURIComponent(runId)}/resume`,
      { resume },
      controller.signal,
    ),
  }
}

export function retryRun(runId: string): RunStream {
  const controller = new AbortController()
  return {
    cancel: () => controller.abort(),
    events: openEventStream(
      `/runs/${encodeURIComponent(runId)}/retry`,
      {},
      controller.signal,
    ),
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

async function readErrorMessage(response: Response): Promise<string> {
  try {
    const payload = await response.json()
    if (
      isRecord(payload) &&
      isRecord(payload.error) &&
      typeof payload.error.message === 'string'
    ) {
      return payload.error.message
    }
  } catch {
    // fall through to generic message
  }
  return `请求失败（HTTP ${response.status}）`
}

function parseFrame(raw: string): RunStreamEvent | null {
  const lines = raw.split('\n')
  let eventName = 'message'
  const dataLines: string[] = []

  for (const line of lines) {
    if (!line || line.startsWith(':')) continue
    if (line.startsWith('event:')) {
      eventName = line.slice(6).trim()
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).trimStart())
    }
  }

  if (dataLines.length === 0) return null

  const dataText = dataLines.join('\n')
  let data: unknown = dataText
  try {
    data = JSON.parse(dataText)
  } catch {
    // keep raw text
  }

  return { event: eventName, data } as RunStreamEvent
}

export async function* openEventStream(
  path: string,
  body: unknown,
  signal: AbortSignal,
): AsyncGenerator<RunStreamEvent, void, unknown> {
  const headers = new Headers({
    Accept: 'text/event-stream',
    'Content-Type': 'application/json',
  })
  const token = getApiToken()
  if (token) headers.set('X-API-Key', token)

  const response = await fetch(`${BASE}${path}`, {
    method: 'POST',
    headers,
    body: JSON.stringify(body),
    signal,
  })

  if (!response.ok) {
    throw new Error(await readErrorMessage(response))
  }
  if (!response.body) {
    throw new Error('运行接口没有返回可读的事件流')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n')

      let boundary = buffer.indexOf('\n\n')
      while (boundary !== -1) {
        const rawFrame = buffer.slice(0, boundary)
        buffer = buffer.slice(boundary + 2)
        const frame = parseFrame(rawFrame)
        if (frame) yield frame
        boundary = buffer.indexOf('\n\n')
      }
    }

    if (buffer.trim()) {
      const frame = parseFrame(buffer)
      if (frame) yield frame
    }
  } finally {
    reader.releaseLock()
  }
}
