import type { RawDebugFrame } from '@/api/debug'

export type TimelineKind =
  | 'run'
  | 'node'
  | 'message'
  | 'tool'
  | 'interrupt'
  | 'custom'
  | 'error'
  | 'done'

export type TimelineStatus = 'active' | 'completed' | 'failed' | 'interrupted'

export interface TimelineRawEvent {
  event: string
  data: unknown
}

export interface TimelineEvent {
  id: string
  /** 相对本次运行开始的毫秒数。 */
  at: number
  kind: TimelineKind
  label: string
  nodeId?: string
  status?: TimelineStatus
  durationMs?: number
  detail?: string
  content?: string
  input?: unknown
  output?: unknown
  payload?: unknown
  error?: unknown
  rawEvents?: TimelineRawEvent[]
}

export interface DebugTimelineResult {
  items: TimelineEvent[]
  interrupt: unknown | null
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value)
}

function contentText(value: unknown): string {
  if (typeof value === 'string') return value
  if (Array.isArray(value)) {
    return value
      .map((item) => {
        if (typeof item === 'string') return item
        if (isRecord(item) && typeof item.text === 'string') return item.text
        return ''
      })
      .join('')
  }
  return ''
}

function interruptSummary(payload: unknown): string {
  if (isRecord(payload) && typeof payload.question === 'string') {
    return payload.question
  }
  if (isRecord(payload) && typeof payload.action === 'string') {
    return payload.action
  }
  return '等待人工审批'
}

function compact(value: unknown, max = 140): string {
  try {
    const text = typeof value === 'string' ? value : JSON.stringify(value)
    if (!text) return ''
    return text.length > max ? `${text.slice(0, max)}…` : text
  } catch {
    return String(value)
  }
}

export function buildDebugTimeline(
  frames: RawDebugFrame[],
  resolveLabel: (nodeId: string) => string,
): DebugTimelineResult {
  const items: TimelineEvent[] = []
  const taskItems = new Map<string, TimelineEvent>()
  const nodeItems = new Map<string, TimelineEvent>()
  const toolItems = new Map<string, TimelineEvent>()
  let lastAt = 0
  let lastMessageItem: TimelineEvent | undefined
  let lastMessageNode: string | undefined
  let activeInterrupt: unknown | null = null
  let seenRunStart = false

  const push = (item: Omit<TimelineEvent, 'id'>): TimelineEvent => {
    const full: TimelineEvent = { ...item, id: `tl-${items.length + 1}` }
    items.push(full)
    return full
  }

  const withRaw = (item: TimelineEvent, frame: RawDebugFrame) => {
    if (!item.rawEvents) item.rawEvents = []
    item.rawEvents.push({ event: frame.event, data: frame.data })
  }

  for (const frame of frames) {
    const at = typeof frame.at === 'number' && Number.isFinite(frame.at)
      ? Math.max(0, frame.at)
      : lastAt
    lastAt = at
    const name = frame.event.startsWith('messages') ? 'messages' : frame.event
    const data = frame.data

    if (name === 'metadata') {
      const record = isRecord(data) ? data : {}
      const label = seenRunStart ? '运行已恢复' : '运行开始'
      seenRunStart = true
      push({
        at,
        kind: 'run',
        label,
        status: 'completed',
        detail:
          typeof record.run_id === 'string' ? `run ${record.run_id.slice(0, 8)}` : undefined,
        payload: data,
        rawEvents: [{ event: frame.event, data }],
      })
      continue
    }

    if (name === 'resume') {
      activeInterrupt = null
      const approved = Boolean((isRecord(data) && data.approved) || data === true)
      push({
        at,
        kind: 'node',
        label: approved ? '审批已批准，继续执行' : '审批已拒绝',
        status: 'completed',
        payload: data,
        rawEvents: [{ event: 'resume', data }],
      })
      continue
    }

    if (name === 'tasks') {
      const record = isRecord(data) ? data : null
      if (!record || typeof record.name !== 'string') continue
      const nodeId = record.name
      const taskId = record.id != null ? String(record.id) : nodeId
      const isFinish =
        'result' in record || 'error' in record || 'interrupts' in record
      if (!isFinish) {
        const item = push({
          at,
          kind: 'node',
          label: resolveLabel(nodeId),
          nodeId,
          status: 'active',
          input: record.input,
          payload: {
            triggers: record.triggers,
            metadata: record.metadata,
          },
          rawEvents: [{ event: frame.event, data }],
        })
        taskItems.set(taskId, item)
        nodeItems.set(nodeId, item)
      } else {
        const interrupts = Array.isArray(record.interrupts) ? record.interrupts : []
        const status: TimelineStatus = record.error
          ? 'failed'
          : interrupts.length > 0
            ? 'interrupted'
            : 'completed'
        let item = taskItems.get(taskId) ?? nodeItems.get(nodeId)
        if (!item) {
          item = push({
            at,
            kind: 'node',
            label: resolveLabel(nodeId),
            nodeId,
            status,
            rawEvents: [{ event: frame.event, data }],
          })
          taskItems.set(taskId, item)
          nodeItems.set(nodeId, item)
        } else {
          item.status = status
          item.durationMs = Math.max(0, at - item.at)
          withRaw(item, frame)
        }
        if (record.result !== undefined) item.output = record.result
        if (record.error) item.error = record.error
        if (interrupts.length > 0) item.payload = { interrupts }
      }
      continue
    }

    if (name === 'updates') {
      const record = isRecord(data) ? data : null
      if (!record) continue
      for (const [nodeId, update] of Object.entries(record)) {
        if (nodeId.startsWith('__')) continue
        const current = nodeItems.get(nodeId)
        if (current && current.status === 'active') {
          current.status = 'completed'
          current.durationMs = Math.max(0, at - current.at)
          if (current.output === undefined) current.output = update
          withRaw(current, frame)
        } else if (current && current.output === undefined) {
          current.output = update
          withRaw(current, frame)
        } else {
          const item = push({
            at,
            kind: 'node',
            label: resolveLabel(nodeId),
            nodeId,
            status: 'completed',
            durationMs: 0,
            output: update,
            rawEvents: [{ event: frame.event, data }],
          })
          nodeItems.set(nodeId, item)
        }
      }
      continue
    }

    if (name === 'messages') {
      const arrayData = Array.isArray(data) ? data : null
      const chunk = isRecord(arrayData ? arrayData[0] : data)
        ? (arrayData ? arrayData[0] : data) as Record<string, unknown>
        : null
      const meta = arrayData && isRecord(arrayData[1])
        ? (arrayData[1] as Record<string, unknown>)
        : null
      if (!chunk) continue
      const sourceNode =
        meta && typeof meta.langgraph_node === 'string'
          ? meta.langgraph_node
          : typeof chunk.langgraph_node === 'string'
            ? chunk.langgraph_node
            : undefined

      const role = typeof chunk.role === 'string' ? chunk.role : ''
      if (role === 'tool' || chunk.type === 'tool') {
        const toolName =
          typeof chunk.name === 'string' && chunk.name.trim() ? chunk.name.trim() : ''
        if (toolName) {
          const matched = [...toolItems.values()]
            .reverse()
            .find((tool) => tool.label === `调用工具：${toolName}`)
          if (matched) {
            matched.output = contentText(chunk.content)
            matched.status = 'completed'
            matched.durationMs = Math.max(0, at - matched.at)
            withRaw(matched, frame)
          }
        }
        continue
      }

      const text = contentText(chunk.content)
      if (text) {
        if (!lastMessageItem || lastMessageNode !== sourceNode) {
          lastMessageItem = push({
            at,
            kind: 'message',
            nodeId: sourceNode,
            label: sourceNode
              ? `模型输出 · ${resolveLabel(sourceNode)}`
              : '模型输出',
            content: '',
            status: 'active',
            rawEvents: [{ event: frame.event, data }],
          })
          lastMessageNode = sourceNode
        }
        lastMessageItem.content = `${lastMessageItem.content ?? ''}${text}`
      }

      const calls = [
        ...(Array.isArray(chunk.tool_calls) ? chunk.tool_calls : []),
        ...(Array.isArray(chunk.tool_call_chunks) ? chunk.tool_call_chunks : []),
      ]
      for (const call of calls) {
        const record = isRecord(call) ? call : null
        if (!record) continue
        const fn = isRecord(record.function) ? record.function : null
        const toolName =
          typeof record.name === 'string' && record.name
            ? record.name
            : fn && typeof fn.name === 'string'
              ? fn.name
              : ''
        if (!toolName) continue
        const key = String(record.id ?? record.index ?? toolName)
        let tool = toolItems.get(key)
        if (!tool) {
          tool = push({
            at,
            kind: 'tool',
            nodeId: sourceNode,
            label: `调用工具：${toolName}`,
            status: 'active',
            input: record.args ?? fn?.arguments ?? record.input,
            payload: record,
            rawEvents: [{ event: frame.event, data }],
          })
          toolItems.set(key, tool)
          // 工具调用之后的新文本属于下一段模型输出
          lastMessageItem = undefined
          lastMessageNode = undefined
        } else if (tool.input == null) {
          tool.input = record.args ?? fn?.arguments ?? record.input
        }
      }
      continue
    }

    if (name === 'values') {
      const record = isRecord(data) ? data : null
      const list = record && Array.isArray(record.__interrupt__)
        ? record.__interrupt__
        : null
      if (list && list.length > 0) {
        const first = list[0]
        const firstRecord = isRecord(first) ? first : null
        const payload =
          firstRecord && 'value' in firstRecord ? firstRecord.value : first
        activeInterrupt = payload
        push({
          at,
          kind: 'interrupt',
          label: `等待人工审批：${interruptSummary(payload)}`,
          status: 'interrupted',
          detail: compact(payload),
          payload,
          rawEvents: [{ event: frame.event, data }],
        })
      }
      continue
    }

    if (name === 'custom') {
      const record = isRecord(data) ? data : null
      const source =
        record && typeof record.source === 'string'
          ? record.source
          : record && typeof record.name === 'string'
            ? record.name
            : '自定义事件'
      push({
        at,
        kind: 'custom',
        label: `自定义事件：${source}`,
        status: 'completed',
        detail:
          record && record.data !== undefined ? compact(record.data) : compact(data),
        payload: record && record.data !== undefined ? record.data : data,
        rawEvents: [{ event: frame.event, data }],
      })
      continue
    }

    if (name === 'error') {
      const record = isRecord(data) ? data : null
      const message =
        record && typeof record.message === 'string'
          ? record.message
          : compact(data)
      push({
        at,
        kind: 'error',
        label: `错误：${message}`,
        status: 'failed',
        error: data,
        rawEvents: [{ event: frame.event, data }],
      })
      continue
    }

    if (name === 'done') {
      const record = isRecord(data) ? data : null
      const status =
        record && typeof record.status === 'string' ? record.status : 'success'
      const itemStatus: TimelineStatus =
        status === 'success'
          ? 'completed'
          : status === 'interrupted'
            ? 'interrupted'
            : 'failed'
      for (const item of items) {
        if (
          item.status === 'active' &&
          (item.kind === 'node' || item.kind === 'message' || item.kind === 'tool')
        ) {
          item.status =
            status === 'success'
              ? 'completed'
              : status === 'interrupted'
                ? 'interrupted'
                : 'failed'
          if (item.kind !== 'message' && item.durationMs === undefined) {
            item.durationMs = Math.max(0, at - item.at)
          }
        }
      }
      push({
        at,
        kind: 'done',
        label: `运行结束 · ${status}`,
        status: itemStatus,
        payload: data,
        rawEvents: [{ event: frame.event, data }],
      })
    }
  }

  return { items, interrupt: activeInterrupt }
}
