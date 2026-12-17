import { Bot, History, Settings } from 'lucide-react'
import { Link, NavLink } from 'react-router-dom'
import { cn } from '@/lib/utils'

const navItems = [
  { to: '/agents', label: 'Agents', icon: Bot },
  { to: '/runs', label: '运行记录', icon: History },
  { to: '/settings', label: 'Settings', icon: Settings },
]

export function Sidebar() {
  return (
    <aside className="flex w-60 shrink-0 flex-col border-r border-neutral-800 bg-neutral-950">
      <div className="flex h-14 items-center gap-2.5 border-b border-neutral-800 px-5">
        <div className="flex size-8 items-center justify-center rounded-lg bg-neutral-100 text-neutral-950">
          <Bot className="size-5" />
        </div>
        <div className="leading-tight">
          <p className="text-sm font-semibold text-neutral-50">Agent Builder</p>
          <p className="text-[11px] text-neutral-500">LangGraph 构建台</p>
        </div>
      </div>

      <nav className="flex-1 space-y-1 p-3">
        <p className="px-2 pb-1 pt-2 text-[11px] font-medium uppercase tracking-wider text-neutral-600">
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
                  ? 'bg-neutral-800 text-neutral-50'
                  : 'text-neutral-400 hover:bg-neutral-900 hover:text-neutral-100',
              )
            }
          >
            <item.icon className="size-4" />
            <span>{item.label}</span>
          </NavLink>
        ))}
      </nav>

      <div className="border-t border-neutral-800 p-4">
        <Link
          to="/agents"
          className="block rounded-lg border border-neutral-800 bg-neutral-900/40 p-3 transition-colors hover:border-neutral-700 hover:bg-neutral-900"
        >
          <div className="flex items-center gap-2 text-xs font-medium text-neutral-300">
            <span className="size-1.5 rounded-full bg-emerald-400" />
            本地开发环境
          </div>
          <p className="mt-1.5 text-[11px] leading-4 text-neutral-500">
            骨架版本 · Day 1
          </p>
        </Link>
      </div>
    </aside>
  )
}
