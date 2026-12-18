import { GitBranch, MessageSquare, Play, Workflow, Wrench } from 'lucide-react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import { cn } from '@/lib/utils'

export type AgentPanelKey = 'graph' | 'tools' | 'versions'

const tabs = [
  { segment: 'builder', label: 'Builder', icon: MessageSquare },
  { segment: 'graph', label: '流程图', icon: Workflow },
  { segment: 'tools', label: '工具', icon: Wrench },
  { segment: 'versions', label: '版本', icon: GitBranch },
  { segment: 'run', label: '运行', icon: Play },
] as const

interface AgentTabsProps {
  agentId: string
  /** 在 Builder 页内使用时，点击 tab 直接切换右侧面板 */
  activePanel?: AgentPanelKey | null
  onOpenPanel?: (panel: AgentPanelKey | null) => void
  className?: string
}

export function AgentTabs({
  agentId,
  activePanel,
  onOpenPanel,
  className,
}: AgentTabsProps) {
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const panelParam = searchParams.get('panel') as AgentPanelKey | null

  const controlled = typeof onOpenPanel === 'function'
  const activeSegment = controlled
    ? activePanel ?? 'builder'
    : location.pathname.endsWith('/run')
      ? 'run'
      : location.pathname.includes('/builder')
        ? panelParam ?? 'builder'
        : ''

  function tabClass(active: boolean) {
    return cn(
      'inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-medium transition-colors',
      active
        ? 'bg-neutral-800 text-neutral-100'
        : 'text-neutral-500 hover:bg-neutral-900 hover:text-neutral-300',
    )
  }

  return (
    <nav
      className={cn('flex items-center gap-1 overflow-x-auto', className)}
      aria-label="Agent 导航"
    >
      {tabs.map((tab) => {
        const active = activeSegment === tab.segment
        const Icon = tab.icon
        if (controlled && tab.segment !== 'run') {
          return (
            <button
              key={tab.segment}
              type="button"
              className={tabClass(active)}
              onClick={() =>
                onOpenPanel(
                  tab.segment === 'builder'
                    ? null
                    : (tab.segment as AgentPanelKey),
                )
              }
            >
              <Icon className="size-3.5" />
              {tab.label}
            </button>
          )
        }
        const to =
          tab.segment === 'run'
            ? `/agents/${agentId}/run`
            : tab.segment === 'builder'
              ? `/agents/${agentId}/builder`
              : `/agents/${agentId}/builder?panel=${tab.segment}`
        return (
          <Link key={tab.segment} to={to} className={tabClass(active)}>
            <Icon className="size-3.5" />
            {tab.label}
          </Link>
        )
      })}
    </nav>
  )
}
