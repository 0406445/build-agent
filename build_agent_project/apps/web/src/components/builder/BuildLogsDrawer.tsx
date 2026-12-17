import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, FileText, Loader2, X } from 'lucide-react'
import { getBuildLogs } from '@/api/builds'
import { getErrorMessage } from '@/api/client'
import { Button } from '@/components/ui/button'

interface BuildLogsDrawerProps {
  buildId: string | null
  open: boolean
  onClose: () => void
}

export function BuildLogsDrawer({
  buildId,
  open,
  onClose,
}: BuildLogsDrawerProps) {
  const [logs, setLogs] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const scrollRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (!open || !buildId) return

    let cancelled = false
    setLoading(true)
    setError(null)
    setLogs('')

    getBuildLogs(buildId)
      .then((text) => {
        if (!cancelled) setLogs(text)
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(getErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [open, buildId])

  useEffect(() => {
    if (!open) return

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') onClose()
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [open, onClose])

  const allLines = logs.split(/\r?\n/)
  if (allLines.length > 0 && allLines[allLines.length - 1] === '') {
    allLines.pop()
  }
  const visibleLines = allLines.slice(-200)
  const visibleLogs = visibleLines.join('\n')
  const totalLines = allLines.length
  const truncated = totalLines > 200

  useEffect(() => {
    if (!open || loading) return
    const element = scrollRef.current
    if (element) element.scrollTop = element.scrollHeight
  }, [open, loading, visibleLogs])

  if (!open) return null

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-sm"
      onMouseDown={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="构建日志"
        className="flex h-full w-full max-w-2xl flex-col border-l border-neutral-800 bg-neutral-950 shadow-2xl"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <div className="flex shrink-0 items-center justify-between gap-3 border-b border-neutral-800 px-4 py-3">
          <div className="flex min-w-0 items-center gap-2">
            <FileText className="size-4 text-neutral-400" />
            <div className="min-w-0">
              <p className="text-sm font-medium text-neutral-200">构建日志</p>
              <p className="truncate font-mono text-[10px] text-neutral-600">
                {buildId ?? '—'}
              </p>
            </div>
          </div>
          <Button
            variant="ghost"
            size="icon-sm"
            onClick={onClose}
            aria-label="关闭日志"
          >
            <X className="size-4" />
          </Button>
        </div>

        <div
          ref={scrollRef}
          className="min-h-0 flex-1 overflow-auto bg-neutral-950 p-4"
        >
          {loading ? (
            <div className="flex h-full items-center justify-center gap-2 text-xs text-neutral-500">
              <Loader2 className="size-4 animate-spin" />
              正在加载日志…
            </div>
          ) : error ? (
            <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
              <AlertTriangle className="size-6 text-red-400" />
              <p className="max-w-md break-words text-xs leading-5 text-red-300">
                {error}
              </p>
            </div>
          ) : totalLines === 0 ? (
            <p className="text-xs text-neutral-600">暂无构建日志。</p>
          ) : (
            <pre className="whitespace-pre-wrap break-words font-mono text-[11px] leading-5 text-neutral-300">
              {visibleLogs}
            </pre>
          )}
        </div>

        <div className="flex shrink-0 items-center justify-between gap-2 border-t border-neutral-800 px-4 py-2 text-[10px] text-neutral-600">
          <span>
            {truncated
              ? `仅显示末尾 200 行 / 共 ${totalLines} 行`
              : `共 ${totalLines} 行`}
          </span>
          <span className="font-mono">text/plain</span>
        </div>
      </div>
    </div>
  )
}
