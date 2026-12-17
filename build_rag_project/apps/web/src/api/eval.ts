import { apiGet, apiPost } from './client'
import type {
  EvalCaseRecord,
  EvalRunRecord,
  EvalSetDetail,
  EvalSetRecord,
} from './types'

export async function listEvalSets(
  kbId: string,
  signal?: AbortSignal,
): Promise<EvalSetRecord[]> {
  return apiGet<EvalSetRecord[]>(`/kbs/${kbId}/eval-sets`, signal)
}

export async function createEvalSet(kbId: string, name: string): Promise<EvalSetRecord> {
  return apiPost<EvalSetRecord>(`/kbs/${kbId}/eval-sets`, { name })
}

export async function getEvalSet(
  evalSetId: string,
  signal?: AbortSignal,
): Promise<EvalSetDetail> {
  return apiGet<EvalSetDetail>(`/eval-sets/${evalSetId}`, signal)
}

export interface CreateEvalCaseInput {
  question: string
  expected_chunk_ids: string[]
  expected_answer?: string | null
}

export async function addEvalCase(
  evalSetId: string,
  input: CreateEvalCaseInput,
): Promise<EvalCaseRecord> {
  return apiPost<EvalCaseRecord>(`/eval-sets/${evalSetId}/cases`, {
    question: input.question,
    expected_chunk_ids: input.expected_chunk_ids,
    ...(input.expected_answer ? { expected_answer: input.expected_answer } : {}),
  })
}

export async function runEvalSet(
  evalSetId: string,
  input?: { k?: number; config?: Record<string, unknown> },
): Promise<EvalRunRecord> {
  return apiPost<EvalRunRecord>(`/eval-sets/${evalSetId}/run`, {
    k: input?.k ?? 5,
    config: input?.config ?? {},
  })
}
