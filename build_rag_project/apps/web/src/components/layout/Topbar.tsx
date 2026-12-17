import { CircleDot, Moon, Sun } from 'lucide-react'
import { useLocation } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import { useTheme } from '@/lib/theme'

const sectionLabels: Record<string, string> = {
  kbs: '知识库',
}

function detailLabel(segments: string[]): string | null {
  const [section, second] = segments
  if (section === 'kbs' && second) return '知识库详情'
  return null
}

export function Topbar() {
  const { pathname } = useLocation()
  const { theme, toggleTheme } = useTheme()
  const segments = pathname.split('/').filter(Boolean)
  const section = segments[0] ?? 'kbs'
  const sectionLabel = sectionLabels[section] ?? 'RAG Studio'
  const detail = detailLabel(segments)

  return (
    <header className="flex h-14 shrink-0 items-center justify-between border-b border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/80 px-6 backdrop-blur">
      <div className="flex min-w-0 items-center gap-2 text-sm">
        <span className="shrink-0 text-neutral-500">RAG Studio</span>
        <span className="text-neutral-300 dark:text-neutral-700">/</span>
        <span className="truncate font-medium text-neutral-800 dark:text-neutral-200">{sectionLabel}</span>
        {detail ? (
          <>
            <span className="text-neutral-300 dark:text-neutral-700">/</span>
            <span className="truncate text-neutral-600 dark:text-neutral-400">{detail}</span>
          </>
        ) : null}
      </div>

      <div className="flex items-center gap-2">
        <span className="hidden items-center gap-1.5 rounded-full border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/60 px-2.5 py-1 text-[11px] text-neutral-600 dark:text-neutral-400 sm:inline-flex">
          <CircleDot className="size-3 text-emerald-600 dark:text-emerald-400" />
          local · 7200
        </span>
        <Button
          variant="ghost"
          size="icon-sm"
          onClick={toggleTheme}
          title={theme === 'dark' ? '切换到亮色主题' : '切换到暗色主题'}
          aria-label={theme === 'dark' ? '切换到亮色主题' : '切换到暗色主题'}
        >
          {theme === 'dark' ? <Sun className="size-4" /> : <Moon className="size-4" />}
        </Button>
        <div className="flex size-8 items-center justify-center rounded-full border border-neutral-300 dark:border-neutral-700 bg-neutral-100 dark:bg-neutral-800 text-[11px] font-medium text-neutral-700 dark:text-neutral-300">
          RS
        </div>
      </div>
    </header>
  )
}
