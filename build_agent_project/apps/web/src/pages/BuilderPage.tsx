import { useEffect, useRef, useState } from 'react'
import {
  ArrowLeft,
  Bot,
  Bug,
  CheckCircle2,
  ClipboardList,
  Code2,
  Hammer,
  Loader2,
  Lock,
  Unlock,
  XCircle,
} from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import type { Build, Requirement } from '@shared/types'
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
import {
  confirmRequirement,
  getRequirement,
  saveRequirement,
  type RequirementInput,
} from '@/api/requirement'
import { BuildLogsDrawer } from '@/components/builder/BuildLogsDrawer'
import { ChatPanel } from '@/components/builder/ChatPanel'
import { CodePanel } from '@/components/builder/CodePanel'
import { DebugDrawer } from '@/components/builder/DebugDrawer'
import { TestCasesDialog, type UserTestCase } from '@/components/builder/TestCasesDialog'
import { VerifyPanel } from '@/components/builder/VerifyPanel'
import { GatePanel } from '@/components/builder/GatePanel'
import type {
  BuildMode,
  BuildPhase,
  GraphPhase,
} from '@/components/builder/types'
import { AgentTabs } from '@/components/layout/AgentTabs'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const POLL_INTERVAL_MS = 2000
const POLL_TIMEOUT_MS = 10 * 60 * 1000

export function BuilderPage() {
  const { agentId } = useParams<{ agentId: string }>()
  const isRealAgentId = Boolean(agentId && UUID_PATTERN.test(agentId))

  const [requirement, setRequirement] = useState<Requirement | null>(null)
  const [requirementLoading, setRequirementLoading] = useState(true)
  const [requirementError, setRequirementError] = useState<string | null>(null)
  const [requirementNotice, setRequirementNotice] = useState<string | null>(
    null,
  )
  const [savingRequirement, setSavingRequirement] = useState(false)
  const [confirmingRequirement, setConfirmingRequirement] = useState(false)
  const [requirementReloadToken, setRequirementReloadToken] = useState(0)
  const [design, setDesign] = useState<DesignPayload | null>(null)
  const [designLoading, setDesignLoading] = useState(true)
  const [designError, setDesignError] = useState<string | null>(null)
  const [designReloadToken, setDesignReloadToken] = useState(0)
  const [runtimeConfig, setRuntimeConfig] = useState<AgentRuntimeConfig | null>(null)
  const [runtimeLoading, setRuntimeLoading] = useState(true)
  const [runtimeSaving, setRuntimeSaving] = useState(false)
  const [runtimeError, setRuntimeError] = useState<string | null>(null)
  const [runtimeNotice, setRuntimeNotice] = useState<string | null>(null)

  const [buildPhase, setBuildPhase] = useState<BuildPhase>('idle')
  const [buildMode, setBuildMode] = useState<BuildMode>('real')
  const [build, setBuild] = useState<Build | null>(null)
  const [buildError, setBuildError] = useState<string | null>(null)
  const [graphPhase, setGraphPhase] = useState<GraphPhase>('idle')
  const [graphNodeCount, setGraphNodeCount] = useState<number | null>(null)
  const [logsOpen, setLogsOpen] = useState(false)
  const [showCode, setShowCode] = useState(false)
  const [showPanels, setShowPanels] = useState(false)
  const [debugOpen, setDebugOpen] = useState(false)
  const [selfTest, setSelfTest] = useState<BuilderSelfTestData | null>(null)
  const [testDialogOpen, setTestDialogOpen] = useState(false)
  const [savingTestCases, setSavingTestCases] = useState(false)
  const [testCasesError, setTestCasesError] = useState<string | null>(null)
  const [testNotice, setTestNotice] = useState<string | null>(null)
  const [verifyOpen, setVerifyOpen] = useState(false)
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
    setLogsOpen(false)
  }

  useEffect(() => {
    invalidateRun()
    setBuildPhase('idle')
    setBuildMode('real')
    setBuild(null)
    setBuildError(null)
    setGraphPhase('idle')
    setGraphNodeCount(null)
    setLogsOpen(false)
    setDraftDiff(null)
    setDraftVersion(0)
    setShowDiffVersion(0)
    setDraftDirty(false)
    setRequirement(null)
    setRequirementError(null)
    setRequirementNotice(null)
    setSavingRequirement(false)
    setConfirmingRequirement(false)

    return () => {
      invalidateRun()
    }
  }, [agentId])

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
    if (!agentId) {
      setDesignLoading(false)
      return
    }
    let cancelled = false
    setDesignLoading(true)
    setDesignError(null)
    getDesign(agentId)
      .then((value) => {
        if (!cancelled) setDesign(value)
      })
      .catch((err: unknown) => {
        if (!cancelled) setDesignError(getErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setDesignLoading(false)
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

  const requirementConfirmed = Boolean(requirement?.confirmed_at)

  function handleSaveRequirement(input: RequirementInput) {
    if (!agentId || savingRequirement || confirmingRequirement) return

    setSavingRequirement(true)
    setRequirementError(null)
    setRequirementNotice(null)

    void saveRequirement(agentId, input)
      .then((saved) => {
        setRequirement(saved)
        setRequirementNotice(
          saved.confirmed_at
            ? '需求已保存'
            : '需求已保存，目标/验收标准变更后需重新确认',
        )
      })
      .catch((err: unknown) => {
        setRequirementError(getErrorMessage(err))
      })
      .finally(() => {
        setSavingRequirement(false)
      })
  }

  function handleConfirmRequirement(input: RequirementInput) {
    if (!agentId || savingRequirement || confirmingRequirement) return

    setConfirmingRequirement(true)
    setRequirementError(null)
    setRequirementNotice(null)

    void (async () => {
      try {
        const saved = await saveRequirement(agentId, input)
        setRequirement(saved)
        const confirmed = await confirmRequirement(agentId)
        setRequirement(confirmed)
        setRequirementNotice('需求已确认')
      } catch (err: unknown) {
        setRequirementError(getErrorMessage(err))
      } finally {
        setConfirmingRequirement(false)
      }
    })()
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
      setVerifyOpen(true)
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

    const changed = Boolean(
      diff && (diff.patch.trim() || diff.files.length > 0),
    )
    if (changed) {
      setDraftDirty(true)
      setShowDiffVersion((version) => version + 1)
      setDesignReloadToken((token) => token + 1)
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
    if (!requirementConfirmed || buildPhase === 'building') return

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
          err instanceof ApiClientError &&
            String(err.code) === 'REQUIREMENT_NOT_CONFIRMED'
            ? '需求尚未确认，请先在右侧保存并确认需求。'
            : err instanceof ApiClientError && err.status === 404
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
            : requirementConfirmed
              ? '可构建'
              : '需求确认中'

  const statusVariant: 'warning' | 'success' | 'destructive' =
    buildPhase === 'failed' || buildPhase === 'timeout'
      ? 'destructive'
      : buildPhase === 'building' || !requirementConfirmed
        ? 'warning'
        : 'success'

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
              <span className="truncate text-sm font-medium text-neutral-200">
                未命名 Agent
              </span>
              <Badge variant={statusVariant}>
                {buildPhase === 'building' ? (
                  <Loader2 className="size-3 animate-spin" />
                ) : buildPhase === 'success' ? (
                  <CheckCircle2 className="size-3" />
                ) : buildPhase === 'failed' || buildPhase === 'timeout' ? (
                  <XCircle className="size-3" />
                ) : requirementConfirmed ? (
                  <Unlock className="size-3" />
                ) : (
                  <Lock className="size-3" />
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
            disabled={
              !agentId ||
              !requirementConfirmed ||
              requirementLoading ||
              buildPhase === 'building'
            }
            title={
              !requirementConfirmed
                ? '请先在右侧确认需求，才能构建草稿'
                : buildPhase === 'building'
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
            variant="outline"
            size="sm"
            onClick={() => setDebugOpen(true)}
            title="直接试跑当前草稿，不需要发布"
          >
            <Bug className="size-3.5" />
            调试
          </Button>
          <Button
            variant={showCode ? 'secondary' : 'outline'}
            size="sm"
            onClick={() => setShowCode((value) => !value)}
            title="显示/隐藏代码与 Diff"
          >
            <Code2 className="size-3.5" />
            代码
          </Button>
          <Button
            variant={showPanels ? 'secondary' : 'outline'}
            size="sm"
            onClick={() => setShowPanels((value) => !value)}
            title="显示/隐藏需求、设计与验证"
          >
            <ClipboardList className="size-3.5" />
            需求/设计
          </Button>
          <AgentTabs agentId={agentId ?? ''} />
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
        <div
        className={cn(
          'grid min-h-0 min-w-0 flex-1 grid-cols-1 gap-3 overflow-y-auto p-3 xl:overflow-hidden',
          showCode && showPanels
            ? 'xl:grid-cols-[minmax(0,1.05fr)_minmax(0,1.25fr)_minmax(0,0.9fr)]'
            : showCode
              ? 'xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]'
              : showPanels
                ? 'xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]'
                : 'xl:grid-cols-1',
        )}
      >
        <ChatPanel
          agentId={agentId}
          onDraftChanged={handleDraftChanged}
          onTestIntent={() => {
            setTestCasesError(null)
            setTestDialogOpen(true)
          }}
          onSelfTest={(payload) => {
            setSelfTest(payload)
            setDebugOpen(true)
          }}
          injectedMessage={chatInjection}
        />
        {showCode ? (
          <CodePanel
            agentId={agentId}
            canBuild={requirementConfirmed && !requirementLoading}
            buildPhase={buildPhase}
            buildMode={buildMode}
            build={build}
            dirty={draftDirty}
            draftDiff={draftDiff}
            draftVersion={draftVersion}
            showDiffVersion={showDiffVersion}
            onBuild={handleBuild}
          />
        ) : null}
        {showPanels ? (
          <GatePanel
          agentId={agentId}
          requirement={requirement}
          requirementLoading={requirementLoading}
          requirementError={requirementError}
          requirementNotice={requirementNotice}
          savingRequirement={savingRequirement}
          confirmingRequirement={confirmingRequirement}
          onReloadRequirement={handleReloadRequirement}
          onSaveRequirement={handleSaveRequirement}
          onConfirmRequirement={handleConfirmRequirement}
          buildPhase={buildPhase}
          buildMode={buildMode}
          build={build}
          buildError={buildError}
          graphPhase={graphPhase}
          graphNodeCount={graphNodeCount}
          onViewLogs={() => setLogsOpen(true)}
          onMockBuild={handleMockBuild}
          design={design}
          designLoading={designLoading}
          designError={designError}
          onReloadDesign={() => setDesignReloadToken((token) => token + 1)}
          runtimeConfig={runtimeConfig}
          runtimeLoading={runtimeLoading}
          runtimeSaving={runtimeSaving}
          runtimeError={runtimeError}
          runtimeNotice={runtimeNotice}
          onSaveRuntimeConfig={handleSaveRuntimeConfig}
          />
        ) : null}
        </div>

        <DebugDrawer
          agentId={agentId}
          open={debugOpen}
          selfTest={selfTest}
          onClose={() => setDebugOpen(false)}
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

      <VerifyPanel
        agentId={agentId}
        open={verifyOpen}
        cases={verifyCases}
        onClose={() => setVerifyOpen(false)}
        onFix={(report) => {
          setVerifyOpen(false)
          setChatInjection({ id: Date.now(), content: report })
        }}
      />

      <BuildLogsDrawer
        buildId={build?.id ?? null}
        open={logsOpen && build !== null}
        onClose={() => setLogsOpen(false)}
      />
    </div>
  )
}
