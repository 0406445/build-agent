import {
  useEffect,
  useRef,
  useState,
  type ClipboardEvent as ReactClipboardEvent,
  type FormEvent,
  type KeyboardEvent,
} from 'react'
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  ChevronRight,
  Circle,
  History,
  Loader2,
  MessageCircle,
  Paperclip,
  Plus,
  RotateCw,
  Send,
  Square,
  Trash2,
  Wrench,
  X,
} from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import type { GraphJSON, ThreadMap } from '@shared/types'
import { uploadAttachments, type PendingAttachment } from '@/api/attachments'
import { ApiClientError, getErrorMessage } from '@/api/client'
import { getDraftGraph } from '@/api/graph'
import {
  cancelRun,
  createThread,
  deleteThreads,
  getThread,
  getThreadMessages,
  listThreads,
  resumeRun,
  retryRun,
  streamRun,
  type RunStream,
  type RunStreamEvent,
} from '@/api/threads'
import { GraphCanvas } from '@/components/graph/GraphCanvas'
import { AttachmentPicker } from '@/components/chat/AttachmentPicker'
import { FileDropOverlay } from '@/components/chat/FileDropOverlay'
import { MarkdownContent } from '@/components/chat/MarkdownContent'
import { AgentIdentity } from '@/components/layout/AgentIdentity'
import { AgentTabs } from '@/components/layout/AgentTabs'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from '@/components/ui/collapsible'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { useFileDrop } from '@/hooks/useFileDrop'
import {
  collectPastedFiles,
  droppedFilesNotice,
  mergePendingAttachments,
} from '@/lib/attachments'
import { formatDateTime, formatMessageTime } from '@/lib/format'
import { cn } from '@/lib/utils'

type ChatRole = 'user' | 'assistant' | 'tool' | 'system'

interface ChatMessage {
  id: string
  role: ChatRole
  content: string
  createdAt?: string
  toolName?: string
  attachments?: string[]
}

interface ToolCall {
  name: string
  args: string
}

interface ParsedMessage {
  id?: string
  role: ChatRole
  content: string
  createdAt?: string
  toolName?: string
  toolCalls: ToolCall[]
  attachments?: string[]
}

interface TaskNode {
  key: string
  status: string
  errorMessage?: string
}

interface InterruptInfo {
  question?: string
  action?: string
  amount?: string
  json: string
}

export function RunChatPage() {
  const { agentId } = useParams<{ agentId: string }>()
  const [searchParams, setSearchParams] = useSearchParams()
  const requestedThreadId = searchParams.get('thread')
  const [threads, setThreads] = useState<ThreadMap[]>([])
  const [thread, setThread] = useState<ThreadMap | null>(null)
  const [threadLoading, setThreadLoading] = useState(true)
  const [threadError, setThreadError] = useState<string | null>(null)
  const [threadReloadToken, setThreadReloadToken] = useState(0)
  const [creatingThread, setCreatingThread] = useState(false)
  const [selectedThreadIds, setSelectedThreadIds] = useState<string[]>([])
  const [deletingThreads, setDeletingThreads] = useState(false)
  const [historyLoading, setHistoryLoading] = useState(false)
  const [historyError, setHistoryError] = useState<string | null>(null)
  const [historyReloadToken, setHistoryReloadToken] = useState(0)
  const [graph, setGraph] = useState<GraphJSON | null>(null)
  const [graphLoading, setGraphLoading] = useState(true)

  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [draft, setDraft] = useState('')
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [modelConfigError, setModelConfigError] = useState(false)
  const [runId, setRunId] = useState<string | null>(null)
  const [runEnded, setRunEnded] = useState(false)
  const [interrupt, setInterrupt] = useState<unknown>(null)
  const [pendingAttachments, setPendingAttachments] = useState<PendingAttachment[]>([])
  const [uploading, setUploading] = useState(false)
  const [attachNotice, setAttachNotice] = useState<string | null>(null)

  const [activeNodes, setActiveNodes] = useState<string[]>([])
  const [completedNodes, setCompletedNodes] = useState<string[]>([])
  const [failedNodes, setFailedNodes] = useState<string[]>([])

  const streamRef = useRef<RunStream | null>(null)
  const listRef = useRef<HTMLDivElement | null>(null)

  const dragDisabled = !thread || running || uploading

  function applyIncomingFiles(
    items: PendingAttachment[],
    info: { truncated: boolean; skippedLarge: string[] },
  ) {
    if (items.length === 0 && info.skippedLarge.length === 0) {
      setAttachNotice('没有可添加的文件')
      return
    }
    if (items.length > 0) {
      setPendingAttachments((prev) => mergePendingAttachments(prev, items))
    }
    setAttachNotice(droppedFilesNotice(info))
  }

  const { dragActive, dropping, dropProps } = useFileDrop({
    disabled: dragDisabled,
    onFiles: (items, info) => applyIncomingFiles(items, info),
  })
  const inputDisabled = dragDisabled || dropping

  function handlePaste(event: ReactClipboardEvent<HTMLTextAreaElement>) {
    const result = collectPastedFiles(event.clipboardData)
    const hasFiles =
      result.items.length > 0 ||
      result.skippedLarge.length > 0 ||
      result.truncated
    if (!hasFiles) return
    event.preventDefault()
    if (inputDisabled) return
    applyIncomingFiles(result.items, result)
  }

  useEffect(() => {
    if (!agentId) {
      setThreadError('缺少 Agent ID')
      setThreadLoading(false)
      return
    }

    let cancelled = false
    setThreadLoading(true)
    setThreadError(null)
    setThread(null)
    setThreads([])
    setSelectedThreadIds([])
    setMessages([])
    setRunId(null)
    setRunEnded(false)
    setInterrupt(null)
    setError(null)
    setModelConfigError(false)

    void (async () => {
      try {
        const page = await listThreads(agentId, { limit: 100 })
        const items = page.items
        const target =
          items.find((item) => item.id === requestedThreadId) ??
          (requestedThreadId ? await loadRequestedThread(requestedThreadId, agentId) : null) ??
          items[0]
        if (cancelled) return
        if (target) {
          const nextThreads = items.some((item) => item.id === target.id)
            ? items
            : [target, ...items]
          setThreads(nextThreads)
          setThread(target)
          updateThreadParam(target.id, true)
          return
        }
        const created = await createThread(agentId, { title: '' })
        if (cancelled) return
        setThreads([created])
        setThread(created)
        updateThreadParam(created.id, true)
      } catch (err: unknown) {
        if (!cancelled) setThreadError(describeThreadError(err))
      } finally {
        if (!cancelled) setThreadLoading(false)
      }
    })()

    return () => {
      cancelled = true
      streamRef.current?.cancel()
      streamRef.current = null
    }
    // requestedThreadId is only read on initial load/agent switch; selection updates URL itself.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agentId, threadReloadToken])

  useEffect(() => {
    if (!thread?.id) return
    let cancelled = false
    setHistoryLoading(true)
    setHistoryError(null)
    setMessages([])
    setRunId(null)
    setRunEnded(false)
    setInterrupt(null)
    setError(null)
    setModelConfigError(false)

    Promise.all([
      getThreadMessages(thread.id),
      getThread(thread.id).catch(() => null),
    ])
      .then(([response, detail]) => {
        if (cancelled) return
        const history = messagesFromHistory(response.messages, {
          fallbackTime: thread.created_at,
          runTimes: detail?.runs.map((run) => run.created_at) ?? [],
        })
        setMessages(history)
        if (!thread.title) {
          const firstUser = history.find((item) => item.role === 'user')
          if (firstUser) {
            const title = firstUser.content.replace(/\s+/g, ' ').trim().slice(0, 60)
            if (title) {
              setThreads((prev) =>
                prev.map((item) =>
                  item.id === thread.id ? { ...item, title } : item,
                ),
              )
              setThread((prev) =>
                prev && prev.id === thread.id ? { ...prev, title } : prev,
              )
            }
          }
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) setHistoryError(getErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setHistoryLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [thread?.id, historyReloadToken])

  function updateThreadParam(threadId: string, replace = true) {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev)
        next.set('thread', threadId)
        return next
      },
      { replace },
    )
  }

  function selectThread(next: ThreadMap) {
    if (next.id === thread?.id) return
    if (running) {
      streamRef.current?.cancel()
      streamRef.current = null
      setRunning(false)
      setRunEnded(true)
    }
    setActiveNodes([])
    setCompletedNodes([])
    setFailedNodes([])
    setThread(next)
    updateThreadParam(next.id)
  }

  function toggleThreadSelection(threadId: string) {
    setSelectedThreadIds((prev) =>
      prev.includes(threadId)
        ? prev.filter((id) => id !== threadId)
        : [...prev, threadId],
    )
  }

  function toggleSelectAllThreads() {
    setSelectedThreadIds((prev) =>
      prev.length === threads.length ? [] : threads.map((item) => item.id),
    )
  }

  async function handleDeleteThreads(ids: string[]) {
    if (ids.length === 0 || deletingThreads) return
    const message =
      ids.length > 1
        ? `确定删除选中的 ${ids.length} 个会话及其运行记录吗？此操作不可恢复。`
        : '确定删除该会话及其运行记录吗？此操作不可恢复。'
    if (!window.confirm(message)) return
    setDeletingThreads(true)
    setError(null)
    try {
      const response = await deleteThreads(ids)
      const deleted = new Set(response.deleted)
      const remaining = threads.filter((item) => !deleted.has(item.id))
      setThreads(remaining)
      setSelectedThreadIds((prev) => prev.filter((id) => !deleted.has(id)))

      if (thread && deleted.has(thread.id)) {
        if (running) {
          streamRef.current?.cancel()
          streamRef.current = null
          setRunning(false)
          setRunEnded(true)
        }
        setActiveNodes([])
        setCompletedNodes([])
        setFailedNodes([])
        if (remaining[0]) {
          setThread(remaining[0])
          updateThreadParam(remaining[0].id)
        } else if (agentId) {
          const created = await createThread(agentId, { title: '' })
          setThreads([created])
          setThread(created)
          updateThreadParam(created.id)
        } else {
          setThread(null)
        }
      }
    } catch (err: unknown) {
      setError(getErrorMessage(err))
    } finally {
      setDeletingThreads(false)
    }
  }

  async function handleNewThread() {
    if (!agentId || creatingThread) return
    if (thread && messages.length === 0 && !historyLoading) {
      updateThreadParam(thread.id)
      return
    }
    setCreatingThread(true)
    setError(null)
    try {
      const created = await createThread(agentId, { title: '' })
      setThreads((prev) => [created, ...prev])
      if (running) {
        streamRef.current?.cancel()
        streamRef.current = null
        setRunning(false)
        setRunEnded(true)
      }
      setActiveNodes([])
      setCompletedNodes([])
      setFailedNodes([])
      setThread(created)
      updateThreadParam(created.id)
    } catch (err: unknown) {
      setError(getErrorMessage(err))
    } finally {
      setCreatingThread(false)
    }
  }

  useEffect(() => {
    if (!agentId) return

    let cancelled = false
    setGraphLoading(true)
    getDraftGraph(agentId)
      .then((response) => {
        if (!cancelled) setGraph(mainGraph(response.graph_json))
      })
      .catch(() => {
        if (!cancelled) setGraph(null)
      })
      .finally(() => {
        if (!cancelled) setGraphLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [agentId])

  useEffect(() => {
    const list = listRef.current
    if (list) list.scrollTop = list.scrollHeight
  }, [messages, running, interrupt])

  function applyMessageEvent(data: unknown) {
    const chunk = Array.isArray(data) ? data[0] : data
    const parsed = parseIncomingMessage(chunk)
    if (!parsed) return

    const id = parsed.id ?? (parsed.role === 'tool' ? 'tool-stream' : 'assistant-stream')
    const createdAt = parsed.createdAt ?? new Date().toISOString()

    if (parsed.content) {
      setMessages((prev) =>
        mergeChatMessage(prev, {
          id,
          role: parsed.role,
          content: parsed.content,
          createdAt,
          toolName: parsed.toolName,
        }),
      )
    }

    if (parsed.toolCalls.length > 0) {
      setMessages((prev) => {
        let next = prev
        parsed.toolCalls.forEach((call, index) => {
          next = mergeChatMessage(next, {
            id: `${id}-tool-${index}`,
            role: 'tool',
            toolName: call.name,
            content: call.args,
            createdAt,
          })
        })
        return next
      })
    }
  }

  function applyUpdates(data: unknown) {
    if (!isRecord(data)) return
    const keys = Object.keys(data)
    if (keys.length === 0) return
    setCompletedNodes((prev) => unique([...prev, ...keys]))
    setActiveNodes([keys[keys.length - 1]])
  }

  function applyTasks(data: unknown) {
    const tasks = collectTasks(data)
      .map(parseTask)
      .filter((task): task is TaskNode => task !== null)
    if (tasks.length === 0) return

    const active = tasks
      .filter((task) => ['running', 'started', 'in_progress'].includes(task.status))
      .map((task) => task.key)
    const completedTasks = tasks.filter((task) =>
      ['completed', 'success', 'done'].includes(task.status),
    )
    const completed = completedTasks.map((task) => task.key)
    const failedTasks = tasks.filter((task) =>
      ['failed', 'error'].includes(task.status),
    )
    const failed = failedTasks.map((task) => task.key)

    if (active.length > 0) {
      setActiveNodes((prev) => unique([...prev, ...active]))
    }
    if (completed.length > 0) {
      setCompletedNodes((prev) => unique([...prev, ...completed]))
      setActiveNodes((prev) =>
        prev.filter(
          (id) => !completed.some((done) => nodeMatches(done, id)),
        ),
      )
    }
    if (failed.length > 0) {
      setFailedNodes((prev) => unique([...prev, ...failed]))
      setActiveNodes((prev) =>
        prev.filter((id) => !failed.some((bad) => nodeMatches(bad, id))),
      )
      const detail = [...failedTasks]
        .reverse()
        .find((task) => task.errorMessage)?.errorMessage
      if (detail) {
        setError((prev) => prev ?? detail)
        setModelConfigError(
          (prev) => prev || looksLikeModelError(detail),
        )
      }
    }
  }

  function applyValues(data: unknown) {
    if (!isRecord(data) || !('__interrupt__' in data)) return
    const raw = data.__interrupt__
    if (Array.isArray(raw) && raw.length === 0) {
      setInterrupt(null)
      return
    }
    const first = Array.isArray(raw) ? raw[0] : raw
    setInterrupt(
      isRecord(first) && 'value' in first ? first.value : first,
    )
  }

  function applyCustom(data: unknown) {
    const record = isRecord(data) ? data : null
    const name =
      record && typeof record.name === 'string'
        ? record.name
        : record && typeof record.tool === 'string'
          ? record.tool
          : 'custom'
    const payload = record && 'data' in record ? record.data : data
    setMessages((prev) =>
      mergeChatMessage(prev, {
        id: `custom-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        role: 'tool',
        toolName: name,
        content: stringifyUnknown(payload),
        createdAt: new Date().toISOString(),
      }),
    )
  }

  function handleEvent(event: RunStreamEvent): boolean {
    switch (event.event) {
      case 'metadata': {
        if (isRecord(event.data) && typeof event.data.run_id === 'string') {
          setRunId(event.data.run_id)
        }
        return true
      }
      case 'messages':
        applyMessageEvent(event.data)
        return true
      case 'updates':
        applyUpdates(event.data)
        return true
      case 'tasks':
        applyTasks(event.data)
        return true
      case 'values':
        applyValues(event.data)
        return true
      case 'custom':
        applyCustom(event.data)
        return true
      case 'error': {
        const data = isRecord(event.data) ? event.data : null
        const message =
          data && typeof data.message === 'string'
            ? data.message
            : '运行失败'
        setError((prev) => prev ?? message)
        setModelConfigError(
          (prev) =>
            prev ||
            looksLikeModelError(message) ||
            data?.code === 'RUNTIME_UNAVAILABLE',
        )
        return false
      }
      case 'done':
        return false
      default:
        return true
    }
  }

  async function consumeStream(
    stream: RunStream,
    mode: 'run' | 'resume' | 'retry',
  ) {
    streamRef.current = stream
    setRunning(true)
    setError(null)
    setModelConfigError(false)
    if (mode === 'run' || mode === 'retry') {
      setInterrupt(null)
      setActiveNodes([])
      setCompletedNodes([])
      setFailedNodes([])
      setRunId(null)
      setRunEnded(false)
    }

    try {
      for await (const event of stream.events) {
        if (!handleEvent(event)) {
          stream.cancel()
          break
        }
      }
    } catch (err: unknown) {
      if (!isAbortError(err)) {
        const message = getErrorMessage(err)
        setError(message)
        setModelConfigError(looksLikeModelError(message))
      }
    } finally {
      setRunning(false)
      setRunEnded(true)
      if (streamRef.current === stream) streamRef.current = null
    }
  }

  async function sendMessage() {
    const content = draft.trim()
    if ((!content && pendingAttachments.length === 0) || running || !thread) return

    const files = pendingAttachments
    setError(null)
    let attachmentIds: string[] = []
    if (files.length > 0) {
      setUploading(true)
      try {
        if (!agentId) throw new Error('缺少 Agent ID')
        const uploaded = await uploadAttachments(agentId, files)
        attachmentIds = [uploaded.id]
      } catch (err: unknown) {
        setError(getErrorMessage(err))
        return
      } finally {
        setUploading(false)
      }
    }

    if (thread && !thread.title.trim() && content) {
      const title = content.replace(/\s+/g, ' ').trim().slice(0, 60)
      if (title) {
        setThreads((prev) =>
          prev.map((item) =>
            item.id === thread.id ? { ...item, title } : item,
          ),
        )
        setThread((prev) =>
          prev && prev.id === thread.id ? { ...prev, title } : prev,
        )
      }
    }
    setMessages((prev) => [
      ...prev,
      {
        id: `user-${Date.now()}`,
        role: 'user',
        content: content || `[已上传 ${files.length} 个附件]`,
        createdAt: new Date().toISOString(),
        attachments: files.map((item) => item.path),
      },
    ])
    setDraft('')
    setPendingAttachments([])

    const stream = streamRun(thread.id, {
      input: { messages: [{ role: 'user', content: content || '请阅读附件并回答。' }] },
      attachment_ids: attachmentIds,
    })
    await consumeStream(stream, 'run')
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void sendMessage()
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      void sendMessage()
    }
  }

  async function stopRun() {
    streamRef.current?.cancel()
    streamRef.current = null

    if (runId) {
      try {
        await cancelRun(runId)
      } catch {
        // The stream is already stopped locally; cancel errors are non-fatal.
      }
    }
    setRunning(false)
    setActiveNodes([])
    setRunEnded(true)
  }

  async function handleRetry() {
    if (!runId || running) return
    setInterrupt(null)
    setError(null)
    setModelConfigError(false)
    const stream = retryRun(runId)
    await consumeStream(stream, 'retry')
  }

  async function handleResume(approved: boolean) {
    if (!runId || running) return
    setInterrupt(null)
    const stream = resumeRun(runId, approved)
    await consumeStream(stream, 'resume')
  }

  const interruptInfo = describeInterrupt(interrupt)
  const statusLabel = threadError
    ? '不可用'
    : interrupt
      ? '等待审批'
      : running
        ? '运行中'
        : error
          ? '失败'
          : thread
            ? '就绪'
            : '准备中'

  return (
    <div className="flex h-full flex-col">
      <div className="flex min-h-12 shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-neutral-800 px-4 py-2">
        <div className="flex min-w-0 items-center gap-3">
          <Link
            to="/agents"
            className="inline-flex items-center gap-1.5 text-xs text-neutral-500 transition-colors hover:text-neutral-300"
          >
            <ArrowLeft className="size-3.5" />
            返回
          </Link>
          <span className="h-4 w-px bg-neutral-800" />
          <AgentIdentity agentId={agentId} />
        </div>
        <AgentTabs agentId={agentId ?? ''} />
      </div>

      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-neutral-800 px-6 py-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <MessageCircle className="size-4 text-neutral-400" />
          <h1 className="text-sm font-medium text-neutral-200">Run Chat</h1>
          <Badge
            variant={
              threadError || error
                ? 'destructive'
                : interrupt
                  ? 'warning'
                  : running
                    ? 'warning'
                    : thread
                      ? 'success'
                      : 'secondary'
            }
          >
            {running ? <Loader2 className="size-3 animate-spin" /> : null}
            {statusLabel}
          </Badge>
          {thread ? (
            <span className="max-w-56 truncate font-mono text-[10px] text-neutral-600">
              thread {thread.id}
            </span>
          ) : null}
          {runId ? (
            <span className="max-w-56 truncate font-mono text-[10px] text-neutral-600">
              run {runId}
            </span>
          ) : null}
          {!running && runEnded && runId && !interrupt ? (
            <Button
              variant="outline"
              size="sm"
              onClick={() => void handleRetry()}
            >
              <RotateCw className="size-3.5" />
              重试
            </Button>
          ) : null}
        </div>
        <Link
          to={`/agents/${agentId ?? ''}/builder?panel=versions`}
          className="text-[11px] text-neutral-600 transition-colors hover:text-neutral-300"
        >
          发布记录 / 回滚
        </Link>
      </div>

      <div className="grid min-h-0 flex-1 grid-cols-1 grid-rows-[minmax(0,1fr)_15rem] xl:grid-cols-[16rem_minmax(0,1fr)_22rem] xl:grid-rows-1">
        <aside className="hidden min-h-0 flex-col border-r border-neutral-800 xl:flex">
          <SessionList
            threads={threads}
            activeThreadId={thread?.id ?? null}
            loading={threadLoading}
            creating={creatingThread}
            selectedIds={selectedThreadIds}
            deleting={deletingThreads}
            onSelect={selectThread}
            onToggleSelect={toggleThreadSelection}
            onToggleSelectAll={toggleSelectAllThreads}
            onDeleteSelected={() => void handleDeleteThreads(selectedThreadIds)}
            onCreate={() => void handleNewThread()}
          />
        </aside>

        <div className="relative flex min-h-0 flex-col" {...dropProps}>
          <div className="flex shrink-0 items-center gap-2 border-b border-neutral-800 px-4 py-2 xl:hidden">
            <History className="size-3.5 shrink-0 text-neutral-500" />
            <Select
              value={thread?.id ?? ''}
              onChange={(event) => {
                const next = threads.find((item) => item.id === event.target.value)
                if (next) selectThread(next)
              }}
              disabled={threads.length === 0}
              aria-label="选择历史会话"
              className="h-8 min-w-0 flex-1 bg-neutral-900 px-2 py-1.5 text-xs text-neutral-200 focus-visible:border-neutral-700 focus-visible:ring-0"
            >
              {threads.length === 0 ? (
                <option value="">暂无会话</option>
              ) : (
                threads.map((item) => (
                  <option key={item.id} value={item.id}>
                    {threadLabel(item)} · {formatDateTime(item.created_at)}
                  </option>
                ))
              )}
            </Select>
            <Button
              variant="outline"
              size="sm"
              onClick={() => void handleNewThread()}
              disabled={creatingThread}
            >
              {creatingThread ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Plus className="size-3.5" />
              )}
              新会话
            </Button>
            {thread ? (
              <Button
                variant="outline"
                size="sm"
                onClick={() => void handleDeleteThreads([thread.id])}
                disabled={deletingThreads}
                aria-label="删除当前会话"
                title="删除当前会话"
                className="px-2 text-red-300 hover:border-red-900/70 hover:text-red-200"
              >
                {deletingThreads ? (
                  <Loader2 className="size-3.5 animate-spin" />
                ) : (
                  <Trash2 className="size-3.5" />
                )}
              </Button>
            ) : null}
          </div>

          <div
            ref={listRef}
            className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4"
            aria-live="polite"
          >
            {threadError ? (
              <div className="mx-auto max-w-xl rounded-xl border border-red-900/40 bg-red-950/10 p-4 text-center">
                <p className="text-sm text-red-200">{threadError}</p>
                <div className="mt-3 flex justify-center gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => setThreadReloadToken((token) => token + 1)}
                  >
                    重试
                  </Button>
                  <Button asChild variant="outline" size="sm">
                    <Link to={`/agents/${agentId ?? ''}/builder?panel=versions`}>
                      去版本页发布
                    </Link>
                  </Button>
                </div>
              </div>
            ) : threadLoading || historyLoading ? (
              <div className="flex h-full items-center justify-center gap-2 text-xs text-neutral-500">
                <Loader2 className="size-4 animate-spin" />
                {threadLoading ? '正在准备会话…' : '正在加载历史会话…'}
              </div>
            ) : historyError ? (
              <div className="mx-auto max-w-xl rounded-xl border border-red-900/40 bg-red-950/10 p-4 text-center">
                <p className="text-sm text-red-200">
                  加载会话记录失败：{historyError}
                </p>
                <div className="mt-3 flex justify-center">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => setHistoryReloadToken((token) => token + 1)}
                  >
                    重试
                  </Button>
                </div>
              </div>
            ) : messages.length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center gap-4 px-6 text-center">
                <div className="flex size-14 items-center justify-center rounded-2xl border border-neutral-800 bg-neutral-900">
                  <MessageCircle className="size-7 text-neutral-500" />
                </div>
                <div className="space-y-1.5">
                  <h2 className="text-base font-medium text-neutral-200">
                    开始一次运行
                  </h2>
                  <p className="mx-auto max-w-md text-sm leading-6 text-neutral-500">
                    输入消息后会通过 SSE 流式返回。Agent 使用已发布版本；右侧图谱会随节点执行高亮。
                  </p>
                </div>
              </div>
            ) : (
              groupMessageRuns(messages).map((run) =>
                run.kind === 'tools' ? (
                  <ToolMessageGroup key={run.key} messages={run.messages} />
                ) : (
                  <RunMessageItem key={run.message.id} message={run.message} />
                ),
              )
            )}

            {running ? (
              <div className="flex items-center gap-2 text-xs text-neutral-500">
                <Loader2 className="size-3.5 animate-spin" />
                正在运行…
              </div>
            ) : null}
          </div>

          {error ? (
            <div className="mx-4 mb-2 rounded-lg border border-red-900/40 bg-red-950/10 px-3 py-2">
              <div className="flex items-center gap-2">
                <AlertTriangle className="size-3.5 text-red-400" />
                <p className="text-xs font-medium text-red-200">
                  {modelConfigError ? '模型未配置' : '运行失败'}
                </p>
              </div>
              <p className="mt-1 break-words text-[11px] leading-5 text-red-300/90">
                {error}
              </p>
              {modelConfigError ? (
                <p className="mt-1 text-[10px] text-neutral-500">
                  请配置 OLLAMA_API_KEY（或 Settings 中的模型密钥）后重试。
                </p>
              ) : null}
            </div>
          ) : null}

          {interrupt && interruptInfo ? (
            <div className="mx-4 mb-2 rounded-lg border border-amber-800/50 bg-amber-950/20 p-3">
              <div className="flex items-center gap-2 text-xs font-medium text-amber-200">
                <AlertTriangle className="size-3.5" />
                需要人工审批
              </div>
              {interruptInfo.question ? (
                <p className="mt-1.5 text-xs leading-5 text-amber-100/90">
                  {interruptInfo.question}
                </p>
              ) : null}
              <div className="mt-2 flex flex-wrap gap-3 text-[11px] text-amber-200/80">
                {interruptInfo.action ? (
                  <span>动作：{interruptInfo.action}</span>
                ) : null}
                {interruptInfo.amount ? (
                  <span>金额：{interruptInfo.amount}</span>
                ) : null}
              </div>
              <pre className="mt-2 max-h-32 overflow-auto rounded bg-neutral-950/60 p-2 font-mono text-[10px] leading-5 text-neutral-400">
                {interruptInfo.json}
              </pre>
              <div className="mt-2 flex gap-2">
                <Button
                  size="sm"
                  onClick={() => void handleResume(true)}
                  disabled={running}
                >
                  <Check className="size-3.5" />
                  批准
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => void handleResume(false)}
                  disabled={running}
                >
                  <X className="size-3.5" />
                  拒绝
                </Button>
              </div>
            </div>
          ) : null}

          <div className="shrink-0 border-t border-neutral-800 bg-neutral-950/80 p-4">
            {attachNotice ? (
              <p className="mx-auto mb-1.5 max-w-3xl px-1 text-[11px] text-neutral-500">
                {attachNotice}
              </p>
            ) : null}
            <form className="mx-auto max-w-3xl" onSubmit={handleSubmit}>
              <div className="rounded-xl border border-neutral-800 bg-neutral-900/50 p-2 focus-within:border-neutral-700">
                <AttachmentPicker
                  pending={pendingAttachments}
                  onChange={setPendingAttachments}
                  disabled={inputDisabled}
                  className="px-1 pb-1"
                />
                <Textarea
                  value={draft}
                  onChange={(event) => setDraft(event.target.value)}
                  onKeyDown={handleKeyDown}
                  onPaste={handlePaste}
                  rows={2}
                  disabled={!thread || Boolean(interrupt) || dropping}
                  placeholder={
                    interrupt
                      ? '请先批准或拒绝上面的审批卡…'
                      : '输入消息，与已发布的 Agent 对话…（可粘贴截图 / 拖入文件 / 文件夹）'
                  }
                  className="min-h-0 resize-none border-0 bg-transparent px-2 py-1.5 text-sm text-neutral-100 shadow-none placeholder:text-neutral-600 focus-visible:border-transparent focus-visible:ring-0 disabled:cursor-not-allowed disabled:opacity-50"
                  aria-label="运行消息"
                />
                <div className="mt-1 flex items-center justify-between px-1">
                  <span className="text-[11px] text-neutral-600">
                    Enter 发送 · Shift+Enter 换行
                  </span>
                  {running ? (
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => void stopRun()}
                    >
                      <Square className="size-3 fill-current" />
                      停止
                    </Button>
                  ) : (
                    <Button
                      type="submit"
                      size="sm"
                      disabled={
                        (!draft.trim() && pendingAttachments.length === 0) ||
                        !thread ||
                        Boolean(interrupt) ||
                        uploading ||
                        dropping
                      }
                    >
                      <Send className="size-3.5" />
                      发送
                    </Button>
                  )}
                </div>
              </div>
            </form>
          </div>
          <FileDropOverlay active={dragActive || dropping} busy={dropping} />
        </div>

        <aside className="flex min-h-0 flex-col border-t border-neutral-800 xl:border-l xl:border-t-0">
          <div className="flex shrink-0 items-center justify-between gap-2 border-b border-neutral-800 px-3 py-2">
            <span className="text-xs font-medium text-neutral-300">运行图</span>
            <div className="flex items-center gap-2 text-[10px] text-neutral-600">
              <LegendDot className="bg-amber-400" label="当前" />
              <LegendDot className="bg-emerald-500" label="完成" />
              <LegendDot className="bg-red-500" label="失败" />
            </div>
          </div>
          <div className="relative min-h-0 flex-1">
            {graphLoading ? (
              <div className="flex h-full items-center justify-center gap-2 text-xs text-neutral-500">
                <Loader2 className="size-4 animate-spin" />
                加载图谱…
              </div>
            ) : graph ? (
              <GraphCanvas
                graph={graph}
                activeNodeIds={activeNodes}
                completedNodeIds={completedNodes}
                failedNodeIds={failedNodes}
              />
            ) : (
              <div className="flex h-full flex-col items-center justify-center gap-2 px-4 text-center">
                <Circle className="size-6 text-neutral-700" />
                <p className="text-xs text-neutral-500">暂无可用图谱</p>
                <p className="text-[10px] leading-4 text-neutral-600">
                  构建草稿后可在流程图页查看。
                </p>
              </div>
            )}
          </div>
        </aside>
      </div>
    </div>
  )
}

function SessionList({
  threads,
  activeThreadId,
  loading,
  creating,
  selectedIds,
  deleting,
  onSelect,
  onToggleSelect,
  onToggleSelectAll,
  onDeleteSelected,
  onCreate,
}: {
  threads: ThreadMap[]
  activeThreadId: string | null
  loading: boolean
  creating: boolean
  selectedIds: string[]
  deleting: boolean
  onSelect: (thread: ThreadMap) => void
  onToggleSelect: (threadId: string) => void
  onToggleSelectAll: () => void
  onDeleteSelected: () => void
  onCreate: () => void
}) {
  const allSelected = threads.length > 0 && selectedIds.length === threads.length
  return (
    <>
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-neutral-800 px-3 py-2">
        <span className="flex items-center gap-1.5 text-xs font-medium text-neutral-300">
          <History className="size-3.5 text-neutral-500" />
          会话记录
        </span>
        <Button
          variant="outline"
          size="sm"
          onClick={onCreate}
          disabled={creating}
        >
          {creating ? (
            <Loader2 className="size-3.5 animate-spin" />
          ) : (
            <Plus className="size-3.5" />
          )}
          新会话
        </Button>
      </div>
      {!loading && threads.length > 0 ? (
        <div className="flex shrink-0 items-center justify-between gap-2 border-b border-neutral-800/70 px-3 py-1.5">
          <Label className="flex cursor-pointer items-center gap-1.5 text-[11px] font-normal text-neutral-500 hover:text-neutral-300">
            <Checkbox
              checked={allSelected}
              onChange={onToggleSelectAll}
              className="size-3.5"
            />
            全选
          </Label>
          {selectedIds.length > 0 ? (
            <Button
              variant="outline"
              onClick={onDeleteSelected}
              disabled={deleting}
              className="h-auto gap-1 border-red-900/50 px-2 py-1 text-[11px] font-normal text-red-300 hover:bg-red-950/30 hover:text-red-300 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {deleting ? (
                <Loader2 className="size-3 animate-spin" />
              ) : (
                <Trash2 className="size-3" />
              )}
              删除 ({selectedIds.length})
            </Button>
          ) : (
            <span className="text-[10px] text-neutral-600">勾选可批量删除</span>
          )}
        </div>
      ) : null}
      <div className="min-h-0 flex-1 space-y-1 overflow-y-auto p-2">
        {loading ? (
          <div className="flex items-center justify-center gap-2 py-8 text-[11px] text-neutral-500">
            <Loader2 className="size-3.5 animate-spin" />
            加载中…
          </div>
        ) : threads.length === 0 ? (
          <p className="px-2 py-6 text-center text-[11px] text-neutral-600">
            暂无历史会话
          </p>
        ) : (
          threads.map((item) => (
            <div
              key={item.id}
              className={cn(
                'flex items-start gap-2 rounded-md border px-2 py-2 transition-colors',
                item.id === activeThreadId
                  ? 'border-neutral-700 bg-neutral-800/80'
                  : 'border-transparent hover:border-neutral-800 hover:bg-neutral-900',
              )}
            >
              <Checkbox
                checked={selectedIds.includes(item.id)}
                onChange={() => onToggleSelect(item.id)}
                aria-label={`选择会话 ${threadLabel(item)}`}
                className="mt-0.5 shrink-0"
              />
              <Button
                variant="ghost"
                onClick={() => onSelect(item)}
                title={threadLabel(item)}
                className="h-auto min-w-0 flex-1 justify-start whitespace-normal rounded-md px-0 py-0 text-left font-normal hover:bg-transparent"
              >
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-xs font-medium text-neutral-200">
                    {threadLabel(item)}
                  </span>
                  <span className="mt-1 flex items-center justify-between gap-2 font-mono text-[10px] text-neutral-600">
                    <span>{formatDateTime(item.created_at)}</span>
                    <span>{item.id.slice(0, 8)}</span>
                  </span>
                </span>
              </Button>
            </div>
          ))
        )}
      </div>
    </>
  )
}

function threadLabel(thread: ThreadMap): string {
  const title = thread.title?.trim()
  return title || `会话 ${thread.id.slice(0, 8)}`
}

async function loadRequestedThread(
  threadId: string,
  agentId: string,
): Promise<ThreadMap | null> {
  try {
    const detail = await getThread(threadId)
    return detail.thread.agent_id === agentId ? detail.thread : null
  } catch {
    return null
  }
}

function messagesFromHistory(
  rawMessages: unknown[],
  timeContext?: { fallbackTime?: string; runTimes?: string[] },
): ChatMessage[] {
  const result: ChatMessage[] = []
  let turnIndex = -1
  rawMessages.forEach((raw, index) => {
    const parsed = parseIncomingMessage(raw)
    if (!parsed) return
    if (parsed.role === 'user') turnIndex += 1
    const turnTime =
      turnIndex >= 0 ? timeContext?.runTimes?.[turnIndex] : undefined
    const createdAt =
      parsed.createdAt ?? turnTime ?? timeContext?.fallbackTime
    const baseId = `history-${index}-${parsed.id ?? 'msg'}`
    if (parsed.role !== 'tool') {
      if (parsed.content.trim() || parsed.role !== 'assistant') {
        result.push({
          id: baseId,
          role: parsed.role,
          content: parsed.content,
          createdAt,
          toolName: parsed.toolName,
          attachments: parsed.attachments,
        })
      }
    } else {
      result.push({
        id: baseId,
        role: 'tool',
        content: parsed.content,
        createdAt,
        toolName: parsed.toolName,
      })
    }
    parsed.toolCalls.forEach((call, callIndex) => {
      result.push({
        id: `${baseId}-tool-${callIndex}`,
        role: 'tool',
        toolName: call.name,
        content: call.args,
        createdAt,
      })
    })
  })
  return result
}

type MessageRun =
  | { kind: 'message'; message: ChatMessage }
  | { kind: 'tools'; key: string; messages: ChatMessage[] }

function groupMessageRuns(messages: ChatMessage[]): MessageRun[] {
  const runs: MessageRun[] = []
  let index = 0
  while (index < messages.length) {
    const message = messages[index]
    if (message.role !== 'tool') {
      runs.push({ kind: 'message', message })
      index += 1
      continue
    }
    const toolMessages: ChatMessage[] = []
    const key = `tools-${message.id}`
    while (index < messages.length && messages[index].role === 'tool') {
      toolMessages.push(messages[index])
      index += 1
    }
    runs.push({ kind: 'tools', key, messages: toolMessages })
  }
  return runs
}

function ToolMessageGroup({ messages }: { messages: ChatMessage[] }) {
  const isSingle = messages.length === 1
  const names = messages.map((message) => message.toolName ?? 'tool')
  const uniqueNames = unique(names)
  const summary = isSingle
    ? (messages[0]?.content ?? '').replace(/\s+/g, ' ').trim()
    : uniqueNames.join(' · ')
  const firstTime = messages[0]?.createdAt

  return (
    <Collapsible className="mx-auto max-w-3xl overflow-hidden rounded-lg border border-neutral-800/80 bg-neutral-900/40">
      <CollapsibleTrigger className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[11px] text-neutral-400 transition-colors hover:bg-neutral-900 hover:text-neutral-300">
        <Wrench className="size-3 shrink-0 text-neutral-500" />
        <span className="shrink-0 font-medium text-neutral-300">
          {isSingle ? names[0] : `工具调用 · ${messages.length}`}
        </span>
        <span className="min-w-0 flex-1 truncate font-mono text-[10px] text-neutral-600">
          {summary || '无参数'}
        </span>
        {firstTime ? (
          <span className="shrink-0 font-mono text-[10px] text-neutral-600">
            {formatMessageTime(firstTime)}
          </span>
        ) : null}
        <ChevronRight className="size-3.5 shrink-0 text-neutral-600 transition-transform data-[state=open]:rotate-90" />
      </CollapsibleTrigger>
      <CollapsibleContent className="space-y-1.5 border-t border-neutral-800/80 p-2">
        {messages.map((message) => (
          <div
            key={message.id}
            className="rounded-md bg-neutral-950/60 px-2.5 py-2"
          >
            <div className="flex items-center gap-1.5 text-[10px] font-medium text-amber-300/80">
              <Wrench className="size-3" />
              {message.toolName ?? 'tool'}
            </div>
            <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-words font-mono text-[10px] leading-5 text-neutral-400">
              {message.content || '（无参数）'}
            </pre>
          </div>
        ))}
      </CollapsibleContent>
    </Collapsible>
  )
}

function RunMessageItem({ message }: { message: ChatMessage }) {
  const isUser = message.role === 'user'

  return (
    <div className={isUser ? 'flex justify-end' : 'flex justify-start'}>
      <div
        className={
          isUser
            ? 'max-w-[85%] rounded-xl bg-neutral-100 px-3 py-2 text-neutral-950'
            : 'max-w-[85%] rounded-xl border border-neutral-800 bg-neutral-900 px-3 py-2 text-neutral-300'
        }
      >
        <div
          className={
            isUser
              ? 'mb-0.5 flex items-center justify-end gap-2 text-[10px] font-medium text-neutral-600'
              : 'mb-0.5 flex items-center gap-2 text-[10px] font-medium text-neutral-500'
          }
        >
          <span>
            {isUser ? '你' : message.role === 'system' ? 'System' : 'Assistant'}
          </span>
          {message.createdAt ? (
            <span
              className={
                isUser
                  ? 'font-mono font-normal text-neutral-500'
                  : 'font-mono font-normal text-neutral-600'
              }
            >
              {formatMessageTime(message.createdAt)}
            </span>
          ) : null}
        </div>
        {message.attachments && message.attachments.length > 0 ? (
          <div className={isUser ? 'mb-1 flex flex-wrap justify-end gap-1' : 'mb-1 flex flex-wrap gap-1'}>
            {message.attachments.map((name) => (
              <span
                key={name}
                className={
                  isUser
                    ? 'inline-flex max-w-[240px] items-center gap-1 rounded border border-neutral-300 bg-neutral-200 px-1.5 py-0.5 text-[10px] text-neutral-700'
                    : 'inline-flex max-w-[240px] items-center gap-1 rounded border border-neutral-800 bg-neutral-950 px-1.5 py-0.5 text-[10px] text-neutral-400'
                }
              >
                <Paperclip className="size-2.5 shrink-0" />
                <span className="truncate">{name}</span>
              </span>
            ))}
          </div>
        ) : null}
        {isUser ? (
          <p className="whitespace-pre-wrap break-words text-xs leading-5">
            {message.content || '（空消息）'}
          </p>
        ) : (
          <MarkdownContent content={message.content || '（空消息）'} />
        )}
      </div>
    </div>
  )
}

function LegendDot({ className, label }: { className: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1">
      <span className={`inline-block size-2 rounded-full ${className}`} />
      {label}
    </span>
  )
}

function describeThreadError(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.status === 404) return '后端无此 Agent。'
    if (error.status === 409 || error.code === 'RUNTIME_UNAVAILABLE') {
      return '需要先发布版本并启动运行时，才能开始 Run Chat。'
    }
  }
  return getErrorMessage(error)
}

function describeInterrupt(value: unknown): InterruptInfo | null {
  if (value === null || value === undefined) return null
  const record = isRecord(value) ? value : null
  return {
    question:
      record && typeof record.question === 'string'
        ? record.question
        : undefined,
    action:
      record && typeof record.action === 'string' ? record.action : undefined,
    amount:
      record && (typeof record.amount === 'string' || typeof record.amount === 'number')
        ? String(record.amount)
        : undefined,
    json: stringifyUnknown(value),
  }
}

function splitAttachmentManifest(content: string): {
  content: string
  attachments: string[]
} {
  const marker = '\n\n用户上传了附件（只读'
  const index = content.indexOf(marker)
  if (index === -1) return { content, attachments: [] }
  const tail = content.slice(index)
  const attachments = [...tail.matchAll(/^- (.+?) \([^\n]+\)$/gm)].map(
    (match) => match[1].trim(),
  )
  return { content: content.slice(0, index).trim(), attachments }
}

function parseIncomingMessage(chunk: unknown): ParsedMessage | null {
  let value = chunk
  if (Array.isArray(value)) value = value[0]
  if (typeof value === 'string') {
    return { role: 'assistant', content: value, toolCalls: [] }
  }
  if (!isRecord(value)) return null

  const id = typeof value.id === 'string' ? value.id : undefined
  const rawRole =
    typeof value.role === 'string'
      ? value.role
      : typeof value.type === 'string'
        ? value.type
        : undefined
  const role = normalizeRole(rawRole)
  const rawContent = extractText(value.content)
  const { content, attachments } =
    role === 'user'
      ? splitAttachmentManifest(rawContent)
      : { content: rawContent, attachments: [] }
  const toolName = typeof value.name === 'string' ? value.name : undefined
  const toolCalls = parseToolCalls(value.tool_calls)
  const createdAt = extractCreatedAt(value)

  return { id, role, content, createdAt, toolName, toolCalls, attachments }
}

function extractCreatedAt(value: Record<string, unknown>): string | undefined {
  const direct = value.created_at ?? value.createdAt
  if (typeof direct === 'string' && direct) return direct
  for (const key of ['response_metadata', 'additional_kwargs', 'metadata']) {
    const nested = value[key]
    if (!isRecord(nested)) continue
    const timestamp = nested.created_at ?? nested.createdAt
    if (typeof timestamp === 'string' && timestamp) return timestamp
  }
  return undefined
}

function normalizeRole(raw: string | undefined): ChatRole {
  const value = (raw ?? '').toLowerCase()
  if (value.includes('human') || value.includes('user')) return 'user'
  if (value.includes('tool')) return 'tool'
  if (value.includes('system')) return 'system'
  return 'assistant'
}

function extractText(value: unknown): string {
  if (typeof value === 'string') return value
  if (Array.isArray(value)) return value.map(extractText).join('')
  if (isRecord(value)) {
    if (typeof value.text === 'string') return value.text
    if (typeof value.content === 'string') return value.content
    if (typeof value.value === 'string') return value.value
    if (Array.isArray(value.content)) return extractText(value.content)
  }
  return ''
}

function parseToolCalls(value: unknown): ToolCall[] {
  if (!Array.isArray(value)) return []
  return value.map((call, index) => {
    const record = isRecord(call) ? call : null
    const fn = record && isRecord(record.function) ? record.function : null
    const name =
      fn && typeof fn.name === 'string'
        ? fn.name
        : record && typeof record.name === 'string'
          ? record.name
          : `tool_${index + 1}`
    const args =
      fn && 'arguments' in fn
        ? fn.arguments
        : record && 'args' in record
          ? record.args
          : {}
    return {
      name,
      args: typeof args === 'string' ? args : stringifyUnknown(args),
    }
  })
}

function mergeChatMessage(
  list: ChatMessage[],
  incoming: ChatMessage,
): ChatMessage[] {
  const index = list.findIndex((message) => message.id === incoming.id)
  if (index === -1) return [...list, incoming]

  if (incoming.role === 'tool') return list

  const existing = list[index]
  const content = !incoming.content
    ? existing.content
    : incoming.content.startsWith(existing.content)
      ? incoming.content
      : existing.content + incoming.content

  const next = [...list]
  next[index] = {
    ...existing,
    ...incoming,
    content,
    createdAt: existing.createdAt ?? incoming.createdAt,
  }
  return next
}

function collectTasks(data: unknown): unknown[] {
  if (Array.isArray(data)) return data
  if (!isRecord(data)) return []
  if (Array.isArray(data.tasks)) return data.tasks
  if (typeof data.name === 'string' || typeof data.id === 'string') return [data]
  return Object.values(data)
}

function parseTask(value: unknown): TaskNode | null {
  if (!isRecord(value)) return null
  const name =
    typeof value.name === 'string'
      ? value.name
      : typeof value.id === 'string'
        ? value.id
        : ''
  const namespace =
    typeof value.namespace === 'string' ? value.namespace : ''
  let status =
    typeof value.status === 'string' ? value.status.toLowerCase() : ''
  if (!status) {
    if (value.error) status = 'failed'
    else if ('result' in value) status = 'completed'
    else if ('input' in value) status = 'running'
  }
  if (!name || !status) return null

  let errorMessage: string | undefined
  if (typeof value.error === 'string') {
    errorMessage = value.error
  } else if (isRecord(value.error) && typeof value.error.message === 'string') {
    errorMessage = value.error.message
  }

  return {
    key: namespace ? `${namespace}:${name}` : name,
    status,
    errorMessage,
  }
}

function nodeMatches(left: string, right: string): boolean {
  return (
    left === right ||
    left.endsWith(`:${right}`) ||
    right.endsWith(`:${left}`)
  )
}

function looksLikeModelError(message: string): boolean {
  return /ollama|api[\s_-]?key|model.*(未|not|missing|required)|llm|responseerror|execution failed|unauthorized|401/i.test(
    message,
  )
}

function isAbortError(error: unknown): boolean {
  return (
    (error instanceof DOMException && error.name === 'AbortError') ||
    (error instanceof Error && error.name === 'AbortError')
  )
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function mainGraph(graph: GraphJSON): GraphJSON {
  const nodes = graph.nodes.filter((node) => !node.parent)
  const ids = new Set(nodes.map((node) => node.id))
  return {
    nodes,
    edges: graph.edges.filter(
      (edge) => ids.has(edge.source) && ids.has(edge.target),
    ),
    subgraphs: graph.subgraphs,
  }
}

function stringifyUnknown(value: unknown): string {
  if (typeof value === 'string') return value
  try {
    return JSON.stringify(value, null, 2) ?? String(value)
  } catch {
    return String(value)
  }
}

function unique(values: string[]): string[] {
  return Array.from(new Set(values))
}
