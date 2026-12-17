import { apiDelete, apiGet, apiPost } from './client'

export interface ModelSettings {
  provider: string
  base_url: string
  model: string
  has_key: boolean
}

export interface SaveModelSettingsRequest {
  base_url: string
  model: string
  api_key?: string
}

export interface ModelTestResult {
  ok: boolean
  latency_ms: number
  error?: string
}

export interface AvailableModel {
  id: string
  name?: string
}

export interface AvailableModels {
  provider: string
  models: AvailableModel[]
}

export interface SecretInfo {
  name: string
  masked: string
  updated_at: string
}

export interface CreateSecretRequest {
  name: string
  value: string
}

export function getModelSettings(): Promise<ModelSettings> {
  return apiGet<ModelSettings>('/settings/models')
}

export function saveModelSettings(
  body: SaveModelSettingsRequest,
): Promise<ModelSettings> {
  return apiPost<ModelSettings, SaveModelSettingsRequest>(
    '/settings/models',
    body,
  )
}

export function testModelSettings(
  body: SaveModelSettingsRequest,
): Promise<ModelTestResult> {
  return apiPost<ModelTestResult, SaveModelSettingsRequest>(
    '/settings/models/test',
    body,
  )
}

export function getAvailableModels(): Promise<AvailableModels> {
  return apiGet<AvailableModels>('/settings/models/available')
}

export function listSecrets(): Promise<SecretInfo[]> {
  return apiGet<SecretInfo[]>('/settings/secrets')
}

export function createSecret(body: CreateSecretRequest): Promise<SecretInfo> {
  return apiPost<SecretInfo, CreateSecretRequest>('/settings/secrets', body)
}

export function deleteSecret(name: string): Promise<void> {
  return apiDelete<void>(`/settings/secrets/${encodeURIComponent(name)}`)
}
