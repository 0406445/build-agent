export interface ListQuery {
  limit?: number
  cursor?: string | null
}

/** 把分页/筛选参数拼成查询串，空值自动省略。 */
export function toQuery(
  params: ListQuery & { status?: string | null; agent_id?: string | null } = {},
): string {
  const search = new URLSearchParams()

  if (params.limit !== undefined) {
    search.set('limit', String(params.limit))
  }
  if (params.cursor) {
    search.set('cursor', params.cursor)
  }
  if (params.status) {
    search.set('status', params.status)
  }
  if (params.agent_id) {
    search.set('agent_id', params.agent_id)
  }

  const value = search.toString()
  return value ? `?${value}` : ''
}
