import type { ToolInfo, ToolTestResult } from '@shared/types'
import { apiGet, apiPost } from './client'

export function listTools(agentId: string): Promise<ToolInfo[]> {
  return apiGet<ToolInfo[]>(`/agents/${encodeURIComponent(agentId)}/tools`)
}

export function testTool(
  agentId: string,
  tool: string,
  args: Record<string, unknown>,
): Promise<ToolTestResult> {
  return apiPost<ToolTestResult, { tool: string; args: Record<string, unknown> }>(
    `/agents/${encodeURIComponent(agentId)}/tools/test`,
    { tool, args },
  )
}
