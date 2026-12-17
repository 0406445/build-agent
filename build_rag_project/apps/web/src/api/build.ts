import { apiGet, apiPost, openEventStream, type SseFrame } from './client'

export type BuildStepStatus = 'done' | 'skipped' | 'running' | 'pending' | 'blocked' | 'failed'
export type BuildOverallStatus = 'active' | 'attention' | 'completed'

export interface BuildStepBlocker {
  code: string
  message: string
}

export interface BuildNextAction {
  tool: string
  label: string
  manual: boolean
  destructive: boolean
}

export interface BuildStep {
  key: string
  title: string
  description: string
  status: BuildStepStatus
  requires: string[]
  optional: boolean
  manual: boolean
  tool: string
  action_label: string
  blockers: BuildStepBlocker[]
  next_action: BuildNextAction | null
  details: Record<string, unknown>
}

export interface BuildSession {
  id: string
  kb_id: string
  goal: string
  status: BuildOverallStatus
  current_step: string
  created_at: string
  updated_at: string
}

export interface BuildStatus {
  id: string
  kb_id: string
  kb_name: string
  goal: string
  status: BuildOverallStatus
  current_step: string
  progress: number
  steps: BuildStep[]
  stats: Record<string, unknown>
  next: BuildStep | null
  created_at: string | null
  updated_at: string | null
}

export interface BuildStepRunResult {
  session_id: string
  key: string
  status: string
  message: string
  result: Record<string, unknown>
  status_snapshot: BuildStatus | null
}

export interface BuildMessage {
  id: string
  session_id: string
  role: 'user' | 'assistant'
  content: string
  tool_calls: unknown | null
  created_at: string
}

export interface BuildEvent {
  id: string
  session_id: string
  type: string
  message: string
  data: Record<string, unknown>
  created_at: string
}

export async function ensureBuildSession(
  kbId: string,
  goal?: string,
  signal?: AbortSignal,
): Promise<BuildSession> {
  return apiPost<BuildSession>(
    `/kbs/${kbId}/build-sessions`,
    { goal: goal ?? '', reuse: true },
    signal,
  )
}

export async function getBuildStatus(
  sessionId: string,
  options?: { checkHealth?: boolean; signal?: AbortSignal },
): Promise<BuildStatus> {
  const query = options?.checkHealth ? '?check_health=true' : ''
  return apiGet<BuildStatus>(`/build-sessions/${sessionId}/status${query}`, options?.signal)
}

export async function runBuildStep(
  sessionId: string,
  key: string,
  input?: { confirm?: boolean; params?: Record<string, unknown> },
): Promise<BuildStepRunResult> {
  return apiPost<BuildStepRunResult>(`/build-sessions/${sessionId}/steps/${key}/run`, {
    confirm: input?.confirm ?? false,
    params: input?.params ?? {},
  })
}

export async function skipBuildStep(sessionId: string, key: string): Promise<BuildStatus> {
  return apiPost<BuildStatus>(`/build-sessions/${sessionId}/steps/${key}/skip`)
}

export async function resetBuildStep(sessionId: string, key: string): Promise<BuildStatus> {
  return apiPost<BuildStatus>(`/build-sessions/${sessionId}/steps/${key}/reset`)
}

export async function listBuildMessages(
  sessionId: string,
  signal?: AbortSignal,
): Promise<BuildMessage[]> {
  return apiGet<BuildMessage[]>(`/build-sessions/${sessionId}/messages`, signal)
}

export async function listBuildEvents(
  sessionId: string,
  signal?: AbortSignal,
): Promise<BuildEvent[]> {
  return apiGet<BuildEvent[]>(`/build-sessions/${sessionId}/events`, signal)
}

export async function* streamBuildChat(
  sessionId: string,
  message: string,
  signal: AbortSignal,
): AsyncGenerator<SseFrame, void, unknown> {
  yield* openEventStream(`/build-sessions/${sessionId}/chat`, { message }, signal)
}
