import type { LabelSource, LabelStatus, LabelTarget } from '@shared/types'
import { apiGet, apiPatch, apiPost } from './client'
import {
  isRecord,
  type LabelBulkResult,
  type LabelConsistencyRecord,
  type LabelRecord,
  type LabelSchemaRecord,
} from './types'

export interface LabelFilters {
  kb_id: string
  status?: LabelStatus
  target_type?: LabelTarget
}

function normalizeLabel(value: unknown): LabelRecord | null {
  if (!isRecord(value)) return null
  const { id, kb_id, target_type, target_id, key, status } = value
  if (typeof id !== 'string' || typeof kb_id !== 'string') return null
  if (typeof key !== 'string' || typeof target_type !== 'string' || typeof target_id !== 'string') {
    return null
  }
  const source: LabelSource = value.source === 'human' ? 'human' : 'llm'
  const normalizedStatus: LabelStatus =
    status === 'approved' || status === 'rejected' ? status : 'pending'
  return {
    id,
    kb_id,
    target_type: target_type === 'chunk' ? 'chunk' : 'document',
    target_id,
    key,
    value: value.value,
    source,
    confidence: typeof value.confidence === 'number' ? value.confidence : null,
    status: normalizedStatus,
    created_at: typeof value.created_at === 'string' ? value.created_at : '',
    updated_at: typeof value.updated_at === 'string' ? value.updated_at : '',
    ...(typeof value.schema_version === 'string'
      ? { schema_version: value.schema_version }
      : {}),
    ...(typeof value.reviewed_by === 'string' ? { reviewed_by: value.reviewed_by } : {}),
  }
}

function extractList(payload: unknown): unknown[] | null {
  if (Array.isArray(payload)) return payload
  if (isRecord(payload) && Array.isArray(payload.items)) return payload.items
  return null
}

export async function listLabels(
  filters: LabelFilters,
  signal?: AbortSignal,
): Promise<LabelRecord[]> {
  const params = new URLSearchParams({ kb_id: filters.kb_id })
  if (filters.status) params.set('status', filters.status)
  if (filters.target_type) params.set('target_type', filters.target_type)

  const payload = await apiGet<unknown>(`/labels?${params.toString()}`, signal)
  const list = extractList(payload)
  if (!list) throw new Error('标注列表返回格式无法识别')
  return list
    .map(normalizeLabel)
    .filter((item): item is LabelRecord => item !== null)
}

/** 触发文档级自动标注。返回结构未冻结，因此只关心成功/失败。 */
export async function autoLabelDocument(documentId: string): Promise<unknown> {
  return apiPost<unknown>(`/documents/${documentId}/labels/auto`)
}

/** 按 chunk 生成 QA 标注。 */
export async function generateDocumentQa(
  documentId: string,
  maxChunks: number,
): Promise<LabelRecord[]> {
  const limit = Math.min(100, Math.max(1, Math.round(maxChunks)))
  const payload = await apiPost<unknown>(
    `/documents/${documentId}/labels/qa?max_chunks=${limit}`,
  )
  if (!Array.isArray(payload)) return []
  return payload
    .map(normalizeLabel)
    .filter((item): item is LabelRecord => item !== null)
}

export async function getLabelSchema(signal?: AbortSignal): Promise<LabelSchemaRecord> {
  return apiGet<LabelSchemaRecord>('/labels/schema', signal)
}

export async function getLabelConsistency(
  kbId: string,
  signal?: AbortSignal,
): Promise<LabelConsistencyRecord> {
  const params = new URLSearchParams({ kb_id: kbId })
  return apiGet<LabelConsistencyRecord>(`/labels/consistency?${params.toString()}`, signal)
}

export interface PatchLabelInput {
  status: LabelStatus
  value?: unknown
}

export async function patchLabel(
  labelId: string,
  input: PatchLabelInput,
  reviewer?: string,
): Promise<unknown> {
  const body: Record<string, unknown> = { status: input.status }
  if (input.value !== undefined) body.value = input.value
  const headers = reviewer?.trim() ? { 'X-Reviewer': reviewer.trim() } : undefined
  return apiPatch<unknown>(`/labels/${labelId}`, body, undefined, headers)
}

export async function bulkReviewLabels(
  ids: string[],
  status: LabelStatus,
  reviewer?: string,
): Promise<LabelBulkResult> {
  const headers = reviewer?.trim() ? { 'X-Reviewer': reviewer.trim() } : undefined
  return apiPost<LabelBulkResult>(
    '/labels/bulk',
    { ids, status, ...(reviewer?.trim() ? { reviewer: reviewer.trim() } : {}) },
    undefined,
    headers,
  )
}
