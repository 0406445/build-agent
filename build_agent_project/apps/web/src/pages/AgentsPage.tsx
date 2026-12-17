import { useEffect, useState, type FormEvent } from 'react'
import {
  Bot,
  CheckCircle2,
  ChevronRight,
  Loader2,
  Plus,
  Trash2,
  X,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import type { Agent } from '@shared/types'
import { createAgent, deleteAgent, listAgents } from '@/api/agents'
import { ApiClientError, getErrorMessage } from '@/api/client'
import { ErrorState, LoadingState } from '@/components/feedback/AsyncState'
import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { formatDateTime } from '@/lib/format'

const SLUG_PATTERN = /^[a-z0-9-]+$/

export function AgentsPage() {
  const [agents, setAgents] = useState<Agent[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadToken, setReloadToken] = useState(0)
  const [formOpen, setFormOpen] = useState(false)
  const [createdAgent, setCreatedAgent] = useState<Agent | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)

    listAgents({ limit: 50 })
      .then((page) => {
        if (!cancelled) setAgents(page.items)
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
  }, [reloadToken])

  function refresh() {
    setReloadToken((token) => token + 1)
  }

  async function handleDelete(agent: Agent) {
    const confirmed = window.confirm(
      `删除 Agent「${agent.name}」？\n会同时删除版本、镜像、容器、草稿数据库和工作区，不可恢复。`,
    )
    if (!confirmed) return
    setDeletingId(agent.id)
    try {
      await deleteAgent(agent.id)
      refresh()
    } catch (err: unknown) {
      setError(getErrorMessage(err))
    } finally {
      setDeletingId(null)
    }
  }

  function handleCreated(agent: Agent) {
    setFormOpen(false)
    setCreatedAgent(agent)
    refresh()
  }

  return (
    <div className="mx-auto w-full max-w-6xl p-6">
      <PageHeader
        title="Agents"
        description="Agent 是顶层实体。每个 Agent 独立维护草稿、版本、运行记录与发布。"
        actions={
          formOpen ? undefined : (
            <Button onClick={() => setFormOpen(true)}>
              <Plus className="size-4" />
              新建 Agent
            </Button>
          )
        }
      />

      {createdAgent ? (
        <div className="mt-5 flex flex-wrap items-center gap-3 rounded-lg border border-emerald-900/40 bg-emerald-950/10 px-3 py-2 text-xs text-emerald-300">
          <CheckCircle2 className="size-3.5 shrink-0" />
          <span className="flex-1">
            已创建 Agent「{createdAgent.name}」。
          </span>
          <Link
            to={`/agents/${createdAgent.id}/builder`}
            className="inline-flex items-center gap-1.5 rounded-md border border-emerald-800/60 px-2.5 py-1 text-emerald-200 transition-colors hover:bg-emerald-950/40"
          >
            进入 Builder
            <ChevronRight className="size-3.5" />
          </Link>
          <button
            type="button"
            onClick={() => setCreatedAgent(null)}
            className="text-emerald-500/70 hover:text-emerald-300"
            aria-label="关闭提示"
          >
            <X className="size-3.5" />
          </button>
        </div>
      ) : null}

      {formOpen ? (
        <CreateAgentForm
          onCreated={handleCreated}
          onCancel={() => setFormOpen(false)}
        />
      ) : null}

      <div className="mt-6">
        <div className="mb-3 flex items-center gap-2">
          <h2 className="text-sm font-medium text-neutral-300">Agent 列表</h2>
          <Badge variant="secondary">{agents.length} 个</Badge>
        </div>

        {loading ? (
          <LoadingState label="正在加载 Agents…" />
        ) : error ? (
          <ErrorState message={error} onRetry={refresh} />
        ) : agents.length === 0 ? (
          formOpen ? (
            <p className="text-xs text-neutral-500">
              创建 Agent 后会显示在这里。
            </p>
          ) : (
            <Card className="border-dashed bg-neutral-900/30">
              <CardContent className="flex flex-col items-center justify-center gap-4 px-6 py-20 text-center">
                <div className="flex size-14 items-center justify-center rounded-2xl border border-neutral-800 bg-neutral-900">
                  <Bot className="size-7 text-neutral-500" />
                </div>
                <div className="space-y-1.5">
                  <h2 className="text-base font-medium text-neutral-200">
                    创建第一个 Agent
                  </h2>
                  <p className="max-w-sm text-sm leading-6 text-neutral-500">
                    新建 Agent 会自动创建草稿工作区与首个版本，然后进入 Builder
                    Chat 开始构建。
                  </p>
                </div>
                <Button variant="outline" onClick={() => setFormOpen(true)}>
                  <Bot className="size-4" />
                  创建第一个 Agent
                </Button>
              </CardContent>
            </Card>
          )
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {agents.map((agent) => (
              <Link
                key={agent.id}
                to={`/agents/${agent.id}/builder`}
                className="group block rounded-xl outline-none focus-visible:ring-2 focus-visible:ring-neutral-500 focus-visible:ring-offset-2 focus-visible:ring-offset-neutral-950"
              >
                <Card className="h-full transition-colors group-hover:border-neutral-700 group-hover:bg-neutral-900">
                  <CardContent className="flex items-start justify-between gap-4 p-5">
                    <div className="flex min-w-0 gap-3">
                      <div className="flex size-10 shrink-0 items-center justify-center rounded-lg border border-neutral-800 bg-neutral-900">
                        <Bot className="size-5 text-neutral-400" />
                      </div>
                      <div className="min-w-0">
                        <h3 className="truncate text-sm font-medium text-neutral-100">
                          {agent.name}
                        </h3>
                        <p className="mt-1 truncate font-mono text-[11px] text-neutral-400">
                          {agent.slug}
                        </p>
                        <p className="mt-1 truncate font-mono text-[10px] text-neutral-600">
                          {agent.id}
                        </p>
                        <p className="mt-3 text-[11px] text-neutral-500">
                          创建于 {formatDateTime(agent.created_at)}
                        </p>
                      </div>
                    </div>
                    <div className="flex shrink-0 flex-col items-center gap-3">
                      <ChevronRight className="size-4 text-neutral-600 transition-colors group-hover:text-neutral-300" />
                      <button
                        type="button"
                        title="删除 Agent（含镜像/容器）"
                        disabled={deletingId === agent.id}
                        onClick={(event) => {
                          event.preventDefault()
                          event.stopPropagation()
                          void handleDelete(agent)
                        }}
                        className="rounded p-1 text-neutral-600 transition-colors hover:bg-red-950/40 hover:text-red-300 disabled:opacity-50"
                      >
                        {deletingId === agent.id ? (
                          <Loader2 className="size-3.5 animate-spin" />
                        ) : (
                          <Trash2 className="size-3.5" />
                        )}
                      </button>
                    </div>
                  </CardContent>
                </Card>
              </Link>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

interface CreateAgentFormProps {
  onCreated: (agent: Agent) => void
  onCancel: () => void
}

function CreateAgentForm({ onCreated, onCancel }: CreateAgentFormProps) {
  const [name, setName] = useState('')
  const [slug, setSlug] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmedName = name.trim()
    const trimmedSlug = slug.trim()

    if (!trimmedName) {
      setError('请输入 Agent 名称')
      return
    }
    if (trimmedSlug && !SLUG_PATTERN.test(trimmedSlug)) {
      setError('Slug 只能包含小写字母、数字和 -')
      return
    }

    setSubmitting(true)
    setError(null)

    try {
      const agent = await createAgent({
        name: trimmedName,
        ...(trimmedSlug ? { slug: trimmedSlug } : {}),
      })
      onCreated(agent)
    } catch (err: unknown) {
      setError(
        err instanceof ApiClientError && err.status === 409
          ? 'slug 已存在，请换一个'
          : getErrorMessage(err),
      )
      setSubmitting(false)
    }
  }

  return (
    <Card className="mt-6 bg-neutral-900/40">
      <CardContent className="p-4">
        <form className="space-y-3" onSubmit={handleSubmit}>
          <div className="flex flex-wrap items-end gap-3">
            <div className="min-w-56 flex-1 space-y-1.5">
              <label
                htmlFor="new-agent-name"
                className="text-xs font-medium text-neutral-400"
              >
                Agent 名称
              </label>
              <Input
                id="new-agent-name"
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="例如：客服助手"
                autoComplete="off"
                autoFocus
                disabled={submitting}
                aria-invalid={Boolean(error)}
              />
            </div>
            <div className="min-w-48 flex-1 space-y-1.5">
              <label
                htmlFor="new-agent-slug"
                className="text-xs font-medium text-neutral-400"
              >
                Slug（可选）
              </label>
              <Input
                id="new-agent-slug"
                value={slug}
                onChange={(event) => setSlug(event.target.value)}
                placeholder="留空自动生成"
                autoComplete="off"
                disabled={submitting}
                className="font-mono"
              />
            </div>
            <div className="flex items-center gap-2">
              <Button type="submit" disabled={submitting}>
                {submitting ? (
                  <Loader2 className="size-4 animate-spin" />
                ) : (
                  <Plus className="size-4" />
                )}
                创建
              </Button>
              <Button
                variant="ghost"
                onClick={onCancel}
                disabled={submitting}
              >
                取消
              </Button>
            </div>
          </div>
          {error ? (
            <p role="alert" className="text-xs text-red-400">
              {error}
            </p>
          ) : (
            <p className="text-[11px] text-neutral-600">
              Slug 全局唯一，只能包含小写字母、数字和 -；留空由服务端生成。
            </p>
          )}
        </form>
      </CardContent>
    </Card>
  )
}
