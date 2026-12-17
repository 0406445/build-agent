import { apiGet, apiPut } from './client'
import type {
  EngineConfigInput,
  EngineConfigRecord,
  EngineHealthRecord,
  EngineInfoRecord,
} from './types'

/** 所有已注册引擎。 */
export async function listEngines(signal?: AbortSignal): Promise<EngineInfoRecord[]> {
  return apiGet<EngineInfoRecord[]>('/engines', signal)
}

/** 当前知识库已保存的引擎配置（含 enabled=false 的记录）。 */
export async function listKbEngines(
  kbId: string,
  signal?: AbortSignal,
): Promise<EngineConfigRecord[]> {
  return apiGet<EngineConfigRecord[]>(`/kbs/${kbId}/engines`, signal)
}

/** 整体替换知识库引擎配置。 */
export async function putKbEngines(
  kbId: string,
  items: EngineConfigInput[],
): Promise<EngineConfigRecord[]> {
  return apiPut<EngineConfigRecord[]>(`/kbs/${kbId}/engines`, items)
}

/** 各引擎健康状态。 */
export async function getEngineHealth(
  kbId: string,
  signal?: AbortSignal,
): Promise<EngineHealthRecord[]> {
  return apiGet<EngineHealthRecord[]>(`/kbs/${kbId}/engines/health`, signal)
}
