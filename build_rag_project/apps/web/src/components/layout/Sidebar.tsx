import { Layers3, LibraryBig, Sparkles } from 'lucide-react'
import { NavLink } from 'react-router-dom'
import { API_BASE } from '@/api/client'
import { cn } from '@/lib/utils'

const navItems = [{ to: '/kbs', label: '知识库', icon: LibraryBig }]

export function Sidebar() {
  return (
    <aside className="hidden w-60 shrink-0 flex-col border-r border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950 md:flex">
      <div className="flex h-14 items-center gap-2.5 border-b border-neutral-200 dark:border-neutral-800 px-5">
        <div className="flex size-8 items-center justify-center rounded-lg bg-emerald-400 text-emerald-950">
          <Layers3 className="size-4.5" />
        </div>
        <div className="leading-tight">
          <p className="text-sm font-semibold text-neutral-900 dark:text-neutral-50">RAG Studio</p>
          <p className="text-[11px] text-neutral-500">知识库工作台</p>
        </div>
      </div>

      <nav className="flex-1 space-y-1 p-3">
        <p className="px-2 pb-1 pt-2 text-[11px] font-medium uppercase tracking-wider text-neutral-500 dark:text-neutral-600">
          工作区
        </p>
        {navItems.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            className={({ isActive }) =>
              cn(
                'flex items-center gap-3 rounded-md px-2.5 py-2 text-sm transition-colors',
                isActive
                  ? 'bg-neutral-100 dark:bg-neutral-800 text-neutral-900 dark:text-neutral-50'
                  : 'text-neutral-600 dark:text-neutral-400 hover:bg-neutral-50 dark:hover:bg-neutral-900 hover:text-neutral-900 dark:hover:text-neutral-100',
              )
            }
          >
            <item.icon className="size-4" />
            <span>{item.label}</span>
          </NavLink>
        ))}

        <div className="mt-5 rounded-lg border border-neutral-200/80 dark:border-neutral-800/80 bg-neutral-50 dark:bg-neutral-900/30 p-3">
          <div className="flex items-center gap-1.5 text-[11px] font-medium text-neutral-700 dark:text-neutral-300">
            <Sparkles className="size-3 text-emerald-600 dark:text-emerald-400" />
            使用流程
          </div>
          <ol className="mt-2 space-y-1.5 text-[11px] leading-4 text-neutral-500">
            <li>1. 建库并上传文档</li>
            <li>2. 处理文档，检查切片</li>
            <li>3. 标注与召回测试</li>
            <li>4. 在库内直接问答</li>
          </ol>
        </div>
      </nav>

      <div className="border-t border-neutral-200 dark:border-neutral-800 p-4">
        <div className="rounded-lg border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/40 p-3">
          <div className="flex items-center gap-2 text-xs font-medium text-neutral-700 dark:text-neutral-300">
            <span className="size-1.5 rounded-full bg-neutral-500" />
            API 端点
          </div>
          <p className="mt-1.5 break-all font-mono text-[10px] leading-4 text-neutral-500">
            {API_BASE}
          </p>
        </div>
      </div>
    </aside>
  )
}
