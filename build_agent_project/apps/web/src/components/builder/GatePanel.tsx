import { useEffect, useState, type ReactNode } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Circle,
  ClipboardList,
  ListTodo,
  Loader2,
  RefreshCw,
} from 'lucide-react'
import type { OpenQuestion, Requirement } from '@shared/types'
import { getErrorMessage } from '@/api/client'
import { listTasks, type AgentTask, type TaskStatus } from '@/api/tasks'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { formatDateTime } from '@/lib/format'
import { cn } from '@/lib/utils'

interface GatePanelProps {
  agentId?: string
  requirement: Requirement | null
  requirementLoading: boolean
  requirementError: string | null
  onReloadRequirement: () => void
  tasksReloadToken: number
}

export function GatePanel({
  agentId,
  requirement,
  requirementLoading,
  requirementError,
  onReloadRequirement,
  tasksReloadToken,
}: GatePanelProps) {
  return (
    <section
      className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-4"
      aria-label="需求与任务"
    >
      <RequirementSummaryCard
        requirement={requirement}
        loading={requirementLoading}
        error={requirementError}
        onReload={onReloadRequirement}
      />
      <TasksCard agentId={agentId} reloadToken={tasksReloadToken} />
    </section>
  )
}

function RequirementSummaryCard({
  requirement,
  loading,
  error,
  onReload,
}: {
  requirement: Requirement | null
  loading: boolean
  error: string | null
  onReload: () => void
}) {
  const goal = requirement?.goal ?? ''
  const constraints = requirement?.constraints ?? []
  const assumptions = requirement?.assumptions ?? []
  const acceptance = requirement?.acceptance ?? []
  const questions: OpenQuestion[] = requirement?.open_questions ?? []

  return (
    <Card className="bg-neutral-900/40">
      <CardHeader className="flex-row items-start justify-between gap-2 p-4">
        <div className="flex items-center gap-2">
          <div className="flex size-7 items-center justify-center rounded-md border border-neutral-800 bg-neutral-900">
            <ClipboardList className="size-3.5 text-neutral-400" />
          </div>
          <CardTitle>需求摘要</CardTitle>
        </div>
        <div className="flex items-center gap-1.5">
          <Badge variant="secondary">仅作参考</Badge>
          <Button
            variant="ghost"
            size="sm"
            className="h-7 px-2"
            onClick={onReload}
            title="刷新需求摘要"
          >
            <RefreshCw className="size-3" />
          </Button>
        </div>
      </CardHeader>

      <CardContent className="space-y-4 px-4 pb-4">
        {loading ? (
          <div className="flex items-center gap-2 py-6 text-xs text-neutral-500">
            <Loader2 className="size-4 animate-spin" />
            正在加载需求…
          </div>
        ) : error && !requirement ? (
          <div className="space-y-2 rounded-lg border border-red-900/40 bg-red-950/10 p-3">
            <div className="flex items-start gap-2">
              <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-red-400" />
              <p className="break-words text-[11px] leading-5 text-red-300">
                {error}
              </p>
            </div>
            <Button variant="outline" size="sm" onClick={onReload}>
              <RefreshCw className="size-3.5" />
              重试
            </Button>
          </div>
        ) : (
          <>
            <SummaryBlock label="目标">
              {goal ? (
                <p className="whitespace-pre-wrap break-words text-xs leading-5 text-neutral-200">
                  {goal}
                </p>
              ) : (
                <EmptyLine />
              )}
            </SummaryBlock>

            <SummaryBlock label="约束">
              <SummaryLines items={constraints} />
            </SummaryBlock>

            <SummaryBlock label="假设">
              <SummaryLines items={assumptions} />
            </SummaryBlock>

            <SummaryBlock label="验收标准">
              <SummaryLines items={acceptance} />
            </SummaryBlock>

            <SummaryBlock label="待确认问题">
              {questions.length === 0 ? (
                <p className="text-[11px] text-neutral-600">暂无待确认问题</p>
              ) : (
                <ul className="space-y-1.5">
                  {questions.map((question, index) => (
                    <li
                      key={`${question.text}-${index}`}
                      className="flex items-start gap-2 text-[11px] leading-5"
                    >
                      {question.resolved ? (
                        <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-emerald-400" />
                      ) : (
                        <Circle className="mt-0.5 size-3.5 shrink-0 text-amber-400" />
                      )}
                      <span
                        className={
                          question.resolved
                            ? 'text-neutral-500 line-through'
                            : 'text-neutral-300'
                        }
                      >
                        {question.text}
                        <span className="ml-1 text-[10px] text-neutral-600">
                          （{question.resolved ? '已解决' : '待确认'}）
                        </span>
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </SummaryBlock>

            {error ? (
              <p className="break-words text-[11px] leading-5 text-red-400">
                {error}
              </p>
            ) : null}
          </>
        )}
      </CardContent>
    </Card>
  )
}

function SummaryBlock({
  label,
  children,
}: {
  label: string
  children: ReactNode
}) {
  return (
    <div className="space-y-1.5">
      <p className="text-[10px] font-medium uppercase tracking-wider text-neutral-500">
        {label}
      </p>
      {children}
    </div>
  )
}

function SummaryLines({ items }: { items: string[] }) {
  if (items.length === 0) return <EmptyLine />
  return (
    <ul className="space-y-1">
      {items.map((item, index) => (
        <li
          key={`${item}-${index}`}
          className="flex items-start gap-1.5 whitespace-pre-wrap break-words text-[11px] leading-5 text-neutral-300"
        >
          <span className="mt-[7px] size-1 shrink-0 rounded-full bg-neutral-600" />
          <span>{item}</span>
        </li>
      ))}
    </ul>
  )
}

function EmptyLine() {
  return <p className="text-[11px] text-neutral-600">未填写</p>
}

const TASK_STATUS_META: Record<
  TaskStatus,
  { label: string; variant: 'secondary' | 'warning' | 'success' | 'destructive' }
> = {
  todo: { label: '待做', variant: 'secondary' },
  doing: { label: '在做', variant: 'warning' },
  done: { label: '已完成', variant: 'success' },
  blocked: { label: '阻塞', variant: 'destructive' },
}

const TASK_ORDER: Record<TaskStatus, number> = {
  doing: 0,
  todo: 1,
  blocked: 2,
  done: 3,
}

function taskUpdatedMs(task: AgentTask): number {
  const value = Date.parse(task.updated_at)
  return Number.isNaN(value) ? 0 : value
}

function TasksCard({
  agentId,
  reloadToken,
}: {
  agentId?: string
  reloadToken: number
}) {
  const [items, setItems] = useState<AgentTask[]>([])
  const [archived, setArchived] = useState<AgentTask[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [localToken, setLocalToken] = useState(0)

  useEffect(() => {
    if (!agentId) {
      setItems([])
      setArchived([])
      setLoading(false)
      setError(null)
      return
    }
    let cancelled = false
    const currentAgentId = agentId
    async function fetchTasks(showLoading: boolean) {
      if (showLoading) setLoading(true)
      try {
        const data = await listTasks(currentAgentId)
        if (!cancelled) {
          setItems(data.items)
          setArchived(data.archived ?? [])
          setError(null)
        }
      } catch (err: unknown) {
        if (!cancelled) setError(getErrorMessage(err))
      } finally {
        if (!cancelled && showLoading) setLoading(false)
      }
    }
    void fetchTasks(items.length === 0)
    // SSE 事件之外再加兜底轮询：保证 Builder 脚本更新任务表后页面一定能刷到
    const timer = window.setInterval(() => void fetchTasks(false), 3000)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agentId, reloadToken, localToken])

  const sorted = [...items].sort((a, b) => {
    const statusDiff = TASK_ORDER[a.status] - TASK_ORDER[b.status]
    if (statusDiff !== 0) return statusDiff
    return taskUpdatedMs(b) - taskUpdatedMs(a)
  })
  const groups = (['doing', 'todo', 'blocked', 'done'] as TaskStatus[])
    .map((status) => ({
      status,
      meta: TASK_STATUS_META[status],
      tasks: sorted.filter((task) => task.status === status),
    }))
    .filter((group) => group.tasks.length > 0)
  const doingCount = items.filter((item) => item.status === 'doing').length
  const todoCount = items.filter((item) => item.status === 'todo').length
  const doneCount = items.filter((item) => item.status === 'done').length
  const todoFull = todoCount >= 10

  return (
    <Card className="bg-neutral-900/40">
      <CardHeader className="flex-row items-start justify-between gap-2 p-4">
        <div className="flex items-center gap-2">
          <div className="flex size-7 items-center justify-center rounded-md border border-neutral-800 bg-neutral-900">
            <ListTodo className="size-3.5 text-neutral-400" />
          </div>
          <CardTitle>任务表</CardTitle>
        </div>
        <div className="flex flex-wrap items-center justify-end gap-1.5">
          {doingCount > 0 ? (
            <Badge variant="warning">在做 {doingCount}</Badge>
          ) : null}
          {items.length > 0 ? (
            <Badge variant={todoFull ? 'warning' : 'secondary'}>
              待做 {todoCount}/10
            </Badge>
          ) : null}
          {doneCount > 0 ? (
            <Badge variant="success">最近完成 {doneCount}/5</Badge>
          ) : null}
          <Button
            variant="ghost"
            size="sm"
            className="h-7 px-2"
            onClick={() => setLocalToken((token) => token + 1)}
            title="刷新任务"
          >
            <RefreshCw className="size-3" />
          </Button>
        </div>
      </CardHeader>

      <CardContent className="space-y-2 px-4 pb-4">
        <p className="text-[10px] leading-4 text-neutral-600">
          由 Builder 在对话中自动维护，只读；调用 platform_tasks 后实时刷新。改代码前必须先进入任务表；待做上限 10 条，最近完成保留 5 条，更早自动归档。
        </p>
        {todoFull ? (
          <div className="rounded-md border border-amber-900/50 bg-amber-950/20 px-2.5 py-2 text-[10px] leading-4 text-amber-300">
            待做任务已满 10 条，Builder 需要先完成、删除或归档旧任务，或把暂不做的标记为阻塞，才能继续添加。
          </div>
        ) : null}
        {loading && items.length === 0 ? (
          <div className="flex items-center gap-2 py-4 text-[11px] text-neutral-500">
            <Loader2 className="size-3 animate-spin" />
            正在加载任务…
          </div>
        ) : error ? (
          <div className="flex items-center gap-1.5 rounded-md border border-amber-900/50 bg-amber-950/20 px-2.5 py-2 text-[10px] text-amber-300">
            <AlertTriangle className="size-3" />
            {error}
          </div>
        ) : items.length === 0 ? (
          <div className="rounded-md border border-dashed border-neutral-800 px-2.5 py-3 text-center text-[10px] leading-4 text-neutral-500">
            暂无任务。在对话里明确要做的事情后，Builder 会自动记到这里。
          </div>
        ) : (
          <div className="space-y-2.5">
            {groups.map((group) => (
              <div key={group.status} className="space-y-1.5">
                <div className="flex items-center justify-between px-0.5">
                  <span className="flex items-center gap-1.5 text-[10px] font-medium text-neutral-500">
                    {group.status === 'doing' ? (
                      <Loader2 className="size-3 animate-spin text-amber-400" />
                    ) : group.status === 'done' ? (
                      <CheckCircle2 className="size-3 text-emerald-400" />
                    ) : (
                      <Circle className="size-3 text-neutral-600" />
                    )}
                    {group.meta.label}
                  </span>
                  <span className="text-[10px] text-neutral-600">
                    {group.tasks.length}
                  </span>
                </div>
                <ul className="space-y-1.5">
                  {group.tasks.map((task) => (
                    <li
                      key={task.id}
                      className={cn(
                        'rounded-md border bg-neutral-950/40 px-2.5 py-2',
                        task.status === 'doing'
                          ? 'border-amber-800/50'
                          : task.status === 'done'
                            ? 'border-emerald-900/40'
                            : 'border-neutral-800',
                      )}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span
                          className={
                            task.status === 'done'
                              ? 'break-words text-[11px] font-medium text-neutral-400'
                              : 'break-words text-[11px] font-medium text-neutral-200'
                          }
                        >
                          {task.title}
                        </span>
                        <Badge variant={group.meta.variant} className="shrink-0">
                          {group.meta.label}
                        </Badge>
                      </div>
                      {task.detail ? (
                        <p className="mt-1 whitespace-pre-wrap break-words text-[10px] leading-4 text-neutral-500">
                          {task.detail}
                        </p>
                      ) : null}
                      <p className="mt-1 text-[10px] text-neutral-600">
                        更新于 {formatDateTime(task.updated_at)}
                      </p>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        )}
        {archived.length > 0 ? (
          <details className="rounded-md border border-neutral-800 bg-neutral-950/30 px-2.5 py-2">
            <summary className="cursor-pointer text-[10px] text-neutral-500 hover:text-neutral-300">
              已归档 {archived.length} 条（保留历史，不注入 Builder；最近完成超过 5 条时最早完成的会自动归档到这里）
            </summary>
            <ul className="mt-2 space-y-1.5">
              {archived.map((task) => {
                const meta = TASK_STATUS_META[task.status]
                return (
                  <li
                    key={task.id}
                    className="flex items-start justify-between gap-2 border-t border-neutral-800/60 pt-1.5 first:border-t-0 first:pt-0"
                  >
                    <div className="min-w-0">
                      <p className="break-words text-[10px] text-neutral-500">
                        {task.title}
                      </p>
                      {task.detail ? (
                        <p className="mt-0.5 break-words text-[10px] text-neutral-600">
                          {task.detail}
                        </p>
                      ) : null}
                      {task.archived_at ? (
                        <p className="mt-0.5 text-[10px] text-neutral-700">
                          归档于 {formatDateTime(task.archived_at)}
                        </p>
                      ) : null}
                    </div>
                    <Badge variant={meta.variant} className="shrink-0">
                      {meta.label}
                    </Badge>
                  </li>
                )
              })}
            </ul>
          </details>
        ) : null}
      </CardContent>
    </Card>
  )
}
