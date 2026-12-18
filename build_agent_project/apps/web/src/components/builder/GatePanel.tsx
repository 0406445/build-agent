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
  CardFooter,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { formatDateTime } from '@/lib/format'

interface GatePanelProps {
  agentId?: string
  requirement: Requirement | null
  requirementLoading: boolean
  requirementError: string | null
  requirementNotice: string | null
  confirmingRequirement: boolean
  onReloadRequirement: () => void
  onConfirmRequirement: () => void
  tasksReloadToken: number
}

export function GatePanel({
  agentId,
  requirement,
  requirementLoading,
  requirementError,
  requirementNotice,
  confirmingRequirement,
  onReloadRequirement,
  onConfirmRequirement,
  tasksReloadToken,
}: GatePanelProps) {
  return (
    <section
      className="flex min-h-0 flex-col gap-3 xl:overflow-y-auto"
      aria-label="需求与任务"
    >
      <RequirementSummaryCard
        requirement={requirement}
        loading={requirementLoading}
        error={requirementError}
        notice={requirementNotice}
        confirming={confirmingRequirement}
        onReload={onReloadRequirement}
        onConfirm={onConfirmRequirement}
      />
      <TasksCard agentId={agentId} reloadToken={tasksReloadToken} />
    </section>
  )
}

function RequirementSummaryCard({
  requirement,
  loading,
  error,
  notice,
  confirming,
  onReload,
  onConfirm,
}: {
  requirement: Requirement | null
  loading: boolean
  error: string | null
  notice: string | null
  confirming: boolean
  onReload: () => void
  onConfirm: () => void
}) {
  const confirmed = Boolean(requirement?.confirmed_at)
  const goal = requirement?.goal ?? ''
  const constraints = requirement?.constraints ?? []
  const assumptions = requirement?.assumptions ?? []
  const acceptance = requirement?.acceptance ?? []
  const questions: OpenQuestion[] = requirement?.open_questions ?? []
  const unresolved = questions.filter((question) => !question.resolved).length
  const canConfirm =
    Boolean(goal.trim()) && unresolved === 0 && !confirming && !loading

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
          <Badge variant={confirmed ? 'success' : 'warning'}>
            {confirmed ? '已确认' : '待确认'}
          </Badge>
          <Button
            variant="ghost"
            size="sm"
            className="h-7 px-2"
            onClick={onReload}
            title="刷新需求"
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
          </>
        )}
      </CardContent>

      <CardFooter className="flex-col items-stretch gap-2 px-4 pb-4">
        {notice ? (
          <p className="flex items-center gap-1.5 text-[11px] text-emerald-400">
            <CheckCircle2 className="size-3.5" />
            {notice}
          </p>
        ) : null}
        {error ? (
          <p className="break-words text-[11px] leading-5 text-red-400">
            {error}
          </p>
        ) : null}
        {confirmed ? (
          <p className="text-center text-[10px] leading-4 text-neutral-600">
            确认于{' '}
            {requirement?.confirmed_at
              ? formatDateTime(requirement.confirmed_at)
              : '—'}
          </p>
        ) : (
          <>
            <Button
              size="sm"
              onClick={onConfirm}
              disabled={!canConfirm}
              title={
                !goal.trim()
                  ? '请先让 Builder 补全需求目标'
                  : unresolved > 0
                    ? `还有 ${unresolved} 个待确认问题`
                    : undefined
              }
            >
              {confirming ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <CheckCircle2 className="size-3.5" />
              )}
              确认需求
            </Button>
            <p className="text-center text-[10px] leading-4 text-neutral-600">
              {!goal.trim()
                ? '需求卡还没有目标。在对话里告诉 Builder 要做什么。'
                : unresolved > 0
                  ? `还有 ${unresolved} 个待确认问题，回答后由 Builder 写入需求卡。`
                  : '确认需求后才能 Build 草稿。'}
            </p>
          </>
        )}
      </CardFooter>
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

function TasksCard({
  agentId,
  reloadToken,
}: {
  agentId?: string
  reloadToken: number
}) {
  const [items, setItems] = useState<AgentTask[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [localToken, setLocalToken] = useState(0)

  useEffect(() => {
    if (!agentId) {
      setItems([])
      setLoading(false)
      setError(null)
      return
    }
    let cancelled = false
    setLoading(true)
    setError(null)
    listTasks(agentId)
      .then((data) => {
        if (!cancelled) setItems(data.items)
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(getErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [agentId, reloadToken, localToken])

  const sorted = items
    .map((item, index) => ({ item, index }))
    .sort(
      (a, b) =>
        TASK_ORDER[a.item.status] - TASK_ORDER[b.item.status] ||
        a.index - b.index,
    )
    .map(({ item }) => item)
  const doneCount = items.filter((item) => item.status === 'done').length

  return (
    <Card className="bg-neutral-900/40">
      <CardHeader className="flex-row items-start justify-between gap-2 p-4">
        <div className="flex items-center gap-2">
          <div className="flex size-7 items-center justify-center rounded-md border border-neutral-800 bg-neutral-900">
            <ListTodo className="size-3.5 text-neutral-400" />
          </div>
          <CardTitle>任务表</CardTitle>
        </div>
        <div className="flex items-center gap-1.5">
          {items.length > 0 ? (
            <Badge variant="secondary">
              {doneCount}/{items.length} 已完成
            </Badge>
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
          由 Builder 在对话中自动维护，只读。
        </p>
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
          <ul className="space-y-1.5">
            {sorted.map((task) => {
              const meta = TASK_STATUS_META[task.status]
              return (
                <li
                  key={task.id}
                  className="rounded-md border border-neutral-800 bg-neutral-950/40 px-2.5 py-2"
                >
                  <div className="flex items-start justify-between gap-2">
                    <span
                      className={
                        task.status === 'done'
                          ? 'break-words text-[11px] font-medium text-neutral-500 line-through'
                          : 'break-words text-[11px] font-medium text-neutral-200'
                      }
                    >
                      {task.title}
                    </span>
                    <Badge variant={meta.variant} className="shrink-0">
                      {meta.label}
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
              )
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}
