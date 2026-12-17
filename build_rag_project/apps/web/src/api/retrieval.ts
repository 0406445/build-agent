import { apiPost } from './client'
import type { RetrievalResponse } from './types'

export interface RetrievalTestInput {
  query: string
  top_k?: number
  engines?: string[]
  rewrite?: boolean
  multi_query?: boolean
  hyde?: boolean
  compression?: boolean
  min_score?: number
}

export async function testRetrieval(
  kbId: string,
  input: RetrievalTestInput,
  signal?: AbortSignal,
): Promise<RetrievalResponse> {
  return apiPost<RetrievalResponse>(`/kbs/${kbId}/retrieval/test`, input, signal)
}
