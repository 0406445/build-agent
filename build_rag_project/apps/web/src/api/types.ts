import type {
  DocumentStatus,
  ISODateTime,
  LabelSource,
  LabelStatus,
  LabelTarget,
  UUID,
} from '@shared/types'

/** 与后端 schemas 对齐的 DTO（后端字段为 meta，而非共享类型里的 metadata）。 */

export interface Kb {
  id: UUID
  name: string
  description: string
  created_at: ISODateTime
  updated_at: ISODateTime
}

export interface DocumentRecord {
  id: UUID
  kb_id: UUID
  filename: string
  mime: string
  size: number
  sha256: string
  status: DocumentStatus
  version: number
  parent_id: UUID | null
  is_latest: boolean
  content_hash: string | null
  error: string | null
  meta: Record<string, unknown>
  created_at: ISODateTime
  processed_at: ISODateTime | null
}

export interface DocumentDetailRecord extends DocumentRecord {
  raw_text: string | null
  cleaned_text: string | null
}

/** GET /documents/:id/versions 的精简条目。 */
export interface DocumentVersionRecord {
  id: UUID
  kb_id: UUID
  filename: string
  version: number
  is_latest: boolean
  parent_id: UUID | null
  content_hash: string | null
  status: DocumentStatus
  size: number
  sha256: string
  error: string | null
  created_at: ISODateTime | null
  processed_at: ISODateTime | null
}

export interface DocumentUploadResult {
  filename: string
  status: 'created' | 'duplicate' | 'failed'
  document_id: UUID | null
  error: string | null
}

export interface DocumentBatchResult {
  files: number
  created: number
  duplicates: number
  failed: number
  documents: DocumentRecord[]
  results: DocumentUploadResult[]
}

export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'

export interface JobProgress {
  stage?: string
  percent?: number
  document_status?: string
  updated_at?: string
  [key: string]: unknown
}

export interface JobRecord {
  id: UUID
  type: string
  status: JobStatus
  target_id: UUID | null
  progress: JobProgress
  payload: Record<string, unknown>
  result: Record<string, unknown>
  error: string | null
  attempts: number
  cancel_requested: boolean
  created_at: ISODateTime | null
  started_at: ISODateTime | null
  finished_at: ISODateTime | null
}

export interface ProcessDocumentResult {
  status: string
  job_id: UUID
  document_id: UUID
  job_status: JobStatus
  reused: boolean
}

export interface ChunkRecord {
  id: UUID
  kb_id: UUID
  document_id: UUID
  ordinal: number
  content: string
  heading: string | null
  tokens: number
  meta: Record<string, unknown>
}

export interface CleanPreview {
  document_id: UUID
  raw_chars: number
  cleaned_chars: number
  removed_lines: number
  diff: string
}

export interface LabelRecord {
  id: UUID
  kb_id: UUID
  target_type: LabelTarget
  target_id: UUID
  key: string
  value: unknown
  source: LabelSource
  confidence: number | null
  status: LabelStatus
  created_at: ISODateTime
  updated_at: ISODateTime
  schema_version?: string
  reviewed_by?: string | null
}

export interface LabelSchemaKey {
  key: string
  value_type: string
  targets: LabelTarget[]
  description: string
  example: unknown
}

export interface LabelSchemaRecord {
  version: string
  target_types: LabelTarget[]
  statuses: LabelStatus[]
  sources: LabelSource[]
  keys: LabelSchemaKey[]
}

export interface LabelConsistencyGroupRecord {
  target_type: string
  target_id: UUID
  key: string
  approved: number
  rejected: number
  pending: number
  total: number
  state: 'consistent' | 'mixed'
}

export interface LabelConsistencyTotals {
  groups: number
  labels: number
  approved: number
  rejected: number
  pending: number
  mixed: number
  conflicts: number
}

export interface LabelConsistencyRecord {
  kb_id: UUID | null
  totals: LabelConsistencyTotals
  groups: LabelConsistencyGroupRecord[]
}

export interface LabelBulkResult {
  updated: number
  status: LabelStatus
  labels: LabelRecord[]
}

export interface RetrievalHit {
  chunk_id: UUID
  document_id: UUID
  score: number
  content: string
  metadata?: Record<string, unknown>
}

export interface EngineHitGroup {
  engine: string
  query?: string
  hits: RetrievalHit[]
  error?: string
}

export interface FusedHit {
  chunk_id: UUID
  document_id?: UUID
  score: number
  rrf?: number
  sources: string[]
  engine_scores?: Record<string, number>
  content?: string
}

export interface RewriteInfo {
  enabled?: boolean
  queries?: string[]
  hyde?: string | null
  source?: string
  error?: string | null
}

export interface RetrievalTimings {
  rewrite_ms?: number
  engines?: Record<string, number>
  fusion_ms?: number
  total_ms?: number
}

export interface FusionInfo {
  strategy?: string
  k?: number
  lists?: number
  queries?: number
  candidates?: number
  returned?: number
  min_score?: number
  requested_min_score?: number
  relative_floor?: number
  effective_min_score?: number
  top_score?: number
  weights?: Record<string, number>
}

export interface CompressionInfo {
  enabled?: boolean
  chars_before?: number
  chars_after?: number
}

export interface ContextItem {
  index?: number
  chunk_id: UUID
  chunk_ids?: string[]
  document_id?: string
  heading?: string | null
  ordinal_start?: number | null
  ordinal_end?: number | null
  score?: number
  tokens?: number
  sources?: string[]
  content: string
}

export interface RetrievalStages {
  clean?: { query: string }
  rewrite?: RewriteInfo
  chunk_hits?: EngineHitGroup[]
  fused?: FusedHit[]
  fusion?: FusionInfo
  compression?: CompressionInfo
  refused?: boolean
  timings?: RetrievalTimings
  reranked?: RetrievalHit[]
  context?: ContextItem[]
}

export interface RetrievalResponse {
  query: string
  stages: RetrievalStages
  latency_ms: number
}

export interface AgentRecord {
  id: UUID
  kb_id: UUID
  name: string
  prompt: string
  model: string
  top_k: number
  created_at: ISODateTime
  updated_at: ISODateTime
  api_key_hint: string | null
  monthly_quota_tokens: number
  used_tokens: number
  memory_window: number
}

export interface QuotaSnapshot {
  monthly_quota_tokens: number
  used_tokens: number
  remaining_tokens: number
}

export interface FeedbackRecord {
  id: UUID
  message_id: UUID
  rating: number
  comment: string | null
  created_at: ISODateTime
}

export interface ConversationRecord {
  id: UUID
  agent_id: UUID
  title: string
  created_at: ISODateTime
}

export type ChatRole = 'user' | 'assistant'

export interface MessageRecord {
  id: UUID
  conversation_id: UUID
  role: ChatRole | string
  content: string
  citations: unknown
  created_at: ISODateTime
  usage?: TokenUsage | null
  cost?: number | null
  latency_ms?: number | null
  retrieval_ms?: number | null
  llm_ms?: number | null
  mode?: string | null
}

export interface ConversationDetail {
  conversation: ConversationRecord
  messages: MessageRecord[]
}

export interface Citation {
  chunk_id: UUID
  document_id: UUID
  filename: string
  snippet: string
  score?: number
}

export interface EngineInfoRecord {
  name: string
  capabilities: string[]
  config_schema: Record<string, unknown>
}

export interface EngineConfigRecord {
  id: UUID
  kb_id: UUID
  engine: string
  config: Record<string, unknown>
  enabled: boolean
}

export interface EngineConfigInput {
  engine: string
  config: Record<string, unknown>
  enabled: boolean
}

export interface EngineHealthRecord {
  engine: string
  ok: boolean
  message: string
}

/* ---------------- 评测 ---------------- */

export interface EvalSetRecord {
  id: UUID
  kb_id: UUID
  name: string
  created_at: ISODateTime
}

export interface EvalCaseRecord {
  id: UUID
  eval_set_id: UUID
  question: string
  expected_chunk_ids: string[]
  expected_answer: string | null
  created_at: ISODateTime
}

export interface EvalMetrics {
  hit?: number
  mrr?: number
  ndcg?: number
  answer_relevancy?: number
  faithfulness?: number
  answer_f1?: number
  answer_exact?: number
}

export interface EvalCaseResult {
  case_id: string
  question: string
  expected: string[]
  ranked: string[]
  answer?: string
  answer_mode?: string
  context_tokens?: number
  context_chunk_ids?: string[]
  metrics: EvalMetrics
}

export interface EvalRunDetails {
  k?: number
  config?: Record<string, unknown>
  retrieval_config?: Record<string, unknown>
  answer_mode?: string
  cases?: EvalCaseResult[]
  error?: string
}

export interface EvalRunRecord {
  id: UUID
  eval_set_id: UUID
  status: string
  metrics: EvalMetrics
  details: EvalRunDetails
  created_at: ISODateTime
  finished_at: ISODateTime | null
}

export interface EvalSetDetail {
  eval_set: EvalSetRecord
  cases: EvalCaseRecord[]
  runs: EvalRunRecord[]
}

/* ---------------- SSE 事件 ---------------- */

export interface ChatMetadataEvent {
  conversation_id: UUID
  message_id: UUID
  agent_id: UUID
  memory_messages?: number
}

export interface ChatRetrievalEvent {
  hits: RetrievalHit[]
  timings?: RetrievalTimings
  refused?: boolean
  rewrite?: RewriteInfo
}

export interface ChatTokenEvent {
  delta: string
}

export interface TokenUsage {
  prompt_tokens?: number
  completion_tokens?: number
  total_tokens?: number
}

export interface ChatDoneEvent {
  message_id: UUID
  latency_ms: number
  retrieval_ms?: number
  llm_ms?: number
  usage?: TokenUsage
  cost?: number
  mode?: string
  memory_messages?: number
  quota?: QuotaSnapshot
}

export interface ChatErrorEvent {
  code: string
  message: string
}

export type ChatStreamEvent =
  | { event: 'metadata'; data: ChatMetadataEvent }
  | { event: 'retrieval'; data: ChatRetrievalEvent }
  | { event: 'token'; data: ChatTokenEvent }
  | { event: 'citations'; data: Citation[] }
  | { event: 'done'; data: ChatDoneEvent }
  | { event: 'error'; data: ChatErrorEvent }
  | { event: 'unknown'; data: unknown }

/* ---------------- 类型守卫 ---------------- */

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function asString(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value : fallback
}

export function asNumber(value: unknown, fallback = 0): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback
}

/** 把 citations（DB 里是 jsonb）安全归一化为数组。 */
export function parseCitations(value: unknown): Citation[] {
  if (!Array.isArray(value)) return []
  const out: Citation[] = []
  for (const item of value) {
    if (!isRecord(item)) continue
    const chunkId = asString(item.chunk_id)
    const documentId = asString(item.document_id)
    if (!chunkId && !documentId) continue
    out.push({
      chunk_id: chunkId,
      document_id: documentId,
      filename: asString(item.filename, '未命名文档'),
      snippet: asString(item.snippet ?? item.content),
      ...(typeof item.score === 'number' ? { score: item.score } : {}),
    })
  }
  return out
}
