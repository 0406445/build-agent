import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
} from 'react'
import {
  AlertTriangle,
  ArrowLeft,
  Bot,
  CheckCircle2,
  Circle,
  ExternalLink,
  KeyRound,
  Loader2,
  Play,
  RefreshCw,
  Send,
  SkipForward,
  Sparkles,
  UploadCloud,
  X,
} from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import {
  ensureBuildSession,
  getBuildStatus,
  listBuildMessages,
  resetBuildStep,
  runBuildStep,
  skipBuildStep,
  streamBuildChat,
  type BuildMessage,
  type BuildStatus,
  type BuildStep,
  type BuildStepStatus,
} from '@/api/build'
import { getErrorMessage } from '@/api/client'
import { uploadDocumentsBatch } from '@/api/documents'
import { BuildMarkdown } from '@/components/build/BuildMarkdown'
import { BuildToolCard, type BuildToolEvent } from '@/components/build/BuildToolCard'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { ErrorState, InlineError, LoadingState, Notice, Spinner } from '@/components/feedback/AsyncState'
import { cn } from '@/lib/utils'

const STEP_ICON: Record<BuildStepStatus, typeof Circle> = {
  done: CheckCircle2,
  skipped: SkipForward,
  running: Loader2,
  pending: Circle,
  blocked: Circle,
  failed: AlertTriangle,
}

const STEP_BADGE: Record<BuildStepStatus, string> = {
  done: '已完成',
  skipped: '已跳过',
  running: '进行中',
  pending: '待办',
  blocked: '被阻塞',
  failed: '失败',
}

const STATUS_VARIANT: Record<BuildStepStatus, 'success' | 'secondary' | 'warning' | 'destructive' | 'info'> = {
  done: 'success',
  skipped: 'secondary',
  running: 'info',
  pending: 'warning',
  blocked: 'secondary',
  failed: 'destructive',
}

interface ChatEntry {
  key: string
  role: 'user' | 'assistant'
  content: string
  tools: BuildToolEvent[]
  error?: string
  pending?: boolean
}

function detailsEntries(step: BuildStep): Array<[string, string]> {
  const skip = new Set([
    'override',
    'ready_ids',
    'failed_ids',
    'pending_ids',
    'labeled_document_ids',
    'last_conversation_id',
    'last_run_id',
    'last_set_id',
    'last_query',
    'last_latency_ms',
    'last_at',
    'last_metrics',
    'last_status',
    'health',
  ])
  const entries: Array<[string, string]> = []
  for (const [key, value] of Object.entries(step.details || {})) {
    if (skip.has(key) || value === null || value === undefined) continue
    if (Array.isArray(value) && value.length === 0) continue
    if (typeof value === 'object') {
      if (key === 'by_status' || key === 'by_document') {
        const text = Object.entries(value as Record<string, unknown>)
          .map(([name, count]) => `${name}:${String(count)}`)
          .join(' ')
        if (text) entries.push([key, text])
      } else {
        const text = JSON.stringify(value)
        if (text && text !== '{}') entries.push([key, text.slice(0, 240)])
      }
    } else {
      entries.push([key, String(value)])
    }
  }
  return entries
}

function defaultParams(step: BuildStep, query: string): Record<string, unknown> {
  switch (step.key) {
    case 'labels':
      return { max_docs: 3 }
    case 'eval':
      return { max_cases: 5 }
    case 'retrieval':
      return { query: query.trim(), top_k: 8 }
    default:
      return {}
  }
}

function isDestructive(step: BuildStep): boolean {
  return Boolean(step.next_action?.destructive)
}

function stepButtonLabel(step: BuildStep): string {
  const action = step.next_action
  if (action) return action.label
  return step.action_label
}

export function BuildPage() {
  const { kbId = '' } = useParams()
  const [sessionId, setSessionId] = useState('')
  const [status, setStatus] = useState<BuildStatus | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busyKey, setBusyKey] = useState<string | null>(null)
  const [selectedKey, setSelectedKey] = useState('')
  const [query, setQuery] = useState('退款多久到账')
  const [uploading, setUploading] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)
  const folderRef = useRef<HTMLInputElement>(null)

  const [messages, setMessages] = useState<ChatEntry[]>([])
  const [chatInput, setChatInput] = useState('')
  const [chatting, setChatting] = useState(false)
  const chatAbortRef = useRef<AbortController | null>(null)
  const chatEndRef = useRef<HTMLDivElement | null>(null)
  const pollRef = useRef<number | null>(null)

  useEffect(() => {
    folderRef.current?.setAttribute('webkitdirectory', '')
    folderRef.current?.setAttribute('directory', '')
  }, [])

  const steps = status?.steps ?? []
  const selectedStep = useMemo(
    () => steps.find((step) => step.key === selectedKey) ?? status?.next ?? steps[0] ?? null,
    [steps, selectedKey, status],
  )

  const refresh = useCallback(async (target?: string) => {
    const id = target ?? sessionId
    if (!id) return
    try {
      const next = await getBuildStatus(id)
      setStatus(next)
      setLoadError(null)
      setSelectedKey((current) => {
        if (current && next.steps.some((step) => step.key === current)) return current
        return next.current_step
      })
    } catch (err: unknown) {
      setLoadError(getErrorMessage(err))
    }
  }, [sessionId])

  useEffect(() => {
    if (!kbId) return
    let cancelled = false
    setLoading(true)
    ensureBuildSession(kbId)
      .then((session) => {
        if (cancelled) return
        setSessionId(session.id)
        return getBuildStatus(session.id)
      })
      .then((next) => {
        if (cancelled || !next) return
        setStatus(next)
        setSelectedKey(next.current_step)
        setLoading(false)
      })
      .catch((err: unknown) => {
        if (cancelled) return
        setLoadError(getErrorMessage(err))
        setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [kbId])

  useEffect(() => {
    if (!sessionId) return
    void refresh()
    if (pollRef.current) window.clearInterval(pollRef.current)
    pollRef.current = window.setInterval(() => {
      if (!chatting) void refresh()
    }, 5000)
    return () => {
      if (pollRef.current) window.clearInterval(pollRef.current)
      pollRef.current = null
    }
  }, [sessionId, refresh, chatting])

  useEffect(() => {
    if (!sessionId) return
    let cancelled = false
    listBuildMessages(sessionId)
      .then((rows) => {
        if (cancelled) return
        setMessages(
          rows.map((row: BuildMessage) => {
            const calls = row.tool_calls as
              | { tools?: BuildToolEvent[]; error?: string | null }
              | null
              | undefined
            return {
              key: row.id,
              role: row.role,
              content: row.content,
              tools: Array.isArray(calls?.tools) ? calls.tools : [],
              ...(typeof calls?.error === 'string' && calls.error ? { error: calls.error } : {}),
            }
          }),
        )
      })
      .catch(() => undefined)
    return () => {
      cancelled = true
    }
  }, [sessionId])

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  async function handleUpload(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? [])
    if (!files.length) return
    setUploading(true)
    setActionError(null)
    try {
      const result = await uploadDocumentsBatch(kbId, files)
      const parts = [`新建 ${result.created} 个文档`]
      if (result.duplicates) parts.push(`重复 ${result.duplicates}`)
      if (result.failed) parts.push(`失败 ${result.failed}`)
      setNotice(`上传完成：${parts.join('，')}。`)
      if (result.failed) {
        const detail = result.results
          .filter((item) => item.status === 'failed')
          .slice(0, 5)
          .map((item) => `${item.filename}：${item.error ?? '未知错误'}`)
          .join('；')
        setActionError(detail)
      }
      await refresh()
    } catch (err: unknown) {
      setActionError(getErrorMessage(err))
    } finally {
      setUploading(false)
      if (fileRef.current) fileRef.current.value = ''
      if (folderRef.current) folderRef.current.value = ''
    }
  }

  async function handleRun(step: BuildStep) {
    if (!sessionId) return
    if (isDestructive(step)) {
      const ok = window.confirm(
        `「${step.title}」会生成对外 API Key（明文只显示一次）。确认继续？`,
      )
      if (!ok) return
    }
    setBusyKey(step.key)
    setActionError(null)
    setNotice(null)
    try {
      const result = await runBuildStep(sessionId, step.key, {
        confirm: isDestructive(step),
        params: defaultParams(step, query),
      })
      const apiKey = result.result?.api_key
      if (typeof apiKey === 'string' && apiKey) {
        setNotice(`发布成功。API Key（只显示一次）：${apiKey}`)
      } else {
        setNotice(result.message || '完成')
      }
      if (result.status_snapshot) {
        setStatus(result.status_snapshot)
      } else {
        await refresh()
      }
    } catch (err: unknown) {
      setActionError(getErrorMessage(err))
    } finally {
      setBusyKey(null)
    }
  }

  async function handleSkip(step: BuildStep) {
    if (!sessionId) return
    setBusyKey(step.key)
    setActionError(null)
    try {
      const next = await skipBuildStep(sessionId, step.key)
      setStatus(next)
      setNotice(`已跳过「${step.title}」。`)
    } catch (err: unknown) {
      setActionError(getErrorMessage(err))
    } finally {
      setBusyKey(null)
    }
  }

  async function handleReset(step: BuildStep) {
    if (!sessionId) return
    setBusyKey(step.key)
    setActionError(null)
    try {
      const next = await resetBuildStep(sessionId, step.key)
      setStatus(next)
      setNotice(`已重置「${step.title}」。`)
    } catch (err: unknown) {
      setActionError(getErrorMessage(err))
    } finally {
      setBusyKey(null)
    }
  }

  async function sendChat(message: string) {
    const text = message.trim()
    if (!text || !sessionId || chatting) return
    const controller = new AbortController()
    chatAbortRef.current = controller
    setChatting(true)
    setChatInput('')
    const assistantKey = `local-${Date.now()}`
    setMessages((current) => [
      ...current,
      { key: `user-${Date.now()}`, role: 'user', content: text, tools: [] },
      { key: assistantKey, role: 'assistant', content: '', tools: [], pending: true },
    ])
    try {
      for await (const frame of streamBuildChat(sessionId, text, controller.signal)) {
        const data = frame.data as Record<string, unknown>
        if (frame.event === 'text') {
          const delta = typeof data?.delta === 'string' ? data.delta : ''
          setMessages((current) =>
            current.map((item) =>
              item.key === assistantKey ? { ...item, content: item.content + delta } : item,
            ),
          )
        } else if (frame.event === 'tool') {
          setMessages((current) =>
            current.map((item) =>
              item.key === assistantKey ? { ...item, tools: [...item.tools, data as BuildToolEvent] } : item,
            ),
          )
        } else if (frame.event === 'error') {
          const message = typeof data?.message === 'string' ? data.message : 'Build Agent 出错'
          setMessages((current) =>
            current.map((item) =>
              item.key === assistantKey ? { ...item, error: message, pending: false } : item,
            ),
          )
        } else if (frame.event === 'done') {
          setMessages((current) =>
            current.map((item) =>
              item.key === assistantKey ? { ...item, pending: false } : item,
            ),
          )
        }
      }
    } catch (err: unknown) {
      if (!controller.signal.aborted) {
        setMessages((current) =>
          current.map((item) =>
            item.key === assistantKey
              ? { ...item, error: getErrorMessage(err), pending: false }
              : item,
          ),
        )
      }
    } finally {
      setMessages((current) =>
        current.map((item) =>
          item.key === assistantKey ? { ...item, pending: false } : item,
        ),
      )
      setChatting(false)
      chatAbortRef.current = null
      void refresh()
    }
  }

  function onSubmitChat(event: FormEvent) {
    event.preventDefault()
    void sendChat(chatInput)
  }

  function stopChat() {
    chatAbortRef.current?.abort()
    setChatting(false)
  }

  if (!kbId) {
    return (
      <div className="p-6">
        <ErrorState message="缺少知识库 ID" />
      </div>
    )
  }

  if (loading && !status) {
    return (
      <div className="mx-auto max-w-7xl p-6">
        <LoadingState label="正在打开 Build 向导…" />
      </div>
    )
  }

  if (loadError && !status) {
    return (
      <div className="mx-auto max-w-7xl p-6">
        <ErrorState message={loadError} onRetry={() => void refresh()} />
      </div>
    )
  }

  if (!status || !selectedStep) {
    return (
      <div className="mx-auto max-w-7xl p-6">
        <ErrorState message="Build 会话没有返回步骤。" onRetry={() => void refresh()} />
      </div>
    )
  }

  return (
    <div className="mx-auto flex w-full max-w-[1500px] flex-col gap-4 p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <Link
            to={`/kbs/${kbId}`}
            className="inline-flex items-center gap-1.5 text-xs text-neutral-500 transition-colors hover:text-neutral-800 dark:hover:text-neutral-200"
          >
            <ArrowLeft className="size-3.5" />
            返回知识库
          </Link>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-50">
              {status.kb_name} · Build
            </h1>
            <Badge variant={status.status === 'completed' ? 'success' : status.status === 'attention' ? 'warning' : 'info'}>
              {status.status === 'completed' ? '已完成' : status.status === 'attention' ? '需要处理' : '进行中'}
            </Badge>
          </div>
          <p className="max-w-3xl text-sm leading-6 text-neutral-600 dark:text-neutral-400">
            {status.goal || '按步骤把知识库建到可问答状态；Build Chat 可以解释卡点并执行受控操作。'}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => void refresh()} disabled={busyKey !== null}>
            <RefreshCw className="size-4" />
            刷新
          </Button>
          <Link to={`/kbs/${kbId}?tab=chat`}>
            <Button variant="secondary" size="sm">
              <Bot className="size-4" />
              问答验收
            </Button>
          </Link>
        </div>
      </div>

      <Card className="bg-neutral-50/70 dark:bg-neutral-900/40">
        <CardContent className="space-y-2 p-4">
          <div className="flex items-center justify-between text-xs text-neutral-600 dark:text-neutral-400">
            <span>
              进度 {status.progress}% · 当前：{steps.find((step) => step.key === status.current_step)?.title ?? status.current_step}
            </span>
            <span>{steps.filter((step) => step.status === 'done' || step.status === 'skipped').length}/{steps.length} 步</span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-neutral-200 dark:bg-neutral-800">
            <div
              className="h-full rounded-full bg-emerald-400 transition-all"
              style={{ width: `${status.progress}%` }}
            />
          </div>
        </CardContent>
      </Card>

      {actionError ? <InlineError message={actionError} onRetry={() => setActionError(null)} /> : null}
      {notice ? (
        <Notice variant="success" onDismiss={() => setNotice(null)}>
          {notice}
        </Notice>
      ) : null}
      {loadError ? <InlineError message={loadError} onRetry={() => void refresh()} /> : null}

      <div className="grid min-h-0 grid-cols-1 gap-4 xl:grid-cols-[280px_minmax(0,1fr)_390px]">
        <Card className="self-start">
          <CardHeader className="pb-2">
            <CardTitle>施工步骤</CardTitle>
            <CardDescription>状态来自真实数据；模型只负责解释和执行。</CardDescription>
          </CardHeader>
          <CardContent className="space-y-1 p-3 pt-0">
            {steps.map((step, index) => {
              const Icon = STEP_ICON[step.status]
              const active = step.key === selectedStep.key
              return (
                <button
                  key={step.key}
                  type="button"
                  onClick={() => setSelectedKey(step.key)}
                  className={cn(
                    'flex w-full items-start gap-2.5 rounded-lg border px-2.5 py-2 text-left transition-colors',
                    active
                      ? 'border-emerald-300/70 bg-emerald-50 dark:border-emerald-800 dark:bg-emerald-950/30'
                      : 'border-transparent hover:bg-neutral-100 dark:hover:bg-neutral-900',
                  )}
                >
                  <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full border border-neutral-200 text-[10px] font-medium text-neutral-500 dark:border-neutral-700">
                    {step.status === 'done' ? <CheckCircle2 className="size-4 text-emerald-600" /> : index + 1}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-1.5">
                      <span className="truncate text-xs font-medium text-neutral-800 dark:text-neutral-200">
                        {step.title}
                      </span>
                      {step.optional ? (
                        <span className="rounded bg-neutral-100 px-1 text-[9px] text-neutral-500 dark:bg-neutral-800">
                          可选
                        </span>
                      ) : null}
                    </span>
                    <span className="mt-0.5 flex items-center gap-1 text-[10px] text-neutral-500">
                      <Icon className={cn('size-3', step.status === 'running' && 'animate-spin')} />
                      {STEP_BADGE[step.status]}
                      {step.blockers[0] ? <span className="truncate">· {step.blockers[0].message}</span> : null}
                    </span>
                  </span>
                </button>
              )
            })}
          </CardContent>
        </Card>

        <Card className="self-start">
          <CardHeader>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <CardTitle className="flex items-center gap-2 text-base">
                  {selectedStep.title}
                  <Badge variant={STATUS_VARIANT[selectedStep.status]}>{STEP_BADGE[selectedStep.status]}</Badge>
                </CardTitle>
                <CardDescription className="mt-1">{selectedStep.description}</CardDescription>
              </div>
              <span className="rounded-md border border-neutral-200 px-2 py-1 font-mono text-[10px] text-neutral-500 dark:border-neutral-800">
                {selectedStep.key}
              </span>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            {selectedStep.blockers.length ? (
              <div className="space-y-1.5">
                {selectedStep.blockers.map((blocker) => (
                  <div
                    key={blocker.code + blocker.message}
                    className="flex items-start gap-2 rounded-lg border border-amber-200/60 bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/20 dark:text-amber-200"
                  >
                    <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
                    <span>{blocker.message}</span>
                  </div>
                ))}
              </div>
            ) : null}

            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {detailsEntries(selectedStep).map(([key, value]) => (
                <div
                  key={key}
                  className="rounded-lg border border-neutral-200 bg-white px-2.5 py-2 dark:border-neutral-800 dark:bg-neutral-950/40"
                >
                  <p className="font-mono text-[10px] uppercase tracking-wide text-neutral-500">{key}</p>
                  <p className="mt-0.5 break-words text-xs text-neutral-800 dark:text-neutral-200">{value}</p>
                </div>
              ))}
            </div>

            {selectedStep.key === 'upload' ? (
              <div className="rounded-xl border border-dashed border-neutral-300 p-4 dark:border-neutral-700">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2 text-sm text-neutral-700 dark:text-neutral-300">
                    <UploadCloud className="size-4" />
                    文件 / 文件夹 / zip（MD/TXT/PDF/DOCX/XLSX/PPTX/HTML，单文件 ≤ 1GB）
                  </div>
                  <div className="flex items-center gap-2">
                    <input
                      ref={fileRef}
                      type="file"
                      multiple
                      accept=".md,.markdown,.txt,.pdf,.docx,.xlsx,.pptx,.html,.htm,.zip"
                      onChange={(event) => void handleUpload(event)}
                      className="hidden"
                    />
                    <input
                      ref={folderRef}
                      type="file"
                      multiple
                      onChange={(event) => void handleUpload(event)}
                      className="hidden"
                    />
                    <Button size="sm" onClick={() => fileRef.current?.click()} disabled={uploading}>
                      {uploading ? <Spinner /> : <UploadCloud className="size-4" />}
                      上传文件
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => folderRef.current?.click()}
                      disabled={uploading}
                    >
                      <UploadCloud className="size-4" />
                      上传文件夹
                    </Button>
                  </div>
                </div>
              </div>
            ) : null}

            {selectedStep.key === 'retrieval' ? (
              <div className="space-y-2">
                <label className="text-xs font-medium text-neutral-700 dark:text-neutral-300">测试问题</label>
                <Input
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="例如：退款多久到账？"
                />
              </div>
            ) : null}

            {selectedStep.key === 'acceptance' ? (
              <div className="rounded-lg border border-neutral-200 bg-neutral-50 p-3 text-xs leading-5 text-neutral-600 dark:border-neutral-800 dark:bg-neutral-900/40 dark:text-neutral-400">
                用真实问题向 Agent 提问，确认引用正确、资料不足时会拒答。Build Chat 也可以直接执行
                <span className="mx-1 font-mono">ragctl agent chat</span>。
              </div>
            ) : null}

            <div className="flex flex-wrap items-center gap-2">
              {selectedStep.status !== 'done' && selectedStep.status !== 'skipped' ? (
                <Button
                  onClick={() => void handleRun(selectedStep)}
                  disabled={busyKey !== null || selectedStep.status === 'blocked'}
                >
                  {busyKey === selectedStep.key ? <Spinner /> : <Play className="size-4" />}
                  {stepButtonLabel(selectedStep)}
                </Button>
              ) : null}
              {selectedStep.status === 'done' ? (
                <Button variant="outline" size="sm" onClick={() => void handleReset(selectedStep)} disabled={busyKey !== null}>
                  <RefreshCw className="size-4" />
                  重跑本步
                </Button>
              ) : null}
              {selectedStep.status !== 'done' && selectedStep.status !== 'skipped' ? (
                <Button variant="ghost" size="sm" onClick={() => void handleSkip(selectedStep)} disabled={busyKey !== null}>
                  <SkipForward className="size-4" />
                  跳过
                </Button>
              ) : null}
              {selectedStep.status === 'skipped' ? (
                <Button variant="outline" size="sm" onClick={() => void handleReset(selectedStep)} disabled={busyKey !== null}>
                  <RefreshCw className="size-4" />
                  恢复本步
                </Button>
              ) : null}
              {selectedStep.key === 'agent' && selectedStep.details?.api_key_hint ? (
                <span className="inline-flex items-center gap-1 text-xs text-neutral-500">
                  <KeyRound className="size-3.5" />
                  Key：{String(selectedStep.details.api_key_hint)}
                </span>
              ) : null}
              <Link
                to={`/kbs/${kbId}${selectedStep.key === 'labels' ? '?tab=labels' : selectedStep.key === 'chunks' ? '?tab=documents' : selectedStep.key === 'acceptance' ? '?tab=chat' : ''}`}
                className="ml-auto inline-flex items-center gap-1 text-xs text-emerald-700 hover:underline dark:text-emerald-300"
              >
                去完整页面
                <ExternalLink className="size-3" />
              </Link>
            </div>

            {selectedStep.status === 'blocked' ? (
              <p className="text-xs text-neutral-500">先完成前置步骤，或在前置步骤选择跳过。</p>
            ) : null}
          </CardContent>
        </Card>

        <Card className="flex max-h-[78vh] min-h-[520px] flex-col">
          <CardHeader className="border-b border-neutral-200 pb-3 dark:border-neutral-800">
            <CardTitle className="flex items-center gap-2">
              <Sparkles className="size-4 text-emerald-600 dark:text-emerald-400" />
              Build Chat
            </CardTitle>
            <CardDescription>对话 + 调试；执行走受控 ragctl，关键动作会请求确认。</CardDescription>
          </CardHeader>
          <CardContent className="flex min-h-0 flex-1 flex-col gap-3 p-3">
            <div className="min-h-0 flex-1 space-y-3 overflow-auto pr-1">
              {messages.length === 0 ? (
                <div className="rounded-lg border border-dashed border-neutral-200 p-3 text-xs leading-5 text-neutral-500 dark:border-neutral-800">
                  试着问：
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {['现在卡在哪一步？', '帮我处理剩下的文档', '为什么召回不到？'].map((item) => (
                      <button
                        key={item}
                        type="button"
                        onClick={() => void sendChat(item)}
                        className="rounded-full border border-neutral-200 px-2 py-1 text-[11px] hover:border-emerald-300 hover:text-emerald-700 dark:border-neutral-700 dark:hover:border-emerald-800 dark:hover:text-emerald-300"
                      >
                        {item}
                      </button>
                    ))}
                  </div>
                </div>
              ) : null}
              {messages.map((entry) => (
                <div key={entry.key} className={cn('flex gap-2', entry.role === 'user' && 'justify-end')}>
                  {entry.role === 'assistant' ? (
                    <div className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300">
                      <Bot className="size-3.5" />
                    </div>
                  ) : null}
                  <div
                    className={cn(
                      'space-y-1.5 rounded-xl px-3 py-2 text-xs leading-5',
                      entry.role === 'user'
                        ? 'max-w-[88%] whitespace-pre-wrap break-words bg-emerald-400 text-emerald-950'
                        : 'max-w-[92%] border border-neutral-200 bg-white text-neutral-800 dark:border-neutral-800 dark:bg-neutral-950/50 dark:text-neutral-200',
                    )}
                  >
                    {entry.content ? (
                      entry.role === 'assistant' ? (
                        <BuildMarkdown content={entry.content} />
                      ) : (
                        <p className="break-words">{entry.content}</p>
                      )
                    ) : null}
                    {entry.tools.map((tool, index) => (
                      <BuildToolCard key={`${entry.key}-tool-${index}`} tool={tool} />
                    ))}
                    {entry.error ? (
                      <p className="flex items-start gap-1 text-[11px] text-red-600 dark:text-red-400">
                        <AlertTriangle className="mt-0.5 size-3 shrink-0" />
                        {entry.error}
                      </p>
                    ) : null}
                    {entry.pending ? (
                      <p className="flex items-center gap-1 text-[10px] text-neutral-500">
                        <Loader2 className="size-3 animate-spin" />
                        思考/执行中…
                      </p>
                    ) : null}
                  </div>
                </div>
              ))}
              <div ref={chatEndRef} />
            </div>
            <form onSubmit={onSubmitChat} className="space-y-2 border-t border-neutral-200 pt-2 dark:border-neutral-800">
              <Textarea
                value={chatInput}
                onChange={(event) => setChatInput(event.target.value)}
                placeholder="问状态、让它处理文档、调试召回……"
                className="min-h-16 text-xs"
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !event.shiftKey) {
                    event.preventDefault()
                    void sendChat(chatInput)
                  }
                }}
              />
              <div className="flex items-center justify-between gap-2">
                <span className="text-[10px] text-neutral-500">Enter 发送 · Shift+Enter 换行</span>
                <div className="flex items-center gap-2">
                  {chatting ? (
                    <Button type="button" variant="outline" size="sm" onClick={stopChat}>
                      <X className="size-3.5" />
                      停止
                    </Button>
                  ) : null}
                  <Button type="submit" size="sm" disabled={!chatInput.trim() || chatting}>
                    <Send className="size-3.5" />
                    发送
                  </Button>
                </div>
              </div>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
