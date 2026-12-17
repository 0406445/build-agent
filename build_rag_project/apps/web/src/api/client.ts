import type { ApiError } from '@shared/types'

/**
 * 后端 API 根地址（含 /api 前缀）。
 * 通过 VITE_API_BASE_URL 覆盖，默认指向本地 API。
 */
export const API_BASE = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:7201/api'

export class ApiClientError extends Error {
  readonly status: number
  readonly code: string
  readonly details?: Record<string, unknown>
  readonly requestId?: string

  constructor(
    message: string,
    options: {
      status: number
      code: string
      details?: Record<string, unknown>
      requestId?: string
    },
  ) {
    super(message)
    this.name = 'ApiClientError'
    this.status = options.status
    this.code = options.code
    this.details = options.details
    this.requestId = options.requestId
  }

  toApiError(): ApiError {
    return {
      error: {
        code: this.code,
        message: this.message,
        ...(this.details ? { details: this.details } : {}),
        ...(this.requestId ? { request_id: this.requestId } : {}),
      },
    }
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function parsePayloadError(payload: unknown): ApiError['error'] | null {
  if (!isRecord(payload) || !isRecord(payload.error)) return null
  const { code, message, details, request_id } = payload.error
  if (typeof code !== 'string' || typeof message !== 'string') return null
  return {
    code,
    message,
    ...(isRecord(details) ? { details } : {}),
    ...(typeof request_id === 'string' ? { request_id } : {}),
  }
}

function fallbackCode(status: number): string {
  if (status === 401 || status === 403) return 'UNAUTHORIZED'
  if (status === 404) return 'NOT_FOUND'
  if (status === 409) return 'CONFLICT'
  if (status === 422) return 'VALIDATION_ERROR'
  return 'INTERNAL_ERROR'
}

async function readJson(response: Response): Promise<unknown> {
  try {
    return await response.json()
  } catch {
    return null
  }
}

async function toApiError(response: Response): Promise<ApiClientError> {
  const payload = await readJson(response)
  const parsed = parsePayloadError(payload)
  return new ApiClientError(parsed?.message ?? `请求失败（HTTP ${response.status}）`, {
    status: response.status,
    code: parsed?.code ?? fallbackCode(response.status),
    ...(parsed?.details ? { details: parsed.details } : {}),
    ...(parsed?.request_id ? { requestId: parsed.request_id } : {}),
  })
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'
  body?: unknown
  formData?: FormData
  signal?: AbortSignal
  headers?: HeadersInit
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers = new Headers(options.headers)
  if (!headers.has('Accept')) headers.set('Accept', 'application/json')
  let body: BodyInit | undefined

  if (options.formData) {
    body = options.formData
  } else if (options.body !== undefined) {
    headers.set('Content-Type', 'application/json')
    body = JSON.stringify(options.body)
  }

  const response = await fetch(`${API_BASE}${path}`, {
    method: options.method ?? 'GET',
    headers,
    body,
    signal: options.signal,
  })

  if (!response.ok) {
    throw await toApiError(response)
  }

  if (response.status === 204) {
    return undefined as T
  }

  return (await readJson(response)) as T
}

export function apiGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  return request<T>(path, { signal })
}

export function apiPost<T>(
  path: string,
  body?: unknown,
  signal?: AbortSignal,
  headers?: HeadersInit,
): Promise<T> {
  return request<T>(path, { method: 'POST', body, signal, headers })
}

export function apiPatch<T>(
  path: string,
  body?: unknown,
  signal?: AbortSignal,
  headers?: HeadersInit,
): Promise<T> {
  return request<T>(path, { method: 'PATCH', body, signal, headers })
}

export function apiPut<T>(
  path: string,
  body?: unknown,
  signal?: AbortSignal,
  headers?: HeadersInit,
): Promise<T> {
  return request<T>(path, { method: 'PUT', body, signal, headers })
}

export function apiDelete(path: string, signal?: AbortSignal): Promise<void> {
  return request<void>(path, { method: 'DELETE', signal })
}

export function apiUpload<T>(path: string, formData: FormData, signal?: AbortSignal): Promise<T> {
  return request<T>(path, { method: 'POST', formData, signal })
}

export function isNotFound(error: unknown): boolean {
  return error instanceof ApiClientError && error.status === 404
}

/** 提取可直接展示给用户的错误文案。 */
export function getErrorMessage(error: unknown): string {
  if (error instanceof ApiClientError) {
    switch (error.code) {
      case 'NOT_FOUND':
        return '资源不存在或已被删除。'
      case 'CONFLICT':
        return '操作冲突：该文件可能已存在于当前知识库。'
      case 'UNSUPPORTED_FILE':
        return '不支持的文件类型，请上传 MD / TXT / PDF / DOCX / XLSX / PPTX / HTML / ZIP。'
      case 'PARSE_FAILED':
        return `文档解析失败：${error.message}`
      case 'ENGINE_UNAVAILABLE':
        return '索引或检索引擎不可用，请稍后重试。'
      case 'LLM_ERROR':
        return `模型调用失败：${error.message}`
      case 'VALIDATION_ERROR':
        return error.message === 'request validation failed'
          ? '请求参数无效，请检查输入。'
          : error.message
      default:
        return error.message
    }
  }
  if (error instanceof TypeError) return '无法连接后端，请确认 API 服务（localhost:7201）已启动。'
  if (error instanceof Error) return error.message
  return '发生未知错误'
}

/* ---------------- SSE ---------------- */

export interface SseFrame {
  event: string
  data: unknown
}

function parseFrame(raw: string): SseFrame | null {
  const lines = raw.split('\n')
  let event = 'message'
  const dataLines: string[] = []

  for (const line of lines) {
    if (!line || line.startsWith(':')) continue
    if (line.startsWith('event:')) {
      event = line.slice(6).trim()
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).trimStart())
    }
  }

  if (dataLines.length === 0) return null

  const dataText = dataLines.join('\n')
  let data: unknown = dataText
  try {
    data = JSON.parse(dataText) as unknown
  } catch {
    // 保留原始文本，交给上层兜底
  }
  return { event, data }
}

/** 读取 POST 的 text/event-stream 响应，逐帧产出。 */
export async function* openEventStream(
  path: string,
  body: unknown,
  signal: AbortSignal,
  extraHeaders?: HeadersInit,
): AsyncGenerator<SseFrame, void, unknown> {
  const headers = new Headers(extraHeaders)
  headers.set('Accept', 'text/event-stream')
  headers.set('Content-Type', 'application/json')

  const response = await fetch(`${API_BASE}${path}`, {
    method: 'POST',
    headers,
    body: JSON.stringify(body),
    signal,
  })

  if (!response.ok) {
    throw await toApiError(response)
  }
  if (!response.body) {
    throw new Error('接口没有返回可读的事件流')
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
