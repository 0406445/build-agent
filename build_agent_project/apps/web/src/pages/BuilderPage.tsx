import { useEffect, useRef, useState, type FormEvent } from 'react'
import {
  ArrowLeft,
  Bot,
  Bug,
  CheckCircle2,
  ClipboardList,
  Code2,
  FileText,
  FlaskConical,
  Gauge,
  GitBranch,
  Hammer,
  KeyRound,
  Loader2,
  Pencil,
  Trash2,
  Unlock,
  Wrench,
  Workflow,
  XCircle,
} from 'lucide-react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import type { Agent, Build, Requirement } from '@shared/types'
import { deleteAgent, getAgent, updateAgent } from '@/api/agents'
import type { BuilderSelfTestData, DraftDiff } from '@/api/builder'
import { getDesign, saveDesign, type DesignPayload, type DesignTest } from '@/api/design'
import {
  getRuntimeConfig,
  saveRuntimeConfig,
  type AgentRuntimeConfig,
} from '@/api/runtime'
import { createBuild, getBuild } from '@/api/builds'
import { ApiClientError, getErrorMessage } from '@/api/client'
import { getDraftGraph } from '@/api/graph'
import { getRequirement } from '@/api/requirement'
import { BuildLogsDrawer } from '@/components/builder/BuildLogsDrawer'
import { EnvDrawer, RuntimeDrawer } from '@/components/builder/AgentSettings'
import { ChatPanel } from '@/components/builder/ChatPanel'
import { CodePanel } from '@/components/builder/CodePanel'
import { DebugDrawer } from '@/components/builder/DebugDrawer'
import { TestCasesDialog, type UserTestCase } from '@/components/builder/TestCasesDialog'
import { VerifyPanel } from '@/components/builder/VerifyPanel'
import { GatePanel } from '@/components/builder/GatePanel'
import { GraphPanel } from '@/components/panels/GraphPanel'
import { ToolsPanel } from '@/components/panels/ToolsPanel'
import { VersionsPanel } from '@/components/panels/VersionsPanel'
import type {
  BuildMode,
  BuildPhase,
  GraphPhase,
} from '@/components/builder/types'
import { AgentTabs } from '@/components/layout/AgentTabs'
import { RightPanel } from '@/components/layout/RightPanel'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { cn } from '@/lib/utils'

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const POLL_INTERVAL_MS = 2000
const POLL_TIMEOUT_MS = 10 * 60 * 1000

type PanelKey =
  | 'code'
  | 'requirements'
  | 'debug'
  | 'graph'
  | 'tools'
  | 'versions'
  | 'env'
  | 'runtime'
  | 'logs'
  | 'verify'

const PANEL_KEYS: PanelKey[] = [
  'code',
  'requirements',
  'debug',
  'graph',
  'tools',
  'versions',
  'env',
  'runtime',
  'logs',
  'verify',
]

function parsePanel(value: string | null): PanelKey | null {
  return value && (PANEL_KEYS as string[]).includes(value)
    ? (value as PanelKey)
    : null
}

export function BuilderPage() {
  const { agentId } = useParams<{ agentId: string }>()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const panelParam = parsePanel(searchParams.get('panel'))
  const isRealAgentId = Boolean(agentId && UUID_PATTERN.test(agentId))

  const [requirement, setRequirement] = useState<Requirement | null>(null)
  const [agent, setAgent] = useState<Agent | null>(null)
  const [agentLoaded, setAgentLoaded] = useState(false)
  const [renameOpen, setRenameOpen] = useState(false)
  const [renameInput, setRenameInput] = useState('')
  const [renameSaving, setRenameSaving] = useState(false)
  const [renameError, setRenameError] = useState<string | null>(null)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [deleteSaving, setDeleteSaving] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)
  const [requirementLoading, setRequirementLoading] = useState(true)
  const [requirementError, setRequirementError] = useState<string | null>(null)
  const [requirementReloadToken, setRequirementReloadToken] = useState(0)
  const [design, setDesign] = useState<DesignPayload | null>(null)
  const [designReloadToken, setDesignReloadToken] = useState(0)
  const [runtimeConfig, setRuntimeConfig] = useState<AgentRuntimeConfig | null>(null)
  const [runtimeLoading, setRuntimeLoading] = useState(true)
  const [runtimeSaving, setRuntimeSaving] = useState(false)
  const [runtimeError, setRuntimeError] = useState<string | null>(null)
  const [runtimeNotice, setRuntimeNotice] = useState<string | null>(null)
  const [activePanel, setActivePanel] = useState<PanelKey | null>(() =>
    parsePanel(searchParams.get('panel')),
  )
  const [tasksReloadToken, setTasksReloadToken] = useState(0)

  const [buildPhase, setBuildPhase] = useState<BuildPhase>('idle')
  const [buildMode, setBuildMode] = useState<BuildMode>('real')
  const [build, setBuild] = useState<Build | null>(null)
  const [buildError, setBuildError] = useState<string | null>(null)
  const [graphPhase, setGraphPhase] = useState<GraphPhase>('idle')
  const [graphNodeCount, setGraphNodeCount] = useState<number | null>(null)
  const [selfTest, setSelfTest] = useState<BuilderSelfTestData | null>(null)
  const [selfTestUnseen, setSelfTestUnseen] = useState(false)
  const [testDialogOpen, setTestDialogOpen] = useState(false)
  const [savingTestCases, setSavingTestCases] = useState(false)
  const [testCasesError, setTestCasesError] = useState<string | null>(null)
  const [testNotice, setTestNotice] = useState<string | null>(null)
  const [verifyCases, setVerifyCases] = useState<UserTestCase[]>([])
  const [chatInjection, setChatInjection] = useState<{ id: number; content: string } | null>(null)
  const [draftDiff, setDraftDiff] = useState<DraftDiff | null>(null)
  const [draftVersion, setDraftVersion] = useState(0)
  const [showDiffVersion, setShowDiffVersion] = useState(0)
  const [draftDirty, setDraftDirty] = useState(false)

  const pollIntervalRef = useRef<number | null>(null)
  const mockTimerRef = useRef<number | null>(null)
  const pollBusyRef = useRef(false)
  const runTokenRef = useRef(0)

  function openPanel(panel: PanelKey | null) {
    setActivePanel(panel)
    setSearchParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (panel) next.set('panel', panel)
        else next.delete('panel')
        return next
      },
      { replace: true },
    )
  }

  useEffect(() => {
    setActivePanel(panelParam)
  }, [panelParam, agentId])

  function clearPolling() {
    if (pollIntervalRef.current !== null) {
      window.clearInterval(pollIntervalRef.current)
      pollIntervalRef.current = null
    }
    pollBusyRef.current = false
  }

  function clearMockTimer() {
    if (mockTimerRef.current !== null) {
      window.clearTimeout(mockTimerRef.current)
      mockTimerRef.current = null
    }
  }

  function invalidateRun() {
    runTokenRef.current += 1
    clearPolling()
    clearMockTimer()
    return runTokenRef.current
  }

  function resetBuildState() {
    setBuild(null)
    setBuildError(null)
    setGraphPhase('idle')
    setGraphNodeCount(null)
    setActivePanel((current) => (current === 'logs' ? null : current))
  }

  useEffect(() => {
    invalidateRun()
    setBuildPhase('idle')
    setBuildMode('real')
    setBuild(null)
    setBuildError(null)
    setGraphPhase('idle')
    setGraphNodeCount(null)
    setActivePanel(null)
    setDraftDiff(null)
    setDraftVersion(0)
    setShowDiffVersion(0)
    setDraftDirty(false)
    setRequirement(null)
    setRequirementError(null)
    setTasksReloadToken(0)
    setSelfTest(null)
    setSelfTestUnseen(false)
    setRenameOpen(false)
    setRenameError(null)
    setDeleteOpen(false)
    setDeleteError(null)

    return () => {
      invalidateRun()
    }
  }, [agentId])

  useEffect(() => {
    setAgent(null)
    setAgentLoaded(false)
    if (!agentId || !isRealAgentId) return
    let cancelled = false
    getAgent(agentId)
      .then((value) => {
        if (!cancelled) setAgent(value)
      })
      .catch(() => {
        if (!cancelled) setAgent(null)
      })
      .finally(() => {
        if (!cancelled) setAgentLoaded(true)
      })
    return () => {
      cancelled = true
    }
  }, [agentId, isRealAgentId])

  function openRename() {
    setRenameInput(agent?.name ?? '')
    setRenameError(null)
    setRenameOpen(true)
  }

  async function handleRename(event: FormEvent) {
    event.preventDefault()
    const name = renameInput.trim()
    if (!agentId || !name) {
      setRenameError('请输入 Agent 名称')
      return
    }
    setRenameSaving(true)
    setRenameError(null)
    try {
      const updated = await updateAgent(agentId, { name })
      setAgent(updated)
      setRenameOpen(false)
    } catch (err: unknown) {
      setRenameError(getErrorMessage(err))
    } finally {
      setRenameSaving(false)
    }
  }

  async function handleDeleteAgent() {
    if (!agentId || deleteSaving) return
    setDeleteSaving(true)
    setDeleteError(null)
    try {
      await deleteAgent(agentId)
      setDeleteOpen(false)
      navigate('/agents')
    } catch (err: unknown) {
      setDeleteError(getErrorMessage(err))
    } finally {
      setDeleteSaving(false)
    }
  }

  useEffect(() => {
    if (!agentId) {
      setRequirementLoading(false)
      setRequirementError('缺少 Agent ID')
      return
    }
    let cancelled = false
    setRequirementLoading(true)
    setRequirementError(null)

    getRequirement(agentId)
      .then((value) => {
        if (!cancelled) setRequirement(value)
      })
      .catch((err: unknown) => {
        if (!cancelled) setRequirementError(getErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setRequirementLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [agentId, requirementReloadToken])

  useEffect(() => {
    if (!agentId) return
    let cancelled = false
    getDesign(agentId)
      .then((value) => {
        if (!cancelled) setDesign(value)
      })
      .catch(() => {
        // 设计契约只用于测试用例弹窗；读取失败时不阻塞主流程
      })
    return () => {
      cancelled = true
    }
  }, [agentId, designReloadToken])

  useEffect(() => {
    if (!agentId) {
      setRuntimeLoading(false)
      return
    }
    let cancelled = false
    setRuntimeLoading(true)
    setRuntimeError(null)
    getRuntimeConfig(agentId)
      .then((value) => {
        if (!cancelled) setRuntimeConfig(value)
      })
      .catch((err: unknown) => {
        if (!cancelled) setRuntimeError(getErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setRuntimeLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [agentId])

  async function handleSaveRuntimeConfig(config: AgentRuntimeConfig) {
    if (!agentId) return
    setRuntimeSaving(true)
    setRuntimeError(null)
    try {
      const saved = await saveRuntimeConfig(agentId, config)
      setRuntimeConfig(saved)
      setRuntimeNotice('运行资源已保存，下次启动运行时生效。')
      window.setTimeout(() => setRuntimeNotice(null), 5000)
    } catch (err: unknown) {
      setRuntimeError(getErrorMessage(err))
    } finally {
      setRuntimeSaving(false)
    }
  }

  function handleReloadRequirement() {
    setRequirementReloadToken((token) => token + 1)
  }

  async function handleTestCasesConfirm(cases: UserTestCase[]) {
    if (!agentId) return
    setSavingTestCases(true)
    setTestCasesError(null)
    try {
      const base: DesignPayload = design ?? {
        contract: {},
        scenarios: [],
        flows: [],
        implementation_map: [],
      }
      const byScenario = new Map<string, DesignTest[]>()
      for (const item of cases) {
        const list = byScenario.get(item.scenario) ?? []
        list.push({ input: item.input, expect: item.expect, source: 'user' })
        byScenario.set(item.scenario, list)
      }
      const names = base.scenarios.map((scenario) => scenario.name ?? '')
      const scenarios = base.scenarios.map((scenario) => {
        const tests = byScenario.get(scenario.name ?? '')
        return tests ? { ...scenario, tests } : scenario
      })
      for (const [name, tests] of byScenario) {
        if (!names.includes(name)) {
          scenarios.push({ name, disposition: 'active', tests })
        }
      }
      const saved = await saveDesign(agentId, { ...base, scenarios })
      setDesign(saved)
      setTestDialogOpen(false)
      setVerifyCases(cases)
      openPanel('verify')
      setTestNotice(`已保存 ${cases.length} 条测试用例，开始验收。`)
      window.setTimeout(() => setTestNotice(null), 6000)
    } catch (err: unknown) {
      setTestCasesError(getErrorMessage(err))
    } finally {
      setSavingTestCases(false)
    }
  }

  function handleDraftChanged(diff: DraftDiff | null) {
    setDraftDiff(diff)
    setDraftVersion((version) => version + 1)
    // Builder 每轮可能通过脚本更新需求卡/任务表或撤回代码，轮次结束统一刷新
    setRequirementReloadToken((token) => token + 1)
    setTasksReloadToken((token) => token + 1)
    setDesignReloadToken((token) => token + 1)

    const changed = Boolean(
      diff && (diff.patch.trim() || diff.files.length > 0),
    )
    if (changed) {
      setDraftDirty(true)
      setShowDiffVersion((version) => version + 1)
    }
  }

  function handleMockBuild() {
    if (buildPhase === 'building') return

    const token = invalidateRun()
    setBuildMode('mock')
    setBuildPhase('building')
    resetBuildState()

    mockTimerRef.current = window.setTimeout(() => {
      if (token !== runTokenRef.current) return
      setBuildPhase('success')
      setGraphPhase('passed')
      setGraphNodeCount(6)
      mockTimerRef.current = null
    }, 2000)
  }

  function handleBuild() {
    if (buildPhase === 'building') return

    if (!agentId || !isRealAgentId) {
      handleMockBuild()
      return
    }

    const token = invalidateRun()
    setBuildMode('real')
    setBuildPhase('building')
    resetBuildState()

    void createBuild(agentId, {})
      .then((created) => {
        if (token !== runTokenRef.current) return
        setBuild(created)

        if (created.status === 'succeeded') {
          finishSuccess(created, token)
        } else if (created.status === 'failed') {
          finishFailure(created)
        } else if (created.status === 'cancelled') {
          finishFailure(created, '构建已取消')
        } else {
          startPolling(created.id, token)
        }
      })
      .catch((err: unknown) => {
        if (token !== runTokenRef.current) return
        setBuildPhase('failed')
        setBuildError(
          err instanceof ApiClientError && err.status === 404
            ? '后端无此 Agent（404），可切换到 Mock 演示。'
            : getErrorMessage(err),
        )
      })
  }

  function finishSuccess(nextBuild: Build, token: number) {
    clearPolling()
    setBuild(nextBuild)
    setBuildPhase('success')
    setDraftDirty(false)
    void loadDraftGraph(token)
  }

  function finishFailure(nextBuild: Build, fallbackMessage = '构建失败') {
    clearPolling()
    setBuild(nextBuild)
    setBuildPhase('failed')
    setBuildError(nextBuild.error?.message ?? fallbackMessage)
  }

  function loadDraftGraph(token: number) {
    if (!agentId || !isRealAgentId) return

    setGraphPhase('loading')
    setGraphNodeCount(null)

    getDraftGraph(agentId)
      .then((graph) => {
        if (token !== runTokenRef.current) return
        setGraphNodeCount(graph.graph_json.nodes.length)
        setGraphPhase('passed')
      })
      .catch((err: unknown) => {
        if (token !== runTokenRef.current) return
        setGraphNodeCount(null)
        setGraphPhase(
          err instanceof ApiClientError && err.status === 422
            ? 'no-graph'
            : 'failed',
        )
      })
  }

  function startPolling(buildId: string, token: number) {
    const deadline = Date.now() + POLL_TIMEOUT_MS

    pollIntervalRef.current = window.setInterval(() => {
      if (token !== runTokenRef.current) {
        clearPolling()
        return
      }

      if (Date.now() >= deadline) {
        clearPolling()
        setBuildPhase('timeout')
        setBuildError('构建轮询超时（10 分钟），已停止轮询。')
        return
      }

      if (pollBusyRef.current) return
      pollBusyRef.current = true

      getBuild(buildId)
        .then((next) => {
          if (token !== runTokenRef.current) return
          setBuild(next)

          if (next.status === 'succeeded') {
            finishSuccess(next, token)
          } else if (next.status === 'failed') {
            finishFailure(next)
          } else if (next.status === 'cancelled') {
            finishFailure(next, '构建已取消')
          }
        })
        .catch((err: unknown) => {
          if (token !== runTokenRef.current) return
          clearPolling()
          setBuildPhase('failed')
          setBuildError(`查询构建状态失败：${getErrorMessage(err)}`)
        })
        .finally(() => {
          pollBusyRef.current = false
        })
    }, POLL_INTERVAL_MS)
  }

  const statusLabel =
    buildPhase === 'building'
      ? '构建中'
      : buildPhase === 'success'
        ? '已构建'
        : buildPhase === 'failed'
          ? '构建失败'
          : buildPhase === 'timeout'
            ? '构建超时'
            : '可构建'

  const statusVariant: 'warning' | 'success' | 'destructive' =
    buildPhase === 'failed' || buildPhase === 'timeout'
      ? 'destructive'
      : buildPhase === 'building'
        ? 'warning'
        : 'success'

  const agentName =
    agent?.name?.trim() ||
    (!isRealAgentId || agentLoaded ? '未命名 Agent' : '加载中…')

  return (
    <div className="flex h-full flex-col">
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-neutral-800 px-4 py-2">
        <div className="flex min-w-0 items-center gap-3">
          <Link
            to="/agents"
            className="inline-flex items-center gap-1.5 text-xs text-neutral-500 transition-colors hover:text-neutral-300"
          >
            <ArrowLeft className="size-3.5" />
            返回
          </Link>
          <span className="h-5 w-px bg-neutral-800" />
          <div className="flex size-8 shrink-0 items-center justify-center rounded-lg border border-neutral-800 bg-neutral-900">
            <Bot className="size-4 text-neutral-400" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span
                className="max-w-[16rem] truncate text-sm font-medium text-neutral-200"
                title={agent?.name?.trim() || undefined}
              >
                {agentName}
              </span>
              {isRealAgentId ? (
                <Button
                  variant="ghost"
                  size="icon-xs"
                  disabled={!agent}
                  onClick={openRename}
                  title="编辑 Agent 名称"
                  aria-label="编辑 Agent 名称"
                  className="size-5 text-neutral-500 hover:text-neutral-200"
                >
                  <Pencil className="size-3" />
                </Button>
              ) : null}
              <Badge variant={statusVariant}>
                {buildPhase === 'building' ? (
                  <Loader2 className="size-3 animate-spin" />
                ) : buildPhase === 'success' ? (
                  <CheckCircle2 className="size-3" />
                ) : buildPhase === 'failed' || buildPhase === 'timeout' ? (
                  <XCircle className="size-3" />
                ) : (
                  <Unlock className="size-3" />
                )}
                {statusLabel}
              </Badge>
            </div>
            <p className="max-w-[22rem] truncate font-mono text-[10px] text-neutral-600">
              {agentId ?? '—'}
              {!isRealAgentId ? (
                <span className="text-amber-500/80">
                  {' '}
                  · 后端无此 Agent（Mock 演示）
                </span>
              ) : null}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            onClick={() => void handleBuild()}
            disabled={!agentId || buildPhase === 'building'}
            title={
              buildPhase === 'building'
                ? '正在构建'
                : '构建草稿（不影响线上版本）'
            }
          >
            {buildPhase === 'building' ? (
              <Loader2 className="size-3.5 animate-spin" />
            ) : (
              <Hammer className="size-3.5" />
            )}
            {buildPhase === 'building'
              ? '构建中'
              : buildPhase === 'success'
                ? '重新构建'
                : 'Build 草稿'}
          </Button>
          <Button
            variant={activePanel === 'debug' ? 'secondary' : 'outline'}
            size="sm"
            onClick={() => {
              openPanel(activePanel === 'debug' ? null : 'debug')
              setSelfTestUnseen(false)
            }}
            title={
              selfTestUnseen && activePanel !== 'debug'
                ? '直接试跑当前草稿，不需要发布（有新的 Builder 自测结果）'
                : '直接试跑当前草稿，不需要发布'
            }
            className="relative"
          >
            <Bug className="size-3.5" />
            调试
            {selfTestUnseen && activePanel !== 'debug' ? (
              <span
                className="absolute -right-0.5 -top-0.5 size-1.5 rounded-full bg-emerald-400"
                aria-label="有新的自测结果"
              />
            ) : null}
          </Button>
          <Button
            variant={activePanel === 'code' ? 'secondary' : 'outline'}
            size="sm"
            onClick={() => openPanel(activePanel === 'code' ? null : 'code')}
            title="打开/关闭代码与 Diff"
          >
            <Code2 className="size-3.5" />
            代码
          </Button>
          <Button
            variant={activePanel === 'requirements' ? 'secondary' : 'outline'}
            size="sm"
            onClick={() =>
              openPanel(activePanel === 'requirements' ? null : 'requirements')
            }
            title="打开/关闭需求摘要与任务表"
          >
            <ClipboardList className="size-3.5" />
            需求/设计
          </Button>
          <Button
            variant={activePanel === 'env' ? 'secondary' : 'outline'}
            size="sm"
            onClick={() => openPanel(activePanel === 'env' ? null : 'env')}
            title="管理 Agent 环境变量"
          >
            <KeyRound className="size-3.5" />
            环境变量
          </Button>
          <Button
            variant={activePanel === 'runtime' ? 'secondary' : 'outline'}
            size="sm"
            onClick={() => openPanel(activePanel === 'runtime' ? null : 'runtime')}
            title="配置运行资源"
          >
            <Gauge className="size-3.5" />
            运行资源
          </Button>
          <Button
            variant={activePanel === 'logs' ? 'secondary' : 'outline'}
            size="sm"
            disabled={!build}
            onClick={() => openPanel(activePanel === 'logs' ? null : 'logs')}
            title={build ? '查看构建日志' : '先执行构建后可查看日志'}
          >
            <FileText className="size-3.5" />
            日志
          </Button>
          {isRealAgentId ? (
            <Button
              variant="outline"
              size="sm"
              disabled={!agent}
              onClick={() => {
                setDeleteError(null)
                setDeleteOpen(true)
              }}
              title="删除 Agent（含版本、镜像、容器、工作区）"
              className="text-red-300 hover:border-red-900/70 hover:text-red-200"
            >
              <Trash2 className="size-3.5" />
              删除
            </Button>
          ) : null}
          <AgentTabs
            agentId={agentId ?? ''}
            activePanel={
              activePanel === 'graph' ||
              activePanel === 'tools' ||
              activePanel === 'versions'
                ? activePanel
                : null
            }
            onOpenPanel={(panel) => openPanel(panel)}
          />
        </div>
      </header>

      {buildPhase === 'success' && draftDirty ? (
        <div className="flex shrink-0 items-center gap-2 border-b border-amber-900/40 bg-amber-950/10 px-4 py-1.5 text-[11px] text-amber-300">
          <span className="size-1.5 rounded-full bg-amber-400" />
          代码已变更，需要重新 Build
        </div>
      ) : null}

      {testNotice ? (
        <div className="flex shrink-0 items-center gap-2 border-b border-emerald-900/50 bg-emerald-950/20 px-4 py-2 text-[11px] text-emerald-300">
          <CheckCircle2 className="size-3.5" />
          {testNotice}
        </div>
      ) : null}

      <div className="flex min-h-0 flex-1 flex-col xl:flex-row">
        <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden p-3 [&>section]:min-h-0 [&>section]:flex-1">
          <ChatPanel
            agentId={agentId}
            onDraftChanged={handleDraftChanged}
            onTestIntent={() => {
              setTestCasesError(null)
              setTestDialogOpen(true)
            }}
            onSelfTest={(payload) => {
              // Builder 在对话里自己跑自测脚本时只记录结果，不自动弹出调试抽屉
              setSelfTest(payload)
              setSelfTestUnseen(true)
            }}
            onTasksChanged={() => setTasksReloadToken((token) => token + 1)}
            injectedMessage={chatInjection}
          />
        </div>

        <RightPanel
          open={activePanel === 'code'}
          title="代码与 Diff"
          icon={<Code2 className="size-4 text-neutral-400" />}
          widthKey="code"
          defaultWidth={720}
          minWidth={420}
          onClose={() => openPanel(null)}
        >
          <CodePanel
            agentId={agentId}
            canBuild={Boolean(agentId) && !requirementLoading}
            buildPhase={buildPhase}
            buildMode={buildMode}
            build={build}
            dirty={draftDirty}
            draftDiff={draftDiff}
            draftVersion={draftVersion}
            showDiffVersion={showDiffVersion}
            onBuild={handleBuild}
          />
        </RightPanel>

        <RightPanel
          open={activePanel === 'requirements'}
          title="需求 / 设计"
          icon={<ClipboardList className="size-4 text-neutral-400" />}
          widthKey="requirements"
          defaultWidth={480}
          minWidth={360}
          onClose={() => openPanel(null)}
        >
          <GatePanel
            agentId={agentId}
            requirement={requirement}
            requirementLoading={requirementLoading}
            requirementError={requirementError}
            onReloadRequirement={handleReloadRequirement}
            tasksReloadToken={tasksReloadToken}
          />
        </RightPanel>

        <RightPanel
          open={activePanel === 'graph'}
          title="流程图"
          icon={<Workflow className="size-4 text-neutral-400" />}
          widthKey="graph"
          defaultWidth={720}
          minWidth={440}
          onClose={() => openPanel(null)}
        >
          <GraphPanel agentId={agentId} />
        </RightPanel>

        <RightPanel
          open={activePanel === 'tools'}
          title="工具"
          icon={<Wrench className="size-4 text-neutral-400" />}
          widthKey="tools"
          defaultWidth={640}
          minWidth={420}
          onClose={() => openPanel(null)}
        >
          <ToolsPanel agentId={agentId} />
        </RightPanel>

        <RightPanel
          open={activePanel === 'versions'}
          title="版本"
          icon={<GitBranch className="size-4 text-neutral-400" />}
          widthKey="versions"
          defaultWidth={560}
          minWidth={420}
          onClose={() => openPanel(null)}
        >
          <VersionsPanel agentId={agentId} />
        </RightPanel>

        <DebugDrawer
          agentId={agentId}
          open={activePanel === 'debug'}
          selfTest={selfTest}
          onClose={() => openPanel(null)}
        />

        <VerifyPanel
          agentId={agentId}
          open={activePanel === 'verify'}
          cases={verifyCases}
          onClose={() => openPanel(null)}
          onFix={(report) => {
            openPanel(null)
            setChatInjection({ id: Date.now(), content: report })
          }}
        />

        <BuildLogsDrawer
          buildId={build?.id ?? null}
          open={activePanel === 'logs' && build !== null}
          onClose={() => openPanel(null)}
        />

        <EnvDrawer
          agentId={agentId}
          open={activePanel === 'env'}
          onClose={() => openPanel(null)}
        />

        <RuntimeDrawer
          open={activePanel === 'runtime'}
          onClose={() => openPanel(null)}
          config={runtimeConfig}
          loading={runtimeLoading}
          saving={runtimeSaving}
          error={runtimeError}
          notice={runtimeNotice}
          onSave={handleSaveRuntimeConfig}
        />
      </div>

      <TestCasesDialog
        open={testDialogOpen}
        design={design}
        saving={savingTestCases}
        error={testCasesError}
        onClose={() => setTestDialogOpen(false)}
        onConfirm={handleTestCasesConfirm}
      />

      <Dialog open={renameOpen} onOpenChange={setRenameOpen}>
        <DialogHeader>
          <DialogTitle>编辑 Agent 名称</DialogTitle>
          <DialogDescription>名称会立即保存到平台，其他页面同步显示。</DialogDescription>
        </DialogHeader>
        <form onSubmit={(event) => void handleRename(event)} className="mt-4 space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="builder-agent-name">Agent 名称</Label>
            <Input
              id="builder-agent-name"
              value={renameInput}
              onChange={(event) => setRenameInput(event.target.value)}
              maxLength={80}
              autoFocus
              disabled={renameSaving}
              placeholder="请输入名称"
            />
          </div>
          {renameError ? (
            <p className="break-words text-[11px] leading-5 text-red-400">{renameError}</p>
          ) : null}
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => setRenameOpen(false)}
              disabled={renameSaving}
            >
              取消
            </Button>
            <Button type="submit" disabled={renameSaving || !renameInput.trim()}>
              {renameSaving ? '保存中…' : '保存'}
            </Button>
          </DialogFooter>
        </form>
      </Dialog>

      <Dialog
        open={deleteOpen}
        onOpenChange={(open) => {
          if (!deleteSaving) setDeleteOpen(open)
        }}
      >
        <DialogHeader>
          <DialogTitle>删除 Agent「{agent?.name ?? '—'}」？</DialogTitle>
          <DialogDescription>
            会同时删除它的版本、镜像、容器、草稿数据库和工作区，当前 Builder 会话也会一并移除，操作不可恢复。
          </DialogDescription>
        </DialogHeader>
        {deleteError ? (
          <p className="mt-3 break-words text-[11px] leading-5 text-red-400">{deleteError}</p>
        ) : null}
        <DialogFooter className="mt-5">
          <Button
            variant="outline"
            onClick={() => setDeleteOpen(false)}
            disabled={deleteSaving}
          >
            取消
          </Button>
          <Button
            variant="destructive"
            onClick={() => void handleDeleteAgent()}
            disabled={deleteSaving}
          >
            {deleteSaving ? '删除中…' : '确认删除'}
          </Button>
        </DialogFooter>
      </Dialog>

    </div>
  )
}
