import { useEffect, useState } from 'react'
import { ChevronRight, History, Loader2, RefreshCw } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { RunMap, RunStatus } from '@shared/types'
import { getErrorMessage } from '@/api/client'
import { listRuns } from '@/api/runs'
import { ErrorState, LoadingState } from '@/components/feedback/AsyncState'
import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { formatDateTime } from '@/lib/format'
import { cn } from '@/lib/utils'

type StatusFilter = RunStatus | 'all'

const filters: Array<{ key: StatusFilter; label: string }> = [
  { key: 'all', label: '全部' },
  { key: 'success', label: '成功' },
  { key: 'error', label: '失败' },
  { key: 'interrupted', label: '中断' },
  { key: 'cancelled', label: '已取消' },
]

const statusLabels: Record<RunStatus, string> = {
  pending: '等待',
  running: '运行中',
  success: '成功',
  error: '失败',
  cancelled: '已取消',
  interrupted: '中断',
}

export function RunsPage() {
  const [runs, setRuns] = useState<RunMap[]>([])
  const [status, setStatus] = useState<StatusFilter>('all')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadToken, setReloadToken] = useState(0)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)

    listRuns({
      limit: 50,
      ...(status === 'all' ? {} : { status }),
    })
      .then((page) => {
        if (!cancelled) setRuns(page.items)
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
  }, [status, reloadToken])

  function refresh() {
    setReloadToken((token) => token + 1)
  }

  return (
    <div className="mx-auto w-full max-w-6xl p-6">
      <PageHeader
        title="运行记录"
        description="查看所有 Agent 的运行记录、耗时、tokens 与 Trace，点击进入可查看对应会话。"
        actions={
          <Button variant="outline" size="sm" onClick={refresh}>
            <RefreshCw className="size-3.5" />
            刷新
          </Button>
        }
      />

      <div className="mt-5 flex flex-wrap items-center gap-1 rounded-lg border border-neutral-800 bg-neutral-900/40 p-1">
        {filters.map((filter) => (
          <button
            key={filter.key}
            type="button"
            onClick={() => setStatus(filter.key)}
            className={cn(
              'rounded-md px-3 py-1.5 text-xs font-medium transition-colors',
              status === filter.key
                ? 'bg-neutral-800 text-neutral-100'
                : 'text-neutral-500 hover:text-neutral-300',
            )}
          >
            {filter.label}
          </button>
        ))}
        <span className="ml-auto px-2 text-[11px] text-neutral-600">
          {loading ? '加载中…' : `${runs.length} 条`}
        </span>
      </div>

      <div className="mt-4">
        {loading ? (
          <LoadingState label="正在加载运行记录…" />
        ) : error ? (
          <ErrorState message={error} onRetry={refresh} />
        ) : runs.length === 0 ? (
          <Card className="border-dashed bg-neutral-900/30">
            <CardContent className="flex flex-col items-center justify-center gap-4 px-6 py-20 text-center">
              <div className="flex size-12 items-center justify-center rounded-xl border border-neutral-800 bg-neutral-900">
                <History className="size-6 text-neutral-500" />
              </div>
              <div className="space-y-1.5">
                <h2 className="text-sm font-medium text-neutral-200">
                  暂无运行记录
                </h2>
                <p className="max-w-sm text-xs leading-5 text-neutral-500">
                  {status === 'all'
                    ? '在某个 Agent 的 Run Chat 中发起对话后，运行记录会出现在这里。'
                    : '当前筛选条件下没有运行记录。'}
                </p>
              </div>
            </CardContent>
          </Card>
        ) : (
          <Card className="overflow-hidden">
            <div className="hidden grid-cols-[1.4fr_1.2fr_0.7fr_0.6fr_0.7fr_1fr] gap-3 border-b border-neutral-800 bg-neutral-900/60 px-4 py-2.5 text-[10px] font-medium uppercase tracking-wider text-neutral-500 md:grid">
              <span>Run ID</span>
              <span>Thread</span>
              <span>状态</span>
              <span>耗时</span>
              <span>Tokens</span>
              <span>创建时间</span>
            </div>
            <div className="divide-y divide-neutral-800">
              {runs.map((run) => (
                <Link
                  key={run.id}
                  to={`/runs/${run.id}`}
                  className="grid gap-2 px-4 py-3 transition-colors hover:bg-neutral-900/60 md:grid-cols-[1.4fr_1.2fr_0.7fr_0.6fr_0.7fr_1fr] md:items-center md:gap-3"
                >
                  <div className="flex min-w-0 items-center gap-2">
                    <ChevronRight className="size-3.5 shrink-0 text-neutral-700" />
                    <span className="truncate font-mono text-[11px] text-neutral-300">
                      {run.id}
                    </span>
                  </div>
                  <span className="truncate font-mono text-[10px] text-neutral-600">
                    {run.thread_map_id}
                  </span>
                  <RunStatusBadge status={run.status} />
                  <span className="font-mono text-[11px] text-neutral-400">
                    {run.latency_ms !== null ? `${run.latency_ms} ms` : '—'}
                  </span>
                  <span className="font-mono text-[11px] text-neutral-400">
                    {run.tokens ?? '—'}
                  </span>
                  <span className="text-[11px] text-neutral-500">
                    {formatDateTime(run.created_at)}
                  </span>
                </Link>
              ))}
            </div>
          </Card>
        )}
      </div>
    </div>
  )
}

function RunStatusBadge({ status }: { status: RunStatus }) {
  return (
    <Badge variant={statusVariant(status)}>
      {status === 'running' || status === 'pending' ? (
        <Loader2
          className={cn('size-3', status === 'running' && 'animate-spin')}
        />
      ) : null}
      {statusLabels[status]}
    </Badge>
  )
}

function statusVariant(
  status: RunStatus,
): 'secondary' | 'warning' | 'success' | 'destructive' | 'outline' {
  switch (status) {
    case 'success':
      return 'success'
    case 'error':
      return 'destructive'
    case 'running':
    case 'interrupted':
      return 'warning'
    case 'pending':
      return 'outline'
    default:
      return 'secondary'
  }
}
