import { useEffect, useState, type ReactNode } from 'react'
import {
  ArrowUpRight,
  CheckCircle2,
  GitBranch,
  History,
  Loader2,
  Lock,
  Rocket,
  RotateCcw,
  X,
} from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import type {
  AgentVersion,
  Release,
  VersionStatus,
} from '@shared/types'
import { ApiClientError, getErrorMessage } from '@/api/client'
import {
  getActiveRelease,
  listReleases,
  listVersions,
  publish,
  rollback,
} from '@/api/releases'
import { ErrorState, LoadingState } from '@/components/feedback/AsyncState'
import { AgentIdentity } from '@/components/layout/AgentIdentity'
import { AgentTabs } from '@/components/layout/AgentTabs'
import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { formatDateTime } from '@/lib/format'
import { cn } from '@/lib/utils'

type VersionTab = 'drafts' | 'published'

const tabLabels: Array<{ key: VersionTab; label: string }> = [
  { key: 'drafts', label: '草稿' },
  { key: 'published', label: '已发布' },
]

const statusLabels: Record<VersionStatus, string> = {
  draft: '草稿',
  building: '构建中',
  draft_built: '已构建',
  draft_validated: '已验证',
  published: '已发布',
  archived: '已归档',
  build_failed: '构建失败',
}

export function VersionsPage() {
  const { agentId } = useParams<{ agentId: string }>()
  const [tab, setTab] = useState<VersionTab>('drafts')
  const [versions, setVersions] = useState<AgentVersion[]>([])
  const [releases, setReleases] = useState<Release[]>([])
  const [activeRelease, setActiveRelease] = useState<Release | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadToken, setReloadToken] = useState(0)
  const [notice, setNotice] = useState<string | null>(null)

  const [publishTarget, setPublishTarget] = useState<AgentVersion | null>(null)
  const [rollbackTarget, setRollbackTarget] = useState<Release | null>(null)
  const [note, setNote] = useState('')
  const [actionBusy, setActionBusy] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)

  useEffect(() => {
    if (!agentId) {
      setLoading(false)
      setError('缺少 Agent ID')
      return
    }

    let cancelled = false
    setLoading(true)
    setError(null)

    Promise.all([
      listVersions(agentId, { limit: 50 }),
      listReleases(agentId, { limit: 50 }),
    ])
      .then(async ([versionPage, releasePage]) => {
        if (cancelled) return
        setVersions(versionPage.items)
        setReleases(releasePage.items)

        try {
          const active = await getActiveRelease(agentId)
          if (!cancelled) setActiveRelease(active)
        } catch (err: unknown) {
          if (!cancelled) {
            setActiveRelease(
              err instanceof ApiClientError && err.status === 404
                ? null
                : releasePage.items.find((item) => item.active) ?? null,
            )
          }
        }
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

  const drafts = versions.filter(
    (version) =>
      version.status !== 'published' && version.status !== 'archived',
  )
  const versionById = new Map(versions.map((version) => [version.id, version]))
  const history = releases.filter((release) => release.id !== activeRelease?.id)

  function refresh() {
    setReloadToken((token) => token + 1)
  }

  function openPublish(version: AgentVersion) {
    setPublishTarget(version)
    setRollbackTarget(null)
    setNote('')
    setActionError(null)
  }

  function openRollback(release: Release) {
    setRollbackTarget(release)
    setPublishTarget(null)
    setActionError(null)
  }

  async function confirmPublish() {
    if (!agentId || !publishTarget) return
    setActionBusy(true)
    setActionError(null)
    try {
      await publish(agentId, {
        agent_version_id: publishTarget.id,
        ...(note.trim() ? { note: note.trim() } : {}),
      })
      setNotice(`已发布 v${publishTarget.number}`)
      setPublishTarget(null)
      refresh()
    } catch (err: unknown) {
      setActionError(getErrorMessage(err))
    } finally {
      setActionBusy(false)
    }
  }

  async function confirmRollback() {
    if (!agentId || !rollbackTarget) return
    setActionBusy(true)
    setActionError(null)
    try {
      const version = versionById.get(rollbackTarget.agent_version_id)
      await rollback(agentId, { release_id: rollbackTarget.id })
      setNotice(`已回滚到 ${version ? `v${version.number}` : '目标版本'}`)
      setRollbackTarget(null)
      refresh()
    } catch (err: unknown) {
      setActionError(getErrorMessage(err))
    } finally {
      setActionBusy(false)
    }
  }

  function releaseLabel(release: Release): string {
    const version = versionById.get(release.agent_version_id)
    return version ? `v${version.number}` : release.agent_version_id.slice(0, 8)
  }

  return (
    <div className="mx-auto w-full max-w-6xl p-6">
      <PageHeader
        title="版本"
        description="草稿用于构建与验证；发布后的版本不可变，可随时回滚。"
        actions={
          <Link
            to={`/agents/${agentId ?? ''}/builder`}
            className="inline-flex items-center gap-1.5 rounded-md border border-neutral-700 px-3 py-1.5 text-xs text-neutral-300 transition-colors hover:bg-neutral-800"
          >
            进入 Builder
            <ArrowUpRight className="size-3.5" />
          </Link>
        }
      />

      <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-b border-neutral-800 pb-2">
        <AgentIdentity agentId={agentId} />
        <AgentTabs agentId={agentId ?? ''} />
      </div>

      {notice ? (
        <div className="mt-4 flex items-center gap-2 rounded-lg border border-emerald-900/40 bg-emerald-950/10 px-3 py-2 text-xs text-emerald-300">
          <CheckCircle2 className="size-3.5" />
          <span className="flex-1">{notice}</span>
          <button
            type="button"
            onClick={() => setNotice(null)}
            className="text-emerald-500/70 hover:text-emerald-300"
            aria-label="关闭提示"
          >
            <X className="size-3.5" />
          </button>
        </div>
      ) : null}

      <div className="mt-4 flex items-center gap-1 rounded-lg border border-neutral-800 bg-neutral-900/40 p-1">
        {tabLabels.map((item) => (
          <button
            key={item.key}
            type="button"
            onClick={() => setTab(item.key)}
            className={cn(
              'flex flex-1 items-center justify-center gap-2 rounded-md px-4 py-2 text-xs font-medium transition-colors',
              tab === item.key
                ? 'bg-neutral-800 text-neutral-100'
                : 'text-neutral-500 hover:text-neutral-300',
            )}
          >
            {item.key === 'drafts' ? (
              <GitBranch className="size-3.5" />
            ) : (
              <Rocket className="size-3.5" />
            )}
            {item.label}
            <Badge variant="secondary">
              {item.key === 'drafts' ? drafts.length : releases.length}
            </Badge>
          </button>
        ))}
      </div>

      <div className="mt-4">
        {loading ? (
          <LoadingState label="正在加载版本与发布记录…" />
        ) : error ? (
          <ErrorState message={error} onRetry={refresh} />
        ) : tab === 'drafts' ? (
          drafts.length === 0 ? (
            <Card className="border-dashed bg-neutral-900/30">
              <CardContent className="flex flex-col items-center justify-center gap-4 px-6 py-16 text-center">
                <div className="flex size-12 items-center justify-center rounded-xl border border-neutral-800 bg-neutral-900">
                  <GitBranch className="size-6 text-neutral-500" />
                </div>
                <div className="space-y-1.5">
                  <h2 className="text-sm font-medium text-neutral-200">
                    暂无草稿版本
                  </h2>
                  <p className="max-w-sm text-xs leading-5 text-neutral-500">
                    在 Builder 中生成代码并执行构建后，草稿版本会出现在这里。
                  </p>
                </div>
              </CardContent>
            </Card>
          ) : (
            <div className="space-y-3">
              {drafts.map((version) => (
                <Card key={version.id} className="bg-neutral-900/40">
                  <CardContent className="flex flex-wrap items-center justify-between gap-4 p-4">
                    <div className="flex min-w-0 items-start gap-3">
                      <div className="flex size-10 shrink-0 items-center justify-center rounded-lg border border-neutral-800 bg-neutral-900 font-mono text-xs text-neutral-300">
                        v{version.number}
                      </div>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="text-sm font-medium text-neutral-100">
                            版本 v{version.number}
                          </h3>
                          <Badge variant={statusVariant(version.status)}>
                            {statusLabels[version.status]}
                          </Badge>
                        </div>
                        <p className="mt-1 text-[11px] text-neutral-500">
                          创建于 {formatDateTime(version.created_at)}
                          {version.built_at
                            ? ` · 构建于 ${formatDateTime(version.built_at)}`
                            : ''}
                        </p>
                        {version.image_digest ? (
                          <p className="mt-1 truncate font-mono text-[10px] text-neutral-600">
                            {version.image_digest.slice(0, 24)}
                          </p>
                        ) : null}
                      </div>
                    </div>

                    <div className="flex items-center gap-2">
                      {version.status === 'draft_validated' ? (
                        <Button
                          size="sm"
                          onClick={() => openPublish(version)}
                        >
                          <Rocket className="size-3.5" />
                          发布
                        </Button>
                      ) : (
                        <Button
                          size="sm"
                          variant="outline"
                          disabled
                          title="仅 draft_validated 版本可以发布"
                        >
                          <Lock className="size-3.5" />
                          不可发布
                        </Button>
                      )}
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          )
        ) : releases.length === 0 ? (
          <Card className="border-dashed bg-neutral-900/30">
            <CardContent className="flex flex-col items-center justify-center gap-4 px-6 py-16 text-center">
              <div className="flex size-12 items-center justify-center rounded-xl border border-neutral-800 bg-neutral-900">
                <Lock className="size-6 text-neutral-500" />
              </div>
              <div className="space-y-1.5">
                <h2 className="text-sm font-medium text-neutral-200">
                  还没有已发布版本
                </h2>
                <p className="max-w-sm text-xs leading-5 text-neutral-500">
                  草稿通过验证并手动发布后，版本会变为不可变，并可用于 Run Chat。
                </p>
              </div>
            </CardContent>
          </Card>
        ) : (
          <div className="space-y-5">
            {activeRelease ? (
              <Card className="border-emerald-900/40 bg-emerald-950/10">
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Rocket className="size-4 text-emerald-400" />
                      <CardTitle>当前生效版本</CardTitle>
                    </div>
                    <Badge variant="success">active</Badge>
                  </div>
                  <CardDescription>
                    已发布 {formatDateTime(activeRelease.published_at)}
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <div className="flex flex-wrap items-end justify-between gap-3">
                    <div>
                      <p className="text-lg font-semibold text-emerald-200">
                        {releaseLabel(activeRelease)}
                      </p>
                      <p className="mt-1 text-[11px] text-neutral-500">
                        {activeRelease.note || '无发布备注'}
                      </p>
                    </div>
                    <p className="truncate font-mono text-[10px] text-neutral-600">
                      release {activeRelease.id}
                    </p>
                  </div>
                </CardContent>
              </Card>
            ) : null}

            <div>
              <div className="mb-2 flex items-center gap-2">
                <History className="size-4 text-neutral-500" />
                <h3 className="text-sm font-medium text-neutral-300">
                  发布历史
                </h3>
                <Badge variant="secondary">{history.length}</Badge>
              </div>
              {history.length === 0 ? (
                <p className="rounded-lg border border-dashed border-neutral-800 px-3 py-6 text-center text-xs text-neutral-600">
                  没有其他历史发布。
                </p>
              ) : (
                <div className="space-y-2">
                  {history.map((release) => (
                    <Card key={release.id} className="bg-neutral-900/40">
                      <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="text-sm font-medium text-neutral-200">
                              {releaseLabel(release)}
                            </span>
                            <Badge variant="secondary">archived</Badge>
                          </div>
                          <p className="mt-1 text-[11px] text-neutral-500">
                            发布于 {formatDateTime(release.published_at)}
                            {release.note ? ` · ${release.note}` : ''}
                          </p>
                        </div>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => openRollback(release)}
                        >
                          <RotateCcw className="size-3.5" />
                          回滚到此版本
                        </Button>
                      </CardContent>
                    </Card>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      {publishTarget ? (
        <ActionDialog
          title={`发布 v${publishTarget.number}`}
          description="发布后版本不可变，Run Chat 将切换到该版本。此操作需要确认。"
          confirmLabel="确认发布"
          busy={actionBusy}
          error={actionError}
          onConfirm={() => void confirmPublish()}
          onClose={() => setPublishTarget(null)}
        >
          <label
            htmlFor="publish-note"
            className="text-xs font-medium text-neutral-400"
          >
            发布备注（可选）
          </label>
          <textarea
            id="publish-note"
            value={note}
            onChange={(event) => setNote(event.target.value)}
            rows={3}
            placeholder="例如：首个可用版本"
            className="w-full resize-none rounded-md border border-neutral-800 bg-neutral-950/60 px-3 py-2 text-xs text-neutral-200 outline-none focus-visible:border-neutral-600 focus-visible:ring-2 focus-visible:ring-neutral-800"
          />
        </ActionDialog>
      ) : null}

      {rollbackTarget ? (
        <ActionDialog
          title={`回滚到 ${releaseLabel(rollbackTarget)}`}
          description="回滚会切换 active release，不会重新构建或重启。确认切换到该历史版本？"
          confirmLabel="确认回滚"
          busy={actionBusy}
          error={actionError}
          onConfirm={() => void confirmRollback()}
          onClose={() => setRollbackTarget(null)}
        />
      ) : null}
    </div>
  )
}

function statusVariant(
  status: VersionStatus,
): 'secondary' | 'warning' | 'success' | 'destructive' | 'outline' {
  switch (status) {
    case 'draft_validated':
    case 'published':
      return 'success'
    case 'building':
    case 'draft_built':
      return 'warning'
    case 'build_failed':
      return 'destructive'
    case 'draft':
      return 'outline'
    default:
      return 'secondary'
  }
}

interface ActionDialogProps {
  title: string
  description: string
  confirmLabel: string
  busy: boolean
  error: string | null
  onConfirm: () => void
  onClose: () => void
  children?: ReactNode
}

function ActionDialog({
  title,
  description,
  confirmLabel,
  busy,
  error,
  onConfirm,
  onClose,
  children,
}: ActionDialogProps) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      onMouseDown={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="w-full max-w-md rounded-xl border border-neutral-800 bg-neutral-950 p-5 shadow-2xl"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="text-sm font-medium text-neutral-100">{title}</h2>
            <p className="mt-1 text-xs leading-5 text-neutral-500">
              {description}
            </p>
          </div>
          <Button
            variant="ghost"
            size="icon-sm"
            onClick={onClose}
            aria-label="关闭"
          >
            <X className="size-4" />
          </Button>
        </div>

        {children ? <div className="mt-4 space-y-1.5">{children}</div> : null}

        {error ? (
          <p className="mt-3 break-words rounded-md border border-red-900/40 bg-red-950/10 px-3 py-2 text-xs text-red-300">
            {error}
          </p>
        ) : null}

        <div className="mt-5 flex justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={onClose} disabled={busy}>
            取消
          </Button>
          <Button size="sm" onClick={onConfirm} disabled={busy}>
            {busy ? <Loader2 className="size-3.5 animate-spin" /> : null}
            {confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  )
}
