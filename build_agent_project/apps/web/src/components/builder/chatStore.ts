import { useSyncExternalStore } from 'react'
import type { BuilderSessionInfo, BuilderSelfTestData, BuilderStream, BuilderUsageData, DraftDiff } from '@/api/builder'

export type ChatRole = 'user' | 'assistant' | 'tool'

export interface BuilderToolEvent {
  name: string
  status: string
  input?: unknown
  output?: unknown
  title?: string
}

export interface ChatMessage {
  id: string
  role: ChatRole
  content: string
  createdAt?: string
  /** 流式回复开始时间；完成后 createdAt 为结束时间，可用它计算耗时。 */
  startedAt?: string
  attachments?: string[]
  tools?: BuilderToolEvent[]
  usage?: BuilderUsageData
  error?: string | null
  streaming?: boolean
  codeChanged?: boolean
}

export interface ChatState {
  session: BuilderSessionInfo | null
  loaded: boolean
  loading: boolean
  error: string | null
  messages: ChatMessage[]
  sending: boolean
  stopping: boolean
  streamError: string | null
  notice: string | null
  lastDiff: DraftDiff | null
  lastSelfTest: BuilderSelfTestData | null
  stream: BuilderStream | null
  assistantId: string | null
  /** 当前是否是在续接页面刷新前就已开始的后台轮次 */
  following: boolean
}

const INITIAL_STATE: ChatState = {
  session: null,
  loaded: false,
  loading: false,
  error: null,
  messages: [],
  sending: false,
  stopping: false,
  streamError: null,
  notice: null,
  lastDiff: null,
  lastSelfTest: null,
  stream: null,
  assistantId: null,
  following: false,
}

type Listener = () => void

export class BuilderChatStore {
  private state: ChatState = INITIAL_STATE
  private listeners = new Set<Listener>()

  getSnapshot = (): ChatState => this.state

  subscribe = (listener: Listener): (() => void) => {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  set(patch: Partial<ChatState>): void {
    this.state = { ...this.state, ...patch }
    this.listeners.forEach((listener) => listener())
  }

  updateMessages(
    updater: (messages: ChatMessage[]) => ChatMessage[],
  ): void {
    this.set({ messages: updater(this.state.messages) })
  }

  reset(): void {
    this.set({ ...INITIAL_STATE })
  }
}

const stores = new Map<string, BuilderChatStore>()

export function getBuilderChatStore(agentId: string): BuilderChatStore {
  let store = stores.get(agentId)
  if (!store) {
    store = new BuilderChatStore()
    stores.set(agentId, store)
  }
  return store
}

const EMPTY_STATE = INITIAL_STATE

function noopSubscribe(): () => void {
  return () => undefined
}

function emptySnapshot(): ChatState {
  return EMPTY_STATE
}

export function useBuilderChat(agentId?: string): {
  store: BuilderChatStore | null
  state: ChatState
} {
  const store = agentId ? getBuilderChatStore(agentId) : null
  const state = useSyncExternalStore(
    store ? store.subscribe : noopSubscribe,
    store ? store.getSnapshot : emptySnapshot,
    store ? store.getSnapshot : emptySnapshot,
  )
  return { store, state }
}
