import { openEventStream, type RunStream } from './threads'
import type { UserTestCase } from '@/components/builder/TestCasesDialog'

export interface VerifyCasePayload {
  scenario: string
  input: string
  expect: { tools: string[]; contains: string[]; status: string }
  source: 'user'
}

export function streamVerify(
  agentId: string,
  cases: (UserTestCase | VerifyCasePayload)[],
): RunStream {
  const controller = new AbortController()
  return {
    cancel: () => controller.abort(),
    events: openEventStream(
      `/agents/${encodeURIComponent(agentId)}/verify/stream`,
      { cases },
      controller.signal,
    ),
  }
}
