import { CircleDot, Command, Moon, Sun } from 'lucide-react'
import { useLocation } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import { useTheme } from '@/hooks/useTheme'

const sectionLabels: Record<string, string> = {
  agents: 'Agents',
  runs: '运行记录',
  settings: '设置',
}

const agentViews: Record<string, string> = {
  builder: 'Builder',
  graph: '流程图',
  tools: '工具',
  versions: '版本',
  run: '运行',
}

export function Topbar() {
  const { pathname } = useLocation()
  const { theme, toggle } = useTheme()

  const segments = pathname.split('/').filter(Boolean)
  const section = segments[0] ?? 'agents'
  const label = sectionLabels[section] ?? 'Agent Builder'

  let detail: string | null = null
  if (section === 'runs' && segments[1]) {
    detail = 'Run 详情'
  } else if (section === 'agents' && segments[1]) {
    detail = segments[2] ? (agentViews[segments[2]] ?? 'Agent') : 'Agent'
  }

  return (
    <header className="flex h-14 shrink-0 items-center justify-between border-b border-neutral-800 bg-neutral-950/80 px-6 backdrop-blur">
      <div className="flex items-center gap-2 text-sm">
        <span className="text-neutral-500">Agent Builder</span>
        <span className="text-neutral-700">/</span>
        <span className="font-medium text-neutral-200">{label}</span>
        {detail ? (
          <>
            <span className="text-neutral-700">/</span>
            <span className="text-neutral-400">{detail}</span>
          </>
        ) : null}
      </div>

      <div className="flex items-center gap-3">
        <span className="hidden items-center gap-1.5 rounded-full border border-neutral-800 bg-neutral-900/60 px-2.5 py-1 text-[11px] text-neutral-400 sm:inline-flex">
          <CircleDot className="size-3 text-emerald-400" />
          本地开发
        </span>

        {/* 主题切换按钮 */}
        <Button
          variant="outline"
          size="icon-sm"
          onClick={toggle}
          aria-label={theme === 'dark' ? '切换到亮色模式' : '切换到暗色模式'}
          className="border-neutral-800 text-neutral-400 hover:border-neutral-700 hover:bg-neutral-800 hover:text-neutral-200"
        >
          {theme === 'dark' ? (
            <Sun className="size-4" />
          ) : (
            <Moon className="size-4" />
          )}
        </Button>

        <span className="hidden items-center gap-1 rounded-md border border-neutral-800 px-2 py-1 text-[11px] text-neutral-500 md:inline-flex">
          <Command className="size-3" />K
        </span>
        <div className="flex size-8 items-center justify-center rounded-full border border-neutral-700 bg-neutral-800 text-xs font-medium text-neutral-300">
          AB
        </div>
      </div>
    </header>
  )
}
