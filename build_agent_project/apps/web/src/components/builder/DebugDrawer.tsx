import { useEffect, useRef, useState, type FormEvent } from 'react'
import {
  Bug,
  CheckCircle2,
  Circle,
  Loader2,
  MessageSquare,
  Send,
  ShieldCheck,
  Square,
  Wrench,
  X,
  XCircle,
} from 'lucide-react'
import type { AgentVersion, GraphJSON } from '@shared/types'
import type { BuilderSelfTestData } from '@/api/builder'
import { listAgentVersions } from '@/api/agents'
import { getErrorMessage } from '@/api/client'
import { resumeDebug, streamDebug, type DebugRunBody } from '@/api/debug'
import { getDraftGraph } from '@/api/graph'
import type { RunStream } from '@/api/threads'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from '@/components/ui/collapsible'
import { Textarea } from '@/components/ui/textarea'
import { useTheme } from '@/hooks/useTheme'
import { cn } from '@/lib/utils'

interface DebugMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
}

type TimelineKind = 'start' | 'node' | 'message' | 'tool' | 'interrupt' | 'error' | 'done'

interface TimelineEvent {
  id: string
  /** 相对本次运行开始的毫秒数。 */
  at: number
  kind: TimelineKind
  label: string
  detail?: string
  status?: 'active' | 'completed' | 'failed'
}

interface DebugDrawerProps {
  agentId?: string
  open: boolean
  selfTest?: BuilderSelfTestData | null
  onClose: () => void
}

const APPROVAL_NODE = 'approval'

interface InterruptOption {
  label: string
  value: unknown
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null
}

function compactJson(value: unknown): string {
  try {
    const text = JSON.stringify(value)
    return text && text.length > 180 ? `${text.slice(0, 180)}…` : text || String(value)
  } catch {
    return String(value)
  }
}

function approvalLabel(payload: unknown): string {
  const record = asRecord(payload)
  if (record) {
    if (typeof record.question === 'string') return String(record.question)
    if (typeof record.action === 'string' && record.amount !== undefined) {
      return `${record.action} ${record.amount}`
    }
  }
  return '等待人工审批'
}

function interruptQuestion(payload: unknown): string | null {
  const record = asRecord(payload)
  return record && typeof record.question === 'string' ? record.question : null
}

function interruptOptions(payload: unknown): InterruptOption[] {
  const record = asRecord(payload)
  if (!record || !Array.isArray(record.options)) return []
  return record.options.flatMap((option) => {
    const item = asRecord(option)
    if (!item || typeof item.label !== 'string' || !('value' in item)) return []
    return [{ label: item.label, value: item.value }]
  })
}

interface SelfTestView {
  raw: string
  nodes: string[]
  replies: string[]
  interrupt: string | null
  thread: string | null
  build: string | null
}

function parseSelfTest(payload: BuilderSelfTestData | null | undefined): SelfTestView {
  const raw =
    typeof payload?.output === 'string'
      ? payload.output
      : payload?.output
        ? JSON.stringify(payload.output, null, 2)
        : ''
  const nodes: string[] = []
  const replies: string[] = []
  let interrupt: string | null = null
  let thread: string | null = null
  let build: string | null = null

  for (const line of raw.split('\n')) {
    const text = line.trim()
    if (text.startsWith('node: ')) {
      const node = text.slice(6).trim()
      if (node && !nodes.includes(node)) nodes.push(node)
    } else if (text.startsWith('assistant: ')) {
      const reply = text.slice(11).trim()
      if (reply) replies.push(reply)
    } else if (text.startsWith('interrupt: ')) {
      interrupt = text.slice(11).trim()
    } else if (text.startsWith('thread: ')) {
      thread = text.slice(8).trim()
    } else if (text.startsWith('build: ')) {
      build = text.slice(7).trim()
    }
  }
  return { raw, nodes, replies, interrupt, thread, build }
}

function selfTestStatusLabel(status: string | undefined): string {
  if (status === 'running') return '运行中'
  if (status === 'completed') return '完成'
  if (status === 'error') return '失败'
  return status || '等待'
}

export function DebugDrawer({ agentId, open, selfTest, onClose }: DebugDrawerProps) {
  const { theme } = useTheme()
  const [version, setVersion] = useState<AgentVersion | null>(null)
  const [graph, setGraph] = useState<GraphJSON | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [input, setInput] = useState('')
  const [messages, setMessages] = useState<DebugMessage[]>([])
  const [timeline, setTimeline] = useState<TimelineEvent[]>([])
  const [tools, setTools] = useState<string[]>([])
  const [running, setRunning] = useState(false)
  const [deciding, setDeciding] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [threadId, setThreadId] = useState<string | null>(null)
  const [threadVersionId, setThreadVersionId] = useState<string | null>(null)
  const [interrupt, setInterrupt] = useState<unknown>(null)
  const streamRef = useRef<RunStream | null>(null)
  const runStartedAtRef = useRef(Date.now())
  const timelineSeqRef = useRef(0)
  const resumingRef = useRef(false)
  const outputLoggedRef = useRef(false)
  const timelineSourceRef = useRef<'selftest' | 'live'>('selftest')
  const seededOutputRef = useRef<string | null>(null)

  useEffect(() => {
    if (!open || !agentId) return
    setLoadError(null)
    Promise.all([
      listAgentVersions(agentId, { limit: 5 }),
      getDraftGraph(agentId).catch(() => null),
    ])
      .then(([versions, graphResponse]) => {
        const latest =
          versions.items.find((item) => item.image_digest) ?? versions.items[0] ?? null
        setVersion(latest ?? null)
        setGraph(graphResponse?.graph_json ?? null)
        if (latest && latest.id !== threadVersionId) {
          setThreadId(null)
          setThreadVersionId(latest.id)
          setMessages([])
          setTimeline([])
          setTools([])
          setInterrupt(null)
        }
      })
      .catch((err: unknown) => setLoadError(getErrorMessage(err)))
    return () => {
      streamRef.current?.cancel()
      streamRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, agentId])

  useEffect(() => {
    return () => {
      streamRef.current?.cancel()
    }
  }, [])

  // Builder agent 在对话里跑的自测：把脚本输出铺成执行时间线，
  // 这样用户点开「调试」就能看到自测当时的执行顺序，不必再手动运行一遍。
  useEffect(() => {
    if (!open || !selfTest || timelineSourceRef.current === 'live') return
    const view = parseSelfTest(selfTest)
    const signature = `${selfTest.status ?? ''}|${view.raw}`
    if (!view.raw || signature === seededOutputRef.current) return
    seededOutputRef.current = signature

    runStartedAtRef.current = Date.now()
    timelineSeqRef.current = 0
    const events: TimelineEvent[] = []
    const add = (
      kind: TimelineKind,
      label: string,
      opts?: { detail?: string; status?: TimelineEvent['status'] },
    ) => {
      timelineSeqRef.current += 1
      events.push({
        id: `self-${runStartedAtRef.current}-${timelineSeqRef.current}`,
        at: timelineSeqRef.current * 40,
        kind,
        label,
        detail: opts?.detail,
        status: opts?.status,
      })
    }

    add('start', `Builder 自测 · ${selfTestStatusLabel(selfTest.status)}`, {
      detail: selfTest.input ? `输入：${selfTest.input}` : undefined,
    })
    if (view.build) add('node', `构建草稿：${view.build}`, { status: 'completed' })
    for (const node of view.nodes) add('node', `节点完成：${node}`, { status: 'completed' })
    for (const reply of view.replies) add('message', `回复：${reply}`)
    if (view.interrupt) add('interrupt', `中断 · ${view.interrupt}`, { status: 'active' })
    if (view.thread) add('done', `线程：${view.thread}`, { status: 'completed' })
    if (events.length === 1) {
      add('error', '自测未产生节点记录', {
        status: 'failed',
        detail: view.raw.slice(0, 200),
      })
    }
    setTimeline(events)
  }, [open, selfTest])

  function labelFor(nodeId: string): string {
    if (!graph) return nodeId
    const found = graph.nodes.find(
      (node) => node.id === nodeId || node.name === nodeId || node.id.endsWith(`:${nodeId}`),
    )
    return found?.label ?? found?.name ?? nodeId
  }

  function resetTimeline() {
    runStartedAtRef.current = Date.now()
    timelineSeqRef.current = 0
    outputLoggedRef.current = false
    resumingRef.current = false
    timelineSourceRef.current = 'live'
    seededOutputRef.current = null
    setTimeline([])
    setTools([])
  }

  function pushTimeline(
    kind: TimelineKind,
    label: string,
    opts?: { detail?: string; status?: TimelineEvent['status'] },
  ) {
    timelineSeqRef.current += 1
    const event: TimelineEvent = {
      id: `tl-${runStartedAtRef.current}-${timelineSeqRef.current}`,
      at: Date.now() - runStartedAtRef.current,
      kind,
      label,
      detail: opts?.detail,
      status: opts?.status,
    }
    setTimeline((current) => [...current, event])
  }

  function appendAssistant(text: string) {
    if (!text) return
    setMessages((current) => {
      const last = current[current.length - 1]
      if (last && last.role === 'assistant') {
        return [...current.slice(0, -1), { ...last, content: last.content + text }]
      }
      return [...current, { id: `assistant-${Date.now()}`, role: 'assistant', content: text }]
    })
  }

  async function consume(stream: RunStream) {
    streamRef.current = stream
    try {
      for await (const frame of stream.events) {
        const eventName = String(frame.event)
        const data = (frame.data ?? {}) as Record<string, unknown>
        if (eventName === 'metadata') {
          if (typeof data.thread_id === 'string') setThreadId(data.thread_id)
          if (typeof data.version_id === 'string') setThreadVersionId(data.version_id)
          pushTimeline('start', resumingRef.current ? '运行已恢复' : '运行已开始', {
            detail: typeof data.run_id === 'string' ? `run ${data.run_id.slice(0, 8)}` : undefined,
          })
          resumingRef.current = false
          outputLoggedRef.current = false
        } else if (eventName === 'messages') {
          const chunk = (Array.isArray(data) ? data[0] : data) as
            | Record<string, unknown>
            | undefined
          const meta = (Array.isArray(data) ? data[1] : null) as
            | Record<string, unknown>
            | null
          const sourceNode = meta && typeof meta.langgraph_node === 'string' ? meta.langgraph_node : null
          const content = chunk && typeof chunk.content === 'string' ? chunk.content : ''
          if (content.trim()) {
            appendAssistant(content)
            if (!outputLoggedRef.current) {
              outputLoggedRef.current = true
              pushTimeline(
                'message',
                sourceNode ? `模型输出 · ${labelFor(sourceNode)}` : '模型开始输出',
              )
            }
          }
          const calls = [
            ...(Array.isArray(chunk?.tool_calls) ? chunk.tool_calls : []),
            ...(Array.isArray(chunk?.tool_call_chunks) ? chunk.tool_call_chunks : []),
          ]
          if (calls.length > 0) {
            const names = calls
              .map((call) => String((call as Record<string, unknown>).name ?? ''))
              .filter(Boolean)
            if (names.length > 0) {
              setTools((current) => [...current, ...names])
              pushTimeline('tool', `调用工具：${Array.from(new Set(names)).join('、')}`)
              outputLoggedRef.current = false
            }
          }
        } else if (eventName === 'updates') {
          for (const nodeId of Object.keys(data)) {
            if (nodeId.startsWith('__')) continue
            pushTimeline('node', `节点完成：${labelFor(nodeId)}`, { status: 'completed' })
          }
        } else if (eventName === 'tasks') {
          const name = typeof data.name === 'string' ? data.name : null
          if (name && !name.startsWith('__')) {
            // Aegra/LangGraph 的 tasks 有两种帧：
            //   开始：{ id, name, input, triggers, metadata }
            //   结束：{ id, name, error, result, interrupts }
            const isFinish = 'result' in data || 'error' in data || 'interrupts' in data
            if (isFinish) {
              if (data.error) {
                pushTimeline('node', `节点失败：${labelFor(name)}`, {
                  status: 'failed',
                  detail: compactJson(data.error),
                })
              } else if (
                Array.isArray(data.interrupts) &&
                data.interrupts.length > 0
              ) {
                pushTimeline('node', `节点中断：${labelFor(name)}`, { status: 'active' })
              }
              // 成功结束的帧不单独记：紧跟其后的 updates/updates 才是权威完成信号，避免重复。
            } else {
              const trigger =
                Array.isArray(data.triggers) && data.triggers.length > 0
                  ? String(data.triggers[0])
                  : undefined
              pushTimeline('node', `进入节点：${labelFor(name)}`, {
                status: 'active',
                detail: trigger,
              })
            }
          }
        } else if (eventName === 'values') {
          const interrupts = data.__interrupt__
          if (Array.isArray(interrupts) && interrupts.length > 0) {
            const first = interrupts[0] as Record<string, unknown>
            const payload = first.value ?? first
            setInterrupt(payload)
            pushTimeline('interrupt', `中断 · ${approvalLabel(payload)}`, {
              status: 'active',
              detail: compactJson(payload),
            })
          }
        } else if (eventName === 'custom') {
          const source =
            typeof data.source === 'string'
              ? data.source
              : typeof data.name === 'string'
                ? data.name
                : '自定义事件'
          pushTimeline('tool', `自定义事件：${source}`, { detail: compactJson(data.data ?? data) })
        } else if (eventName === 'error') {
          const message = String(data.message ?? '运行失败')
          setError(message)
          pushTimeline('error', `错误：${message}`, { status: 'failed' })
        } else if (eventName === 'done') {
          pushTimeline('done', `运行结束 · ${String(data.status ?? 'success')}`, {
            status: 'completed',
          })
          break
        }
      }
    } catch (err: unknown) {
      const message = getErrorMessage(err)
      setError(
        message.includes('409') ? '还没有可运行的草稿，请先点顶栏「Build 草稿」。' : message,
      )
    } finally {
      setRunning(false)
      setDeciding(false)
      streamRef.current = null
    }
  }

  async function send(event?: FormEvent) {
    event?.preventDefault()
    const content = input.trim()
    if (!content || !agentId || running || deciding || interrupt) return
    setInput('')
    setError(null)
    resetTimeline()
    pushTimeline('start', '发起运行')
    setMessages((current) => [
      ...current,
      { id: `user-${Date.now()}`, role: 'user', content },
    ])
    setRunning(true)

    const body: DebugRunBody = {
      input: { messages: [{ role: 'user', content }] },
    }
    if (threadId) body.thread_id = threadId
    if (threadVersionId) body.version_id = threadVersionId
    await consume(streamDebug(agentId, body))
  }

  async function decide(value: unknown) {
    if (!agentId || !threadId || deciding) return
    setDeciding(true)
    setError(null)
    setInterrupt(null)
    resumingRef.current = true
    pushTimeline('node', `审批已${value ? '批准' : '拒绝'} · ${labelFor(APPROVAL_NODE)}`, {
      status: 'completed',
    })
    await consume(resumeDebug(agentId, threadId, value, threadVersionId ?? undefined))
  }

  function stop() {
    streamRef.current?.cancel()
    streamRef.current = null
    setRunning(false)
  }

  if (!open) return null

  const selfTestView = parseSelfTest(selfTest)

  return (
    <aside className="flex h-[65vh] w-full shrink-0 flex-col border-t border-neutral-800 bg-neutral-950 xl:h-full xl:w-[420px] xl:border-l xl:border-t-0">
        <header className="flex shrink-0 items-center justify-between border-b border-neutral-800 px-4 py-3">
          <div className="flex items-center gap-2">
            <Bug className="size-4 text-emerald-400" />
            <h2 className="text-sm font-medium text-neutral-200">草稿调试</h2>
            {version ? (
              <Badge variant="secondary">
                v{version.number} · {version.status}
              </Badge>
            ) : null}
          </div>
          <Button variant="ghost" size="sm" onClick={onClose}>
            <X className="size-4" />
          </Button>
        </header>

        <p className="border-b border-neutral-800 px-4 py-2 text-[10px] leading-4 text-neutral-500">
          运行最近一次 Build 的草稿，不需要发布；同一会话多轮保留上下文。刚改完代码，请先点顶栏「Build 草稿」。
        </p>

        {timeline.length > 0 ? (
          <div className="shrink-0 border-b border-neutral-800 px-4 py-2">
            <div className="mb-1.5 flex items-center justify-between">
              <span className="text-[10px] font-medium text-neutral-400">执行过程</span>
              <span className="text-[10px] text-neutral-600">{timeline.length} 个事件</span>
            </div>
            <ol className="max-h-40 space-y-1 overflow-y-auto pr-1">
              {timeline.map((item) => (
                <li key={item.id} className="flex items-start gap-2 text-[11px] leading-4">
                  <span className="w-9 shrink-0 pt-px font-mono text-[10px] text-neutral-600">
                    +{(item.at / 1000).toFixed(1)}s
                  </span>
                  <span className="mt-0.5 shrink-0">
                    {item.status === 'failed' || item.kind === 'error' ? (
                      <XCircle className="size-3 text-red-400" />
                    ) : item.status === 'completed' || item.kind === 'done' ? (
                      <CheckCircle2 className="size-3 text-emerald-400" />
                    ) : item.status === 'active' || item.kind === 'interrupt' ? (
                      <Loader2 className="size-3 animate-spin text-amber-400" />
                    ) : item.kind === 'tool' ? (
                      <Wrench className="size-3 text-amber-400/80" />
                    ) : item.kind === 'message' ? (
                      <MessageSquare className="size-3 text-sky-400/80" />
                    ) : (
                      <Circle className="size-3 text-neutral-600" />
                    )}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span
                      className={cn(
                        theme === 'light' ? 'text-neutral-700' : 'text-neutral-300',
                        (item.status === 'failed' || item.kind === 'error') &&
                          (theme === 'light' ? 'text-red-700' : 'text-red-300'),
                      )}
                    >
                      {item.label}
                    </span>
                    {item.detail ? (
                      <span className="ml-1.5 break-all font-mono text-[10px] text-neutral-600">
                        {item.detail}
                      </span>
                    ) : null}
                  </span>
                </li>
              ))}
            </ol>
          </div>
        ) : null}

        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
          {selfTest ? (
            <div className="rounded-lg border border-sky-800/60 bg-sky-950/20 p-3">
              <div className="flex items-center justify-between gap-2">
                <p className="flex items-center gap-1.5 text-[11px] font-medium text-sky-300">
                  <Wrench className="size-3.5" />
                  Builder 自测
                  {selfTest.status === 'running' ? (
                    <Loader2 className="size-3 animate-spin" />
                  ) : null}
                </p>
                <Badge variant="secondary">{selfTestStatusLabel(selfTest.status)}</Badge>
              </div>
              {selfTest.input ? (
                <p className="mt-1.5 text-[11px] leading-5 text-sky-100/90">
                  输入：{selfTest.input}
                </p>
              ) : null}
              {selfTestView.nodes.length > 0 ? (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {selfTestView.nodes.map((node) => (
                    <span
                      key={node}
                      className="inline-flex items-center gap-1 rounded-full border border-emerald-800/60 bg-emerald-950/40 px-2 py-0.5 text-[10px] text-emerald-300"
                    >
                      <CheckCircle2 className="size-2.5" />
                      {node}
                    </span>
                  ))}
                </div>
              ) : null}
              {selfTestView.replies.length > 0 ? (
                <div className="mt-2 space-y-1.5">
                  {selfTestView.replies.map((reply, index) => (
                    <p
                      key={`${index}-${reply.slice(0, 12)}`}
                      className="whitespace-pre-wrap break-words rounded border border-neutral-800 bg-neutral-900/40 px-2 py-1.5 text-[11px] leading-5 text-neutral-200"
                    >
                      {reply}
                    </p>
                  ))}
                </div>
              ) : null}
              {selfTestView.interrupt ? (
                <div className="mt-2 rounded border border-amber-800/60 bg-amber-950/20 px-2 py-1.5">
                  <p className="text-[10px] font-medium text-amber-300">停在人工审批</p>
                  <pre className="mt-1 max-h-28 overflow-auto whitespace-pre-wrap break-words font-mono text-[10px] leading-4 text-amber-100/80">
                    {selfTestView.interrupt}
                  </pre>
                  <p className="mt-1 text-[10px] text-amber-200/70">
                    让 Builder 继续时用：--thread {selfTestView.thread ?? '<thread>'} --resume true
                  </p>
                </div>
              ) : null}
              <Collapsible className="mt-2">
                <CollapsibleTrigger className="cursor-pointer text-[10px] text-neutral-500 transition-colors hover:text-neutral-300">
                  原始输出
                </CollapsibleTrigger>
                <CollapsibleContent>
                  <pre className="mt-1 max-h-52 overflow-auto whitespace-pre-wrap break-words rounded bg-neutral-950/60 p-2 font-mono text-[10px] leading-4 text-neutral-400">
                    {selfTestView.raw || '等待输出…'}
                  </pre>
                </CollapsibleContent>
              </Collapsible>
            </div>
          ) : null}

          {loadError ? <p className="text-xs text-red-300">{loadError}</p> : null}
          {messages.length === 0 ? (
            <p className="text-xs leading-5 text-neutral-500">
              输入一条消息，直接在当前草稿上试跑。上方会按发生顺序记录节点、工具调用与中断。
            </p>
          ) : null}
          {messages.map((message) => (
            <div
              key={message.id}
              className={cn(
                'rounded-lg border px-3 py-2 text-xs leading-5',
                message.role === 'user'
                  ? 'border-neutral-800 bg-neutral-900 text-neutral-300'
                  : 'border-neutral-800 bg-neutral-900/40 text-neutral-200',
              )}
            >
              <p className="mb-0.5 text-[10px] text-neutral-500">
                {message.role === 'user' ? '你' : '草稿 Agent'}
              </p>
              <p className="whitespace-pre-wrap break-words">{message.content}</p>
            </div>
          ))}
          {tools.length > 0 ? (
            <p className="flex items-center gap-1.5 text-[10px] text-neutral-500">
              <Wrench className="size-3 text-amber-400/80" />
              工具调用：{tools.join('、')}
            </p>
          ) : null}

          {interrupt ? (
            <div
              className={cn(
                'rounded-lg border p-3',
                theme === 'light'
                  ? 'border-amber-300 bg-amber-50'
                  : 'border-amber-800/60 bg-amber-950/20',
              )}
            >
              <p
                className={cn(
                  'flex items-center gap-1.5 text-[11px] font-medium',
                  theme === 'light' ? 'text-amber-700' : 'text-amber-300',
                )}
              >
                <ShieldCheck className="size-3.5" />
                等待人工审批
              </p>
              {interruptQuestion(interrupt) ? (
                <p
                  className={cn(
                    'mt-1.5 text-xs leading-5',
                    theme === 'light' ? 'text-amber-900' : 'text-amber-100/90',
                  )}
                >
                  {interruptQuestion(interrupt)}
                </p>
              ) : null}
              {/* JSON 代码块：始终使用深色背景，避免亮色模式下近白底+近白字不可见 */}
              <pre
                className={cn(
                  'mt-2 max-h-40 overflow-auto whitespace-pre-wrap break-words rounded p-2 font-mono text-[10px] leading-4',
                  theme === 'light'
                    ? 'bg-zinc-900 text-amber-200'
                    : 'bg-neutral-950/60 text-amber-100/80',
                )}
              >
                {JSON.stringify(interrupt, null, 2)}
              </pre>
              <div className="mt-2 flex flex-wrap justify-end gap-2">
                {interruptOptions(interrupt).length > 0 ? (
                  interruptOptions(interrupt).map((option, index) => (
                    <Button
                      key={`${option.label}-${index}`}
                      size="sm"
                      variant={index === 0 ? 'default' : 'outline'}
                      disabled={deciding}
                      onClick={() => void decide(option.value)}
                    >
                      {option.label}
                    </Button>
                  ))
                ) : (
                  <>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={deciding}
                      onClick={() => void decide(false)}
                    >
                      拒绝
                    </Button>
                    <Button
                      size="sm"
                      disabled={deciding}
                      onClick={() => void decide(true)}
                    >
                      {deciding ? '恢复中…' : '批准'}
                    </Button>
                  </>
                )}
              </div>
            </div>
          ) : null}

          {error ? <p className="text-[11px] text-red-400">{error}</p> : null}
          {running || deciding ? (
            <p className="flex items-center gap-1.5 text-[11px] text-neutral-500">
              <Loader2 className="size-3 animate-spin" />
              {deciding ? '正在恢复审批…' : '正在运行草稿…'}
            </p>
          ) : null}
        </div>

        <form
          onSubmit={(event) => void send(event)}
          className="shrink-0 border-t border-neutral-800 p-3"
        >
          <Textarea
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey) {
                event.preventDefault()
                void send()
              }
            }}
            rows={2}
            disabled={Boolean(interrupt) || deciding}
            placeholder={
              interrupt ? '请先处理上方审批' : '对草稿说一句话，例如：列出所有待办'
            }
            className="min-h-0 resize-none border-neutral-800 bg-neutral-900 px-3 py-2 text-xs text-neutral-200 focus-visible:border-neutral-600 focus-visible:ring-0 disabled:opacity-60"
          />
          <div className="mt-2 flex items-center justify-between">
            <span className="text-[10px] text-neutral-600">Enter 发送 · Shift+Enter 换行</span>
            {running ? (
              <Button type="button" size="sm" variant="secondary" onClick={stop}>
                <Square className="size-3" />
                停止
              </Button>
            ) : (
              <Button
                type="submit"
                size="sm"
                disabled={!input.trim() || Boolean(interrupt) || deciding}
              >
                <Send className="size-3" />
                运行草稿
              </Button>
            )}
          </div>
        </form>
    </aside>
  )
}
