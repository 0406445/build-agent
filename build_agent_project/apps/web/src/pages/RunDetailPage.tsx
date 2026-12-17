import { useEffect, useState } from 'react'
import {
  ArrowLeft,
  ExternalLink,
  GitBranch,
  Loader2,
  MessageCircle,
  Route,
} from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import type { RunMap, RunTraceResponse } from '@shared/types'
import { getErrorMessage } from '@/api/client'
import { getRun, getRunTrace } from '@/api/runs'
import { getThread, type ThreadDetail } from '@/api/threads'
import { ErrorState, LoadingState } from '@/components/feedback/AsyncState'
import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/badge'
import { buttonVariants } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { formatDateTime } from '@/lib/format'
import { cn } from '@/lib/utils'

const statusLabels: Record<RunMap['status'], string> = {
  pending: '等待',
  running: '运行中',
  success: '成功',
  error: '失败',
  cancelled: '已取消',
  interrupted: '中断',
}

export function RunDetailPage() {
  const { runId } = useParams<{ runId: string }>()
  const [run, setRun] = useState<RunMap | null>(null)
  const [threadDetail, setThreadDetail] = useState<ThreadDetail | null>(null)
  const [trace, setTrace] = useState<RunTraceResponse | null>(null)
  const [traceLoading, setTraceLoading] = useState(true)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadToken, setReloadToken] = useState(0)

  useEffect(() => {
    if (!runId) {
      setLoading(false)
      setError('缺少 Run ID')
      return
    }

    let cancelled = false
    setLoading(true)
    setError(null)
    setTraceLoading(true)

    getRun(runId)
      .then((value) => {
        if (!cancelled) {
          setRun(value)
          getThread(value.thread_map_id)
            .then((detail) => {
              if (!cancelled) setThreadDetail(detail)
            })
            .catch(() => {
              if (!cancelled) setThreadDetail(null)
            })
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(getErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    getRunTrace(runId)
      .then((value) => {
        if (!cancelled) setTrace(value)
      })
      .catch(() => {
        if (!cancelled) setTrace(null)
      })
      .finally(() => {
        if (!cancelled) setTraceLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [runId, reloadToken])

  function refresh() {
    setReloadToken((token) => token + 1)
  }

  if (loading) {
    return (
      <div className="mx-auto w-full max-w-5xl p-6">
        <LoadingState label="正在加载运行详情…" />
      </div>
    )
  }

  if (error || !run) {
    return (
      <div className="mx-auto w-full max-w-5xl p-6">
        <Link
          to="/runs"
          className="mb-4 inline-flex items-center gap-1.5 text-xs text-neutral-500 hover:text-neutral-300"
        >
          <ArrowLeft className="size-3.5" />
          返回 Runs
        </Link>
        <ErrorState message={error ?? '未找到运行记录'} onRetry={refresh} />
      </div>
    )
  }

  const traceUrl = trace?.langfuse_url ?? null

  return (
    <div className="mx-auto w-full max-w-5xl p-6">
      <Link
        to="/runs"
        className="mb-4 inline-flex items-center gap-1.5 text-xs text-neutral-500 transition-colors hover:text-neutral-300"
      >
        <ArrowLeft className="size-3.5" />
        返回 Runs
      </Link>

      <PageHeader
        title="Run 详情"
        description={`Run ID：${run.id}`}
        actions={
          <>
            {threadDetail ? (
              <Link
                to={`/agents/${threadDetail.thread.agent_id}/run?thread=${threadDetail.thread.id}`}
                className={cn(
                  buttonVariants({ variant: 'secondary', size: 'sm' }),
                )}
              >
                <MessageCircle className="size-3.5" />
                查看会话记录
              </Link>
            ) : null}
            <Badge variant={statusVariant(run.status)}>
              {run.status === 'running' ? (
                <Loader2 className="size-3 animate-spin" />
              ) : null}
              {statusLabels[run.status]}
            </Badge>
            {traceUrl ? (
              <a
                href={traceUrl}
                target="_blank"
                rel="noreferrer"
                className={cn(buttonVariants({ variant: 'outline', size: 'sm' }))}
              >
                <ExternalLink className="size-3.5" />
                打开 Trace
              </a>
            ) : (
              <span
                className={cn(
                  buttonVariants({ variant: 'outline', size: 'sm' }),
                  'pointer-events-none opacity-50',
                )}
              >
                <ExternalLink className="size-3.5" />
                暂无 Trace
              </span>
            )}
          </>
        }
      />

      <div className="mt-6 grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <div className="flex items-center gap-2">
              <Route className="size-4 text-neutral-400" />
              <CardTitle>运行概览</CardTitle>
            </div>
            <CardDescription>来自 RunMap 的运行元信息。</CardDescription>
          </CardHeader>
          <CardContent>
            <dl className="grid gap-x-6 gap-y-0 text-sm sm:grid-cols-2">
              <InfoRow label="状态" value={statusLabels[run.status]} />
              <InfoRow
                label="耗时"
                value={run.latency_ms !== null ? `${run.latency_ms} ms` : '—'}
              />
              <InfoRow label="输入 Tokens" value={run.input_tokens ?? '—'} />
              <InfoRow label="输出 Tokens" value={run.output_tokens ?? '—'} />
              <InfoRow
                label="费用（估算）"
                value={run.cost !== null ? `≈ ${run.cost}` : '—'}
              />
              <InfoRow label="总 Tokens" value={run.tokens ?? '—'} />
              <InfoRow label="Thread" value={run.thread_map_id} mono />
              <InfoRow label="Aegra Run" value={run.aegra_run_id} mono />
              <InfoRow label="Trace ID" value={run.trace_id ?? '—'} mono />
              <InfoRow
                label="创建时间"
                value={formatDateTime(run.created_at)}
              />
            </dl>
          </CardContent>
        </Card>

        <Card className="h-fit">
          <CardHeader>
            <div className="flex items-center gap-2">
              <GitBranch className="size-4 text-neutral-400" />
              <CardTitle>Trace</CardTitle>
            </div>
            <CardDescription>Langfuse 深链与运行追踪。</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {traceLoading ? (
              <div className="flex items-center gap-2 text-xs text-neutral-500">
                <Loader2 className="size-3.5 animate-spin" />
                正在查询 Trace…
              </div>
            ) : traceUrl ? (
              <>
                <p className="font-mono text-[11px] leading-5 text-neutral-400">
                  trace {trace?.trace_id ?? '—'}
                </p>
                <a
                  href={traceUrl}
                  target="_blank"
                  rel="noreferrer"
                  className={cn(
                    buttonVariants({ variant: 'secondary', size: 'sm' }),
                    'w-full',
                  )}
                >
                  <ExternalLink className="size-3.5" />
                  新窗口打开 Langfuse
                </a>
              </>
            ) : (
              <p className="text-xs leading-5 text-neutral-500">
                暂无 Trace 深链。配置 Langfuse 并重新运行后可见。
              </p>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

function InfoRow({
  label,
  value,
  mono = false,
}: {
  label: string
  value: string | number
  mono?: boolean
}) {
  return (
    <div className="flex items-center justify-between gap-3 border-b border-neutral-800 py-2.5">
      <dt className="text-neutral-500">{label}</dt>
      <dd
        className={cn(
          'max-w-[60%] truncate text-xs text-neutral-300',
          mono && 'font-mono',
        )}
        title={String(value)}
      >
        {value}
      </dd>
    </div>
  )
}

function statusVariant(
  status: RunMap['status'],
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
