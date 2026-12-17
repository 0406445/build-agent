import { apiDelete, apiGet, apiPatch, apiPost } from './client'
import type { AgentRecord, Kb } from './types'

export interface CreateKbInput {
  name: string
  description?: string
}

export async function listKbs(signal?: AbortSignal): Promise<Kb[]> {
  return apiGet<Kb[]>('/kbs', signal)
}

export async function getKb(kbId: string, signal?: AbortSignal): Promise<Kb> {
  return apiGet<Kb>(`/kbs/${kbId}`, signal)
}

/** 每个知识库的默认问答 Agent（不存在时后端自动创建）。 */
export async function getKbAgent(
  kbId: string,
  signal?: AbortSignal,
): Promise<AgentRecord> {
  return apiGet<AgentRecord>(`/kbs/${kbId}/agent`, signal)
}

export async function createKb(input: CreateKbInput): Promise<Kb> {
  return apiPost<Kb>('/kbs', {
    name: input.name,
    description: input.description ?? '',
  })
}

export async function patchKb(
  kbId: string,
  input: { name?: string; description?: string },
): Promise<Kb> {
  return apiPatch<Kb>(`/kbs/${kbId}`, input)
}

export async function deleteKb(kbId: string): Promise<void> {
  return apiDelete(`/kbs/${kbId}`)
}
