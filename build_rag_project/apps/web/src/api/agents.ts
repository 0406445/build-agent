import { apiDelete, apiGet, apiPatch, apiPost, openEventStream } from './client'
import {
  asNumber,
  asString,
  isRecord,
  parseCitations,
  type AgentRecord,
  type ChatStreamEvent,
  type Citation,
  type ConversationDetail,
  type ConversationRecord,
  type FeedbackRecord,
  type QuotaSnapshot,
  type RetrievalHit,
  type RetrievalTimings,
  type RewriteInfo,
  type TokenUsage,
} from './types'

export interface CreateAgentInput {
  name: string
  kb_id: string
  prompt?: string
  model?: string
  top_k?: number
  monthly_quota_tokens?: number
  memory_window?: number
}

export interface PatchAgentInput {
  name?: string
  prompt?: string
  model?: string
  top_k?: number
  monthly_quota_tokens?: number
  memory_window?: number
}

export interface AgentKeyRecord {
  api_key: string
  hint: string
}

export async function listAgents(signal?: AbortSignal): Promise<AgentRecord[]> {
  return apiGet<AgentRecord[]>('/agents', signal)
}

export async function getAgent(agentId: string, signal?: AbortSignal): Promise<AgentRecord> {
  return apiGet<AgentRecord>(`/agents/${agentId}`, signal)
}

export async function createAgent(input: CreateAgentInput): Promise<AgentRecord> {
  return apiPost<AgentRecord>('/agents', {
    name: input.name,
    kb_id: input.kb_id,
    prompt: input.prompt ?? '',
    model: input.model ?? '',
    top_k: input.top_k ?? 5,
    ...(typeof input.monthly_quota_tokens === 'number'
      ? { monthly_quota_tokens: input.monthly_quota_tokens }
      : {}),
    ...(typeof input.memory_window === 'number' ? { memory_window: input.memory_window } : {}),
  })
}

export async function patchAgent(
  agentId: string,
  input: PatchAgentInput,
): Promise<AgentRecord> {
  return apiPatch<AgentRecord>(`/agents/${agentId}`, input)
}

export async function generateAgentKey(agentId: string): Promise<AgentKeyRecord> {
  return apiPost<AgentKeyRecord>(`/agents/${agentId}/key`)
}

export async function deleteAgentKey(agentId: string): Promise<void> {
  return apiDelete(`/agents/${agentId}/key`)
}

export async function submitMessageFeedback(
  messageId: string,
  input: { rating: -1 | 1; comment?: string },
): Promise<FeedbackRecord> {
  return apiPost<FeedbackRecord>(`/messages/${messageId}/feedback`, input)
}

export async function listAgentFeedback(
  agentId: string,
  signal?: AbortSignal,
): Promise<FeedbackRecord[]> {
  return apiGet<FeedbackRecord[]>(`/agents/${agentId}/feedback`, signal)
}

export async function listConversations(
  agentId: string,
  signal?: AbortSignal,
): Promise<ConversationRecord[]> {
  return apiGet<ConversationRecord[]>(`/agents/${agentId}/conversations`, signal)
}

export async function getConversation(
  conversationId: string,
  signal?: AbortSignal,
): Promise<ConversationDetail> {
  return apiGet<ConversationDetail>(`/conversations/${conversationId}`, signal)
}

export async function deleteConversation(conversationId: string): Promise<void> {
  await apiDelete(`/conversations/${conversationId}`)
}

function normalizeHit(value: unknown): RetrievalHit | null {
  if (!isRecord(value)) return null
  const chunkId = asString(value.chunk_id)
  const documentId = asString(value.document_id)
  if (!chunkId) return null
  return {
    chunk_id: chunkId,
    document_id: documentId,
    score: asNumber(value.score),
    content: asString(value.content),
    ...(isRecord(value.metadata) ? { metadata: value.metadata } : {}),
  }
}

function normalizeCitations(value: unknown): Citation[] {
  return parseCitations(value)
}

function normalizeNumberMap(value: unknown): Record<string, number> | undefined {
  if (!isRecord(value)) return undefined
  const out: Record<string, number> = {}
  for (const [key, raw] of Object.entries(value)) {
    if (typeof raw === 'number' && Number.isFinite(raw)) out[key] = raw
  }
  return out
}

function normalizeTimings(value: unknown): RetrievalTimings | undefined {
  if (!isRecord(value)) return undefined
  const engines = normalizeNumberMap(value.engines)
  return {
    ...(typeof value.rewrite_ms === 'number' ? { rewrite_ms: asNumber(value.rewrite_ms) } : {}),
    ...(engines ? { engines } : {}),
    ...(typeof value.fusion_ms === 'number' ? { fusion_ms: asNumber(value.fusion_ms) } : {}),
    ...(typeof value.total_ms === 'number' ? { total_ms: asNumber(value.total_ms) } : {}),
  }
}

function normalizeRewrite(value: unknown): RewriteInfo | undefined {
  if (!isRecord(value)) return undefined
  const queries = Array.isArray(value.queries)
    ? value.queries.filter((item): item is string => typeof item === 'string')
    : undefined
  return {
    ...(typeof value.enabled === 'boolean' ? { enabled: value.enabled } : {}),
    ...(queries ? { queries } : {}),
    ...(typeof value.hyde === 'string' ? { hyde: value.hyde } : { hyde: null }),
    ...(typeof value.source === 'string' ? { source: value.source } : {}),
    ...(typeof value.error === 'string' ? { error: value.error } : {}),
  }
}

function normalizeUsage(value: unknown): TokenUsage | undefined {
  if (!isRecord(value)) return undefined
  return {
    ...(typeof value.prompt_tokens === 'number'
      ? { prompt_tokens: asNumber(value.prompt_tokens) }
      : {}),
    ...(typeof value.completion_tokens === 'number'
      ? { completion_tokens: asNumber(value.completion_tokens) }
      : {}),
    ...(typeof value.total_tokens === 'number'
      ? { total_tokens: asNumber(value.total_tokens) }
      : {}),
  }
}

function normalizeQuota(value: unknown): QuotaSnapshot | undefined {
  if (!isRecord(value)) return undefined
  if (
    typeof value.monthly_quota_tokens !== 'number' ||
    typeof value.used_tokens !== 'number' ||
    typeof value.remaining_tokens !== 'number'
  ) {
    return undefined
  }
  return {
    monthly_quota_tokens: value.monthly_quota_tokens,
    used_tokens: value.used_tokens,
    remaining_tokens: value.remaining_tokens,
  }
}

function mapFrame(event: string, data: unknown): ChatStreamEvent {
  switch (event) {
    case 'metadata': {
      if (!isRecord(data)) return { event: 'unknown', data }
      return {
        event: 'metadata',
        data: {
          conversation_id: asString(data.conversation_id),
          message_id: asString(data.message_id),
          agent_id: asString(data.agent_id),
          ...(typeof data.memory_messages === 'number'
            ? { memory_messages: asNumber(data.memory_messages) }
            : {}),
        },
      }
    }
    case 'retrieval': {
      const rawHits = isRecord(data) && Array.isArray(data.hits) ? data.hits : []
      return {
        event: 'retrieval',
        data: {
          hits: rawHits.map(normalizeHit).filter((hit): hit is RetrievalHit => hit !== null),
          ...(isRecord(data) ? { timings: normalizeTimings(data.timings) } : {}),
          ...(isRecord(data) && typeof data.refused === 'boolean'
            ? { refused: data.refused }
            : {}),
          ...(isRecord(data) ? { rewrite: normalizeRewrite(data.rewrite) } : {}),
        },
      }
    }
    case 'token': {
      if (typeof data === 'string') return { event: 'token', data: { delta: data } }
      if (isRecord(data)) return { event: 'token', data: { delta: asString(data.delta) } }
      return { event: 'unknown', data }
    }
    case 'citations':
      return { event: 'citations', data: normalizeCitations(data) }
    case 'done': {
      if (!isRecord(data)) return { event: 'unknown', data }
      const usage = normalizeUsage(data.usage)
      const quota = normalizeQuota(data.quota)
      return {
        event: 'done',
        data: {
          message_id: asString(data.message_id),
          latency_ms: asNumber(data.latency_ms),
          ...(typeof data.retrieval_ms === 'number'
            ? { retrieval_ms: asNumber(data.retrieval_ms) }
            : {}),
          ...(typeof data.llm_ms === 'number' ? { llm_ms: asNumber(data.llm_ms) } : {}),
          ...(usage ? { usage } : {}),
          ...(typeof data.cost === 'number' ? { cost: asNumber(data.cost) } : {}),
          ...(typeof data.mode === 'string' ? { mode: data.mode } : {}),
          ...(typeof data.memory_messages === 'number'
            ? { memory_messages: asNumber(data.memory_messages) }
            : {}),
          ...(quota ? { quota } : {}),
        },
      }
    }
    case 'error': {
      if (!isRecord(data)) return { event: 'error', data: { code: 'ERROR', message: '流式请求失败' } }
      return {
        event: 'error',
        data: {
          code: asString(data.code, 'ERROR'),
          message: asString(data.message, '流式请求失败'),
        },
      }
    }
    default:
      return { event: 'unknown', data }
  }
}

export interface ChatStreamInput {
  message: string
  conversationId?: string
}

/** 调用 `POST /agents/:id/chat` 并解析 SSE。 */
export async function* streamAgentChat(
  agentId: string,
  input: ChatStreamInput,
  signal: AbortSignal,
  apiKey?: string,
): AsyncGenerator<ChatStreamEvent, void, unknown> {
  const body: Record<string, unknown> = { message: input.message }
  if (input.conversationId) body.conversation_id = input.conversationId

  const headers = new Headers()
  if (apiKey?.trim()) headers.set('X-API-Key', apiKey.trim())

  for await (const frame of openEventStream(
    `/agents/${agentId}/chat`,
    body,
    signal,
    headers,
  )) {
    yield mapFrame(frame.event, frame.data)
  }
}
