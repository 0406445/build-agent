import { useEffect, useRef, useState } from 'react'
import {
  CheckCircle2,
  ChevronDown,
  Circle,
  FlaskConical,
  Loader2,
  RefreshCw,
  X,
  XCircle,
} from 'lucide-react'
import { getErrorMessage } from '@/api/client'
import { streamVerify } from '@/api/verify'
import type { RunStream } from '@/api/threads'
import type { UserTestCase } from '@/components/builder/TestCasesDialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

interface CaseState extends UserTestCase {
  index: number
  status: 'pending' | 'running' | 'passed' | 'failed' | 'unknown'
  reply: string
  tools: string[]
  nodes: string[]
  reasons: string[]
}

interface VerifyPanelProps {
  agentId?: string
  open: boolean
  cases: UserTestCase[]
  onClose: () => void
  onFix: (report: string) => void
}

function statusBadge(status: CaseState['status']) {
  switch (status) {
    case 'passed':
      return <Badge variant="success">通过</Badge>
    case 'failed':
      return <Badge variant="destructive">失败</Badge>
    case 'unknown':
      return <Badge variant="warning">待判断</Badge>
    case 'running':
      return <Badge variant="secondary">运行中</Badge>
    default:
      return <Badge variant="outline">等待</Badge>
  }
}

export function VerifyPanel({ agentId, open, cases, onClose, onFix }: VerifyPanelProps) {
  const [items, setItems] = useState<CaseState[]>([])
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [summary, setSummary] = useState<{
    total: number
    passed: number
    failed: number
    unknown: number
    runId?: string
  } | null>(null)
  const [expanded, setExpanded] = useState<number | null>(null)
  const streamRef = useRef<RunStream | null>(null)
  const startedRef = useRef(false)

  useEffect(() => {
    if (!open) {
      startedRef.current = false
      streamRef.current?.cancel()
      streamRef.current = null
      return
    }
    setItems(
      cases.map((item, index) => ({
        ...item,
        index,
        status: 'pending',
        reply: '',
        tools: [],
        nodes: [],
        reasons: [],
      })),
    )
    setSummary(null)
    setError(null)
    if (!startedRef.current) {
      startedRef.current = true
      void start(cases)
    }
    return () => {
      streamRef.current?.cancel()
      streamRef.current = null
    }
  }, [open, cases])

  function patchCase(index: number, patch: Partial<CaseState>) {
    setItems((current) =>
      current.map((item) => (item.index === index ? { ...item, ...patch } : item)),
    )
  }

  async function start(list: UserTestCase[]) {
    if (!agentId || list.length === 0) return
    streamRef.current?.cancel()
    setRunning(true)
    setSummary(null)
    setError(null)
    setItems(
      list.map((item, index) => ({
        ...item,
        index,
        status: 'pending',
        reply: '',
        tools: [],
        nodes: [],
        reasons: [],
      })),
    )

    const stream = streamVerify(agentId, list)
    streamRef.current = stream
    try {
      for await (const frame of stream.events) {
        const eventName = String(frame.event)
        const data = (frame.data ?? {}) as Record<string, unknown>
        if (eventName === 'case_started') {
          const index = Number(data.index ?? 0)
          patchCase(index, { status: 'running' })
        } else if (eventName === 'case_event') {
          const index = Number(data.index ?? 0)
          const event = String(data.event ?? '')
          if (event === 'messages' && typeof data.content === 'string') {
            const content = data.content
            const calls = Array.isArray(data.tool_calls)
              ? (data.tool_calls as unknown[]).map((tool) => String(tool))
              : []
            setItems((current) =>
              current.map((item) =>
                item.index === index
                  ? {
                      ...item,
                      reply: item.reply + content,
                      tools: calls.length ? [...item.tools, ...calls] : item.tools,
                    }
                  : item,
              ),
            )
          } else if (event === 'updates' && Array.isArray(data.nodes)) {
            const nodes = (data.nodes as unknown[]).map((node) => String(node))
            setItems((current) =>
              current.map((item) =>
                item.index === index
                  ? { ...item, nodes: [...item.nodes, ...nodes] }
                  : item,
              ),
            )
          }
        } else if (eventName === 'case_done') {
          const index = Number(data.index ?? 0)
          patchCase(index, {
            status:
              data.passed === true
                ? 'passed'
                : data.passed === false
                  ? 'failed'
                  : 'unknown',
            reply: String(data.reply ?? ''),
            tools: Array.isArray(data.tools)
              ? (data.tools as unknown[]).map((tool) => String(tool))
              : [],
            nodes: Array.isArray(data.nodes)
              ? (data.nodes as unknown[]).map((node) => String(node))
              : [],
            reasons: Array.isArray(data.reasons)
              ? (data.reasons as unknown[]).map((reason) => String(reason))
              : [],
          })
        } else if (eventName === 'verify_done') {
          setSummary({
            total: Number(data.total ?? 0),
            passed: Number(data.passed ?? 0),
            failed: Number(data.failed ?? 0),
            unknown: Number(data.unknown ?? 0),
            runId: typeof data.run_id === 'string' ? data.run_id : undefined,
          })
        } else if (eventName === 'error') {
          setError(String(data.message ?? '验收失败'))
        }
      }
    } catch (err: unknown) {
      setError(getErrorMessage(err))
    } finally {
      setRunning(false)
      streamRef.current = null
    }
  }

  if (!open) return null

  const done = !running && summary !== null

  function buildReport(): string {
    const failed = items.filter((item) => item.status === 'failed')
    const unknown = items.filter((item) => item.status === 'unknown')
    const lines = [
      `验收结果：${summary?.passed ?? 0}/${summary?.total ?? items.length} 通过，${summary?.failed ?? 0} 失败，${summary?.unknown ?? 0} 待判断。`,
    ]
    if (failed.length > 0) {
      lines.push('', '失败用例：')
      for (const item of failed) {
        lines.push(
          `- ${item.scenario}｜输入：${item.input}｜期望：${JSON.stringify(item.expect)}｜实际：${item.reply.slice(0, 300)}｜原因：${item.reasons.join('；') || '未通过'}`,
        )
      }
    }
    if (unknown.length > 0) {
      lines.push('', '待用户判断：')
      for (const item of unknown) lines.push(`- ${item.scenario}｜${item.input}`)
    }
    lines.push('', '请根据验收结果修复失败项；如果认为是测试用例问题，请说明。')
    return lines.join('\n')
  }

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div className="flex-1 bg-black/50" onClick={onClose} />
      <aside className="flex h-full w-full max-w-xl flex-col border-l border-neutral-800 bg-neutral-950 shadow-2xl">
        <header className="flex shrink-0 items-center justify-between border-b border-neutral-800 px-4 py-3">
          <div className="flex items-center gap-2">
            <FlaskConical className="size-4 text-emerald-400" />
            <h2 className="text-sm font-medium text-neutral-200">验收测试</h2>
            {summary ? (
              <Badge variant={summary.failed > 0 ? 'destructive' : 'success'}>
                {summary.passed}/{summary.total} 通过
                {summary.unknown > 0 ? ` · ${summary.unknown} 待判断` : ''}
              </Badge>
            ) : null}
          </div>
          <Button variant="ghost" size="sm" onClick={onClose}>
            <X className="size-4" />
          </Button>
        </header>

        <p className="border-b border-neutral-800 px-4 py-2 text-[10px] leading-4 text-neutral-500">
          只按你确认的用例判定；没有期望的用例只记录过程，不判定通过。
        </p>

        <div className="min-h-0 flex-1 space-y-2 overflow-y-auto p-4">
          {items.map((item) => (
            <div
              key={item.index}
              className={cn(
                'rounded-lg border bg-neutral-900/40',
                item.status === 'failed'
                  ? 'border-red-900/60'
                  : item.status === 'passed'
                    ? 'border-emerald-900/50'
                    : 'border-neutral-800',
              )}
            >
              <button
                type="button"
                className="flex w-full items-center gap-2 px-3 py-2 text-left"
                onClick={() =>
                  setExpanded((current) => (current === item.index ? null : item.index))
                }
              >
                {item.status === 'passed' ? (
                  <CheckCircle2 className="size-4 text-emerald-400" />
                ) : item.status === 'failed' ? (
                  <XCircle className="size-4 text-red-400" />
                ) : item.status === 'running' ? (
                  <Loader2 className="size-4 animate-spin text-amber-400" />
                ) : (
                  <Circle className="size-4 text-neutral-600" />
                )}
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[11px] text-neutral-200">
                    {item.scenario}
                  </span>
                  <span className="block truncate text-[10px] text-neutral-500">
                    {item.input}
                  </span>
                </span>
                {statusBadge(item.status)}
                <ChevronDown
                  className={cn(
                    'size-3.5 text-neutral-500 transition-transform',
                    expanded === item.index && 'rotate-180',
                  )}
                />
              </button>

              {expanded === item.index ? (
                <div className="space-y-2 border-t border-neutral-800 px-3 py-2 text-[10px] leading-5 text-neutral-400">
                  <p>
                    <span className="text-neutral-600">期望：</span>
                    {item.expect.tools.length ? `工具 ${item.expect.tools.join(', ')}；` : ''}
                    {item.expect.contains.length
                      ? `包含 ${item.expect.contains.join(', ')}；`
                      : ''}
                    {item.expect.status ? `状态 ${item.expect.status}` : '未填写'}
                  </p>
                  {item.reasons.length > 0 ? (
                    <p className="text-red-300">{item.reasons.join('；')}</p>
                  ) : null}
                  {item.tools.length > 0 ? (
                    <p>
                      <span className="text-neutral-600">实际工具：</span>
                      {item.tools.join(', ')}
                    </p>
                  ) : null}
                  {item.nodes.length > 0 ? (
                    <p>
                      <span className="text-neutral-600">节点：</span>
                      {item.nodes.join(' → ')}
                    </p>
                  ) : null}
                  {item.reply ? (
                    <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-words rounded bg-neutral-950 p-2 font-mono text-[10px] text-neutral-300">
                      {item.reply}
                    </pre>
                  ) : null}
                </div>
              ) : null}
            </div>
          ))}

          {error ? <p className="text-[11px] text-red-400">{error}</p> : null}
          {running ? (
            <p className="flex items-center gap-1.5 text-[11px] text-neutral-500">
              <Loader2 className="size-3 animate-spin" />
              正在逐条运行…
            </p>
          ) : null}
          {done && summary?.runId ? (
            <p className="text-[10px] text-neutral-600">记录 ID：{summary.runId}</p>
          ) : null}
        </div>

        <footer className="flex items-center justify-between border-t border-neutral-800 px-4 py-3">
          <span className="text-[10px] text-neutral-600">{items.length} 条用例</span>
          <div className="flex gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => void start(items)}
              disabled={running}
            >
              <RefreshCw className="size-3.5" />
              重新运行
            </Button>
            <Button
              size="sm"
              variant={done && (summary?.failed ?? 0) > 0 ? 'default' : 'outline'}
              disabled={!done}
              onClick={() => onFix(buildReport())}
            >
              让 Builder 修
            </Button>
            <Button size="sm" onClick={onClose}>
              关闭
            </Button>
          </div>
        </footer>
      </aside>
    </div>
  )
}
