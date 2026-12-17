import { GitBranch, MessageSquare, Play, Workflow, Wrench } from 'lucide-react'
import { NavLink } from 'react-router-dom'
import { cn } from '@/lib/utils'

const tabs = [
  { segment: 'builder', label: 'Builder', icon: MessageSquare },
  { segment: 'graph', label: '流程图', icon: Workflow },
  { segment: 'tools', label: '工具', icon: Wrench },
  { segment: 'versions', label: '版本', icon: GitBranch },
  { segment: 'run', label: '运行', icon: Play },
]

interface AgentTabsProps {
  agentId: string
  className?: string
}

export function AgentTabs({ agentId, className }: AgentTabsProps) {
  return (
    <nav
      className={cn('flex items-center gap-1 overflow-x-auto', className)}
      aria-label="Agent 导航"
    >
      {tabs.map((tab) => (
        <NavLink
          key={tab.segment}
          to={`/agents/${agentId}/${tab.segment}`}
          className={({ isActive }) =>
            cn(
              'inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-medium transition-colors',
              isActive
                ? 'bg-neutral-800 text-neutral-100'
                : 'text-neutral-500 hover:bg-neutral-900 hover:text-neutral-300',
            )
          }
        >
          <tab.icon className="size-3.5" />
          {tab.label}
        </NavLink>
      ))}
    </nav>
  )
}
