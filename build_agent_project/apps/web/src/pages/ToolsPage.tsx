import { useEffect, useState } from 'react'
import {
  ArrowUpRight,
  Braces,
  Loader2,
  Play,
  Wrench,
} from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import type { ToolInfo, ToolTestResult } from '@shared/types'
import { ApiClientError, getErrorMessage } from '@/api/client'
import { listTools, testTool } from '@/api/tools'
import { ErrorState, LoadingState } from '@/components/feedback/AsyncState'
import { AgentIdentity } from '@/components/layout/AgentIdentity'
import { AgentTabs } from '@/components/layout/AgentTabs'
import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from '@/components/ui/collapsible'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'

export function ToolsPage() {
  const { agentId } = useParams<{ agentId: string }>()
  const [tools, setTools] = useState<ToolInfo[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notReady, setNotReady] = useState(false)
  const [reloadToken, setReloadToken] = useState(0)

  useEffect(() => {
    if (!agentId) {
      setLoading(false)
      setError('缺少 Agent ID')
      return
    }

    let cancelled = false
    setLoading(true)
    setError(null)
    setNotReady(false)

    listTools(agentId)
      .then((items) => {
        if (!cancelled) setTools(items)
      })
      .catch((err: unknown) => {
        if (cancelled) return
        if (
          err instanceof ApiClientError &&
          (err.status === 404 || err.status === 409 || err.status === 502)
        ) {
          setNotReady(true)
        } else {
          setError(getErrorMessage(err))
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [agentId, reloadToken])

  function refresh() {
    setReloadToken((token) => token + 1)
  }

  return (
    <div className="mx-auto w-full max-w-6xl p-6">
      <PageHeader
        title="工具"
        description="查看已发布版本暴露的工具，并用 JSON 参数做一次受限测试。"
        actions={
          <Button asChild variant="outline" size="sm" className="gap-1.5 font-normal text-neutral-300">
            <Link to={`/agents/${agentId ?? ''}/builder`}>
              进入 Builder
              <ArrowUpRight className="size-3.5" />
            </Link>
          </Button>
        }
      />

      <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-b border-neutral-800 pb-2">
        <AgentIdentity agentId={agentId} />
        <AgentTabs agentId={agentId ?? ''} />
      </div>

      <div className="mt-5">
        {loading ? (
          <LoadingState label="正在加载工具列表…" />
        ) : notReady ? (
          <NotReadyState />
        ) : error ? (
          <ErrorState message={error} onRetry={refresh} />
        ) : tools.length === 0 ? (
          <Card className="border-dashed bg-neutral-900/30">
            <CardContent className="flex flex-col items-center justify-center gap-4 px-6 py-16 text-center">
              <div className="flex size-12 items-center justify-center rounded-xl border border-neutral-800 bg-neutral-900">
                <Wrench className="size-6 text-neutral-500" />
              </div>
              <div className="space-y-1.5">
                <h2 className="text-sm font-medium text-neutral-200">
                  暂无可用工具
                </h2>
                <p className="mx-auto max-w-md text-xs leading-5 text-neutral-500">
                  这个 Agent 的 TOOLS 为空：当前流程不需要工具调用。
                  需要工具时，在 Builder 里给 agent/tools.py 添加并重新构建。
                </p>
              </div>
            </CardContent>
          </Card>
        ) : (
          <div className="grid gap-4 lg:grid-cols-2">
            {tools.map((tool) => (
              <ToolCard key={tool.name} agentId={agentId ?? ''} tool={tool} />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

function NotReadyState() {
  return (
    <Card className="border-dashed bg-neutral-900/30">
      <CardContent className="flex flex-col items-center justify-center gap-4 px-6 py-16 text-center">
        <div className="flex size-12 items-center justify-center rounded-xl border border-amber-900/50 bg-amber-950/20">
          <Wrench className="size-6 text-amber-400" />
        </div>
        <div className="space-y-1.5">
          <h2 className="text-sm font-medium text-neutral-200">
            工具接口未就绪
          </h2>
          <p className="mx-auto max-w-md text-xs leading-5 text-neutral-500">
            当前 Agent 没有可用工具：可能尚未发布版本，或后端工具接口未就绪（404/409/502）。
            工具来自已发布版本的 agent/tools.py，发布后刷新本页即可。
          </p>
        </div>
      </CardContent>
    </Card>
  )
}

function ToolCard({ agentId, tool }: { agentId: string; tool: ToolInfo }) {
  const [argsText, setArgsText] = useState(() =>
    JSON.stringify(skeletonFromSchema(tool.args_schema), null, 2),
  )
  const [running, setRunning] = useState(false)
  const [result, setResult] = useState<ToolTestResult | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function handleRun() {
    let args: unknown
    try {
      args = JSON.parse(argsText)
    } catch {
      setError('参数不是合法 JSON')
      return
    }

    if (!isRecord(args)) {
      setError('参数必须是 JSON 对象')
      return
    }

    setRunning(true)
    setError(null)
    setResult(null)

    try {
      const response = await testTool(agentId, tool.name, args)
      setResult(response)
    } catch (err: unknown) {
      setError(getErrorMessage(err))
    } finally {
      setRunning(false)
    }
  }

  return (
    <Card className="bg-neutral-900/40">
      <CardHeader>
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2">
            <div className="flex size-7 items-center justify-center rounded-md border border-neutral-800 bg-neutral-900">
              <Wrench className="size-3.5 text-neutral-400" />
            </div>
            <div>
              <CardTitle className="font-mono">{tool.name}</CardTitle>
              <CardDescription className="mt-1">
                {tool.description || '暂无描述'}
              </CardDescription>
            </div>
          </div>
          <Badge variant="outline">tool</Badge>
        </div>
      </CardHeader>

      <CardContent className="space-y-3">
        <Collapsible className="rounded-lg border border-neutral-800 bg-neutral-950/40">
          <CollapsibleTrigger className="flex w-full cursor-pointer items-center gap-2 px-3 py-2 text-left text-[11px] text-neutral-500 transition-colors hover:text-neutral-300">
            <Braces className="size-3.5" />
            JSON Schema
          </CollapsibleTrigger>
          <CollapsibleContent>
            <pre className="max-h-56 overflow-auto border-t border-neutral-800 p-3 font-mono text-[10px] leading-5 text-neutral-400">
              {JSON.stringify(tool.args_schema, null, 2)}
            </pre>
          </CollapsibleContent>
        </Collapsible>

        <div className="space-y-1.5">
          <Label htmlFor={`args-${tool.name}`}>参数（JSON）</Label>
          <Textarea
            id={`args-${tool.name}`}
            value={argsText}
            onChange={(event) => setArgsText(event.target.value)}
            rows={7}
            spellCheck={false}
            className="min-h-0 resize-y px-3 py-2 font-mono text-[11px] leading-5 text-neutral-200"
          />
        </div>

        <div className="flex items-center justify-between gap-2">
          <span className="text-[10px] text-neutral-600">
            在受限子进程内执行，超时 30s
          </span>
          <Button size="sm" onClick={handleRun} disabled={running}>
            {running ? (
              <Loader2 className="size-3.5 animate-spin" />
            ) : (
              <Play className="size-3.5" />
            )}
            运行
          </Button>
        </div>

        {error ? (
          <div className="rounded-lg border border-red-900/40 bg-red-950/10 px-3 py-2 text-[11px] leading-5 text-red-300">
            {error}
          </div>
        ) : null}

        {result ? (
          <div
            className={
              result.ok
                ? 'space-y-2 rounded-lg border border-emerald-900/40 bg-emerald-950/10 px-3 py-2'
                : 'space-y-2 rounded-lg border border-red-900/40 bg-red-950/10 px-3 py-2'
            }
          >
            <div className="flex items-center justify-between gap-2 text-[11px]">
              <Badge variant={result.ok ? 'success' : 'destructive'}>
                {result.ok ? 'ok' : 'failed'}
              </Badge>
              <span className="font-mono text-neutral-500">
                {result.latency_ms} ms
              </span>
            </div>
            {result.ok ? (
              <pre className="max-h-56 overflow-auto rounded bg-neutral-950/60 p-2 font-mono text-[10px] leading-5 text-neutral-300">
                {JSON.stringify(result.result, null, 2)}
              </pre>
            ) : (
              <p className="text-[11px] leading-5 text-red-300">
                {result.error ?? '工具执行失败'}
              </p>
            )}
          </div>
        ) : null}
      </CardContent>
    </Card>
  )
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function skeletonFromSchema(schema: Record<string, unknown>): Record<string, unknown> {
  const properties = isRecord(schema.properties) ? schema.properties : {}
  const skeleton: Record<string, unknown> = {}

  for (const [name, value] of Object.entries(properties)) {
    if (!isRecord(value)) {
      skeleton[name] = ''
      continue
    }
    const type = typeof value.type === 'string' ? value.type : 'string'
    if (type === 'boolean') skeleton[name] = false
    else if (type === 'integer' || type === 'number') skeleton[name] = 0
    else if (type === 'array') skeleton[name] = []
    else if (type === 'object') skeleton[name] = {}
    else skeleton[name] = ''
  }

  return skeleton
}
