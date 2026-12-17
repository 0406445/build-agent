import { useState } from 'react'
import { ChevronDown, ChevronRight, Loader2, Terminal } from 'lucide-react'
import { cn } from '@/lib/utils'

export interface BuildToolEvent {
  name?: string
  status?: string
  title?: string
  input?: unknown
  output?: unknown
}

function commandOf(input: unknown): string {
  if (typeof input === 'string') return input
  if (input && typeof input === 'object') {
    const command = (input as Record<string, unknown>).command
    if (typeof command === 'string') return command
  }
  return ''
}

function firstLine(value: unknown): string {
  if (typeof value !== 'string' || !value.trim()) return ''
  const line = value.trim().split('\n')[0]
  return line.length > 120 ? `${line.slice(0, 120)}…` : line
}

function pretty(value: unknown): string {
  if (typeof value === 'string') return value
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

/** 工具调用默认收起，只显示一行摘要；点击展开看输入/输出。 */
export function BuildToolCard({ tool }: { tool: BuildToolEvent }) {
  const [open, setOpen] = useState(false)
  const command = commandOf(tool.input)
  const summary = command || tool.title || tool.name || 'tool'
  const preview = firstLine(tool.output)
  const running = tool.status === 'running' || tool.status === 'pending'

  return (
    <div className="overflow-hidden rounded-lg border border-neutral-200 bg-neutral-50 text-[10px] dark:border-neutral-800 dark:bg-neutral-900/60">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        className="flex w-full items-start gap-2 px-2 py-1.5 text-left transition-colors hover:bg-neutral-100 dark:hover:bg-neutral-800/60"
        aria-expanded={open}
      >
        <Terminal className="mt-0.5 size-3 shrink-0 text-neutral-500" />
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-1.5 font-mono text-[10px] leading-4 text-neutral-800 dark:text-neutral-200">
            <span className="truncate">{summary}</span>
            {tool.status ? (
              <span
                className={cn(
                  'inline-flex shrink-0 items-center gap-0.5 rounded px-1 py-px text-[9px]',
                  running
                    ? 'bg-sky-100 text-sky-700 dark:bg-sky-950/50 dark:text-sky-300'
                    : 'bg-neutral-200/70 text-neutral-600 dark:bg-neutral-800 dark:text-neutral-400',
                )}
              >
                {running ? <Loader2 className="size-2.5 animate-spin" /> : null}
                {tool.status}
              </span>
            ) : null}
          </span>
          {!open && preview ? (
            <span className="mt-0.5 block truncate font-mono text-[10px] text-neutral-500 dark:text-neutral-500">
              {preview}
            </span>
          ) : null}
        </span>
        {open ? (
          <ChevronDown className="mt-0.5 size-3 shrink-0 text-neutral-500" />
        ) : (
          <ChevronRight className="mt-0.5 size-3 shrink-0 text-neutral-500" />
        )}
      </button>
      {open ? (
        <div className="space-y-2 border-t border-neutral-200 p-2 dark:border-neutral-800">
          {tool.title ? (
            <p className="break-words text-[10px] leading-4 text-neutral-600 dark:text-neutral-400">{tool.title}</p>
          ) : null}
          {tool.input ? (
            <div>
              <p className="mb-1 font-mono text-[9px] uppercase tracking-wide text-neutral-500">input</p>
              <pre className="max-h-40 overflow-auto whitespace-pre-wrap break-words rounded bg-white p-2 font-mono text-[10px] leading-4 text-neutral-700 dark:bg-neutral-950/60 dark:text-neutral-300">
                {pretty(tool.input)}
              </pre>
            </div>
          ) : null}
          {tool.output ? (
            <div>
              <p className="mb-1 font-mono text-[9px] uppercase tracking-wide text-neutral-500">output</p>
              <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded bg-white p-2 font-mono text-[10px] leading-4 text-neutral-700 dark:bg-neutral-950/60 dark:text-neutral-300">
                {pretty(tool.output)}
              </pre>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
