import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
} from 'react'
import {
  Bot,
  Brain,
  Check,
  Copy,
  Database,
  FileText,
  Gauge,
  KeyRound,
  Loader2,
  MessageSquare,
  Plus,
  Quote,
  Send,
  Settings2,
  ShieldAlert,
  Sparkles,
  Square,
  ThumbsDown,
  ThumbsUp,
  Timer,
  Trash2,
  User,
  X,
} from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import {
  deleteAgentKey,
  deleteConversation,
  generateAgentKey,
  getConversation,
  listAgentFeedback,
  listConversations,
  patchAgent,
  streamAgentChat,
  submitMessageFeedback,
} from '@/api/agents'
import { ApiClientError, getErrorMessage } from '@/api/client'
import { getKbAgent } from '@/api/kbs'
import type {
  AgentRecord,
  Citation,
  ConversationRecord,
  FeedbackRecord,
  MessageRecord,
  QuotaSnapshot,
  RetrievalHit,
  RetrievalTimings,
  RewriteInfo,
  TokenUsage,
} from '@/api/types'
import { parseCitations } from '@/api/types'
import {
  ErrorState,
  InlineError,
  LoadingState,
  Notice,
  Spinner,
} from '@/components/feedback/AsyncState'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Field, Mono } from '@/components/ui/meta'
import { Select } from '@/components/ui/select'
import { useAsyncData } from '@/hooks/useAsyncData'
import { formatCost, formatDateTime, formatScore } from '@/lib/format'
import { cn } from '@/lib/utils'

interface ChatEntry {
  key: string
  role: 'user' | 'assistant'
  content: string
  citations: Citation[]
  retrieval: RetrievalHit[]
  messageId?: string
  retrievalTimings?: RetrievalTimings
  retrievalRefused?: boolean
  retrievalRewrite?: RewriteInfo
  mode?: string
  usage?: TokenUsage
  cost?: number
  retrievalMs?: number
  llmMs?: number
  memoryMessages?: number
  quota?: QuotaSnapshot
  pending?: boolean
  error?: string
  latencyMs?: number
  stopped?: boolean
}

const MODE_LABELS: Record<string, string> = {
  llm: 'LLM',
  extractive: '抽取式',
  refused: '拒答',
}

const AGENT_KEY_PREFIX = 'rag-studio-agent-key:'

function readAgentKey(agentId: string): string {
  try {
    return window.localStorage.getItem(`${AGENT_KEY_PREFIX}${agentId}`) ?? ''
  } catch {
    return ''
  }
}

function writeAgentKey(agentId: string, value: string): void {
  try {
    if (value) window.localStorage.setItem(`${AGENT_KEY_PREFIX}${agentId}`, value)
    else window.localStorage.removeItem(`${AGENT_KEY_PREFIX}${agentId}`)
  } catch {
    // localStorage 不可用时仅保留内存态
  }
}

function mapMessage(message: MessageRecord): ChatEntry {
  return {
    key: message.id,
    messageId: message.id,
    role: message.role === 'assistant' ? 'assistant' : 'user',
    content: message.content,
    citations: parseCitations(message.citations),
    retrieval: [],
    ...(message.usage ? { usage: message.usage } : {}),
    ...(typeof message.cost === 'number' ? { cost: message.cost } : {}),
    ...(typeof message.latency_ms === 'number' ? { latencyMs: message.latency_ms } : {}),
    ...(typeof message.retrieval_ms === 'number' ? { retrievalMs: message.retrieval_ms } : {}),
    ...(typeof message.llm_ms === 'number' ? { llmMs: message.llm_ms } : {}),
    ...(message.mode ? { mode: message.mode } : {}),
  }
}

export function ChatTab({ kbId }: { kbId: string }) {
  const [searchParams, setSearchParams] = useSearchParams()
  const initialConversation = searchParams.get('conversation')

  const agentQuery = useAsyncData<AgentRecord>(
    (signal) => getKbAgent(kbId, signal),
    [kbId],
    { enabled: kbId.length > 0 },
  )
  const agent = agentQuery.data
  const agentId = agent?.id ?? ''

  const [convTick, setConvTick] = useState(0)
  const conversationsQuery = useAsyncData<ConversationRecord[]>(
    (signal) => listConversations(agentId, signal),
    [agentId, convTick],
    { enabled: agentId.length > 0 },
  )
  const feedbackQuery = useAsyncData<FeedbackRecord[]>(
    (signal) => listAgentFeedback(agentId, signal),
    [agentId],
    { enabled: agentId.length > 0 },
  )

  const [entries, setEntries] = useState<ChatEntry[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [conversationLoading, setConversationLoading] = useState(false)
  const [conversationError, setConversationError] = useState<string | null>(null)

  const [input, setInput] = useState('')
  const [streaming, setStreaming] = useState(false)
  const [savedKey, setSavedKey] = useState('')
  const [keyDraft, setKeyDraft] = useState('')
  const [keyPanelOpen, setKeyPanelOpen] = useState(false)
  const [keyError, setKeyError] = useState<string | null>(null)
  const [keyNotice, setKeyNotice] = useState<string | null>(null)
  const [quotaError, setQuotaError] = useState<string | null>(null)
  const [feedbackRatings, setFeedbackRatings] = useState<Record<string, number>>({})
  const [feedbackBusyId, setFeedbackBusyId] = useState<string | null>(null)
  const [feedbackError, setFeedbackError] = useState<string | null>(null)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [keyGenerating, setKeyGenerating] = useState(false)
  const [serverKey, setServerKey] = useState<{ apiKey: string; hint: string } | null>(null)
  const [copied, setCopied] = useState(false)
  const [quotaDraft, setQuotaDraft] = useState('0')
  const [memoryDraft, setMemoryDraft] = useState('8')
  const [settingsSaving, setSettingsSaving] = useState(false)
  const [settingsError, setSettingsError] = useState<string | null>(null)
  const [settingsNotice, setSettingsNotice] = useState<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const selectedIdRef = useRef<string | null>(null)
  const loadedConversationRef = useRef<string | null>(null)
  const bottomRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    selectedIdRef.current = selectedId
  }, [selectedId])

  useEffect(() => {
    const stored = readAgentKey(agentId)
    setSavedKey(stored)
    setKeyDraft(stored)
    setKeyError(null)
    setKeyNotice(null)
    setKeyPanelOpen(false)
    setQuotaError(null)
  }, [agentId])

  useEffect(() => {
    if (agent?.api_key_hint && !savedKey) setKeyPanelOpen(true)
  }, [agent?.api_key_hint, savedKey])

  useEffect(() => {
    const map: Record<string, number> = {}
    for (const item of feedbackQuery.data ?? []) {
      map[item.message_id] = item.rating
    }
    setFeedbackRatings(map)
  }, [feedbackQuery.data])

  const loadConversation = useCallback(
    async (conversationId: string) => {
      loadedConversationRef.current = conversationId
      setSelectedId(conversationId)
      setSearchParams(
        (prev) => {
          const params = new URLSearchParams(prev)
          params.set('tab', 'chat')
          params.set('conversation', conversationId)
          return params
        },
        { replace: true },
      )

      setConversationLoading(true)
      setConversationError(null)
      setQuotaError(null)
      setFeedbackError(null)
      try {
        const detail = await getConversation(conversationId)
        setEntries(detail.messages.map(mapMessage))
      } catch (err: unknown) {
        setConversationError(getErrorMessage(err))
        setEntries([])
      } finally {
        setConversationLoading(false)
      }
    },
    [setSearchParams],
  )

  useEffect(() => {
    setEntries([])
    setSelectedId(null)
    setConversationError(null)
    loadedConversationRef.current = null
  }, [kbId])

  useEffect(() => {
    if (!initialConversation) return
    if (loadedConversationRef.current === initialConversation) return
    void loadConversation(initialConversation)
  }, [initialConversation, loadConversation])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [entries, streaming])

  useEffect(() => {
    return () => {
      abortRef.current?.abort()
    }
  }, [])

  function startNewConversation() {
    abortRef.current?.abort()
    loadedConversationRef.current = null
    setSelectedId(null)
    setConversationError(null)
    setQuotaError(null)
    setFeedbackError(null)
    setEntries([])
    setInput('')
    setSearchParams(
      (prev) => {
        const params = new URLSearchParams(prev)
        params.set('tab', 'chat')
        params.delete('conversation')
        return params
      },
      { replace: true },
    )
  }

  function selectConversation(conversationId: string) {
    if (conversationId === selectedId) return
    abortRef.current?.abort()
    setEntries([])
    void loadConversation(conversationId)
  }

  async function removeConversation(conversationId: string) {
    if (!window.confirm('删除该会话？消息与反馈会一并删除，不可恢复。')) return
    try {
      await deleteConversation(conversationId)
      if (selectedIdRef.current === conversationId) {
        startNewConversation()
      }
      setConvTick((value) => value + 1)
    } catch (err) {
      setConversationError(getErrorMessage(err))
    }
  }

  function updateEntry(key: string, updater: (entry: ChatEntry) => ChatEntry) {
    setEntries((prev) => prev.map((entry) => (entry.key === key ? updater(entry) : entry)))
  }

  function saveLocalKey() {
    const value = keyDraft.trim()
    if (!value) {
      setKeyError('API Key 不能为空。')
      return
    }
    writeAgentKey(agentId, value)
    setSavedKey(value)
    setKeyError(null)
    setKeyPanelOpen(false)
    setKeyNotice('API Key 已保存到本浏览器 localStorage。')
  }

  function clearLocalKey() {
    writeAgentKey(agentId, '')
    setSavedKey('')
    setKeyDraft('')
    setKeyNotice('已清除本浏览器的 API Key。')
    setKeyError(null)
    if (agent?.api_key_hint) setKeyPanelOpen(true)
  }

  async function handleFeedback(messageId: string, rating: -1 | 1) {
    setFeedbackBusyId(messageId)
    setFeedbackError(null)
    try {
      const feedback = await submitMessageFeedback(messageId, { rating })
      setFeedbackRatings((prev) => ({ ...prev, [feedback.message_id]: feedback.rating }))
    } catch (err: unknown) {
      setFeedbackError(getErrorMessage(err))
    } finally {
      setFeedbackBusyId(null)
    }
  }

  function openSettings() {
    if (!agent) return
    setQuotaDraft(String(agent.monthly_quota_tokens))
    setMemoryDraft(String(agent.memory_window))
    setSettingsError(null)
    setSettingsNotice(null)
    setSettingsOpen(true)
  }

  async function handleSaveSettings() {
    if (!agent) return
    const quota = Math.max(0, Math.floor(Number(quotaDraft) || 0))
    const memory = Math.min(50, Math.max(0, Math.floor(Number(memoryDraft) || 0)))
    setSettingsSaving(true)
    setSettingsError(null)
    try {
      await patchAgent(agent.id, {
        monthly_quota_tokens: quota,
        memory_window: memory,
      })
      setSettingsNotice(
        `已保存：配额 ${quota === 0 ? '不限' : `${quota} tokens`}，记忆 ${memory} 条。`,
      )
      agentQuery.reload()
    } catch (err: unknown) {
      setSettingsError(getErrorMessage(err))
    } finally {
      setSettingsSaving(false)
    }
  }

  async function handleGenerateServerKey() {
    if (!agent) return
    if (agent.api_key_hint && !window.confirm('重新生成会立即让旧 Key 失效，确认继续？')) {
      return
    }
    setKeyGenerating(true)
    setSettingsError(null)
    try {
      const key = await generateAgentKey(agent.id)
      setServerKey({ apiKey: key.api_key, hint: key.hint })
      setCopied(false)
      writeAgentKey(agent.id, key.api_key)
      setSavedKey(key.api_key)
      setKeyDraft(key.api_key)
      setKeyNotice('新 Key 已同时保存到本浏览器，可直接用于对话。')
      setSettingsNotice('已生成新的 API Key。')
      agentQuery.reload()
    } catch (err: unknown) {
      setSettingsError(getErrorMessage(err))
    } finally {
      setKeyGenerating(false)
    }
  }

  async function handleDeleteServerKey() {
    if (!agent) return
    if (!window.confirm('删除该 Agent 的 API Key？删除后恢复匿名访问。')) return
    setKeyGenerating(true)
    setSettingsError(null)
    try {
      await deleteAgentKey(agent.id)
      setSettingsNotice('已删除服务端 Key，Agent 恢复匿名访问。')
      agentQuery.reload()
    } catch (err: unknown) {
      setSettingsError(getErrorMessage(err))
    } finally {
      setKeyGenerating(false)
    }
  }

  async function copyGeneratedKey() {
    if (!serverKey) return
    try {
      await navigator.clipboard.writeText(serverKey.apiKey)
      setCopied(true)
    } catch {
      setSettingsError('复制失败，请手动选中 Key 文本复制。')
    }
  }

  async function handleSend() {
    const content = input.trim()
    if (!content || streaming || !agent) return

    if (agent.api_key_hint && !savedKey) {
      setKeyError('该 Agent 已配置 API Key，请先设置本地 Key 再发送。')
      setKeyPanelOpen(true)
      setKeyNotice(null)
      return
    }

    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    setKeyError(null)
    setQuotaError(null)
    setFeedbackError(null)

    const stamp = Date.now()
    const userKey = `local-user-${stamp}`
    const assistantKey = `local-assistant-${stamp}`

    setInput('')
    setStreaming(true)
    setConversationError(null)
    setEntries((prev) => [
      ...prev,
      {
        key: userKey,
        role: 'user',
        content,
        citations: [],
        retrieval: [],
      },
      {
        key: assistantKey,
        role: 'assistant',
        content: '',
        citations: [],
        retrieval: [],
        pending: true,
      },
    ])

    let conversationId = selectedIdRef.current ?? undefined

    try {
      for await (const event of streamAgentChat(
        agent.id,
        {
          message: content,
          ...(conversationId ? { conversationId } : {}),
        },
        controller.signal,
        savedKey || undefined,
      )) {
        if (event.event === 'metadata') {
          if (event.data.conversation_id) {
            conversationId = event.data.conversation_id
            loadedConversationRef.current = event.data.conversation_id
            selectedIdRef.current = event.data.conversation_id
            setSelectedId(event.data.conversation_id)
            setSearchParams(
              (prev) => {
                const params = new URLSearchParams(prev)
                params.set('tab', 'chat')
                params.set('conversation', event.data.conversation_id)
                return params
              },
              { replace: true },
            )
            setConvTick((value) => value + 1)
          }
          updateEntry(assistantKey, (entry) => ({
            ...entry,
            messageId: event.data.message_id,
            ...(typeof event.data.memory_messages === 'number'
              ? { memoryMessages: event.data.memory_messages }
              : {}),
          }))
        } else if (event.event === 'retrieval') {
          updateEntry(assistantKey, (entry) => ({
            ...entry,
            retrieval: event.data.hits,
            retrievalRefused: event.data.refused === true,
            ...(event.data.timings ? { retrievalTimings: event.data.timings } : {}),
            ...(event.data.rewrite ? { retrievalRewrite: event.data.rewrite } : {}),
          }))
        } else if (event.event === 'token') {
          updateEntry(assistantKey, (entry) => ({
            ...entry,
            content: entry.content + event.data.delta,
          }))
        } else if (event.event === 'citations') {
          updateEntry(assistantKey, (entry) => ({ ...entry, citations: event.data }))
        } else if (event.event === 'done') {
          updateEntry(assistantKey, (entry) => ({
            ...entry,
            messageId: event.data.message_id,
            pending: false,
            latencyMs: event.data.latency_ms,
            ...(event.data.mode ? { mode: event.data.mode } : {}),
            ...(event.data.usage ? { usage: event.data.usage } : {}),
            ...(typeof event.data.cost === 'number' ? { cost: event.data.cost } : {}),
            ...(typeof event.data.retrieval_ms === 'number'
              ? { retrievalMs: event.data.retrieval_ms }
              : {}),
            ...(typeof event.data.llm_ms === 'number' ? { llmMs: event.data.llm_ms } : {}),
            ...(typeof event.data.memory_messages === 'number'
              ? { memoryMessages: event.data.memory_messages }
              : {}),
            ...(event.data.quota ? { quota: event.data.quota } : {}),
          }))
        } else if (event.event === 'error') {
          updateEntry(assistantKey, (entry) => ({
            ...entry,
            pending: false,
            error: `${event.data.code}: ${event.data.message}`,
          }))
        }
      }
    } catch (err: unknown) {
      if (controller.signal.aborted) {
        updateEntry(assistantKey, (entry) => ({
          ...entry,
          pending: false,
          stopped: true,
        }))
      } else if (err instanceof ApiClientError && err.status === 401) {
        setKeyError('API Key 缺失或无效（401）。请设置该 Agent 的有效 Key 后重试。')
        setKeyPanelOpen(true)
        updateEntry(assistantKey, (entry) => ({
          ...entry,
          pending: false,
          error: '需要有效的 API Key（401）。',
        }))
      } else if (err instanceof ApiClientError && err.status === 429) {
        const quota = err.details?.monthly_quota_tokens
        const used = err.details?.used_tokens
        const detail =
          typeof quota === 'number' && typeof used === 'number'
            ? `已用 ${used} / ${quota} tokens`
            : '本月 token 配额已用尽'
        setQuotaError(`配额不足（429）：${detail}。请在「问答 → 设置」中调整月度配额。`)
        updateEntry(assistantKey, (entry) => ({
          ...entry,
          pending: false,
          error: '本月 token 配额不足（429）。',
        }))
      } else {
        updateEntry(assistantKey, (entry) => ({
          ...entry,
          pending: false,
          error: getErrorMessage(err),
        }))
      }
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null
        setStreaming(false)
      }
      updateEntry(assistantKey, (entry) =>
        entry.pending ? { ...entry, pending: false } : entry,
      )
      setConvTick((value) => value + 1)
      agentQuery.reload()
    }
  }

  function stopStreaming() {
    const controller = abortRef.current
    if (!controller) return
    controller.abort()
    setStreaming(false)
    setEntries((prev) =>
      prev.map((entry) =>
        entry.pending ? { ...entry, pending: false, stopped: true } : entry,
      ),
    )
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      void handleSend()
    }
  }

  const conversations = conversationsQuery.data ?? []
  const lastEntry = entries[entries.length - 1]
  const visibleCitations =
    lastEntry?.role === 'assistant' && lastEntry.mode !== 'refused'
      ? lastEntry.citations
      : []

  if (agentQuery.loading && !agent) {
    return (
      <div className="p-6">
        <LoadingState label="正在加载知识库问答 Agent…" />
      </div>
    )
  }

  if (agentQuery.error || !agent) {
    return (
      <div className="p-6">
        <ErrorState
          message={agentQuery.error ?? '该知识库还没有可用 Agent'}
          onRetry={agentQuery.reload}
        />
      </div>
    )
  }

  return (
    <div className="flex h-[calc(100vh-19rem)] min-h-[560px] overflow-hidden rounded-xl border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/40">
      {/* 左侧会话历史 */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/60 lg:flex">
        <div className="flex h-14 items-center justify-between border-b border-neutral-200 dark:border-neutral-800 px-4">
          <div className="flex items-center gap-2 text-xs font-medium text-neutral-700 dark:text-neutral-300">
            <MessageSquare className="size-4 text-emerald-600/80 dark:text-emerald-400/80" />
            会话历史
          </div>
          <Button
            size="icon-sm"
            variant="ghost"
            onClick={startNewConversation}
            aria-label="新建会话"
          >
            <Plus className="size-4" />
          </Button>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto p-2">
          {conversationsQuery.loading && conversations.length === 0 ? (
            <div className="flex items-center gap-2 px-2 py-3 text-[11px] text-neutral-500">
              <Loader2 className="size-3.5 animate-spin" />
              加载会话…
            </div>
          ) : null}

          {conversationsQuery.error ? (
            <div className="px-2 py-2">
              <InlineError
                message={conversationsQuery.error}
                onRetry={() => setConvTick((value) => value + 1)}
              />
            </div>
          ) : null}

          {!conversationsQuery.loading &&
          !conversationsQuery.error &&
          conversations.length === 0 ? (
            <p className="px-2 py-4 text-[11px] leading-5 text-neutral-500 dark:text-neutral-600">
              还没有会话。在右侧输入问题开始第一轮对话。
            </p>
          ) : null}

          <div className="space-y-1">
            {conversations.map((conversation) => {
              const active = conversation.id === selectedId
              return (
                <div key={conversation.id} className="group relative">
                  <button
                    type="button"
                    onClick={() => {
                      selectConversation(conversation.id)
                    }}
                    className={cn(
                      'w-full rounded-md px-2.5 py-2 pr-8 text-left transition-colors',
                      active
                        ? 'bg-neutral-100 dark:bg-neutral-800 text-neutral-900 dark:text-neutral-100'
                        : 'text-neutral-600 dark:text-neutral-400 hover:bg-neutral-50 dark:hover:bg-neutral-900 hover:text-neutral-800 dark:hover:text-neutral-200',
                    )}
                  >
                    <p className="truncate text-xs">{conversation.title || '未命名会话'}</p>
                    <p className="mt-0.5 text-[10px] text-neutral-500 dark:text-neutral-600">
                      {formatDateTime(conversation.created_at)}
                    </p>
                  </button>
                  <button
                    type="button"
                    aria-label="删除会话"
                    title="删除会话"
                    onClick={() => {
                      void removeConversation(conversation.id)
                    }}
                    className="absolute top-1.5 right-1 rounded p-1 text-neutral-400 opacity-0 transition group-hover:opacity-100 hover:bg-red-50 hover:text-red-600 focus-visible:opacity-100 dark:text-neutral-500 dark:hover:bg-red-500/10 dark:hover:text-red-400"
                  >
                    <Trash2 className="size-3.5" />
                  </button>
                </div>
              )
            })}
          </div>
        </div>

        <div className="space-y-2 border-t border-neutral-200 dark:border-neutral-800 p-3">
          <Button
            variant="outline"
            size="sm"
            className="w-full"
            onClick={startNewConversation}
          >
            <Plus className="size-3.5" />
            新对话
          </Button>
          <Button
            variant="ghost"
            size="sm"
            className="w-full"
            onClick={openSettings}
          >
            <Settings2 className="size-3.5" />
            Agent 设置
          </Button>
        </div>
      </aside>

      {/* 右侧对话区 */}
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-neutral-200 dark:border-neutral-800 px-5 py-3">
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-emerald-400 text-emerald-950">
              <Bot className="size-5" />
            </div>
            <div className="min-w-0">
              <h1 className="truncate text-sm font-semibold text-neutral-900 dark:text-neutral-50">{agent.name}</h1>
              <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[10px] text-neutral-500">
                <span className="inline-flex items-center gap-1">
                  <Database className="size-3" />
                  知识库问答
                </span>
                <span>·</span>
                <span>top_k {agent.top_k}</span>
                <span>·</span>
                <span>{agent.model || '默认模型'}</span>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="outline" className="hidden sm:inline-flex">
              <Gauge className="size-3" />
              配额{' '}
              {agent.monthly_quota_tokens > 0
                ? `${agent.used_tokens}/${agent.monthly_quota_tokens}`
                : '不限'}
            </Badge>
            <Badge variant="outline" className="hidden lg:inline-flex">
              <Brain className="size-3" />
              记忆 {agent.memory_window}
            </Badge>
            <Badge variant="outline" className="hidden sm:inline-flex">
              <Sparkles className="size-3" />
              SSE 流式
            </Badge>
            <Button variant="ghost" size="sm" onClick={openSettings}>
              <Settings2 className="size-3.5" />
              设置
            </Button>
            <Button variant="ghost" size="sm" onClick={startNewConversation}>
              <Plus className="size-3.5" />
              新对话
            </Button>
          </div>
        </div>

        {agent.api_key_hint || savedKey || keyError ? (
          <div className="shrink-0 border-b border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/60 px-4 py-2.5 sm:px-6">
            <div className="mx-auto w-full max-w-3xl">
              <div className="flex flex-wrap items-center gap-2 text-[11px]">
                <KeyRound className="size-3.5 text-emerald-600/80 dark:text-emerald-400/80" />
                <span className="font-medium text-neutral-700 dark:text-neutral-300">API Key</span>
                <Badge variant={agent.api_key_hint ? 'accent' : 'secondary'}>
                  {agent.api_key_hint ? `服务端 ••••${agent.api_key_hint}` : '服务端未配置'}
                </Badge>
                <Badge variant={savedKey ? 'success' : 'warning'}>
                  {savedKey ? '本地已保存' : '本地未保存'}
                </Badge>
                <Button
                  size="sm"
                  variant="ghost"
                  className="ml-auto"
                  onClick={() => setKeyPanelOpen((open) => !open)}
                >
                  {keyPanelOpen ? '收起' : '设置 Key'}
                </Button>
              </div>

              {keyPanelOpen ? (
                <div className="mt-2 flex flex-wrap items-start gap-2">
                  <Input
                    type="password"
                    value={keyDraft}
                    onChange={(event) => setKeyDraft(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter') {
                        event.preventDefault()
                        saveLocalKey()
                      }
                    }}
                    placeholder="粘贴该 Agent 的 API Key（只保存在本浏览器）"
                    className="min-w-56 flex-1"
                    autoComplete="off"
                  />
                  <Button size="sm" onClick={saveLocalKey}>
                    保存 Key
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={clearLocalKey}
                    disabled={!savedKey && !keyDraft}
                  >
                    清除
                  </Button>
                </div>
              ) : null}

              <p className="mt-1.5 text-[10px] leading-4 text-neutral-500 dark:text-neutral-600">
                Key 仅保存在本浏览器 <code>localStorage</code>，对话请求会附加{' '}
                <code>X-API-Key</code>。服务端只保存 hash 与 hint。
              </p>
              {keyNotice ? (
                <p className="mt-1 text-[10px] text-emerald-700 dark:text-emerald-300">{keyNotice}</p>
              ) : null}
              {keyError ? <InlineError message={keyError} /> : null}
            </div>
          </div>
        ) : null}

        {/* 移动端会话选择 */}
        <div className="border-b border-neutral-200 dark:border-neutral-800 px-4 py-2 lg:hidden">
          <Select
            value={selectedId ?? ''}
            onChange={(event) => {
              const value = event.target.value
              if (value) selectConversation(value)
              else startNewConversation()
            }}
            aria-label="选择会话"
          >
            <option value="">新对话</option>
            {conversations.map((conversation) => (
              <option key={conversation.id} value={conversation.id}>
                {conversation.title || '未命名会话'}
              </option>
            ))}
          </Select>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-5 sm:px-6">
          <div className="mx-auto w-full max-w-3xl space-y-5">
            {conversationLoading ? <LoadingState label="正在加载会话…" /> : null}

            {conversationError ? (
              <InlineError
                message={conversationError}
                onRetry={() => {
                  if (selectedId) void loadConversation(selectedId)
                }}
              />
            ) : null}

            {quotaError ? (
              <Notice variant="warning" onDismiss={() => setQuotaError(null)}>
                {quotaError}
              </Notice>
            ) : null}

            {feedbackError ? <InlineError message={feedbackError} /> : null}

            {!conversationLoading && !conversationError && entries.length === 0 ? (
              <div className="flex flex-col items-center gap-4 py-14 text-center">
                <div className="flex size-14 items-center justify-center rounded-2xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900 text-emerald-700 dark:text-emerald-300">
                  <Bot className="size-7" />
                </div>
                <div className="space-y-1.5">
                  <h2 className="text-base font-medium text-neutral-800 dark:text-neutral-200">
                    和「{agent.name}」开始对话
                  </h2>
                  <p className="mx-auto max-w-md text-xs leading-5 text-neutral-500">
                    问题会先在知识库中召回片段，再流式生成回答；引用与命中片段会展示在回答下方。
                  </p>
                </div>
                <div className="flex flex-wrap justify-center gap-2">
                  <button
                    type="button"
                    onClick={() => setInput('退款多久到账')}
                    className="rounded-full border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/60 px-3 py-1.5 text-[11px] text-neutral-600 dark:text-neutral-400 transition-colors hover:border-emerald-300 dark:hover:border-emerald-800 hover:text-emerald-800 dark:hover:text-emerald-200"
                  >
                    退款多久到账
                  </button>
                  <button
                    type="button"
                    onClick={() => setInput('这个知识库包含哪些内容？')}
                    className="rounded-full border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/60 px-3 py-1.5 text-[11px] text-neutral-600 dark:text-neutral-400 transition-colors hover:border-emerald-300 dark:hover:border-emerald-800 hover:text-emerald-800 dark:hover:text-emerald-200"
                  >
                    这个知识库包含哪些内容？
                  </button>
                </div>
              </div>
            ) : null}

            {entries.map((entry) => (
              <ChatMessage
                key={entry.key}
                entry={entry}
                feedbackRating={
                  entry.messageId ? feedbackRatings[entry.messageId] : undefined
                }
                feedbackBusy={entry.messageId ? feedbackBusyId === entry.messageId : false}
                onFeedback={handleFeedback}
              />
            ))}

            {streaming && lastEntry?.role === 'assistant' && !lastEntry.content ? (
              <div className="flex items-center gap-2 pl-11 text-xs text-neutral-500">
                <span className="flex gap-1">
                  <span className="size-1.5 animate-bounce rounded-full bg-emerald-400 [animation-delay:-0.2s]" />
                  <span className="size-1.5 animate-bounce rounded-full bg-emerald-400 [animation-delay:-0.1s]" />
                  <span className="size-1.5 animate-bounce rounded-full bg-emerald-400" />
                </span>
                正在检索并生成回答…
              </div>
            ) : null}

            <div ref={bottomRef} />
          </div>
        </div>

        {visibleCitations.length > 0 && !streaming ? (
          <div className="shrink-0 border-t border-neutral-200/70 dark:border-neutral-800/70 bg-white dark:bg-neutral-950/70 px-4 py-2 sm:px-6">
            <div className="mx-auto flex max-w-3xl items-center gap-2 overflow-x-auto text-[10px] text-neutral-500">
              <Quote className="size-3 shrink-0 text-emerald-600/80 dark:text-emerald-400/80" />
              <span className="shrink-0">本轮引用 {visibleCitations.length} 条：</span>
              {visibleCitations.map((citation) => (
                <span
                  key={`${citation.chunk_id}-${citation.filename}`}
                  className="max-w-44 shrink-0 truncate rounded border border-neutral-200 dark:border-neutral-800 px-1.5 py-0.5"
                  title={citation.snippet}
                >
                  {citation.filename}
                </span>
              ))}
            </div>
          </div>
        ) : null}

        <div className="shrink-0 border-t border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/80 p-3 sm:px-6 sm:py-4">
          <div className="mx-auto w-full max-w-3xl">
            <div className="rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/60 p-2 focus-within:border-emerald-300/80 dark:focus-within:border-emerald-800/80">
              <textarea
                value={input}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={handleKeyDown}
                rows={2}
                placeholder={`向 ${agent.name} 提问…`}
                className="max-h-40 min-h-12 w-full resize-none bg-transparent px-2 py-1.5 text-sm leading-6 text-neutral-900 dark:text-neutral-100 outline-none placeholder:text-neutral-500 dark:placeholder:text-neutral-600"
              />
              <div className="flex items-center justify-between gap-2 px-1">
                <p className="text-[10px] text-neutral-500 dark:text-neutral-600">
                  Enter 发送 · Shift + Enter 换行
                </p>
                <div className="flex items-center gap-2">
                  {streaming ? (
                    <Button variant="outline" size="sm" onClick={stopStreaming}>
                      <Square className="size-3.5" />
                      停止
                    </Button>
                  ) : null}
                  <Button
                    size="sm"
                    onClick={() => void handleSend()}
                    disabled={!input.trim() || streaming}
                  >
                    {streaming ? (
                      <Loader2 className="size-3.5 animate-spin" />
                    ) : (
                      <Send className="size-3.5" />
                    )}
                    发送
                  </Button>
                </div>
              </div>
            </div>
            {conversationsQuery.loading && conversations.length > 0 ? (
              <p className="mt-1 flex items-center justify-end gap-1 text-[10px] text-neutral-300 dark:text-neutral-700">
                <Loader2 className="size-2.5 animate-spin" />
                同步会话…
              </p>
            ) : null}
          </div>
        </div>
      </div>

      {settingsOpen && agent ? (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-black/40 dark:bg-black/70"
          role="dialog"
          aria-modal="true"
          aria-label="Agent 设置"
          onClick={(event) => {
            if (event.target === event.currentTarget) setSettingsOpen(false)
          }}
        >
          <div className="flex h-full w-full max-w-md flex-col border-l border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950 shadow-2xl">
            <div className="flex items-center justify-between border-b border-neutral-200 dark:border-neutral-800 px-4 py-3">
              <h3 className="flex items-center gap-2 text-sm font-medium text-neutral-900 dark:text-neutral-100">
                <Settings2 className="size-4 text-emerald-600/80 dark:text-emerald-400/80" />
                Agent 设置 · {agent.name}
              </h3>
              <Button
                size="icon-sm"
                variant="ghost"
                onClick={() => setSettingsOpen(false)}
                aria-label="关闭设置"
              >
                <X className="size-4" />
              </Button>
            </div>

            <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
              <div className="rounded-lg border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/50 p-3 text-[11px] leading-5 text-neutral-600 dark:text-neutral-400">
                <p>
                  绑定知识库：<span className="font-mono">{agent.kb_id.slice(0, 8)}</span>
                </p>
                <p>
                  已用 tokens：<span className="font-mono">{agent.used_tokens}</span>
                  {agent.monthly_quota_tokens > 0
                    ? ` / ${agent.monthly_quota_tokens}`
                    : '（不限）'}
                </p>
                <p>记忆窗口：{agent.memory_window} 条</p>
              </div>

              <div className="space-y-2 rounded-lg border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/40 p-3">
                <p className="flex items-center gap-1.5 text-xs font-medium text-neutral-800 dark:text-neutral-200">
                  <KeyRound className="size-3.5 text-emerald-600/80 dark:text-emerald-400/80" />
                  服务端 API Key
                </p>
                <div className="flex flex-wrap items-center gap-1.5">
                  <Badge variant={agent.api_key_hint ? 'accent' : 'secondary'}>
                    {agent.api_key_hint
                      ? `••••${agent.api_key_hint}`
                      : '未配置 Key'}
                  </Badge>
                  {savedKey ? <Badge variant="success">本浏览器已保存</Badge> : null}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => void handleGenerateServerKey()}
                    disabled={keyGenerating}
                  >
                    {keyGenerating ? (
                      <Loader2 className="size-3.5 animate-spin" />
                    ) : (
                      <KeyRound className="size-3.5" />
                    )}
                    {agent.api_key_hint ? '重新生成' : '生成 Key'}
                  </Button>
                  {agent.api_key_hint ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => void handleDeleteServerKey()}
                      disabled={keyGenerating}
                      className="text-neutral-600 dark:text-neutral-400 hover:text-red-700 dark:hover:text-red-300"
                    >
                      <Trash2 className="size-3.5" />
                      删除 Key
                    </Button>
                  ) : null}
                </div>
                <p className="text-[10px] leading-4 text-neutral-500 dark:text-neutral-600">
                  生成后明文只显示一次；会同时保存到本浏览器，用于 Chat 的 X-API-Key。
                </p>
              </div>

              <div className="space-y-2 rounded-lg border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/40 p-3">
                <p className="flex items-center gap-1.5 text-xs font-medium text-neutral-800 dark:text-neutral-200">
                  <Gauge className="size-3.5 text-emerald-600/80 dark:text-emerald-400/80" />
                  配额与记忆
                </p>
                <div className="grid grid-cols-2 gap-2">
                  <Field label="月度配额" htmlFor="chat-agent-quota" hint="0 = 不限">
                    <Input
                      id="chat-agent-quota"
                      type="number"
                      min={0}
                      value={quotaDraft}
                      onChange={(event) => setQuotaDraft(event.target.value)}
                    />
                  </Field>
                  <Field label="记忆窗口" htmlFor="chat-agent-memory" hint="0–50 条">
                    <Input
                      id="chat-agent-memory"
                      type="number"
                      min={0}
                      max={50}
                      value={memoryDraft}
                      onChange={(event) => setMemoryDraft(event.target.value)}
                    />
                  </Field>
                </div>
                {settingsError ? <InlineError message={settingsError} /> : null}
                {settingsNotice ? <Notice variant="success">{settingsNotice}</Notice> : null}
                <div className="flex justify-end">
                  <Button
                    size="sm"
                    onClick={() => void handleSaveSettings()}
                    disabled={settingsSaving}
                  >
                    {settingsSaving ? <Spinner /> : <Check className="size-3.5" />}
                    保存设置
                  </Button>
                </div>
              </div>

              <Notice variant="info">
                本地 Key 与反馈、主题都保存在浏览器；服务端只存 Key 的 hash 与末 4 位 hint。
              </Notice>
            </div>
          </div>
        </div>
      ) : null}

      {serverKey ? (
        <div
          className="fixed inset-0 z-[60] flex items-center justify-center bg-black/40 dark:bg-black/70 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="新 API Key"
        >
          <div className="w-full max-w-lg overflow-hidden rounded-xl border border-neutral-300 dark:border-neutral-700 bg-white dark:bg-neutral-950 shadow-2xl">
            <div className="flex items-center justify-between border-b border-neutral-200 dark:border-neutral-800 px-4 py-3">
              <h3 className="flex items-center gap-2 text-sm font-medium text-neutral-900 dark:text-neutral-100">
                <KeyRound className="size-4 text-emerald-600/80 dark:text-emerald-400/80" />
                已生成 API Key
              </h3>
              <Button
                size="icon-sm"
                variant="ghost"
                onClick={() => setServerKey(null)}
                aria-label="关闭"
              >
                <X className="size-4" />
              </Button>
            </div>
            <div className="space-y-3 p-4">
              <Notice variant="warning">
                明文 Key 只显示这一次。已自动保存到本浏览器；如需在其他设备使用，请立即复制。
              </Notice>
              <div className="select-all break-all rounded-lg border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/70 p-3 font-mono text-xs leading-5 text-emerald-800 dark:text-emerald-200">
                {serverKey.apiKey}
              </div>
              <p className="text-[11px] text-neutral-500">
                服务端 hint：••••{serverKey.hint}
              </p>
              <div className="flex flex-wrap items-center justify-end gap-2">
                <Button variant="outline" onClick={() => void copyGeneratedKey()}>
                  {copied ? <Check className="size-4" /> : <Copy className="size-4" />}
                  {copied ? '已复制' : '复制 Key'}
                </Button>
                <Button onClick={() => setServerKey(null)}>我已保存</Button>
              </div>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}

function ChatMessage({
  entry,
  feedbackRating,
  feedbackBusy,
  onFeedback,
}: {
  entry: ChatEntry
  feedbackRating?: number
  feedbackBusy: boolean
  onFeedback: (messageId: string, rating: -1 | 1) => void
}) {
  if (entry.role === 'user') {
    return (
      <div className="flex justify-end gap-3">
        <div className="max-w-[85%] rounded-2xl rounded-tr-sm bg-emerald-400 px-4 py-2.5 text-sm leading-6 text-emerald-950 whitespace-pre-wrap break-words">
          {entry.content}
        </div>
        <div className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full border border-neutral-300 dark:border-neutral-700 bg-neutral-100 dark:bg-neutral-800 text-neutral-600 dark:text-neutral-400">
          <User className="size-3.5" />
        </div>
      </div>
    )
  }

  const refused = entry.mode === 'refused'
  const retrievalTotalMs = entry.retrievalTimings?.total_ms

  return (
    <div className="flex gap-3">
      <div className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full bg-emerald-400 text-emerald-950">
        <Bot className="size-3.5" />
      </div>
      <div className="min-w-0 flex-1 space-y-2">
        <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-neutral-500 dark:text-neutral-600">
          <span className="font-medium text-neutral-600 dark:text-neutral-400">助手</span>
          {entry.pending ? (
            <Badge variant="info">
              <Loader2 className="size-3 animate-spin" />
              生成中
            </Badge>
          ) : null}
          {entry.error ? <Badge variant="destructive">出错</Badge> : null}
          {entry.stopped ? <Badge variant="warning">已停止</Badge> : null}
          {entry.mode ? (
            <Badge variant={refused ? 'warning' : entry.mode === 'extractive' ? 'info' : 'outline'}>
              {MODE_LABELS[entry.mode] ?? entry.mode}
            </Badge>
          ) : null}
          {entry.retrievalRefused ? (
            <Badge variant="warning">
              <ShieldAlert className="size-3" />
              未检索到相关内容
            </Badge>
          ) : null}
          {entry.messageId && !entry.pending && !entry.error ? (
            <span className="ml-auto inline-flex items-center gap-1">
              <Button
                size="icon-sm"
                variant={feedbackRating === 1 ? 'secondary' : 'ghost'}
                onClick={() => onFeedback(entry.messageId as string, 1)}
                disabled={feedbackBusy}
                aria-label="回答有帮助"
                className={feedbackRating === 1 ? 'text-emerald-700 dark:text-emerald-300' : ''}
              >
                <ThumbsUp className="size-3.5" />
              </Button>
              <Button
                size="icon-sm"
                variant={feedbackRating === -1 ? 'secondary' : 'ghost'}
                onClick={() => onFeedback(entry.messageId as string, -1)}
                disabled={feedbackBusy}
                aria-label="回答没帮助"
                className={feedbackRating === -1 ? 'text-red-700 dark:text-red-300' : ''}
              >
                <ThumbsDown className="size-3.5" />
              </Button>
              {feedbackRating ? (
                <span className="text-[10px] text-neutral-500">已反馈</span>
              ) : null}
            </span>
          ) : null}
        </div>

        {entry.content ? (
          <div
            className={cn(
              'rounded-2xl rounded-tl-sm border px-4 py-3 text-sm leading-6 whitespace-pre-wrap break-words',
              refused
                ? 'border-amber-200/60 dark:border-amber-900/60 bg-amber-50 dark:bg-amber-950/20 text-amber-900 dark:text-amber-100'
                : 'border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/70 text-neutral-800 dark:text-neutral-200',
            )}
          >
            {refused ? (
              <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-medium text-amber-700 dark:text-amber-300">
                <ShieldAlert className="size-3.5" />
                知识库没有相关内容
              </div>
            ) : null}
            {entry.content}
          </div>
        ) : !entry.pending && !entry.error ? (
          <div className="rounded-2xl rounded-tl-sm border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/40 px-4 py-3 text-xs text-neutral-500">
            （无回答内容）
          </div>
        ) : null}

        {entry.error ? <InlineError message={entry.error} /> : null}

        {typeof entry.latencyMs === 'number' ? (
          <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-neutral-500">
            <Badge variant="outline">
              <Timer className="size-3" />
              总耗时 {entry.latencyMs} ms
            </Badge>
            {typeof entry.retrievalMs === 'number' ? (
              <Badge variant="outline">检索 {entry.retrievalMs} ms</Badge>
            ) : null}
            {typeof entry.llmMs === 'number' && !refused ? (
              <Badge variant="outline">LLM {entry.llmMs} ms</Badge>
            ) : null}
            {typeof entry.usage?.total_tokens === 'number' ? (
              <Badge variant="secondary">
                tokens {entry.usage.total_tokens}
                {typeof entry.usage.prompt_tokens === 'number' &&
                typeof entry.usage.completion_tokens === 'number'
                  ? `（${entry.usage.prompt_tokens} in / ${entry.usage.completion_tokens} out）`
                  : ''}
              </Badge>
            ) : null}
            {typeof entry.cost === 'number' ? (
              <Badge variant="accent">cost ≈ {formatCost(entry.cost)}</Badge>
            ) : null}
            {entry.quota ? (
              <Badge
                variant={
                  entry.quota.monthly_quota_tokens > 0 &&
                  entry.quota.remaining_tokens <= 0
                    ? 'destructive'
                    : 'outline'
                }
              >
                <Gauge className="size-3" />
                配额 {entry.quota.used_tokens}/
                {entry.quota.monthly_quota_tokens > 0
                  ? entry.quota.monthly_quota_tokens
                  : '不限'}
                {entry.quota.monthly_quota_tokens > 0
                  ? ` · 剩 ${entry.quota.remaining_tokens}`
                  : ''}
              </Badge>
            ) : null}
            {typeof entry.memoryMessages === 'number' ? (
              <Badge variant="outline">
                <Brain className="size-3" />
                记忆 {entry.memoryMessages} 条
              </Badge>
            ) : null}
          </div>
        ) : null}

        {entry.retrievalRefused ? (
          <Notice variant="warning">
            知识库没有检索到与该问题相关的内容，Agent 已按固定话术拒答，未调用生成模型。
          </Notice>
        ) : null}

        {entry.retrieval.length > 0 ? (
          <details className="rounded-lg border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/60">
            <summary className="cursor-pointer px-3 py-2 text-[11px] text-neutral-600 dark:text-neutral-400 hover:text-neutral-800 dark:hover:text-neutral-200">
              检索命中 {entry.retrieval.length} 条
              {typeof retrievalTotalMs === 'number' ? ` · ${retrievalTotalMs} ms` : ''}
              {entry.retrievalRewrite?.queries && entry.retrievalRewrite.queries.length > 1
                ? ` · 改写 ${entry.retrievalRewrite.queries.length} 条`
                : ''}
            </summary>
            <ul className="space-y-2 border-t border-neutral-200 dark:border-neutral-800 p-2.5">
              {entry.retrieval.map((hit, index) => (
                <li key={`${hit.chunk_id}-${index}`} className="rounded-md bg-neutral-50 dark:bg-neutral-900/60 p-2">
                  <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-neutral-500 dark:text-neutral-600">
                    <span>#{index + 1}</span>
                    <Badge variant="secondary">score {formatScore(hit.score)}</Badge>
                    <Mono>{hit.chunk_id.slice(0, 8)}</Mono>
                  </div>
                  <p className="mt-1 line-clamp-3 whitespace-pre-wrap break-words text-[11px] leading-5 text-neutral-600 dark:text-neutral-400">
                    {hit.content}
                  </p>
                </li>
              ))}
            </ul>
            {entry.retrievalTimings ? (
              <div className="flex flex-wrap items-center gap-1 border-t border-neutral-200 dark:border-neutral-800 px-2.5 py-2 text-[10px] text-neutral-500 dark:text-neutral-600">
                <span>timings:</span>
                {entry.retrievalRewrite?.source ? (
                  <Mono>rewrite {entry.retrievalRewrite.source}</Mono>
                ) : null}
                <Mono>rewrite {entry.retrievalTimings.rewrite_ms ?? 0} ms</Mono>
                <Mono>fusion {entry.retrievalTimings.fusion_ms ?? 0} ms</Mono>
                {Object.entries(entry.retrievalTimings.engines ?? {}).map(([engine, ms]) => (
                  <Mono key={`chat-timing-${engine}`}>
                    {engine} {ms} ms
                  </Mono>
                ))}
              </div>
            ) : null}
          </details>
        ) : null}

        {!refused && entry.citations.length > 0 ? (
          <div className="rounded-lg border border-emerald-200/40 dark:border-emerald-900/40 bg-emerald-50 dark:bg-emerald-950/10 p-2.5">
            <p className="mb-1.5 flex items-center gap-1.5 text-[10px] font-medium text-emerald-700 dark:text-emerald-300">
              <Quote className="size-3" />
              引用 {entry.citations.length} 条
            </p>
            <ul className="space-y-1.5">
              {entry.citations.map((citation, index) => (
                <li
                  key={`${citation.chunk_id}-${index}`}
                  className="rounded-md border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/60 p-2"
                >
                  <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-neutral-500">
                    <FileText className="size-3 text-emerald-600/70 dark:text-emerald-400/70" />
                    <span className="truncate font-medium text-neutral-700 dark:text-neutral-300">
                      {citation.filename}
                    </span>
                    {typeof citation.score === 'number' ? (
                      <Badge variant="outline">score {formatScore(citation.score)}</Badge>
                    ) : null}
                    <Mono>{citation.chunk_id.slice(0, 8)}</Mono>
                  </div>
                  <p className="mt-1 line-clamp-2 text-[11px] leading-5 text-neutral-600 dark:text-neutral-400">
                    {citation.snippet}
                  </p>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </div>
  )
}
