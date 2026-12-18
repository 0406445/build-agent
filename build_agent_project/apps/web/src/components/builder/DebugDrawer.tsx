import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import {
  Bug,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Circle,
  Clock,
  Loader2,
  MessageSquare,
  Send,
  ShieldCheck,
  Square,
  Wrench,
  XCircle,
} from 'lucide-react'
import type { AgentVersion, GraphJSON } from '@shared/types'
import type { BuilderSelfTestData } from '@/api/builder'
import { listAgentVersions } from '@/api/agents'
import { getErrorMessage } from '@/api/client'
import {
  getLatestSelfTest,
  resumeDebug,
  streamDebug,
  type DebugRunBody,
  type RawDebugFrame,
  type SelfTestRun,
} from '@/api/debug'
import { getDraftGraph } from '@/api/graph'
import type { RunStream } from '@/api/threads'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { GraphCanvas } from '@/components/graph/GraphCanvas'
import { RightPanel } from '@/components/layout/RightPanel'
import { useTheme } from '@/hooks/useTheme'
import { cn } from '@/lib/utils'
import {
  buildDebugTimeline,
  type TimelineEvent,
  type TimelineStatus,
} from './debugTimeline'

interface DebugMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
}

interface InterruptOption {
  label: string
  value: unknown
}

interface DebugDrawerProps {
  agentId?: string
  open: boolean
  selfTest?: BuilderSelfTestData | null
  onClose: () => void
}

interface NodeStatusIds {
  active: string[]
  completed: string[]
  failed: string[]
  interrupted: string[]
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

function selfTestStatusLabel(status: string | undefined): string {
  if (status === 'running') return '运行中'
  if (status === 'completed' || status === 'success') return '完成'
  if (status === 'interrupted') return '等待审批'
  if (status === 'error') return '失败'
  return status || '等待'
}

function formatDuration(ms: number): string {
  if (!Number.isFinite(ms) || ms < 0) return ''
  if (ms < 1000) return `${Math.round(ms)}ms`
  return `${(ms / 1000).toFixed(2)}s`
}

function useStableIds(ids: string[]): string[] {
  const key = ids.join('\u0000')
  const ref = useRef<{ key: string; ids: string[] }>({ key: '', ids: [] })
  if (ref.current.key !== key) {
    ref.current = { key, ids }
  }
  return ref.current.ids
}

function legacySelfTestOutput(payload: BuilderSelfTestData | null | undefined): string {
  if (typeof payload?.output === 'string') return payload.output
  if (payload?.output) return JSON.stringify(payload.output, null, 2)
  return ''
}

function statusIcon(item: TimelineEvent) {
  if (item.status === 'failed' || item.kind === 'error') {
    return <XCircle className="size-3 text-red-400" />
  }
  if (item.status === 'interrupted') {
    return <ShieldCheck className="size-3 text-amber-400" />
  }
  if (item.status === 'completed' || item.kind === 'done') {
    return <CheckCircle2 className="size-3 text-emerald-400" />
  }
  if (item.status === 'active') {
    return <Loader2 className="size-3 animate-spin text-amber-400" />
  }
  if (item.kind === 'tool' || item.kind === 'custom') {
    return <Wrench className="size-3 text-amber-400/80" />
  }
  if (item.kind === 'message') {
    return <MessageSquare className="size-3 text-sky-400/80" />
  }
  return <Circle className="size-3 text-neutral-600" />
}

export function DebugDrawer({ agentId, open, selfTest, onClose }: DebugDrawerProps) {
  const { theme } = useTheme()
  const [version, setVersion] = useState<AgentVersion | null>(null)
  const [graph, setGraph] = useState<GraphJSON | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [input, setInput] = useState('')
  const [messages, setMessages] = useState<DebugMessage[]>([])
  const [liveFrames, setLiveFrames] = useState<RawDebugFrame[]>([])
  const [selftestRun, setSelftestRun] = useState<SelfTestRun | null>(null)
  const [sourceMode, setSourceMode] = useState<'selftest' | 'live'>('live')
  const [running, setRunning] = useState(false)
  const [deciding, setDeciding] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [threadId, setThreadId] = useState<string | null>(null)
  const [threadVersionId, setThreadVersionId] = useState<string | null>(null)
  const [selectedEventId, setSelectedEventId] = useState<string | null>(null)
  const [graphOpen, setGraphOpen] = useState(true)
  const [rawOpen, setRawOpen] = useState(false)

  const streamRef = useRef<RunStream | null>(null)
  const loadedVersionRef = useRef<string | null>(null)
  const liveStartedAtRef = useRef(Date.now())
  const manualActiveRef = useRef(false)
  const seenSelftestIdRef = useRef<string | null>(null)

  useEffect(() => {
    if (!open || !agentId) return
    let cancelled = false
    setLoadError(null)
    Promise.all([
      listAgentVersions(agentId, { limit: 5 }),
      getDraftGraph(agentId).catch(() => null),
    ])
      .then(([versions, graphResponse]) => {
        if (cancelled) return
        const latest =
          versions.items.find((item) => item.image_digest) ?? versions.items[0] ?? null
        setVersion(latest ?? null)
        setGraph(graphResponse?.graph_json ?? null)
        if (latest && loadedVersionRef.current !== latest.id) {
          loadedVersionRef.current = latest.id
          setThreadId(null)
          setThreadVersionId(latest.id)
          setMessages([])
          setLiveFrames([])
          setSelectedEventId(null)
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) setLoadError(getErrorMessage(err))
      })
    return () => {
      cancelled = true
    }
  }, [open, agentId])

  // Builder 自测的结构化事件由平台自测脚本上报到控制面，调试页轮询最新一次运行。
  useEffect(() => {
    if (!open || !agentId) return
    let cancelled = false
    let timer: number | undefined
    const load = async () => {
      try {
        const response = await getLatestSelfTest(agentId)
        if (cancelled) return
        const run = response.run
        setSelftestRun((current) => {
          if (
            current &&
            run &&
            current.id === run.id &&
            current.updated_at === run.updated_at &&
            current.events.length === run.events.length
          ) {
            return current
          }
          return run
        })
        if (run && seenSelftestIdRef.current !== run.id) {
          seenSelftestIdRef.current = run.id
          if (!manualActiveRef.current) {
            setSourceMode('selftest')
            setSelectedEventId(null)
          }
        }
      } catch {
        // 旧版本控制面没有该接口时静默忽略，保留旧版自测卡片
      }
    }
    void load()
    timer = window.setInterval(() => void load(), 900)
    return () => {
      cancelled = true
      if (timer) window.clearInterval(timer)
    }
  }, [open, agentId])

  useEffect(() => {
    return () => {
      streamRef.current?.cancel()
    }
  }, [])

  useEffect(() => {
    if (!open) return
    return () => {
      streamRef.current?.cancel()
      streamRef.current = null
      setRunning(false)
      setDeciding(false)
    }
  }, [open])

  const activeFrames = useMemo(
    () => (sourceMode === 'selftest' && selftestRun ? selftestRun.events : liveFrames),
    [sourceMode, selftestRun, liveFrames],
  )

  const timeline = useMemo(() => {
    const resolveLabel = (nodeId: string): string => {
      if (!graph) return nodeId
      const found = graph.nodes.find(
        (node) =>
          node.id === nodeId ||
          node.name === nodeId ||
          node.id.endsWith(`:${nodeId}`),
      )
      return found?.label ?? found?.name ?? nodeId
    }
    return buildDebugTimeline(activeFrames, resolveLabel)
  }, [activeFrames, graph])

  const nodeStatusIds = useMemo<NodeStatusIds>(() => {
    const active = new Set<string>()
    const completed = new Set<string>()
    const failed = new Set<string>()
    const interrupted = new Set<string>()
    for (const item of timeline.items) {
      if (item.kind !== 'node' || !item.nodeId) continue
      const nodeId = item.nodeId
      active.delete(nodeId)
      completed.delete(nodeId)
      failed.delete(nodeId)
      interrupted.delete(nodeId)
      if (item.status === 'active') active.add(nodeId)
      else if (item.status === 'completed') completed.add(nodeId)
      else if (item.status === 'failed') failed.add(nodeId)
      else if (item.status === 'interrupted') interrupted.add(nodeId)
    }
    return {
      active: [...active],
      completed: [...completed],
      failed: [...failed],
      interrupted: [...interrupted],
    }
  }, [timeline.items])

  const activeNodeIds = useStableIds(nodeStatusIds.active)
  const completedNodeIds = useStableIds(nodeStatusIds.completed)
  const failedNodeIds = useStableIds(nodeStatusIds.failed)
  const interruptedNodeIds = useStableIds(nodeStatusIds.interrupted)

  const selectedEvent = selectedEventId
    ? timeline.items.find((item) => item.id === selectedEventId) ?? null
    : null

  function resetLiveRun() {
    manualActiveRef.current = true
    liveStartedAtRef.current = Date.now()
    setSourceMode('live')
    setLiveFrames([])
    setMessages([])
    setSelectedEventId(null)
    setError(null)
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
        const data = frame.data
        const record = asRecord(data)
        if (eventName === 'metadata') {
          if (record && typeof record.thread_id === 'string') setThreadId(record.thread_id)
          if (record && typeof record.version_id === 'string') {
            setThreadVersionId(record.version_id)
          }
        }
        const at = Date.now() - liveStartedAtRef.current
        setLiveFrames((current) => [
          ...current,
          { at, event: eventName, data },
        ])
        if (eventName === 'messages') {
          const arrayData = Array.isArray(data) ? data : null
          const chunk = asRecord(arrayData ? arrayData[0] : data)
          const role = chunk && typeof chunk.role === 'string' ? chunk.role : ''
          if (chunk && role !== 'tool' && chunk.type !== 'tool') {
            const content =
              typeof chunk.content === 'string'
                ? chunk.content
                : Array.isArray(chunk.content)
                  ? chunk.content
                      .map((part) => {
                        const item = asRecord(part)
                        return item && typeof item.text === 'string' ? item.text : ''
                      })
                      .join('')
                  : ''
            if (content) appendAssistant(content)
          }
        } else if (eventName === 'error') {
          const message =
            record && typeof record.message === 'string'
              ? record.message
              : '运行失败'
          setError(message)
        } else if (eventName === 'done') {
          break
        }
      }
    } catch (err: unknown) {
      const message = getErrorMessage(err)
      setError(
        message.includes('409')
          ? '还没有可运行的草稿，请先点顶栏「Build 草稿」。'
          : message,
      )
    } finally {
      setRunning(false)
      setDeciding(false)
      streamRef.current = null
      if (!deciding) manualActiveRef.current = false
    }
  }

  async function send(event?: FormEvent) {
    event?.preventDefault()
    const content = input.trim()
    if (
      !content ||
      !agentId ||
      running ||
      deciding ||
      (sourceMode === 'live' && timeline.interrupt)
    ) {
      return
    }
    setInput('')
    resetLiveRun()
    setMessages([{ id: `user-${Date.now()}`, role: 'user', content }])
    setRunning(true)

    const body: DebugRunBody = {
      input: { messages: [{ role: 'user', content }] },
    }
    if (threadId) body.thread_id = threadId
    if (threadVersionId) body.version_id = threadVersionId
    else if (version) body.version_id = version.id
    await consume(streamDebug(agentId, body))
  }

  async function decide(value: unknown) {
    if (!agentId || deciding) return
    const activeThreadId =
      sourceMode === 'selftest' ? selftestRun?.thread_id ?? null : threadId
    if (!activeThreadId) return
    const versionId =
      sourceMode === 'selftest'
        ? selftestRun?.version_id ?? version?.id
        : threadVersionId ?? version?.id

    setDeciding(true)
    setError(null)
    if (sourceMode === 'selftest' && selftestRun) {
      manualActiveRef.current = true
      const lastAt =
        selftestRun.events.length > 0
          ? selftestRun.events[selftestRun.events.length - 1].at ?? 0
          : 0
      liveStartedAtRef.current = Date.now() - lastAt
      setLiveFrames(selftestRun.events)
      setSourceMode('live')
      setThreadId(selftestRun.thread_id)
      setSelectedEventId(null)
    }
    const at = Date.now() - liveStartedAtRef.current
    setLiveFrames((current) => [
      ...current,
      { at, event: 'resume', data: { approved: Boolean(value), value } },
    ])
    await consume(resumeDebug(agentId, activeThreadId, value, versionId))
  }

  function stop() {
    streamRef.current?.cancel()
    streamRef.current = null
    setRunning(false)
    manualActiveRef.current = false
  }

  if (!open) return null

  const interrupt = timeline.interrupt
  const blockingInterrupt = sourceMode === 'live' ? interrupt : null
  const hasSelftest = Boolean(selftestRun)
  const legacyRaw = legacySelfTestOutput(selfTest)
  const activeSelftestStatus = selftestRun?.status
  const canResumeInterrupt =
    Boolean(agentId) &&
    !deciding &&
    (sourceMode === 'live' ? Boolean(threadId) : Boolean(selftestRun?.thread_id))
  const assistantReplies =
    sourceMode === 'selftest'
      ? timeline.items
          .filter((item) => item.kind === 'message' && item.content)
          .map((item) => item.content as string)
      : []

  return (
    <RightPanel
      open={open}
      title="草稿调试"
      icon={<Bug className="size-4 text-emerald-400" />}
      meta={
        <>
          {version ? (
            <Badge variant="secondary">
              v{version.number} · {version.status}
            </Badge>
          ) : null}
          {sourceMode === 'selftest' && selftestRun ? (
            <Badge variant="secondary">
              Builder 自测 · {selfTestStatusLabel(activeSelftestStatus)}
            </Badge>
          ) : null}
        </>
      }
      widthKey="debug"
      defaultWidth={620}
      minWidth={420}
      onClose={onClose}
    >
      <p className="shrink-0 border-b border-neutral-800 px-4 py-2 text-[10px] leading-4 text-neutral-500">
        运行最近一次 Build 的草稿，不需要发布；图、时间线和节点详情都来自 LangGraph/Aegra 的同一套 SSE 事件。
      </p>

      {hasSelftest ? (
        <div className="flex shrink-0 items-center gap-1 border-b border-neutral-800 px-3 py-2">
          <Button
            variant={sourceMode === 'selftest' ? 'secondary' : 'ghost'}
            size="sm"
            className="h-7 px-2 text-[11px]"
            onClick={() => {
              setSourceMode('selftest')
              setSelectedEventId(null)
            }}
          >
            Builder 自测
          </Button>
          <Button
            variant={sourceMode === 'live' ? 'secondary' : 'ghost'}
            size="sm"
            className="h-7 px-2 text-[11px]"
            onClick={() => {
              setSourceMode('live')
              setSelectedEventId(null)
            }}
          >
            手动调试
          </Button>
        </div>
      ) : null}

      {graph && timeline.items.length > 0 ? (
        <div className="shrink-0 border-b border-neutral-800">
          <button
            type="button"
            onClick={() => setGraphOpen((value) => !value)}
            className="flex w-full items-center justify-between px-4 py-1.5 text-[10px] font-medium text-neutral-400 transition-colors hover:text-neutral-200"
          >
            <span className="flex items-center gap-1.5">
              {graphOpen ? (
                <ChevronDown className="size-3" />
              ) : (
                <ChevronRight className="size-3" />
              )}
              执行图
              <span className="font-normal text-neutral-600">
                已完成 {completedNodeIds.length} · 运行中 {activeNodeIds.length}
                {failedNodeIds.length ? ` · 失败 ${failedNodeIds.length}` : ''}
                {interruptedNodeIds.length ? ` · 中断 ${interruptedNodeIds.length}` : ''}
              </span>
            </span>
            <span className="font-normal text-neutral-600">只读 · 可拖动节点</span>
          </button>
          {graphOpen ? (
            <div className="h-48 border-t border-neutral-800">
              <GraphCanvas
                graph={graph}
                activeNodeIds={activeNodeIds}
                completedNodeIds={completedNodeIds}
                failedNodeIds={failedNodeIds}
                interruptedNodeIds={interruptedNodeIds}
              />
            </div>
          ) : null}
        </div>
      ) : null}

      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
        {selftestRun && sourceMode === 'selftest' ? (
          <div className="rounded-lg border border-sky-800/60 bg-sky-950/20 p-3">
            <div className="flex items-center justify-between gap-2">
              <p className="flex items-center gap-1.5 text-[11px] font-medium text-sky-300">
                <Wrench className="size-3.5" />
                Builder 自测
                {activeSelftestStatus === 'running' ? (
                  <Loader2 className="size-3 animate-spin" />
                ) : null}
              </p>
              <Badge variant="secondary">
                {selfTestStatusLabel(activeSelftestStatus)}
              </Badge>
            </div>
            {selftestRun.input ? (
              <p className="mt-1.5 break-words text-[11px] leading-5 text-sky-100/90">
                输入：{selftestRun.input}
              </p>
            ) : null}
            {selftestRun.error ? (
              <p className="mt-1.5 break-words text-[11px] leading-5 text-red-300">
                错误：{selftestRun.error}
              </p>
            ) : null}
            {selftestRun.thread_id ? (
              <p className="mt-1 font-mono text-[10px] text-neutral-500">
                thread {selftestRun.thread_id}
              </p>
            ) : null}
          </div>
        ) : null}

        {!selftestRun && selfTest ? (
          <div className="rounded-lg border border-sky-800/60 bg-sky-950/20 p-3">
            <div className="flex items-center justify-between gap-2">
              <p className="flex items-center gap-1.5 text-[11px] font-medium text-sky-300">
                <Wrench className="size-3.5" />
                Builder 自测
              </p>
              <Badge variant="secondary">
                {selfTestStatusLabel(selfTest.status)}
              </Badge>
            </div>
            {selfTest.input ? (
              <p className="mt-1.5 break-words text-[11px] leading-5 text-sky-100/90">
                输入：{selfTest.input}
              </p>
            ) : null}
            <p className="mt-2 text-[10px] leading-4 text-neutral-400">
              这次自测来自旧版脚本，没有上报结构化 SSE 事件。重新自测或点击下方手动运行即可看到完整执行时间线。
            </p>
            {legacyRaw ? (
              <details className="mt-2">
                <summary className="cursor-pointer text-[10px] text-neutral-500 hover:text-neutral-300">
                  原始输出
                </summary>
                <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap break-words rounded bg-neutral-950/60 p-2 font-mono text-[10px] leading-4 text-neutral-400">
                  {legacyRaw}
                </pre>
              </details>
            ) : null}
          </div>
        ) : null}

        <div>
          <div className="mb-1.5 flex items-center justify-between">
            <span className="text-[10px] font-medium text-neutral-400">
              执行过程
            </span>
            <div className="flex items-center gap-2 text-[10px] text-neutral-600">
              <span>{timeline.items.length} 个事件</span>
              <button
                type="button"
                onClick={() => setRawOpen((value) => !value)}
                className="transition-colors hover:text-neutral-300"
              >
                原始事件 {activeFrames.length}
              </button>
            </div>
          </div>

          {timeline.items.length === 0 ? (
            <p className="rounded-md border border-dashed border-neutral-800 px-3 py-3 text-[11px] leading-5 text-neutral-500">
              {sourceMode === 'selftest'
                ? '暂无自测执行事件。等 Builder 跑完自测，或点击下方手动运行一条消息。'
                : '输入一条消息，直接在当前草稿上试跑。时间线会按 LangGraph SSE 事件顺序展开节点、模型输出、工具调用和中断。'}
            </p>
          ) : (
            <ol className="space-y-0.5">
              {timeline.items.map((item) => {
                const selected = selectedEventId === item.id
                const indent =
                  item.kind === 'tool' || item.kind === 'custom' ? 'pl-4' : ''
                return (
                  <li key={item.id} className={indent}>
                    <button
                      type="button"
                      onClick={() =>
                        setSelectedEventId((current) =>
                          current === item.id ? null : item.id,
                        )
                      }
                      className={cn(
                        'flex w-full items-start gap-2 rounded-md px-1.5 py-1 text-left text-[11px] leading-4 transition-colors hover:bg-neutral-900/70',
                        selected && 'bg-neutral-900',
                      )}
                    >
                      <span className="w-10 shrink-0 pt-px font-mono text-[10px] text-neutral-600">
                        +{(item.at / 1000).toFixed(2)}s
                      </span>
                      <span className="mt-0.5 shrink-0">{statusIcon(item)}</span>
                      <span className="min-w-0 flex-1">
                        <span
                          className={cn(
                            theme === 'light' ? 'text-neutral-700' : 'text-neutral-300',
                            (item.status === 'failed' || item.kind === 'error') &&
                              (theme === 'light' ? 'text-red-700' : 'text-red-300'),
                            item.status === 'interrupted' &&
                              (theme === 'light' ? 'text-amber-700' : 'text-amber-300'),
                          )}
                        >
                          {item.label}
                        </span>
                        {item.nodeId && item.label !== item.nodeId ? (
                          <span className="ml-1.5 font-mono text-[10px] text-neutral-600">
                            {item.nodeId}
                          </span>
                        ) : null}
                        {item.durationMs !== undefined ? (
                          <span className="ml-1.5 inline-flex items-center gap-0.5 font-mono text-[10px] text-neutral-600">
                            <Clock className="size-2.5" />
                            {formatDuration(item.durationMs)}
                          </span>
                        ) : null}
                      </span>
                    </button>
                    {selected ? (
                      <TimelineDetail item={item} resolveLabel={(nodeId) => {
                        if (!graph) return nodeId
                        const found = graph.nodes.find(
                          (node) =>
                            node.id === nodeId ||
                            node.name === nodeId ||
                            node.id.endsWith(`:${nodeId}`),
                        )
                        return found?.label ?? found?.name ?? nodeId
                      }} />
                    ) : null}
                  </li>
                )
              })}
            </ol>
          )}

          {rawOpen ? (
            <div className="mt-2 rounded-md border border-neutral-800 bg-neutral-950/70 p-2">
              <div className="mb-1 flex items-center justify-between text-[10px] text-neutral-500">
                <span>原始 SSE 帧</span>
                <button
                  type="button"
                  className="hover:text-neutral-300"
                  onClick={() => setRawOpen(false)}
                >
                  收起
                </button>
              </div>
              <pre className="max-h-56 overflow-auto whitespace-pre-wrap break-words font-mono text-[10px] leading-4 text-neutral-400">
                {activeFrames.length > 0
                  ? JSON.stringify(activeFrames, null, 2)
                  : '暂无事件'}
              </pre>
            </div>
          ) : null}
        </div>

        {assistantReplies.length > 0 ? (
          <div className="space-y-1.5">
            <p className="text-[10px] font-medium text-neutral-400">回复</p>
            {assistantReplies.map((reply, index) => (
              <p
                key={`${index}-${reply.slice(0, 12)}`}
                className="whitespace-pre-wrap break-words rounded-lg border border-neutral-800 bg-neutral-900/40 px-3 py-2 text-xs leading-5 text-neutral-200"
              >
                {reply}
              </p>
            ))}
          </div>
        ) : null}

        {sourceMode === 'live' && messages.length > 0 ? (
          <div className="space-y-2">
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
          </div>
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
            {canResumeInterrupt ? (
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
            ) : (
              <p className="mt-2 text-[10px] text-amber-200/70">
                自测中断没有可恢复的 thread；请在手动调试中继续，或让 Builder 使用 --thread 恢复。
              </p>
            )}
          </div>
        ) : null}

        {loadError ? <p className="text-xs text-red-300">{loadError}</p> : null}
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
          disabled={Boolean(blockingInterrupt) || deciding}
          placeholder={
            blockingInterrupt
              ? '请先处理上方审批'
              : '对草稿说一句话，例如：列出所有待办'
          }
          className="min-h-0 resize-none border-neutral-800 bg-neutral-900 px-3 py-2 text-xs text-neutral-200 focus-visible:border-neutral-600 focus-visible:ring-0 disabled:opacity-60"
        />
        <div className="mt-2 flex items-center justify-between">
          <span className="text-[10px] text-neutral-600">
            Enter 发送 · Shift+Enter 换行
          </span>
          {running ? (
            <Button type="button" size="sm" variant="secondary" onClick={stop}>
              <Square className="size-3" />
              停止
            </Button>
          ) : (
            <Button
              type="submit"
              size="sm"
              disabled={!input.trim() || Boolean(blockingInterrupt) || deciding}
            >
              <Send className="size-3" />
              运行草稿
            </Button>
          )}
        </div>
      </form>
    </RightPanel>
  )
}

function DetailBlock({ label, value }: { label: string; value: unknown }) {
  const text =
    typeof value === 'string'
      ? value
      : (() => {
          try {
            return JSON.stringify(value, null, 2)
          } catch {
            return String(value)
          }
        })()
  return (
    <div>
      <p className="text-[10px] font-medium text-neutral-500">{label}</p>
      <pre className="mt-1 max-h-52 overflow-auto whitespace-pre-wrap break-words rounded bg-neutral-950/70 p-2 font-mono text-[10px] leading-4 text-neutral-300">
        {text}
      </pre>
    </div>
  )
}

function TimelineDetail({
  item,
  resolveLabel,
}: {
  item: TimelineEvent
  resolveLabel: (nodeId: string) => string
}) {
  const status: TimelineStatus | undefined = item.status
  const showPayload =
    item.payload !== undefined &&
    item.kind !== 'message' &&
    item.kind !== 'run' &&
    item.kind !== 'done'
  return (
    <div className="mb-1.5 ml-12 space-y-2 rounded-md border border-neutral-800 bg-neutral-900/50 p-2.5 text-[10px]">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-neutral-500">
        <span>
          类型：
          <span className="text-neutral-300">{item.kind}</span>
        </span>
        {item.nodeId ? (
          <span>
            节点：
            <span className="text-neutral-300">{resolveLabel(item.nodeId)}</span>
            <span className="ml-1 font-mono text-neutral-600">{item.nodeId}</span>
          </span>
        ) : null}
        {status ? (
          <span>
            状态：
            <span
              className={cn(
                status === 'failed'
                  ? 'text-red-300'
                  : status === 'interrupted'
                    ? 'text-amber-300'
                    : status === 'completed'
                      ? 'text-emerald-300'
                      : 'text-amber-300',
              )}
            >
              {status}
            </span>
          </span>
        ) : null}
        {item.durationMs !== undefined ? (
          <span>
            耗时：
            <span className="font-mono text-neutral-300">
              {formatDuration(item.durationMs)}
            </span>
          </span>
        ) : null}
        <span>
          时间：
          <span className="font-mono text-neutral-400">
            +{(item.at / 1000).toFixed(2)}s
          </span>
        </span>
      </div>
      {item.detail ? (
        <p className="break-all text-neutral-400">{item.detail}</p>
      ) : null}
      {item.content ? <DetailBlock label="内容" value={item.content} /> : null}
      {item.input !== undefined ? <DetailBlock label="输入" value={item.input} /> : null}
      {item.output !== undefined ? (
        <DetailBlock label="输出 / 状态变更" value={item.output} />
      ) : null}
      {item.error ? <DetailBlock label="错误" value={item.error} /> : null}
      {showPayload ? <DetailBlock label="事件数据" value={item.payload} /> : null}
      {item.rawEvents && item.rawEvents.length > 0 ? (
        <details>
          <summary className="cursor-pointer text-neutral-500 hover:text-neutral-300">
            原始事件（{item.rawEvents.length}）
          </summary>
          <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded bg-neutral-950/70 p-2 font-mono text-[10px] leading-4 text-neutral-400">
            {JSON.stringify(item.rawEvents, null, 2)}
          </pre>
        </details>
      ) : null}
    </div>
  )
}

// 兼容旧构建产物：仅用于旧版自测卡片展示
export function legacySelfTestSummary(payload: BuilderSelfTestData | null | undefined): string {
  return compactJson(payload?.output ?? '')
}
