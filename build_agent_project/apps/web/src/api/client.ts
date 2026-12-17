import type { ApiError, ErrorCode } from '@shared/types'

/**
 * 后端 API 根地址。
 * 可通过 VITE_API_BASE_URL 覆盖，默认指向本地后端。
 */
export const BASE = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:7101/api'

export const API_TOKEN_STORAGE_KEY = 'agent-builder-token'

/** 读取保存在 localStorage 的可选控制面 token。 */
export function getApiToken(): string | null {
  if (typeof window === 'undefined') return null
  try {
    const value = window.localStorage.getItem(API_TOKEN_STORAGE_KEY)
    return value && value.trim() ? value.trim() : null
  } catch {
    return null
  }
}

export function setApiToken(token: string): void {
  if (typeof window === 'undefined') return
  window.localStorage.setItem(API_TOKEN_STORAGE_KEY, token.trim())
}

export function clearApiToken(): void {
  if (typeof window === 'undefined') return
  window.localStorage.removeItem(API_TOKEN_STORAGE_KEY)
}

export class ApiClientError extends Error {
  readonly status: number
  readonly code: ErrorCode
  readonly details?: Record<string, unknown>
  readonly requestId?: string

  constructor(
    message: string,
    options: {
      status: number
      code: ErrorCode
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

  /** 转成契约里的 ApiError 结构，便于统一展示/上报。 */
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

type RequestOptions = Omit<RequestInit, 'body' | 'method'> & {
  method?: string
  body?: unknown
  responseType?: 'json' | 'text'
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function parseApiError(payload: unknown): ApiError['error'] | null {
  if (!isRecord(payload) || !isRecord(payload.error)) return null

  const { code, message, details, request_id } = payload.error
  if (typeof code !== 'string' || typeof message !== 'string') return null

  return {
    code: code as ErrorCode,
    message,
    ...(isRecord(details) ? { details } : {}),
    ...(typeof request_id === 'string' ? { request_id } : {}),
  }
}

function fallbackCode(status: number): ErrorCode {
  if (status === 401 || status === 403) return 'UNAUTHORIZED'
  if (status === 404) return 'NOT_FOUND'
  if (status === 409) return 'CONFLICT'
  return 'VALIDATION_ERROR'
}

async function readJson(response: Response): Promise<unknown> {
  try {
    return await response.json()
  } catch {
    return null
  }
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { body, headers, responseType = 'json', ...init } = options
  const requestHeaders = new Headers(headers)
  if (!requestHeaders.has('Accept')) {
    requestHeaders.set('Accept', 'application/json')
  }
  if (body !== undefined) {
    requestHeaders.set('Content-Type', 'application/json')
  }
  const token = getApiToken()
  if (token) {
    requestHeaders.set('X-API-Key', token)
  }

  const response = await fetch(`${BASE}${path}`, {
    ...init,
    headers: requestHeaders,
    body: body === undefined ? undefined : JSON.stringify(body),
  })

  if (!response.ok) {
    const payload = await readJson(response)
    const apiError = parseApiError(payload)
    throw new ApiClientError(
      apiError?.message ?? `请求失败（HTTP ${response.status}）`,
      {
        status: response.status,
        code: apiError?.code ?? fallbackCode(response.status),
        details: apiError?.details,
        requestId: apiError?.request_id,
      },
    )
  }

  if (response.status === 204) {
    return undefined as T
  }

  if (responseType === 'text') {
    return (await response.text()) as T
  }

  return (await readJson(response)) as T
}

export function apiGet<T>(
  path: string,
  init?: Omit<RequestOptions, 'method' | 'body' | 'responseType'>,
): Promise<T> {
  return request<T>(path, { ...init, method: 'GET' })
}

export function apiGetText(
  path: string,
  init?: Omit<RequestOptions, 'method' | 'body' | 'responseType'>,
): Promise<string> {
  return request<string>(path, {
    ...init,
    method: 'GET',
    responseType: 'text',
  })
}

export function apiPost<T, TBody = unknown>(
  path: string,
  body?: TBody,
  init?: Omit<RequestOptions, 'method' | 'body'>,
): Promise<T> {
  return request<T>(path, { ...init, method: 'POST', body })
}

export function apiPatch<T, TBody = unknown>(
  path: string,
  body?: TBody,
  init?: Omit<RequestOptions, 'method' | 'body'>,
): Promise<T> {
  return request<T>(path, { ...init, method: 'PATCH', body })
}

export function apiPut<T, TBody = unknown>(
  path: string,
  body?: TBody,
  init?: Omit<RequestOptions, 'method' | 'body'>,
): Promise<T> {
  return request<T>(path, { ...init, method: 'PUT', body })
}

export function apiDelete<T = void>(
  path: string,
  init?: Omit<RequestOptions, 'method' | 'body'>,
): Promise<T> {
  return request<T>(path, { ...init, method: 'DELETE' })
}

/** 提取可直接展示给用户的错误文案。 */
export function getErrorMessage(error: unknown): string {
  if (error instanceof ApiClientError) return error.message
  if (error instanceof TypeError) {
    return '无法连接后端，请确认 API 服务已启动。'
  }
  if (error instanceof Error) return error.message
  return '发生未知错误'
}
