import { apiGet, apiPut } from './client'

export interface DesignContract {
  outcome?: string
  sources_of_truth?: string[]
  authority?: string
  side_effects?: string[]
  global_completion?: string
  out_of_scope?: string[]
}

export interface DesignTest {
  input?: string
  expect?: {
    tools?: string[]
    contains?: string[]
    status?: string
  }
  source?: 'user' | 'proposed'
}

export interface DesignScenario {
  name?: string
  disposition?: string
  trigger?: string
  input?: string
  result?: string
  boundary?: string
  acceptance?: string
  evidence?: string
  tests?: DesignTest[]
}

export interface DesignStage {
  stage?: string
  input_state?: string
  action?: string
  accepted_output?: string
  failure_wait?: string
  next?: string
}

export interface DesignFlow {
  scenario?: string
  stages?: DesignStage[]
}

export interface DesignImplementation {
  stage?: string
  owner?: string
  status?: string
  evidence?: string
  tests?: DesignTest[]
}

export interface DesignIssue {
  level?: string
  code?: string
  message?: string
  scenario?: string
  stage?: string
}

export interface DesignPayload {
  contract: DesignContract
  scenarios: DesignScenario[]
  flows: DesignFlow[]
  implementation_map: DesignImplementation[]
  issues?: DesignIssue[]
}

export function getDesign(agentId: string): Promise<DesignPayload> {
  return apiGet<DesignPayload>(`/agents/${agentId}/design`)
}

export function saveDesign(
  agentId: string,
  payload: DesignPayload,
): Promise<DesignPayload> {
  const { issues: _issues, ...body } = payload
  return apiPut<DesignPayload, Omit<DesignPayload, 'issues'>>(
    `/agents/${agentId}/design`,
    body,
  )
}
