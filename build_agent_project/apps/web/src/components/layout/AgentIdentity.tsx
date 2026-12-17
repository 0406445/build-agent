import { useEffect, useState } from 'react'
import { Bot } from 'lucide-react'
import type { Agent } from '@shared/types'
import { getAgent } from '@/api/agents'
import { Badge } from '@/components/ui/badge'

interface AgentIdentityProps {
  agentId?: string
}

/** 在流程图/工具/版本/运行页统一显示当前 Agent，避免看起来像全局页面。 */
export function AgentIdentity({ agentId }: AgentIdentityProps) {
  const [agent, setAgent] = useState<Agent | null>(null)

  useEffect(() => {
    if (!agentId) return
    let cancelled = false
    getAgent(agentId)
      .then((value) => {
        if (!cancelled) setAgent(value)
      })
      .catch(() => {
        if (!cancelled) setAgent(null)
      })
    return () => {
      cancelled = true
    }
  }, [agentId])

  return (
    <div className="flex min-w-0 items-center gap-2">
      <Bot className="size-4 shrink-0 text-neutral-400" />
      <span className="truncate text-sm font-medium text-neutral-200">
        {agent?.name ?? 'Agent'}
      </span>
      <Badge variant="secondary" className="hidden font-mono sm:inline-flex">
        {agentId ?? '—'}
      </Badge>
    </div>
  )
}
