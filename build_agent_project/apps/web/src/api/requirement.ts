import type { Requirement } from '@shared/types'
import { apiGet, apiPut } from './client'

export type RequirementInput = Requirement

export function getRequirement(agentId: string): Promise<Requirement> {
  return apiGet<Requirement>(
    `/agents/${encodeURIComponent(agentId)}/requirement`,
  )
}

export function saveRequirement(
  agentId: string,
  body: RequirementInput,
): Promise<Requirement> {
  return apiPut<Requirement, RequirementInput>(
    `/agents/${encodeURIComponent(agentId)}/requirement`,
    body,
  )
}
