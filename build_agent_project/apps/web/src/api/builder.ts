import type {
  BuilderMessage,
  BuilderSession,
  Paginated,
} from '@shared/types'
import { BASE, apiGet, apiPost, getApiToken } from './client'
import { toQuery, type ListQuery } from './query'

export interface BuilderSessionInfo extends BuilderSession {
  external_session_id: string | null
}

export interface BuilderSessionDetail {
  session: BuilderSessionInfo
  messages: BuilderMessage[]
}

export interface BatchDeleteBuilderSessionsResponse {
  deleted: string[]
  skipped: string[]
}

export interface DraftDiffFile {
  path: string
  status: string
  additions: number
  deletions: number
}

export interface DraftDiff {
  patch: string
  files: DraftDiffFile[]
}

export interface DraftFileInfo {
  path: string
  size: number
}

export interface DraftFileContent {
  path: string
  content: string
}

export interface BuilderToolData {
  name: string
  status: string
  input?: unknown
  output?: unknown
  title?: string
}

export interface BuilderSelfTestData {
  status?: string
  input?: string
  output?: unknown
}

export interface BuilderUsageData {
  cost: number | null
  tokens: number | null
}

export interface BuilderDoneData {
  message_id?: string
  session_id?: string
  external_session_id?: string
  diff?: DraftDiff | null
  code_changed?: boolean
  files?: DraftDiffFile[]
  error?: string | null
  completed_at?: string
}

export type BuilderStreamEvent =
  | {
      event: 'metadata'
      data: { message_id: string; user_message_id?: string; session_id: string }
    }
  | {
      event: 'snapshot'
      data: {
        message_id: string
        user_message_id?: string
        session_id: string
        content: string
        tools: BuilderToolData[]
        cost: number
        tokens: number
        error: { code: string; message: string } | null
      }
    }
  | { event: 'text'; data: { delta: string } }
  | { event: 'tool'; data: BuilderToolData }
  | { event: 'self_test'; data: BuilderSelfTestData }
  | { event: 'tasks_updated'; data: { status?: string; at?: number } }
  | { event: 'usage'; data: BuilderUsageData }
  | { event: 'error'; data: { code: string; message: string } }
  | { event: 'done'; data: BuilderDoneData }
  | { event: string; data: unknown }

export interface BuilderStream {
  /** 中断 fetch 并停止读取。 */
  cancel: () => void
  /** 逐条消费 SSE 事件。 */
  events: AsyncGenerator<BuilderStreamEvent, void, unknown>
}

export class BuilderRequestError extends Error {
  readonly status: number
  readonly code?: string

  constructor(message: string, status: number, code?: string) {
    super(message)
    this.name = 'BuilderRequestError'
    this.status = status
    this.code = code
  }
}

export function listSessions(
  agentId: string,
  params?: ListQuery,
): Promise<Paginated<BuilderSessionInfo>> {
  return apiGet<Paginated<BuilderSessionInfo>>(
    `/agents/${encodeURIComponent(agentId)}/builder/sessions${toQuery(params)}`,
  )
}

export function createSession(
  agentId: string,
  body: { title?: string } = {},
): Promise<BuilderSessionInfo> {
  return apiPost<BuilderSessionInfo, { title?: string }>(
    `/agents/${encodeURIComponent(agentId)}/builder/sessions`,
    body,
  )
}

export function getSessionDetail(
  sessionId: string,
): Promise<BuilderSessionDetail> {
  return apiGet<BuilderSessionDetail>(
    `/builder/sessions/${encodeURIComponent(sessionId)}`,
  )
}

export function deleteBuilderSessions(
  sessionIds: string[],
): Promise<BatchDeleteBuilderSessionsResponse> {
  return apiPost<BatchDeleteBuilderSessionsResponse>(
    '/builder/sessions/batch-delete',
    { session_ids: sessionIds },
  )
}

export function streamBuilderMessage(
  sessionId: string,
  content: string,
  attachmentIds: string[] = [],
): BuilderStream {
  const controller = new AbortController()
  return {
    cancel: () => controller.abort(),
    events: openBuilderStream(
      `/builder/sessions/${encodeURIComponent(sessionId)}/messages/stream`,
      { content, attachment_ids: attachmentIds },
      controller.signal,
      'POST',
    ),
  }
}

/** 刷新/重连后接入会话中仍在进行的 Builder 流（先收到 snapshot 全量快照，再续传增量）。 */
export function reattachBuilderStream(sessionId: string): BuilderStream {
  const controller = new AbortController()
  return {
    cancel: () => controller.abort(),
    events: openBuilderStream(
      `/builder/sessions/${encodeURIComponent(sessionId)}/stream`,
      undefined,
      controller.signal,
      'GET',
    ),
  }
}

export interface CancelBuilderResult {
  cancelled: boolean
}

export function cancelBuilder(sessionId: string): Promise<CancelBuilderResult> {
  return apiPost<CancelBuilderResult>(
    `/builder/sessions/${encodeURIComponent(sessionId)}/cancel`,
  )
}

export function branchSessionFromMessage(
  sessionId: string,
  messageId: string,
): Promise<BuilderSessionDetail> {
  return apiPost<BuilderSessionDetail>(
    `/builder/sessions/${encodeURIComponent(sessionId)}/messages/${encodeURIComponent(messageId)}/branch`,
  )
}

export function revertMessageCode(
  sessionId: string,
  messageId: string,
): Promise<DraftDiff> {
  return apiPost<DraftDiff>(
    `/builder/sessions/${encodeURIComponent(sessionId)}/messages/${encodeURIComponent(messageId)}/revert-code`,
  )
}

export function getDraftDiff(agentId: string): Promise<DraftDiff> {
  return apiGet<DraftDiff>(`/agents/${encodeURIComponent(agentId)}/draft/diff`)
}

export function getDraftFiles(agentId: string): Promise<DraftFileInfo[]> {
  return apiGet<DraftFileInfo[]>(
    `/agents/${encodeURIComponent(agentId)}/draft/files`,
  )
}

export function getDraftFile(
  agentId: string,
  path: string,
): Promise<DraftFileContent> {
  const query = new URLSearchParams({ path }).toString()
  return apiGet<DraftFileContent>(
    `/agents/${encodeURIComponent(agentId)}/draft/file?${query}`,
  )
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

async function readError(response: Response): Promise<BuilderRequestError> {
  let message = `请求失败（HTTP ${response.status}）`
  let code: string | undefined

  try {
    const payload = await response.json()
    if (isRecord(payload) && isRecord(payload.error)) {
      if (typeof payload.error.message === 'string') {
        message = payload.error.message
      }
      if (typeof payload.error.code === 'string') {
        code = payload.error.code
      }
    }
  } catch {
    // keep generic message
  }

  return new BuilderRequestError(message, response.status, code)
}

function parseFrame(raw: string): BuilderStreamEvent | null {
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

  return { event: eventName, data } as BuilderStreamEvent
}

async function* openBuilderStream(
  path: string,
  body: unknown,
  signal: AbortSignal,
  method: 'GET' | 'POST' = 'POST',
): AsyncGenerator<BuilderStreamEvent, void, unknown> {
  const headers = new Headers({ Accept: 'text/event-stream' })
  if (method === 'POST') headers.set('Content-Type', 'application/json')
  const token = getApiToken()
  if (token) headers.set('X-API-Key', token)

  const response = await fetch(`${BASE}${path}`, {
    method,
    headers,
    ...(method === 'POST' ? { body: JSON.stringify(body) } : {}),
    signal,
  })

  if (!response.ok) {
    throw await readError(response)
  }
  if (!response.body) {
    throw new BuilderRequestError('Builder 接口没有返回可读的事件流', 502)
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
