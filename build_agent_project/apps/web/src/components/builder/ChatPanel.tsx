import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from 'react'
import {
  AlertTriangle,
  Bot,
  ChevronRight,
  GitBranch,
  History,
  MessageSquare,
  Paperclip,
  Plus,
  RotateCw,
  Send,
  Square,
  Trash2,
  Undo2,
  User,
  Wrench,
} from 'lucide-react'
import type { BuilderMessage } from '@shared/types'
import {
  branchSessionFromMessage,
  BuilderRequestError,
  cancelBuilder,
  createSession,
  deleteBuilderSessions,
  getSessionDetail,
  listSessions,
  revertMessageCode,
  streamBuilderMessage,
  type BuilderDoneData,
  type BuilderSelfTestData,
  type BuilderSessionInfo,
  type BuilderStream,
  type BuilderStreamEvent,
  type BuilderToolData,
  type BuilderUsageData,
  type DraftDiff,
} from '@/api/builder'
import { uploadAttachments, type PendingAttachment } from '@/api/attachments'
import { getErrorMessage } from '@/api/client'
import { AttachmentPicker } from '@/components/chat/AttachmentPicker'
import { MarkdownContent } from '@/components/chat/MarkdownContent'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { formatDateTime, formatMessageTime } from '@/lib/format'
import { cn } from '@/lib/utils'

import {
  useBuilderChat,
  type BuilderToolEvent,
  type ChatMessage,
} from './chatStore'

interface ChatPanelProps {
  agentId?: string
  onDraftChanged: (diff: DraftDiff | null) => void
  onTestIntent?: () => void
  injectedMessage?: { id: number; content: string } | null
  onSelfTest?: (payload: BuilderSelfTestData) => void
}

let localSeq = 0

function nextLocalMessageId(prefix: string): string {
  localSeq += 1
  return `local-${prefix}-${Date.now()}-${localSeq}`
}

export function ChatPanel({
  agentId,
  onDraftChanged,
  onTestIntent,
  injectedMessage,
  onSelfTest,
}: ChatPanelProps) {
  const lastInjectedRef = useRef<number | null>(null)
  const { store, state } = useBuilderChat(agentId)
  const session = state.session
  const messages = state.messages
  const sending = state.sending
  const stopping = state.stopping
  const streamError = state.streamError
  const notice = state.notice
  const sessionLoading = Boolean(agentId) && state.loading && !state.loaded
  const sessionError =
    state.error ?? (agentId ? null : '缺少 Agent ID')

  const [draft, setDraft] = useState('')
  const [sessionReloadToken, setSessionReloadToken] = useState(0)
  const [sessions, setSessions] = useState<BuilderSessionInfo[]>([])
  const [sessionsLoading, setSessionsLoading] = useState(false)
  const [creatingSession, setCreatingSession] = useState(false)
  const [deletingSession, setDeletingSession] = useState(false)
  const [pendingAttachments, setPendingAttachments] = useState<PendingAttachment[]>([])
  const [uploading, setUploading] = useState(false)
  const [revertingId, setRevertingId] = useState<string | null>(null)
  const [branchingId, setBranchingId] = useState<string | null>(null)

  const listRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (!agentId || !store) return
    const snapshot = store.getSnapshot()
    // 正在生成时不要用后端历史覆盖实时消息；回到页面直接显示内存里的进度。
    if (snapshot.loading || snapshot.sending) return

    store.set({ loading: true, error: null })
    setSessionsLoading(true)
    void (async () => {
      try {
        const page = await listSessions(agentId, { limit: 100 })
        let items = page.items
        const currentId = store.getSnapshot().session?.id
        let target = currentId
          ? items.find((item) => item.id === currentId)
          : undefined
        if (!target) target = items[0]
        if (!target) {
          target = await createSession(agentId, { title: 'Builder Chat' })
          items = [target, ...items]
        }
        setSessions(items)
        store.set({ session: target })

        const detail = await getSessionDetail(target.id)
        if (store.getSnapshot().sending) {
          store.set({ session: detail.session, loading: false, loaded: true })
          return
        }
        store.set({
          session: detail.session,
          messages: mapHistory(detail.messages),
          loading: false,
          loaded: true,
          error: null,
        })
        setSessions((prev) =>
          prev.map((item) =>
            item.id === detail.session.id ? detail.session : item,
          ),
        )
      } catch (err: unknown) {
        store.set({ error: builderErrorMessage(err), loading: false })
      } finally {
        setSessionsLoading(false)
      }
    })()
  }, [agentId, store, sessionReloadToken])

  // 离开页面期间完成的 diff / 自测结果，回来后补交给父组件。
  useEffect(() => {
    if (!store) return
    const snapshot = store.getSnapshot()
    if (snapshot.lastDiff) onDraftChanged(snapshot.lastDiff)
    if (snapshot.lastSelfTest && onSelfTest) onSelfTest(snapshot.lastSelfTest)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agentId, store])

  useEffect(() => {
    const list = listRef.current
    if (list) list.scrollTop = list.scrollHeight
  }, [messages, sending])

  function ensureAssistant(id: string) {
    if (!store) return
    store.updateMessages((prev) => {
      if (prev.some((message) => message.id === id)) return prev
      return [
        ...prev,
        {
          id,
          role: 'assistant',
          content: '',
          createdAt: new Date().toISOString(),
          streaming: true,
        },
      ]
    })
  }

  function handleEvent(event: BuilderStreamEvent): boolean {
    if (!store) return false
    switch (event.event) {
      case 'metadata': {
        const data = isRecord(event.data) ? event.data : null
        const messageId =
          data && typeof data.message_id === 'string'
            ? data.message_id
            : null
        if (messageId) {
          store.set({ assistantId: messageId })
          ensureAssistant(messageId)
        }
        const userId =
          data && typeof data.user_message_id === 'string'
            ? data.user_message_id
            : null
        if (userId) {
          // 把本地临时用户消息 id 换成后端持久化 id，后续可按消息分支/定位
          store.updateMessages((prev) => {
            for (let index = prev.length - 1; index >= 0; index -= 1) {
              const item = prev[index]
              if (item.role === 'user' && item.id.startsWith('local-')) {
                const next = [...prev]
                next[index] = { ...item, id: userId }
                return next
              }
            }
            return prev
          })
        }
        return true
      }
      case 'text': {
        const data = isRecord(event.data) ? event.data : null
        const delta =
          data && typeof data.delta === 'string' ? data.delta : ''
        if (!delta) return true
        const current = store.getSnapshot().assistantId
        const id =
          current ??
          `assistant-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
        store.set({ assistantId: id })
        ensureAssistant(id)
        store.updateMessages((prev) =>
          updateMessage(prev, id, (message) => ({
            ...message,
            content: message.content + delta,
            streaming: true,
          })),
        )
        return true
      }
      case 'tool': {
        const tool = parseToolData(event.data)
        if (!tool) return true
        const id =
          store.getSnapshot().assistantId ?? nextLocalMessageId('assistant')
        store.set({ assistantId: id })
        ensureAssistant(id)
        store.updateMessages((prev) =>
          updateMessage(prev, id, (message) => ({
            ...message,
            tools: [...(message.tools ?? []), tool],
          })),
        )
        return true
      }
      case 'self_test': {
        const data = isRecord(event.data) ? (event.data as BuilderSelfTestData) : null
        if (data) {
          store.set({ lastSelfTest: data })
          onSelfTest?.(data)
        }
        return true
      }
      case 'usage': {
        const usage = parseUsageData(event.data)
        if (!usage) return true
        const id = store.getSnapshot().assistantId
        if (!id) return true
        store.updateMessages((prev) =>
          updateMessage(prev, id, (message) => ({ ...message, usage })),
        )
        return true
      }
      case 'error': {
        const data = isRecord(event.data) ? event.data : null
        const code =
          data && typeof data.code === 'string' ? data.code : 'BUILDER_ERROR'
        const message =
          data && typeof data.message === 'string'
            ? data.message
            : 'Builder 运行失败'
        store.set({ streamError: streamErrorMessage(code, message) })
        markAssistantDone()
        return false
      }
      case 'done': {
        const data = parseDoneData(event.data)
        const diff = parseDraftDiff(data?.diff)
        store.set({ lastDiff: diff })
        if (data?.error) store.set({ streamError: data.error })
        const currentAssistantId = store.getSnapshot().assistantId
        if (currentAssistantId) {
          const completedAt = data?.completed_at ?? new Date().toISOString()
          const codeChanged = Boolean(data?.code_changed)
          store.updateMessages((prev) =>
            updateMessage(prev, currentAssistantId, (message) => ({
              ...message,
              createdAt: completedAt,
              ...(codeChanged ? { codeChanged: true } : {}),
            })),
          )
        }
        markAssistantDone()
        if (data?.external_session_id) {
          const current = store.getSnapshot().session
          if (current) {
            store.set({
              session: {
                ...current,
                external_session_id: data.external_session_id ?? null,
              },
            })
          }
        }
        onDraftChanged(diff)
        return false
      }
      default:
        return true
    }
  }

  async function cancelActiveStream() {
    if (!store) return
    const snapshot = store.getSnapshot()
    if (!snapshot.sending) return
    markAssistantDone()
    snapshot.stream?.cancel()
    if (snapshot.session) {
      try {
        await cancelBuilder(snapshot.session.id)
      } catch {
        // 停止失败不影响切换会话
      }
    }
    store.set({ stream: null, sending: false, stopping: false, assistantId: null })
  }

  async function openSession(target: BuilderSessionInfo) {
    if (!store) return
    const snapshot = store.getSnapshot()
    if (
      snapshot.session?.id === target.id &&
      snapshot.loaded &&
      !snapshot.loading
    ) {
      return
    }
    if (snapshot.sending) await cancelActiveStream()
    store.set({
      session: target,
      loading: true,
      loaded: false,
      error: null,
      messages: [],
      streamError: null,
      notice: null,
      assistantId: null,
      lastDiff: null,
      lastSelfTest: null,
    })
    try {
      const detail = await getSessionDetail(target.id)
      if (store.getSnapshot().session?.id !== target.id) return
      store.set({
        session: detail.session,
        messages: mapHistory(detail.messages),
        loading: false,
        loaded: true,
        error: null,
      })
      setSessions((prev) =>
        prev.map((item) =>
          item.id === detail.session.id ? detail.session : item,
        ),
      )
    } catch (err: unknown) {
      if (store.getSnapshot().session?.id !== target.id) return
      store.set({
        error: builderErrorMessage(err),
        loading: false,
        loaded: false,
      })
    }
  }

  async function handleNewSession() {
    if (!agentId || !store || creatingSession) return
    const snapshot = store.getSnapshot()
    if (
      snapshot.session &&
      snapshot.loaded &&
      snapshot.messages.length === 0 &&
      !snapshot.sending
    ) {
      return
    }
    setCreatingSession(true)
    try {
      if (snapshot.sending) await cancelActiveStream()
      const created = await createSession(agentId, { title: '' })
      setSessions((prev) => [created, ...prev])
      store.set({
        session: created,
        loading: false,
        loaded: true,
        error: null,
        messages: [],
        streamError: null,
        notice: null,
        assistantId: null,
        lastDiff: null,
        lastSelfTest: null,
      })
    } catch (err: unknown) {
      store.set({ streamError: builderErrorMessage(err) })
    } finally {
      setCreatingSession(false)
    }
  }

  async function handleDeleteSession(sessionIds: string[]) {
    if (!store || sessionIds.length === 0 || deletingSession) return
    const title =
      sessionIds.length === 1 && session
        ? sessionTitle(session)
        : `选中的 ${sessionIds.length} 个会话`
    if (!window.confirm(`确定删除${title}吗？此操作不可恢复。`)) return
    setDeletingSession(true)
    try {
      const snapshot = store.getSnapshot()
      if (snapshot.sending && snapshot.session && sessionIds.includes(snapshot.session.id)) {
        await cancelActiveStream()
      }
      const response = await deleteBuilderSessions(sessionIds)
      const deleted = new Set(response.deleted)
      let remaining = sessions.filter((item) => !deleted.has(item.id))
      setSessions(remaining)
      const current = store.getSnapshot().session
      if (current && deleted.has(current.id)) {
        let next = remaining[0]
        if (!next && agentId) {
          next = await createSession(agentId, { title: '' })
          remaining = [next]
          setSessions(remaining)
        }
        if (next) {
          await openSession(next)
        } else {
          store.reset()
        }
      }
    } catch (err: unknown) {
      store.set({ streamError: builderErrorMessage(err) })
    } finally {
      setDeletingSession(false)
    }
  }

  async function sendMessage(contentOverride?: string) {
    if (!store) return
    const snapshot = store.getSnapshot()
    const rawContent = (contentOverride ?? draft).trim()
    if ((!rawContent && pendingAttachments.length === 0) || snapshot.sending) return
    const content = rawContent || '请阅读附件并说明内容。'

    if (onTestIntent && /^(测一下|测试一下|测试|验收|跑一下|帮我测一下|测测)[。.!！\s]*$/.test(content)) {
      setDraft('')
      onTestIntent()
      return
    }
    if (!snapshot.session) return
    const sessionId = snapshot.session.id
    if (isDefaultSessionTitle(snapshot.session.title) && content) {
      const title = content.replace(/\s+/g, ' ').trim().slice(0, 60)
      if (title) {
        const updated = { ...snapshot.session, title }
        store.set({ session: updated })
        setSessions((prev) =>
          prev.map((item) => (item.id === updated.id ? updated : item)),
        )
      }
    }

    const files = pendingAttachments
    store.set({ streamError: null, notice: null })
    let attachmentIds: string[] = []
    if (files.length > 0) {
      setUploading(true)
      try {
        const uploaded = await uploadAttachments(agentId ?? '', files)
        attachmentIds = [uploaded.id]
      } catch (err: unknown) {
        store.set({ streamError: getErrorMessage(err) })
        return
      } finally {
        setUploading(false)
      }
    }

    setDraft('')
    setPendingAttachments([])
    store.set({ sending: true, assistantId: null })
    store.updateMessages((prev) => [
      ...prev,
      {
        id: nextLocalMessageId('user'),
        role: 'user',
        content,
        createdAt: new Date().toISOString(),
        attachments: files.map((item) => item.path),
      },
    ])

    const stream = streamBuilderMessage(sessionId, content, attachmentIds)
    store.set({ stream })

    try {
      for await (const event of stream.events) {
        if (!handleEvent(event)) {
          stream.cancel()
          break
        }
      }
    } catch (err: unknown) {
      if (!isAbortError(err)) {
        store.set({ streamError: builderErrorMessage(err) })
      }
    } finally {
      if (store.getSnapshot().stream === stream) store.set({ stream: null })
      store.set({ sending: false })
      markAssistantDone()
    }
  }

  function markAssistantDone() {
    if (!store) return
    const id = store.getSnapshot().assistantId
    if (!id) return
    store.updateMessages((prev) =>
      updateMessage(prev, id, (message) => ({
        ...message,
        streaming: false,
      })),
    )
  }

  async function stopGeneration() {
    if (!store) return
    const snapshot = store.getSnapshot()
    if (!snapshot.session || snapshot.stopping) return

    store.set({ stopping: true, streamError: null, notice: null })

    try {
      const result = await cancelBuilder(snapshot.session.id)
      store.set({
        notice: result.cancelled
          ? '已请求停止'
          : '已请求停止（当前轮次可能已经完成）',
      })
    } catch (err: unknown) {
      store.set({ streamError: builderErrorMessage(err) })
    } finally {
      store.getSnapshot().stream?.cancel()
      store.set({ stream: null, sending: false, stopping: false })
      markAssistantDone()
    }
  }

  async function handleRevertCode(message: ChatMessage) {
    if (!store || !session || revertingId || sending) return
    if (!window.confirm('撤回这条消息产生的代码改动？')) return
    setRevertingId(message.id)
    store.set({ streamError: null, notice: null })
    try {
      const diff = await revertMessageCode(session.id, message.id)
      store.updateMessages((prev) =>
        updateMessage(prev, message.id, (item) => ({
          ...item,
          codeChanged: false,
        })),
      )
      store.set({ lastDiff: diff, notice: '已撤回这条消息的代码改动' })
      onDraftChanged(diff)
    } catch (err: unknown) {
      store.set({ streamError: builderErrorMessage(err) })
    } finally {
      setRevertingId(null)
    }
  }

  async function handleBranchFromMessage(message: ChatMessage) {
    if (!store || !session || branchingId || sending) return
    setBranchingId(message.id)
    store.set({ streamError: null, notice: null })
    try {
      const detail = await branchSessionFromMessage(session.id, message.id)
      setSessions((prev) => [detail.session, ...prev])
      store.set({
        session: detail.session,
        loading: false,
        loaded: true,
        error: null,
        messages: mapHistory(detail.messages),
        streamError: null,
        notice: '已从这条消息创建新对话',
        assistantId: null,
        lastDiff: null,
        lastSelfTest: null,
      })
    } catch (err: unknown) {
      store.set({ streamError: builderErrorMessage(err) })
    } finally {
      setBranchingId(null)
    }
  }

  useEffect(() => {
    if (!injectedMessage || !session) return
    if (lastInjectedRef.current === injectedMessage.id) return
    lastInjectedRef.current = injectedMessage.id
    void sendMessage(injectedMessage.content)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [injectedMessage, session])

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

  const hasStreamingMessage = messages.some((message) => message.streaming)

  return (
    <section className="flex min-h-[520px] flex-col overflow-hidden rounded-xl border border-neutral-800 bg-neutral-900/30 xl:min-h-0">
      <div className="flex items-center justify-between border-b border-neutral-800 px-4 py-3">
        <div className="flex items-center gap-2">
          <MessageSquare className="size-4 text-neutral-400" />
          <h2 className="text-sm font-medium text-neutral-200">Chat</h2>
        </div>
        <div className="flex items-center gap-2">
          {sending ? (
            <Button
              variant="outline"
              size="sm"
              onClick={() => void stopGeneration()}
              disabled={stopping}
              title="停止当前 Builder 运行"
            >
              {stopping ? (
                <RotateCw className="size-3 animate-spin" />
              ) : (
                <Square className="size-3 fill-current" />
              )}
              {stopping ? '停止中…' : '停止'}
            </Button>
          ) : null}
          <Badge variant={session ? 'success' : 'secondary'}>
            {sessionLoading
              ? '连接中'
              : session
                ? 'OpenCode 会话'
                : '未连接'}
          </Badge>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-2 border-b border-neutral-800 bg-neutral-950/30 px-3 py-2">
        <History className="size-3.5 shrink-0 text-neutral-500" />
        <select
          value={session?.id ?? ''}
          onChange={(event) => {
            const next = sessions.find(
              (item) => item.id === event.target.value,
            )
            if (next) void openSession(next)
          }}
          disabled={sessionsLoading || sessions.length === 0 || sending || creatingSession}
          aria-label="选择 Builder 会话"
          title={session ? sessionTitle(session) : '选择会话'}
          className="min-w-0 flex-1 rounded-md border border-neutral-800 bg-neutral-900 px-2 py-1.5 text-xs text-neutral-200 outline-none focus:border-neutral-700 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {sessions.length === 0 ? (
            <option value="">
              {sessionsLoading ? '正在加载会话…' : '暂无会话'}
            </option>
          ) : (
            sessions.map((item) => (
              <option key={item.id} value={item.id}>
                {sessionTitle(item)} · {formatDateTime(item.created_at)}
              </option>
            ))
          )}
        </select>
        <Button
          variant="outline"
          size="sm"
          onClick={() => void handleNewSession()}
          disabled={creatingSession || sending}
          title="开启一个新的 Builder 会话"
        >
          {creatingSession ? (
            <RotateCw className="size-3.5 animate-spin" />
          ) : (
            <Plus className="size-3.5" />
          )}
          新会话
        </Button>
        {session ? (
          <Button
            variant="outline"
            size="sm"
            onClick={() => void handleDeleteSession([session.id])}
            disabled={deletingSession || sending}
            aria-label="删除当前会话"
            title="删除当前会话"
            className="px-2 text-red-300 hover:border-red-900/70 hover:text-red-200"
          >
            {deletingSession ? (
              <RotateCw className="size-3.5 animate-spin" />
            ) : (
              <Trash2 className="size-3.5" />
            )}
          </Button>
        ) : null}
      </div>

      {session?.progress ? (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-neutral-800 bg-neutral-950/40 px-4 py-2 text-[10px] text-neutral-500">
          <span className="inline-flex items-center gap-1">
            <span className="size-1.5 rounded-full bg-emerald-400" />
            阶段：{session.progress.phase ?? 'unknown'}
          </span>
          <span className="truncate" title={session.progress.last_handoff}>
            上次交接：{session.progress.last_handoff || '—'}
          </span>
          <span className="truncate" title={session.progress.next}>
            下一步：{session.progress.next || '—'}
          </span>
        </div>
      ) : null}

      <div
        ref={listRef}
        className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4"
        aria-live="polite"
      >
        {sessionError ? (
          <div className="mx-auto max-w-md rounded-lg border border-red-900/40 bg-red-950/10 p-3 text-center">
            <p className="text-xs leading-5 text-red-300">{sessionError}</p>
            <Button
              variant="outline"
              size="sm"
              className="mt-2"
              onClick={() => setSessionReloadToken((token) => token + 1)}
            >
              <RotateCw className="size-3.5" />
              重试
            </Button>
          </div>
        ) : sessionLoading ? (
          <div className="flex h-full items-center justify-center gap-2 text-xs text-neutral-500">
            <RotateCw className="size-4 animate-spin" />
            正在加载 Builder 会话…
          </div>
        ) : messages.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center gap-4 px-6 text-center">
            <div className="flex size-12 items-center justify-center rounded-2xl border border-neutral-800 bg-neutral-900">
              <Bot className="size-6 text-emerald-400" />
            </div>
            <div className="space-y-1.5">
              <p className="text-sm font-medium text-neutral-200">
                开始与 Builder 对话
              </p>
              <p className="mx-auto max-w-xs text-xs leading-5 text-neutral-500">
                直接描述需求或代码修改。Builder 会在真实 workspace 中读写文件，并在结束后给出 diff。
              </p>
            </div>
            <div className="flex flex-wrap justify-center gap-1.5">
              {['看看代码结构', '修改工具实现', '解释构建报错'].map((hint) => (
                <span
                  key={hint}
                  className="rounded-full border border-neutral-800 px-2.5 py-1 text-[11px] text-neutral-500"
                >
                  {hint}
                </span>
              ))}
            </div>
          </div>
        ) : (
          messages.map((message) => (
            <MessageItem
              key={message.id}
              message={message}
              disabled={sending}
              reverting={revertingId === message.id}
              branching={branchingId === message.id}
              onRevertCode={() => void handleRevertCode(message)}
              onBranch={() => void handleBranchFromMessage(message)}
            />
          ))
        )}

        {sending && !hasStreamingMessage ? <StreamingBubble /> : null}
      </div>

      {streamError ? (
        <div className="border-t border-red-900/40 bg-red-950/10 px-4 py-2">
          <div className="flex items-start gap-2">
            <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-red-400" />
            <p className="break-words text-[11px] leading-5 text-red-300">
              {streamError}
            </p>
          </div>
        </div>
      ) : null}

      {notice ? (
        <div className="border-t border-neutral-800 px-4 py-2 text-[11px] text-neutral-400">
          {notice}
        </div>
      ) : null}

      <form className="border-t border-neutral-800 p-3" onSubmit={handleSubmit}>
        <div className="rounded-lg border border-neutral-800 bg-neutral-950/70 p-2 focus-within:border-neutral-700">
          <textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={handleKeyDown}
            rows={3}
            disabled={!session || sending || uploading}
            placeholder="描述需求，或要求 Builder 修改代码…"
            className="w-full resize-none bg-transparent px-1 py-1 text-sm text-neutral-100 outline-none placeholder:text-neutral-600 disabled:cursor-not-allowed disabled:opacity-50"
            aria-label="Builder 消息"
          />
          <AttachmentPicker
            pending={pendingAttachments}
            onChange={setPendingAttachments}
            disabled={!session || sending || uploading}
            className="mt-1 border-t border-neutral-800/60 pt-1.5"
          />
          <div className="mt-1 flex items-center justify-between gap-2">
            <span className="truncate font-mono text-[10px] text-neutral-600">
              {session ? `session ${session.id}` : '等待会话…'}
            </span>
            {sending ? (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => void stopGeneration()}
                disabled={stopping}
              >
                {stopping ? (
                  <RotateCw className="size-3 animate-spin" />
                ) : (
                  <Square className="size-3 fill-current" />
                )}
                {stopping ? '停止中…' : '停止'}
              </Button>
            ) : (
              <Button
                type="submit"
                size="sm"
                disabled={(!draft.trim() && pendingAttachments.length === 0) || !session || uploading}
              >
                <Send className="size-3.5" />
                {uploading ? '上传中…' : '发送'}
              </Button>
            )}
          </div>
        </div>
      </form>
    </section>
  )
}

function MessageItem({
  message,
  disabled,
  reverting,
  branching,
  onRevertCode,
  onBranch,
}: {
  message: ChatMessage
  disabled?: boolean
  reverting?: boolean
  branching?: boolean
  onRevertCode?: () => void
  onBranch?: () => void
}) {
  if (message.role === 'tool') {
    return (
      <div className="rounded-lg border border-neutral-800 bg-neutral-950/60 px-3 py-2.5">
        <div className="flex items-center gap-2 text-[11px] font-medium text-amber-300/90">
          <Wrench className="size-3.5" />
          tool
        </div>
        <p className="mt-1 whitespace-pre-wrap font-mono text-[11px] leading-5 text-neutral-400">
          {message.content}
        </p>
      </div>
    )
  }

  const isUser = message.role === 'user'

  return (
    <div className={cn('flex gap-2.5', isUser && 'flex-row-reverse')}>
      <div
        className={cn(
          'flex size-7 shrink-0 items-center justify-center rounded-md border',
          isUser
            ? 'border-neutral-700 bg-neutral-800'
            : 'border-neutral-800 bg-neutral-900',
        )}
      >
        {isUser ? (
          <User className="size-3.5 text-neutral-300" />
        ) : (
          <Bot className="size-3.5 text-emerald-400" />
        )}
      </div>
      <div
        className={cn(
          'max-w-[88%] min-w-0 rounded-lg px-3 py-2 text-xs leading-5',
          isUser
            ? 'bg-neutral-100 text-neutral-950'
            : 'border border-neutral-800 bg-neutral-900 text-neutral-300',
        )}
      >
        <div
          className={cn(
            'mb-0.5 flex items-center gap-2 text-[10px] font-medium',
            isUser ? 'justify-end text-neutral-600' : 'text-neutral-500',
          )}
        >
          <span>{isUser ? '你' : 'Builder'}</span>
          <MessageTime
            value={message.createdAt}
            streaming={Boolean(message.streaming) && !isUser}
            isUser={isUser}
          />
        </div>

        {message.attachments && message.attachments.length > 0 ? (
          <div className={cn('mb-1 flex flex-wrap gap-1', isUser && 'justify-end')}>
            {message.attachments.map((name) => (
              <span
                key={name}
                className={cn(
                  'inline-flex max-w-[240px] items-center gap-1 rounded border px-1.5 py-0.5 text-[10px]',
                  isUser
                    ? 'border-neutral-300 bg-neutral-200 text-neutral-700'
                    : 'border-neutral-800 bg-neutral-950 text-neutral-400',
                )}
              >
                <Paperclip className="size-2.5 shrink-0" />
                <span className="truncate">{name}</span>
              </span>
            ))}
          </div>
        ) : null}

        {message.content ? (
          isUser ? (
            <p className="whitespace-pre-wrap break-words">{message.content}</p>
          ) : (
            <MarkdownContent content={message.content} />
          )
        ) : message.streaming ? (
          <p className="flex items-center gap-1.5 text-neutral-500">
            <span className="inline-block h-3.5 w-1.5 animate-pulse bg-neutral-400" />
            正在生成…
          </p>
        ) : (
          <p className="text-neutral-600">（无文本输出）</p>
        )}

        {message.tools && message.tools.length > 0 ? (
          <ToolGroup
            messageId={message.id}
            tools={message.tools}
            streaming={message.streaming}
          />
        ) : null}

        {message.usage ? (
          <p
            className="mt-1.5 border-t border-neutral-800 pt-1.5 font-mono text-[10px] text-neutral-600"
            title="成本来自 OpenCode step_finish 事件的估算值；tokens 为各模型步骤输出 tokens 合计（不含输入与缓存 tokens）。"
          >
            {formatCost(message.usage.cost)} · 输出 {message.usage.tokens ?? '—'} tokens
          </p>
        ) : null}

        {message.error ? (
          <p className="mt-1.5 break-words text-[10px] text-red-400">
            {message.error}
          </p>
        ) : null}

        {message.streaming && message.content ? (
          <span className="ml-1 inline-block h-3 w-1.5 animate-pulse bg-neutral-400 align-middle" />
        ) : null}

        {!message.streaming &&
        !disabled &&
        !message.id.startsWith('local-') &&
        (onBranch || (!isUser && message.codeChanged && onRevertCode)) ? (
          <div
            className={cn(
              'mt-1.5 flex flex-wrap items-center gap-1 border-t pt-1.5',
              isUser ? 'justify-end border-neutral-300' : 'border-neutral-800',
            )}
          >
            {!isUser && message.codeChanged && onRevertCode ? (
              <button
                type="button"
                onClick={onRevertCode}
                disabled={reverting}
                title="撤回这条消息产生的代码改动"
                className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] text-neutral-500 transition-colors hover:bg-neutral-800 hover:text-neutral-300 disabled:opacity-50"
              >
                {reverting ? (
                  <RotateCw className="size-3 animate-spin" />
                ) : (
                  <Undo2 className="size-3" />
                )}
                {reverting ? '撤回中…' : '撤回代码'}
              </button>
            ) : null}
            {onBranch ? (
              <button
                type="button"
                onClick={onBranch}
                disabled={branching}
                title="从这条消息创建新的对话"
                className={cn(
                  'inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] transition-colors disabled:opacity-50',
                  isUser
                    ? 'text-neutral-600 hover:bg-neutral-200 hover:text-neutral-800'
                    : 'text-neutral-500 hover:bg-neutral-800 hover:text-neutral-300',
                )}
              >
                {branching ? (
                  <RotateCw className="size-3 animate-spin" />
                ) : (
                  <GitBranch className="size-3" />
                )}
                {branching ? '创建中…' : '从此新开'}
              </button>
            ) : null}
          </div>
        ) : null}
      </div>
    </div>
  )
}


function ToolGroup({
  messageId,
  tools,
  streaming,
}: {
  messageId: string
  tools: BuilderToolEvent[]
  streaming?: boolean
}) {
  const running = tools.filter(
    (tool) => tool.status === 'running' || tool.status === 'pending',
  ).length
  const failed = tools.filter(
    (tool) => tool.status === 'failed' || tool.status === 'error',
  ).length

  return (
    <details className="group mt-1.5 rounded-md border border-neutral-800 bg-neutral-950/50">
      <summary className="flex cursor-pointer flex-wrap items-center gap-2 px-2.5 py-1.5 text-[11px] text-neutral-400">
        <ChevronRight className="size-3 transition-transform group-open:rotate-90" />
        <Wrench className="size-3.5 text-amber-400/80" />
        <span>工具调用 {tools.length} 次</span>
        {running > 0 ? (
          <span className="text-amber-400">进行中 {running}</span>
        ) : null}
        {failed > 0 ? <span className="text-red-400">失败 {failed}</span> : null}
        {streaming ? (
          <span className="text-neutral-600">展开查看实时步骤</span>
        ) : null}
      </summary>
      <div className="space-y-1.5 border-t border-neutral-800 p-2">
        {tools.map((tool, index) => (
          <ToolCard key={`${messageId}-tool-${index}`} tool={tool} />
        ))}
      </div>
    </details>
  )
}

function ToolCard({ tool }: { tool: BuilderToolEvent }) {
  return (
    <details className="mt-1.5 rounded-md border border-neutral-800 bg-neutral-950/50">
      <summary className="flex cursor-pointer flex-wrap items-center gap-2 px-2.5 py-1.5 text-[11px]">
        <Wrench className="size-3.5 text-amber-400/80" />
        <span className="font-mono text-neutral-300">{tool.name}</span>
        {tool.title && tool.title !== tool.name ? (
          <span className="truncate text-neutral-600">{tool.title}</span>
        ) : null}
        <Badge variant={toolStatusVariant(tool.status)} className="ml-auto">
          {tool.status}
        </Badge>
      </summary>
      <div className="space-y-2 border-t border-neutral-800 p-2.5">
        {tool.input !== undefined ? (
          <ToolPayload label="input" value={tool.input} />
        ) : null}
        {tool.output !== undefined ? (
          <ToolPayload label="output" value={tool.output} />
        ) : null}
        {tool.input === undefined && tool.output === undefined ? (
          <p className="text-[10px] text-neutral-600">无输入/输出</p>
        ) : null}
      </div>
    </details>
  )
}

function ToolPayload({ label, value }: { label: string; value: unknown }) {
  return (
    <div>
      <p className="text-[10px] uppercase tracking-wider text-neutral-600">
        {label}
      </p>
      <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap break-words rounded bg-neutral-900/60 p-2 font-mono text-[10px] leading-4 text-neutral-400">
        {stringifyToolPayload(value)}
      </pre>
    </div>
  )
}

function MessageTime({
  value,
  streaming,
  isUser,
}: {
  value?: string
  streaming?: boolean
  isUser?: boolean
}) {
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (!streaming) return
    setNow(Date.now())
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [streaming, value])

  if (!value) return null
  const colorClass = isUser ? 'text-neutral-500' : 'text-neutral-600'

  if (!streaming) {
    return (
      <span className={cn('font-mono font-normal', colorClass)}>
        {formatMessageTime(value)}
      </span>
    )
  }

  return (
    <span
      className={cn('inline-flex items-center gap-1 font-mono font-normal', colorClass)}
      title={`开始于 ${formatMessageTime(value)}`}
    >
      <span>{formatMessageTime(value)}</span>
      <span className="text-emerald-400/80">
        · 已运行 {formatElapsed(value, now)}
      </span>
    </span>
  )
}

function formatElapsed(startValue: string | undefined, nowMs: number): string {
  if (!startValue) return '00:00'
  const start = new Date(startValue).getTime()
  if (Number.isNaN(start)) return '00:00'
  const totalSeconds = Math.max(0, Math.floor((nowMs - start) / 1000))
  const hours = Math.floor(totalSeconds / 3600)
  const minutes = Math.floor((totalSeconds % 3600) / 60)
  const seconds = totalSeconds % 60
  const pad = (value: number) => String(value).padStart(2, '0')
  if (hours > 0) return `${hours}:${pad(minutes)}:${pad(seconds)}`
  return `${pad(minutes)}:${pad(seconds)}`
}

function StreamingBubble() {
  const [startedAt] = useState(() => new Date().toISOString())
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])

  return (
    <div className="flex gap-2.5" role="status" aria-live="polite">
      <div className="flex size-7 shrink-0 items-center justify-center rounded-md border border-neutral-800 bg-neutral-900">
        <Bot className="size-3.5 text-emerald-400" />
      </div>
      <div className="rounded-lg border border-neutral-800 bg-neutral-900 px-3 py-2">
        <p className="mb-0.5 flex items-center gap-1.5 text-[10px] font-medium text-neutral-500">
          <span>Builder</span>
          <span className="font-mono font-normal text-neutral-600">
            {formatMessageTime(startedAt)}
          </span>
        </p>
        <p className="flex items-center gap-1.5 text-xs text-neutral-400">
          <span className="inline-block h-3.5 w-1.5 animate-pulse bg-neutral-400" />
          正在处理… · 已运行 {formatElapsed(startedAt, now)}
        </p>
      </div>
    </div>
  )
}

function mapHistory(messages: BuilderMessage[]): ChatMessage[] {
  const result: ChatMessage[] = []

  for (const message of messages) {
    if (message.role === 'system') continue
    const tools = extractToolEvents(message.tool_calls)
    const usage = extractUsage(message.tool_calls)
    const error = extractError(message.tool_calls)

    if (message.role === 'tool') {
      result.push({
        id: message.id,
        role: 'tool',
        content: message.content,
        createdAt: message.created_at,
        tools,
      })
      continue
    }

    result.push({
      id: message.id,
      role: message.role === 'user' ? 'user' : 'assistant',
      content: message.content,
      createdAt: message.created_at,
      tools,
      usage,
      error,
      codeChanged: Boolean(message.code_changed),
    })
  }

  return result
}

function extractToolEvents(value: unknown): BuilderToolEvent[] {
  if (Array.isArray(value)) {
    return value
      .map(parseToolData)
      .filter((tool): tool is BuilderToolData => tool !== null)
  }
  if (!isRecord(value)) return []
  const events = Array.isArray(value.events) ? value.events : []
  return events
    .map(parseToolData)
    .filter((tool): tool is BuilderToolData => tool !== null)
}

function parseToolData(value: unknown): BuilderToolData | null {
  if (!isRecord(value)) return null
  const name = typeof value.name === 'string' ? value.name : 'tool'
  const status =
    typeof value.status === 'string' ? value.status : 'completed'
  return {
    name,
    status,
    title: typeof value.title === 'string' ? value.title : undefined,
    input: value.input,
    output: value.output,
  }
}

function extractUsage(value: unknown): BuilderUsageData | undefined {
  if (!isRecord(value)) return undefined
  const cost = typeof value.cost === 'number' ? value.cost : null
  const tokens = typeof value.tokens === 'number' ? value.tokens : null
  if (cost === null && tokens === null) return undefined
  return { cost, tokens }
}

function extractError(value: unknown): string | null {
  if (!isRecord(value)) return null
  return typeof value.error === 'string' ? value.error : null
}

function parseUsageData(value: unknown): BuilderUsageData | null {
  if (!isRecord(value)) return null
  const cost = typeof value.cost === 'number' ? value.cost : null
  const tokens = typeof value.tokens === 'number' ? value.tokens : null
  if (cost === null && tokens === null) return null
  return { cost, tokens }
}

function parseDoneData(value: unknown): BuilderDoneData | null {
  return isRecord(value) ? (value as BuilderDoneData) : null
}

function parseDraftDiff(value: unknown): DraftDiff | null {
  if (!isRecord(value)) return null
  const patch = typeof value.patch === 'string' ? value.patch : ''
  const files = Array.isArray(value.files)
    ? value.files
        .map(parseDiffFile)
        .filter((file): file is DraftDiff['files'][number] => file !== null)
    : []
  return { patch, files }
}

function parseDiffFile(value: unknown): DraftDiff['files'][number] | null {
  if (!isRecord(value) || typeof value.path !== 'string') return null
  return {
    path: value.path,
    status: typeof value.status === 'string' ? value.status : 'modified',
    additions: typeof value.additions === 'number' ? value.additions : 0,
    deletions: typeof value.deletions === 'number' ? value.deletions : 0,
  }
}

function updateMessage(
  messages: ChatMessage[],
  id: string,
  update: (message: ChatMessage) => ChatMessage,
): ChatMessage[] {
  const index = messages.findIndex((message) => message.id === id)
  if (index === -1) return messages
  const next = [...messages]
  next[index] = update(next[index])
  return next
}

function builderErrorMessage(error: unknown): string {
  if (error instanceof BuilderRequestError) {
    if (error.status === 409) {
      return 'Workspace 为空，请先上传 / 初始化模板代码。'
    }
    if (error.status === 502) {
      return 'Builder Runtime 未启动（sidecar 4100 不可用）。'
    }
    if (error.status === 404) {
      return '后端无此 Agent 或 Builder 会话不存在。'
    }
    return error.message
  }
  return getErrorMessage(error)
}

function streamErrorMessage(code: string, message: string): string {
  if (
    code.includes('WORKSPACE') ||
    /workspace.*(empty|为空)/i.test(message)
  ) {
    return 'Workspace 为空，请先上传 / 初始化模板代码。'
  }
  if (
    code.includes('RUNTIME') ||
    /sidecar|runtime|ECONNREFUSED/i.test(message)
  ) {
    return 'Builder Runtime 未启动（sidecar 4100 不可用）。'
  }
  return message
}

function toolStatusVariant(
  status: string,
): 'success' | 'warning' | 'destructive' | 'secondary' {
  const value = status.toLowerCase()
  if (value.includes('error') || value.includes('fail')) return 'destructive'
  if (value.includes('run') || value.includes('pending')) return 'warning'
  if (value.includes('complete') || value.includes('success')) return 'success'
  return 'secondary'
}

function sessionTitle(session: BuilderSessionInfo): string {
  const title = session.title?.trim()
  return title || `会话 ${session.id.slice(0, 8)}`
}

function isDefaultSessionTitle(title: string): boolean {
  const value = (title ?? '').trim()
  return (
    !value ||
    /^Builder(?:\s+Chat|\s+\d{2}-\d{2}\s+\d{2}:\d{2})$/.test(value)
  )
}

function formatCost(cost: number | null): string {
  if (cost === null) return '估算 cost —'
  return `估算 cost $${cost.toFixed(6)}`
}

function stringifyToolPayload(value: unknown): string {
  if (typeof value === 'string') return value
  try {
    return JSON.stringify(value, null, 2) ?? String(value)
  } catch {
    return String(value)
  }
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
