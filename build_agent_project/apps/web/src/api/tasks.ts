import { apiGet } from './client'

export type TaskStatus = 'todo' | 'doing' | 'done' | 'blocked'
export type TaskSource = 'builder' | 'user'

export interface AgentTask {
  id: string
  title: string
  status: TaskStatus
  detail: string
  source: TaskSource
  created_at: string
  updated_at: string
  archived_at?: string | null
}

export interface TaskList {
  items: AgentTask[]
  archived: AgentTask[]
}

export function listTasks(agentId: string): Promise<TaskList> {
  return apiGet<TaskList>(`/agents/${encodeURIComponent(agentId)}/tasks`, {
    cache: 'no-store',
  })
}
