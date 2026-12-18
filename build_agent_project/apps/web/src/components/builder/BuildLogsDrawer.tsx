import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, FileText, Loader2, X } from 'lucide-react'
import { getBuildLogs } from '@/api/builds'
import { getErrorMessage } from '@/api/client'
import { Button } from '@/components/ui/button'
import {
  Sheet,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'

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
    <Sheet
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose()
      }}
      className="max-w-2xl"
    >
      <SheetHeader>
        <div className="flex min-w-0 items-center gap-2">
          <FileText className="size-4 text-neutral-400" />
          <div className="min-w-0">
            <SheetTitle>构建日志</SheetTitle>
            <SheetDescription className="truncate font-mono text-neutral-600">
              {buildId ?? '—'}
            </SheetDescription>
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
      </SheetHeader>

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

      <SheetFooter>
        <span>
          {truncated
            ? `仅显示末尾 200 行 / 共 ${totalLines} 行`
            : `共 ${totalLines} 行`}
        </span>
        <span className="font-mono">text/plain</span>
      </SheetFooter>
    </Sheet>
  )
}
