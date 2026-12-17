import type { Requirement } from '@shared/types'
import { apiGet, apiPost, apiPut } from './client'

export type RequirementInput = Omit<Requirement, 'confirmed_at'>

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

export function confirmRequirement(agentId: string): Promise<Requirement> {
  return apiPost<Requirement>(
    `/agents/${encodeURIComponent(agentId)}/requirement/confirm`,
  )
}
