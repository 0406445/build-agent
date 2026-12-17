import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  Box,
  Check,
  CheckCircle2,
  Circle,
  ClipboardList,
  Clock,
  FileText,
  FlaskConical,
  Gauge,
  Hammer,
  KeyRound,
  Loader2,
  Lock,
  PlayCircle,
  Plus,
  RefreshCw,
  Save,
  ShieldCheck,
  Sparkles,
  Trash2,
  Workflow,
  XCircle,
  type LucideIcon,
} from 'lucide-react'
import type { Build, OpenQuestion, Requirement } from '@shared/types'
import type { DesignPayload } from '@/api/design'
import type { AgentRuntimeConfig } from '@/api/runtime'
import type { RequirementInput } from '@/api/requirement'
import {
  createAgentEnv,
  deleteAgentEnv,
  listAgentEnv,
  type AgentEnvInfo,
} from '@/api/env'
import { getErrorMessage } from '@/api/client'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardFooter,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { formatDateTime, formatDuration } from '@/lib/format'
import { cn } from '@/lib/utils'
import type { BuildMode, BuildPhase, GraphPhase } from './types'

const designSummary = [
  { label: '节点', value: 'research → agent ⇄ tools' },
  {
    label: '边',
    value: 'START → research → agent；agent → tools / END（条件）',
  },
  {
    label: '工具',
    value: 'order_lookup · logistics_query · refund_check（HITL）',
  },
  { label: '子图', value: 'research（模板预置，可后续替换）' },
]

type ValidationStatus =
  | 'idle'
  | 'running'
  | 'passed'
  | 'failed'
  | 'no-graph'
  | 'timeout'

interface GatePanelProps {
  agentId?: string
  requirement: Requirement | null
  requirementLoading: boolean
  requirementError: string | null
  requirementNotice: string | null
  savingRequirement: boolean
  confirmingRequirement: boolean
  onReloadRequirement: () => void
  onSaveRequirement: (input: RequirementInput) => void
  onConfirmRequirement: (input: RequirementInput) => void
  buildPhase: BuildPhase
  buildMode: BuildMode
  build: Build | null
  buildError: string | null
  graphPhase: GraphPhase
  graphNodeCount: number | null
  onViewLogs: () => void
  onMockBuild: () => void
  design: DesignPayload | null
  designLoading: boolean
  designError: string | null
  onReloadDesign: () => void
  runtimeConfig: AgentRuntimeConfig | null
  runtimeLoading: boolean
  runtimeSaving: boolean
  runtimeError: string | null
  runtimeNotice: string | null
  onSaveRuntimeConfig: (config: AgentRuntimeConfig) => void
}

export function GatePanel({
  agentId,
  requirement,
  requirementLoading,
  requirementError,
  requirementNotice,
  savingRequirement,
  confirmingRequirement,
  onReloadRequirement,
  onSaveRequirement,
  onConfirmRequirement,
  buildPhase,
  buildMode,
  build,
  buildError,
  graphPhase,
  graphNodeCount,
  onViewLogs,
  onMockBuild,
  design,
  designLoading,
  designError,
  onReloadDesign,
  runtimeConfig,
  runtimeLoading,
  runtimeSaving,
  runtimeError,
  runtimeNotice,
  onSaveRuntimeConfig,
}: GatePanelProps) {
  const [goal, setGoal] = useState('')
  const [constraints, setConstraints] = useState('')
  const [assumptions, setAssumptions] = useState('')
  const [acceptance, setAcceptance] = useState('')
  const [questions, setQuestions] = useState<OpenQuestion[]>([])

  useEffect(() => {
    if (!requirement) {
      setGoal('')
      setConstraints('')
      setAssumptions('')
      setAcceptance('')
      setQuestions([])
      return
    }
    setGoal(requirement.goal)
    setConstraints(requirement.constraints.join('\n'))
    setAssumptions(requirement.assumptions.join('\n'))
    setAcceptance(requirement.acceptance.join('\n'))
    setQuestions(requirement.open_questions.map((item) => ({ ...item })))
  }, [requirement])

  const confirmed = Boolean(requirement?.confirmed_at)
  const unresolved = questions.filter((question) => !question.resolved).length
  const busy = savingRequirement || confirmingRequirement
  const canConfirm =
    Boolean(goal.trim()) &&
    unresolved === 0 &&
    !busy &&
    !requirementLoading &&
    !(requirementError && !requirement)

  function toggleQuestion(index: number) {
    setQuestions((prev) =>
      prev.map((item, itemIndex) =>
        itemIndex === index ? { ...item, resolved: !item.resolved } : item,
      ),
    )
  }

  function buildInput(): RequirementInput {
    return {
      goal: goal.trim(),
      constraints: splitLines(constraints),
      open_questions: questions.map((item) => ({
        text: item.text,
        resolved: item.resolved,
      })),
      assumptions: splitLines(assumptions),
      acceptance: splitLines(acceptance),
    }
  }

  return (
    <section
      className="flex min-h-0 flex-col gap-3 xl:overflow-y-auto"
      aria-label="需求、设计与验证"
    >
      <Card className="bg-neutral-900/40">
        <CardHeader className="flex-row items-start justify-between gap-2 p-4">
          <div className="flex items-center gap-2">
            <div className="flex size-7 items-center justify-center rounded-md border border-neutral-800 bg-neutral-900">
              <ClipboardList className="size-3.5 text-neutral-400" />
            </div>
            <CardTitle>需求</CardTitle>
          </div>
          <Badge variant={confirmed ? 'success' : 'warning'}>
            {confirmed ? '已确认' : '待确认'}
          </Badge>
        </CardHeader>

        <CardContent className="space-y-4 px-4 pb-4">
          {requirementLoading ? (
            <div className="flex items-center gap-2 py-6 text-xs text-neutral-500">
              <Loader2 className="size-4 animate-spin" />
              正在加载需求…
            </div>
          ) : requirementError && !requirement ? (
            <div className="space-y-2 rounded-lg border border-red-900/40 bg-red-950/10 p-3">
              <div className="flex items-start gap-2">
                <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-red-400" />
                <p className="break-words text-[11px] leading-5 text-red-300">
                  {requirementError}
                </p>
              </div>
              <Button
                variant="outline"
                size="sm"
                onClick={onReloadRequirement}
              >
                <RefreshCw className="size-3.5" />
                重试
              </Button>
            </div>
          ) : (
            <>
              <div className="space-y-1.5">
                <label
                  htmlFor="requirement-goal"
                  className="text-[10px] font-medium uppercase tracking-wider text-neutral-500"
                >
                  目标
                </label>
                <textarea
                  id="requirement-goal"
                  value={goal}
                  onChange={(event) => setGoal(event.target.value)}
                  rows={3}
                  placeholder="一句话说明这个 Agent 要解决什么问题…"
                  className="w-full resize-y rounded-md border border-neutral-800 bg-neutral-950/60 px-2.5 py-2 text-xs leading-5 text-neutral-300 outline-none placeholder:text-neutral-600 focus-visible:border-neutral-600 focus-visible:ring-2 focus-visible:ring-neutral-800"
                />
              </div>

              <RequirementLines
                id="requirement-constraints"
                label="约束"
                value={constraints}
                onChange={setConstraints}
                placeholder="每行一条约束"
              />

              <div className="space-y-1.5">
                <p className="text-[10px] font-medium uppercase tracking-wider text-neutral-500">
                  待确认问题
                </p>
                {questions.length === 0 ? (
                  <p className="text-[11px] text-neutral-600">
                    暂无待确认问题
                  </p>
                ) : (
                  <ul className="space-y-2">
                    {questions.map((question, index) => (
                      <li key={`${question.text}-${index}`}>
                        <label className="flex items-start gap-2 text-xs leading-5">
                          <input
                            type="checkbox"
                            checked={question.resolved}
                            onChange={() => toggleQuestion(index)}
                            className="mt-1 size-3.5 shrink-0 accent-neutral-200"
                          />
                          <span
                            className={cn(
                              'text-neutral-400',
                              question.resolved &&
                                'text-neutral-600 line-through',
                            )}
                          >
                            {question.text}
                          </span>
                        </label>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <RequirementLines
                id="requirement-assumptions"
                label="假设"
                value={assumptions}
                onChange={setAssumptions}
                placeholder="每行一条假设"
              />

              <RequirementLines
                id="requirement-acceptance"
                label="验收标准"
                value={acceptance}
                onChange={setAcceptance}
                placeholder="每行一条验收标准"
              />

              {requirementNotice ? (
                <p className="flex items-center gap-1.5 text-[11px] text-emerald-400">
                  <CheckCircle2 className="size-3.5" />
                  {requirementNotice}
                </p>
              ) : null}
              {requirementError ? (
                <p className="break-words text-[11px] leading-5 text-red-400">
                  {requirementError}
                </p>
              ) : null}
            </>
          )}
        </CardContent>

        <CardFooter className="flex-col items-stretch gap-2 px-4 pb-4">
          <div className="flex gap-2">
            <Button
              variant="outline"
              size="sm"
              className="flex-1"
              onClick={() => onSaveRequirement(buildInput())}
              disabled={busy || requirementLoading}
            >
              {savingRequirement ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Save className="size-3.5" />
              )}
              保存
            </Button>
            {confirmed ? (
              <Button variant="secondary" size="sm" className="flex-1" disabled>
                <CheckCircle2 className="size-3.5" />
                需求已确认
              </Button>
            ) : (
              <Button
                size="sm"
                className="flex-1"
                onClick={() => onConfirmRequirement(buildInput())}
                disabled={!canConfirm}
                title={
                  !goal.trim()
                    ? '请先填写目标'
                    : unresolved > 0
                      ? `还有 ${unresolved} 个待确认问题`
                      : undefined
                }
              >
                {confirmingRequirement ? (
                  <Loader2 className="size-3.5 animate-spin" />
                ) : (
                  <Check className="size-3.5" />
                )}
                确认需求
              </Button>
            )}
          </div>
          <p className="text-center text-[10px] leading-4 text-neutral-600">
            {confirmed && requirement?.confirmed_at
              ? `确认于 ${formatDateTime(requirement.confirmed_at)}`
              : !goal.trim()
                ? '请先填写目标'
                : unresolved > 0
                  ? `还有 ${unresolved} 个待确认问题`
                  : '保存后确认需求，才能 Build 草稿。'}
          </p>
        </CardFooter>
      </Card>

      <DesignCard
        design={design}
        loading={designLoading}
        error={designError}
        onReload={onReloadDesign}
      />

      <RuntimeCard
        config={runtimeConfig}
        loading={runtimeLoading}
        saving={runtimeSaving}
        error={runtimeError}
        notice={runtimeNotice}
        onSave={onSaveRuntimeConfig}
      />

      <AgentEnvCard agentId={agentId} />

      <ValidationCard
        buildPhase={buildPhase}
        buildMode={buildMode}
        build={build}
        buildError={buildError}
        graphPhase={graphPhase}
        graphNodeCount={graphNodeCount}
        onViewLogs={onViewLogs}
        onMockBuild={onMockBuild}
      />
    </section>
  )
}


function DesignCard({
  design,
  loading,
  error,
  onReload,
}: {
  design: DesignPayload | null
  loading: boolean
  error: string | null
  onReload: () => void
}) {
  const scenarios = design?.scenarios ?? []
  const flows = design?.flows ?? []
  const impl = design?.implementation_map ?? []
  const done = impl.filter((item) => item.status === 'done').length
  const issues = design?.issues ?? []
  const [showAllIssues, setShowAllIssues] = useState(false)
  const outcome = design?.contract?.outcome?.trim()
  const empty = !loading && !error && !outcome && scenarios.length === 0

  return (
    <Card className="bg-neutral-900/40">
      <CardHeader className="flex-row items-start justify-between gap-2 p-4">
        <div className="flex items-center gap-2">
          <div className="flex size-7 items-center justify-center rounded-md border border-neutral-800 bg-neutral-900">
            <ClipboardList className="size-3.5 text-neutral-400" />
          </div>
          <CardTitle>设计契约</CardTitle>
        </div>
        <div className="flex items-center gap-1.5">
          {scenarios.length > 0 ? (
            <Badge variant="secondary">{scenarios.length} 个场景</Badge>
          ) : null}
          {issues.length > 0 ? (
            <Badge variant="warning">{issues.length} 条待处理</Badge>
          ) : null}
          <Button variant="ghost" size="sm" className="h-7 px-2" onClick={onReload}>
            <RefreshCw className="size-3" />
          </Button>
        </div>
      </CardHeader>

      <CardContent className="space-y-3 px-4 pb-4">
        {loading ? (
          <div className="flex items-center gap-2 text-[11px] text-neutral-500">
            <Loader2 className="size-3 animate-spin" />
            正在读取设计契约…
          </div>
        ) : error ? (
          <div className="flex items-center gap-1.5 rounded-md border border-amber-900/50 bg-amber-950/20 px-2.5 py-2 text-[10px] text-amber-300">
            <AlertTriangle className="size-3" />
            {error}
          </div>
        ) : empty ? (
          <div className="rounded-md border border-dashed border-neutral-800 px-2.5 py-2 text-[10px] leading-4 text-neutral-500">
            还没有设计契约。让 Builder 先梳理场景，或在对话里继续完善；构建时会自动读取
            <code className="mx-1 rounded bg-neutral-800 px-1">design.json</code>。
          </div>
        ) : (
          <>
            {outcome ? (
              <p className="text-[11px] leading-5 text-neutral-300">{outcome}</p>
            ) : null}

            {design?.contract?.authority || design?.contract?.global_completion ? (
              <dl className="space-y-2">
                {design.contract.authority ? (
                  <div>
                    <dt className="text-[10px] uppercase tracking-wider text-neutral-500">权限</dt>
                    <dd className="mt-0.5 text-[11px] text-neutral-400">{design.contract.authority}</dd>
                  </div>
                ) : null}
                {design.contract.global_completion ? (
                  <div>
                    <dt className="text-[10px] uppercase tracking-wider text-neutral-500">完成定义</dt>
                    <dd className="mt-0.5 text-[11px] text-neutral-400">{design.contract.global_completion}</dd>
                  </div>
                ) : null}
              </dl>
            ) : null}

            {scenarios.length > 0 ? (
              <div className="space-y-2">
                <p className="text-[10px] uppercase tracking-wider text-neutral-500">业务场景</p>
                <ul className="space-y-1.5">
                  {scenarios.slice(0, 6).map((scenario, index) => (
                    <li
                      key={`${scenario.name ?? 'scenario'}-${index}`}
                      className="rounded-md border border-neutral-800 bg-neutral-950/40 px-2.5 py-2"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[11px] font-medium text-neutral-200">
                          {scenario.name || '未命名场景'}
                        </span>
                        <span className="text-[9px] text-neutral-500">
                          {scenario.disposition ?? 'active'}
                        </span>
                      </div>
                      {scenario.trigger ? (
                        <p className="mt-0.5 text-[10px] leading-4 text-neutral-500">
                          {scenario.trigger}
                        </p>
                      ) : null}
                      {scenario.acceptance ? (
                        <p className="text-[10px] leading-4 text-neutral-600">
                          验收：{scenario.acceptance}
                        </p>
                      ) : null}
                    </li>
                  ))}
                  {scenarios.length > 6 ? (
                    <li className="text-[10px] text-neutral-600">还有 {scenarios.length - 6} 个场景…</li>
                  ) : null}
                </ul>
              </div>
            ) : null}

            {issues.length > 0 ? (
              <div className="rounded-md border border-amber-900/50 bg-amber-950/20 px-2.5 py-2">
                <div className="flex items-center gap-1.5 text-[10px] font-medium text-amber-300">
                  <AlertTriangle className="size-3" />
                  设计还需要处理
                </div>
                <ul className="mt-1 space-y-1">
                  {(showAllIssues ? issues : issues.slice(0, 4)).map((issue, index) => (
                    <li
                      key={`${issue.code ?? 'issue'}-${index}`}
                      className="text-[10px] leading-4 text-amber-200/80"
                    >
                      · {issue.message}
                    </li>
                  ))}
                  {issues.length > 4 ? (
                    <li>
                      <button
                        type="button"
                        className="text-[10px] text-amber-300/80 underline-offset-2 hover:underline"
                        onClick={() => setShowAllIssues((value) => !value)}
                      >
                        {showAllIssues ? '收起' : `查看全部 ${issues.length} 条`}
                      </button>
                    </li>
                  ) : null}
                </ul>
              </div>
            ) : null}

            <div className="flex items-center justify-between rounded-md border border-neutral-800 px-2.5 py-2 text-[10px] text-neutral-500">
              <span className="inline-flex items-center gap-1.5">
                <Workflow className="size-3" />
                {flows.length} 条业务流
              </span>
              <span>
                实现 {done}/{impl.length}
              </span>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  )
}


function RuntimeCard({
  config,
  loading,
  saving,
  error,
  notice,
  onSave,
}: {
  config: AgentRuntimeConfig | null
  loading: boolean
  saving: boolean
  error: string | null
  notice: string | null
  onSave: (config: AgentRuntimeConfig) => void
}) {
  const defaults: AgentRuntimeConfig = {
    memory_mb: 1024,
    cpu: 2,
    max_concurrency: 2,
    idle_minutes: 30,
  }
  const [draft, setDraft] = useState<AgentRuntimeConfig>(config ?? defaults)

  useEffect(() => {
    if (config) setDraft(config)
  }, [config])

  return (
    <Card className="bg-neutral-900/40">
      <CardHeader className="flex-row items-center justify-between gap-2 p-4">
        <div className="flex items-center gap-2">
          <div className="flex size-7 items-center justify-center rounded-md border border-neutral-800 bg-neutral-900">
            <Gauge className="size-3.5 text-neutral-400" />
          </div>
          <CardTitle>运行资源</CardTitle>
        </div>
        <Badge variant="secondary">下次启动生效</Badge>
      </CardHeader>
      <CardContent className="space-y-3 px-4 pb-4">
        {loading ? (
          <p className="flex items-center gap-1.5 text-[11px] text-neutral-500">
            <Loader2 className="size-3 animate-spin" />
            正在读取配置…
          </p>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-2">
              <label className="space-y-1">
                <span className="text-[10px] text-neutral-500">内存上限</span>
                <select
                  value={draft.memory_mb}
                  onChange={(event) =>
                    setDraft((current) => ({ ...current, memory_mb: Number(event.target.value) }))
                  }
                  className="w-full rounded-md border border-neutral-800 bg-neutral-950 px-2 py-1.5 text-[11px] text-neutral-200 outline-none"
                >
                  {[512, 1024, 2048, 4096].map((value) => (
                    <option key={value} value={value}>
                      {value >= 1024 ? `${value / 1024} GB` : `${value} MB`}
                    </option>
                  ))}
                </select>
              </label>
              <label className="space-y-1">
                <span className="text-[10px] text-neutral-500">CPU 上限</span>
                <select
                  value={draft.cpu}
                  onChange={(event) =>
                    setDraft((current) => ({ ...current, cpu: Number(event.target.value) }))
                  }
                  className="w-full rounded-md border border-neutral-800 bg-neutral-950 px-2 py-1.5 text-[11px] text-neutral-200 outline-none"
                >
                  {[0.5, 1, 2, 4].map((value) => (
                    <option key={value} value={value}>
                      {value} 核
                    </option>
                  ))}
                </select>
              </label>
              <label className="space-y-1">
                <span className="text-[10px] text-neutral-500">并发 run</span>
                <select
                  value={draft.max_concurrency}
                  onChange={(event) =>
                    setDraft((current) => ({
                      ...current,
                      max_concurrency: Number(event.target.value),
                    }))
                  }
                  className="w-full rounded-md border border-neutral-800 bg-neutral-950 px-2 py-1.5 text-[11px] text-neutral-200 outline-none"
                >
                  {[1, 2, 3, 5].map((value) => (
                    <option key={value} value={value}>
                      {value}
                    </option>
                  ))}
                </select>
              </label>
              <label className="space-y-1">
                <span className="text-[10px] text-neutral-500">空闲回收</span>
                <select
                  value={draft.idle_minutes}
                  onChange={(event) =>
                    setDraft((current) => ({
                      ...current,
                      idle_minutes: Number(event.target.value),
                    }))
                  }
                  className="w-full rounded-md border border-neutral-800 bg-neutral-950 px-2 py-1.5 text-[11px] text-neutral-200 outline-none"
                >
                  {[5, 15, 30, 60, 120].map((value) => (
                    <option key={value} value={value}>
                      {value} 分钟
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[10px] text-neutral-600">内存/CPU 为容器上限，并发传给 Aegra worker</span>
              <Button size="sm" variant="outline" disabled={saving} onClick={() => onSave(draft)}>
                {saving ? '保存中…' : '保存'}
              </Button>
            </div>
            {notice ? <p className="text-[10px] text-emerald-300">{notice}</p> : null}
            {error ? <p className="text-[10px] text-red-400">{error}</p> : null}
          </>
        )}
      </CardContent>
    </Card>
  )
}

function AgentEnvCard({ agentId }: { agentId?: string }) {
  const [items, setItems] = useState<AgentEnvInfo[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadToken, setReloadToken] = useState(0)
  const [name, setName] = useState('')
  const [value, setValue] = useState('')
  const [adding, setAdding] = useState(false)
  const [deleting, setDeleting] = useState<string | null>(null)
  const [pendingDelete, setPendingDelete] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  useEffect(() => {
    if (!agentId) {
      setLoading(false)
      return
    }
    let cancelled = false
    setLoading(true)
    setError(null)
    listAgentEnv(agentId)
      .then((next) => {
        if (!cancelled) setItems(next)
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
  }, [agentId, reloadToken])

  async function handleAdd() {
    if (!agentId) return
    const trimmedName = name.trim()
    if (!trimmedName || !value) {
      setError('变量名和值不能为空')
      return
    }
    if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(trimmedName)) {
      setError('变量名只能包含字母、数字、下划线，且不能以数字开头')
      return
    }
    setAdding(true)
    setError(null)
    setNotice(null)
    try {
      await createAgentEnv(agentId, { name: trimmedName, value })
      setName('')
      setValue('')
      setNotice(`已保存 ${trimmedName}，下次运行/自测生效。`)
      setReloadToken((token) => token + 1)
    } catch (err: unknown) {
      setError(getErrorMessage(err))
    } finally {
      setAdding(false)
    }
  }

  async function handleDelete(envName: string) {
    if (!agentId) return
    setDeleting(envName)
    setError(null)
    setNotice(null)
    try {
      await deleteAgentEnv(agentId, envName)
      setPendingDelete(null)
      setNotice(`已删除 ${envName}，下次运行/自测生效。`)
      setReloadToken((token) => token + 1)
    } catch (err: unknown) {
      setError(getErrorMessage(err))
    } finally {
      setDeleting(null)
    }
  }

  return (
    <Card className="bg-neutral-900/40">
      <CardHeader className="flex-row items-center justify-between gap-2 p-4">
        <div className="flex items-center gap-2">
          <div className="flex size-7 items-center justify-center rounded-md border border-neutral-800 bg-neutral-900">
            <KeyRound className="size-3.5 text-neutral-400" />
          </div>
          <CardTitle>环境变量</CardTitle>
        </div>
        <Badge variant="secondary">加密存储 · 下次运行生效</Badge>
      </CardHeader>
      <CardContent className="space-y-3 px-4 pb-4">
        {loading ? (
          <p className="flex items-center gap-1.5 text-[11px] text-neutral-500">
            <Loader2 className="size-3 animate-spin" />
            正在读取环境变量…
          </p>
        ) : (
          <>
            {items.length === 0 ? (
              <p className="rounded-md border border-dashed border-neutral-800 px-2.5 py-3 text-center text-[10px] leading-4 text-neutral-500">
                暂无环境变量。保存后运行时会注入容器，Agent 代码通过
                <code className="mx-1 rounded bg-neutral-800 px-1">
                  os.getenv(&quot;KEY&quot;)
                </code>
                读取。
              </p>
            ) : (
              <div className="space-y-1.5">
                {items.map((item) => (
                  <div
                    key={item.name}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-neutral-800 bg-neutral-950/40 px-2.5 py-1.5"
                  >
                    <div className="min-w-0">
                      <p className="truncate font-mono text-[11px] text-neutral-200">
                        {item.name}
                      </p>
                      <p className="mt-0.5 text-[10px] text-neutral-600">
                        {item.masked} · {formatDateTime(item.updated_at)}
                      </p>
                    </div>
                    {pendingDelete === item.name ? (
                      <div className="flex items-center gap-1">
                        <Button
                          variant="destructive"
                          size="sm"
                          className="h-6 px-2 text-[10px]"
                          onClick={() => void handleDelete(item.name)}
                          disabled={deleting === item.name}
                        >
                          {deleting === item.name ? (
                            <Loader2 className="size-3 animate-spin" />
                          ) : null}
                          确认删除
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          className="h-6 px-2 text-[10px]"
                          onClick={() => setPendingDelete(null)}
                          disabled={deleting === item.name}
                        >
                          取消
                        </Button>
                      </div>
                    ) : (
                      <Button
                        variant="ghost"
                        size="sm"
                        className="h-6 px-2 text-[10px] text-neutral-400"
                        onClick={() => setPendingDelete(item.name)}
                      >
                        <Trash2 className="size-3" />
                        删除
                      </Button>
                    )}
                  </div>
                ))}
              </div>
            )}

            <div className="space-y-2 rounded-md border border-neutral-800 bg-neutral-950/40 p-2.5">
              <p className="text-[10px] font-medium text-neutral-400">
                新增 / 更新环境变量
              </p>
              <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)_auto] gap-2">
                <Input
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  placeholder="NAME"
                  aria-label="环境变量名"
                  className="h-8 font-mono text-[11px]"
                />
                <Input
                  type="password"
                  value={value}
                  onChange={(event) => setValue(event.target.value)}
                  placeholder="值"
                  autoComplete="off"
                  aria-label="环境变量值"
                  className="h-8 text-[11px]"
                />
                <Button
                  size="sm"
                  className="h-8"
                  onClick={() => void handleAdd()}
                  disabled={adding}
                >
                  {adding ? (
                    <Loader2 className="size-3 animate-spin" />
                  ) : (
                    <Plus className="size-3.5" />
                  )}
                  保存
                </Button>
              </div>
              <p className="text-[10px] leading-4 text-neutral-600">
                值不会回显。也可以在 Builder 对话里让 Builder 用{' '}
                <code className="rounded bg-neutral-800 px-1">
                  scripts/platform_env.mjs
                </code>{' '}
                设置。
              </p>
            </div>

            {notice ? <p className="text-[10px] text-emerald-300">{notice}</p> : null}
            {error ? <p className="break-words text-[10px] text-red-400">{error}</p> : null}
          </>
        )}
      </CardContent>
    </Card>
  )
}

function RequirementLines({
  id,
  label,
  value,
  onChange,
  placeholder,
}: {
  id: string
  label: string
  value: string
  onChange: (value: string) => void
  placeholder: string
}) {
  return (
    <div className="space-y-1.5">
      <label
        htmlFor={id}
        className="text-[10px] font-medium uppercase tracking-wider text-neutral-500"
      >
        {label}
      </label>
      <textarea
        id={id}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        rows={2}
        placeholder={placeholder}
        className="w-full resize-y rounded-md border border-neutral-800 bg-neutral-950/60 px-2.5 py-2 text-xs leading-5 text-neutral-300 outline-none placeholder:text-neutral-600 focus-visible:border-neutral-600 focus-visible:ring-2 focus-visible:ring-neutral-800"
      />
    </div>
  )
}

interface ValidationCardProps {
  buildPhase: BuildPhase
  buildMode: BuildMode
  build: Build | null
  buildError: string | null
  graphPhase: GraphPhase
  graphNodeCount: number | null
  onViewLogs: () => void
  onMockBuild: () => void
}

function ValidationCard({
  buildPhase,
  buildMode,
  build,
  buildError,
  graphPhase,
  graphNodeCount,
  onViewLogs,
  onMockBuild,
}: ValidationCardProps) {
  const buildStatus: ValidationStatus =
    buildPhase === 'building'
      ? 'running'
      : buildPhase === 'success'
        ? 'passed'
        : buildPhase === 'failed'
          ? 'failed'
          : buildPhase === 'timeout'
            ? 'timeout'
            : 'idle'

  const graphStatus: ValidationStatus =
    graphPhase === 'loading'
      ? 'running'
      : graphPhase === 'passed'
        ? 'passed'
        : graphPhase === 'no-graph'
          ? 'no-graph'
          : graphPhase === 'failed'
            ? 'failed'
            : 'idle'

  const validationSteps: Array<{
    label: string
    description: string
    icon: LucideIcon
    status: ValidationStatus
  }> = [
    {
      label: 'Build',
      description: describeBuild(buildPhase, buildMode, build !== null),
      icon: Hammer,
      status: buildStatus,
    },
    {
      label: 'Graph',
      description: describeGraph(graphPhase, graphNodeCount, buildMode),
      icon: Workflow,
      status: graphStatus,
    },
    {
      label: 'Runtime',
      description: '启动 sandbox Aegra',
      icon: Box,
      status: 'idle',
    },
    {
      label: 'Smoke',
      description: '发送消息并检查响应',
      icon: PlayCircle,
      status: 'idle',
    },
  ]

  const failureMessage =
    buildPhase === 'timeout'
      ? (buildError ?? '构建轮询超时（10 分钟），已停止轮询。')
      : (build?.error?.message ?? buildError ?? '构建失败')
  const isFailure = buildPhase === 'failed' || buildPhase === 'timeout'
  const digest = build?.image_digest
    ? build.image_digest.slice(0, 12)
    : null

  return (
    <Card className="bg-neutral-900/40">
      <CardHeader className="flex-row items-start justify-between gap-2 p-4">
        <div className="flex items-center gap-2">
          <div className="flex size-7 items-center justify-center rounded-md border border-neutral-800 bg-neutral-900">
            <ShieldCheck className="size-3.5 text-neutral-400" />
          </div>
          <CardTitle>验证</CardTitle>
        </div>
        {buildPhase === 'success' ? (
          <Badge variant="success">
            <CheckCircle2 className="size-3" />
            Build 通过
          </Badge>
        ) : buildPhase === 'failed' ? (
          <Badge variant="destructive">
            <XCircle className="size-3" />
            Build 失败
          </Badge>
        ) : buildPhase === 'timeout' ? (
          <Badge variant="destructive">
            <Clock className="size-3" />
            轮询超时
          </Badge>
        ) : buildPhase === 'building' ? (
          <Badge variant="warning">
            <Loader2 className="size-3 animate-spin" />
            进行中
          </Badge>
        ) : (
          <Badge variant="secondary">未开始</Badge>
        )}
      </CardHeader>

      <CardContent className="space-y-2 px-4 pb-4">
        {validationSteps.map((step) => (
          <div
            key={step.label}
            className="flex items-center justify-between gap-3 rounded-lg border border-neutral-800 bg-neutral-950/40 px-3 py-2"
          >
            <div className="flex min-w-0 items-start gap-2">
              <step.icon className="mt-0.5 size-3.5 shrink-0 text-neutral-500" />
              <div className="min-w-0">
                <p className="text-xs text-neutral-300">{step.label}</p>
                <p className="truncate text-[10px] text-neutral-600">
                  {step.description}
                </p>
              </div>
            </div>
            <ValidationBadge status={step.status} />
          </div>
        ))}

        {buildPhase === 'success' ? (
          <div className="space-y-1.5 rounded-lg border border-emerald-900/40 bg-emerald-950/10 px-3 py-2 text-[11px]">
            <div className="flex items-center justify-between gap-2">
              <span className="text-neutral-500">耗时</span>
              <span className="font-mono text-neutral-300">
                {buildMode === 'mock'
                  ? '2000 ms（Mock）'
                  : formatDuration(build?.duration_ms ?? null)}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-neutral-500">镜像 digest</span>
              <span
                className="truncate font-mono text-neutral-300"
                title={build?.image_digest ?? undefined}
              >
                {buildMode === 'mock' ? 'mock-demo' : (digest ?? '—')}
              </span>
            </div>
          </div>
        ) : null}

        {isFailure ? (
          <div className="space-y-2 rounded-lg border border-red-900/40 bg-red-950/10 p-3">
            <div className="flex items-start gap-2">
              <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-red-400" />
              <p className="min-w-0 break-words text-[11px] leading-5 text-red-300">
                {failureMessage}
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {build ? (
                <Button variant="outline" size="sm" onClick={onViewLogs}>
                  <FileText className="size-3.5" />
                  查看日志
                </Button>
              ) : null}
              {buildMode === 'real' ? (
                <Button variant="ghost" size="sm" onClick={onMockBuild}>
                  <FlaskConical className="size-3.5" />
                  Mock 演示
                </Button>
              ) : null}
            </div>
            {!build ? (
              <p className="text-[10px] text-neutral-600">
                未创建 Build，暂无日志。
              </p>
            ) : null}
          </div>
        ) : null}

        <p className="pt-1 text-[10px] leading-5 text-neutral-600">
          {buildMode === 'mock'
            ? '本地 Mock 演示：未请求真实构建，Graph 节点数为示例。'
            : 'Build 状态每 2s 轮询；成功后自动获取 draft graph。'}
        </p>
      </CardContent>
    </Card>
  )
}

function describeBuild(
  phase: BuildPhase,
  mode: BuildMode,
  hasBuild: boolean,
): string {
  switch (phase) {
    case 'building':
      return mode === 'mock' ? '本地 Mock 构建中…' : '已提交，每 2s 轮询'
    case 'success':
      return mode === 'mock'
        ? '本地 Mock 构建成功'
        : '镜像构建 + import graph 完成'
    case 'failed':
      return hasBuild ? '构建失败，可查看日志' : '构建失败'
    case 'timeout':
      return '10 分钟轮询超时'
    default:
      return '镜像构建 + import graph'
  }
}

function describeGraph(
  phase: GraphPhase,
  nodeCount: number | null,
  mode: BuildMode,
): string {
  switch (phase) {
    case 'loading':
      return '正在获取 draft graph…'
    case 'passed':
      return `${nodeCount ?? 0} 个节点${mode === 'mock' ? ' · Mock' : ''}`
    case 'no-graph':
      return '422 · 当前 draft 无可用图'
    case 'failed':
      return '获取图谱失败'
    default:
      return 'get_graph(xray=True) 校验'
  }
}

function ValidationBadge({ status }: { status: ValidationStatus }) {
  if (status === 'running') {
    return (
      <Badge variant="warning">
        <Loader2 className="size-3 animate-spin" />
        进行中
      </Badge>
    )
  }
  if (status === 'passed') {
    return (
      <Badge variant="success">
        <CheckCircle2 className="size-3" />
        通过
      </Badge>
    )
  }
  if (status === 'failed') {
    return (
      <Badge variant="destructive">
        <XCircle className="size-3" />
        失败
      </Badge>
    )
  }
  if (status === 'no-graph') {
    return (
      <Badge variant="warning">
        <AlertTriangle className="size-3" />
        无图
      </Badge>
    )
  }
  if (status === 'timeout') {
    return (
      <Badge variant="destructive">
        <Clock className="size-3" />
        超时
      </Badge>
    )
  }
  return (
    <Badge variant="secondary">
      <Circle className="size-2.5" />
      未开始
    </Badge>
  )
}

function splitLines(value: string): string[] {
  return value
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
}
