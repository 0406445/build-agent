import { useEffect, useState } from 'react'
import {
  Boxes,
  ChevronDown,
  Database,
  HeartPulse,
  Info,
  RefreshCw,
  Save,
  Search,
  ServerCog,
} from 'lucide-react'
import { getErrorMessage } from '@/api/client'
import { getEngineHealth, listEngines, listKbEngines, putKbEngines } from '@/api/engines'
import type {
  EngineConfigInput,
  EngineConfigRecord,
  EngineHealthRecord,
  EngineInfoRecord,
} from '@/api/types'
import {
  EmptyState,
  ErrorState,
  InlineError,
  LoadingState,
  Notice,
  Spinner,
} from '@/components/feedback/AsyncState'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Field, Mono } from '@/components/ui/meta'
import { Input } from '@/components/ui/input'
import { useAsyncData } from '@/hooks/useAsyncData'
import { cn } from '@/lib/utils'

interface EngineDraft {
  enabled: boolean
  config: Record<string, unknown>
}

interface EngineTabData {
  registry: EngineInfoRecord[]
  configs: EngineConfigRecord[]
  health: EngineHealthRecord[]
}

const CAPABILITY_LABELS: Record<string, string> = {
  keyword: '关键词',
  vector: '向量',
  hybrid: '混合',
  tree: '树索引',
  graph: '图谱',
  rerank: '重排',
}

const ENGINE_DESCRIPTIONS: Record<string, string> = {
  pg_bm25: 'Postgres 全文检索 + trigram 兜底，关键词召回基线。',
  pg_vector: 'pgvector 余弦相似度检索，依赖本地 embedding 模型。',
  es_bm25: 'Elasticsearch BM25 关键词检索，可选外部集群。',
}

function defaultConfig(engine: string): Record<string, unknown> {
  switch (engine) {
    case 'es_bm25':
      return { url: 'http://localhost:7212', index_prefix: 'ragstudio' }
    case 'pg_vector':
      return { batch_size: 32 }
    default:
      return {}
  }
}

function mergeConfig(engine: string, raw: Record<string, unknown>): Record<string, unknown> {
  const defaults = defaultConfig(engine)
  const merged: Record<string, unknown> = { ...defaults, ...raw }
  for (const key of Object.keys(defaults)) {
    if (merged[key] === null || merged[key] === undefined) {
      merged[key] = defaults[key]
    }
  }
  return merged
}

function sanitizeConfig(engine: string, config: Record<string, unknown>): Record<string, unknown> {
  if (engine === 'es_bm25') {
    const url = typeof config.url === 'string' ? config.url.trim() : ''
    const indexPrefix =
      typeof config.index_prefix === 'string' ? config.index_prefix.trim() : ''
    return {
      ...(url ? { url } : {}),
      ...(indexPrefix ? { index_prefix: indexPrefix } : {}),
    }
  }
  if (engine === 'pg_vector') {
    const raw = typeof config.batch_size === 'number' ? config.batch_size : Number(config.batch_size)
    const batchSize = Number.isFinite(raw) ? Math.min(256, Math.max(1, Math.round(raw))) : 32
    return { batch_size: batchSize }
  }
  return { ...config }
}

function configString(config: Record<string, unknown>, key: string, fallback: string): string {
  const value = config[key]
  return typeof value === 'string' ? value : fallback
}

function configNumber(config: Record<string, unknown>, key: string, fallback: number): number {
  const value = config[key]
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback
}

function engineIcon(engine: string) {
  if (engine === 'pg_vector') return <Boxes className="size-4" />
  if (engine === 'es_bm25') return <Search className="size-4" />
  return <Database className="size-4" />
}

export function EnginesTab({ kbId }: { kbId: string }) {
  const query = useAsyncData<EngineTabData>(
    async (signal) => {
      const [registry, configs, health] = await Promise.all([
        listEngines(signal),
        listKbEngines(kbId, signal),
        getEngineHealth(kbId, signal),
      ])
      return { registry, configs, health }
    },
    [kbId],
  )

  const [drafts, setDrafts] = useState<Record<string, EngineDraft>>({})
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  useEffect(() => {
    const data = query.data
    if (!data) return
    const configByEngine = new Map(data.configs.map((item) => [item.engine, item]))
    const hasAnyConfig = data.configs.length > 0
    const next: Record<string, EngineDraft> = {}
    for (const info of data.registry) {
      const existing = configByEngine.get(info.name)
      next[info.name] = {
        enabled: existing ? existing.enabled : !hasAnyConfig && info.name === 'pg_bm25',
        config: mergeConfig(info.name, existing?.config ?? {}),
      }
    }
    setDrafts(next)
    setExpanded((prev) => {
      const merged = { ...prev }
      for (const info of data.registry) {
        if (merged[info.name] === undefined) merged[info.name] = true
      }
      return merged
    })
  }, [query.data])

  function setEnabled(engine: string, enabled: boolean) {
    setDrafts((prev) => {
      const current = prev[engine]
      if (!current) return prev
      return { ...prev, [engine]: { ...current, enabled } }
    })
  }

  function setConfig(engine: string, key: string, value: unknown) {
    setDrafts((prev) => {
      const current = prev[engine]
      if (!current) return prev
      return {
        ...prev,
        [engine]: { ...current, config: { ...current.config, [key]: value } },
      }
    })
  }

  function toggleExpanded(engine: string) {
    setExpanded((prev) => ({ ...prev, [engine]: !prev[engine] }))
  }

  async function handleSave() {
    const data = query.data
    if (!data) return
    const payload: EngineConfigInput[] = data.registry.map((info) => {
      const draft = drafts[info.name] ?? {
        enabled: false,
        config: defaultConfig(info.name),
      }
      return {
        engine: info.name,
        config: sanitizeConfig(info.name, draft.config),
        enabled: draft.enabled,
      }
    })

    setSaving(true)
    setSaveError(null)
    setNotice(null)
    try {
      const updated = await putKbEngines(kbId, payload)
      const enabledCount = updated.filter((item) => item.enabled).length
      setNotice(
        enabledCount > 0
          ? `配置已保存，${enabledCount} 个引擎启用；正在刷新健康状态。`
          : '配置已保存，但当前没有启用引擎（召回会回退到 pg_bm25）。',
      )
      query.reload()
    } catch (err: unknown) {
      setSaveError(getErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  if (query.loading && !query.data) {
    return <LoadingState label="正在加载引擎配置…" />
  }

  if (query.error) {
    return <ErrorState message={query.error} onRetry={query.reload} />
  }

  const data = query.data
  if (!data) return null

  const healthByEngine = new Map(data.health.map((item) => [item.engine, item]))
  const enabledCount = data.registry.filter((info) => drafts[info.name]?.enabled).length
  const hasSavedConfig = data.configs.length > 0

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="flex flex-wrap items-start justify-between gap-4 p-5">
          <div className="max-w-2xl space-y-1.5">
            <div className="flex items-center gap-2 text-sm font-medium text-neutral-900 dark:text-neutral-100">
              <ServerCog className="size-4 text-emerald-600/80 dark:text-emerald-400/80" />
              可插拔检索引擎
            </div>
            <p className="text-xs leading-5 text-neutral-600 dark:text-neutral-400">
              召回测试会同时运行所有已启用的引擎，并按融合分排序。停用某个引擎后，之后的召回测试不再调用它；保存后自动刷新健康状态。
            </p>
            <div className="flex flex-wrap items-center gap-1.5 pt-1">
              <Badge variant="accent">已启用 {enabledCount}</Badge>
              <Badge variant="outline">已注册 {data.registry.length}</Badge>
              {!hasSavedConfig ? <Badge variant="warning">尚未保存配置</Badge> : null}
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="sm" onClick={query.reload} disabled={query.loading}>
              <RefreshCw className={query.loading ? 'size-3.5 animate-spin' : 'size-3.5'} />
              刷新
            </Button>
            <Button onClick={() => void handleSave()} disabled={saving || data.registry.length === 0}>
              {saving ? <Spinner /> : <Save className="size-4" />}
              {saving ? '保存中…' : '保存配置'}
            </Button>
          </div>
        </CardContent>
      </Card>

      {!hasSavedConfig ? (
        <Notice variant="info">
          当前知识库还没有保存引擎配置，召回测试默认使用 <Mono>pg_bm25</Mono>。保存后将按下方勾选结果执行。
        </Notice>
      ) : null}

      {enabledCount === 0 ? (
        <Notice variant="warning">
          所有引擎都被停用。后端在没有任何启用配置时会回退到 <Mono>pg_bm25</Mono>，建议至少保留一个关键词引擎。
        </Notice>
      ) : null}

      {notice ? (
        <Notice variant="success" onDismiss={() => setNotice(null)}>
          {notice}
        </Notice>
      ) : null}
      {saveError ? <InlineError message={saveError} /> : null}

      {data.registry.length === 0 ? (
        <EmptyState
          icon={<ServerCog className="size-6" />}
          title="没有已注册引擎"
          description="后端没有注册任何检索引擎，请检查 API 配置。"
        />
      ) : (
        <div className="space-y-3">
          {data.registry.map((info) => {
            const draft = drafts[info.name] ?? {
              enabled: false,
              config: defaultConfig(info.name),
            }
            const health = healthByEngine.get(info.name)
            const isExpanded = expanded[info.name] ?? true
            const description = ENGINE_DESCRIPTIONS[info.name] ?? '自定义检索引擎。'
            return (
              <Card
                key={info.name}
                className={cn(
                  'overflow-hidden transition-colors',
                  draft.enabled ? 'border-neutral-200 dark:border-neutral-800' : 'border-neutral-200/60 dark:border-neutral-800/60 bg-neutral-50 dark:bg-neutral-900/30',
                )}
              >
                <div className="flex flex-wrap items-center gap-3 px-5 py-4">
                  <label className="flex cursor-pointer items-center gap-2.5">
                    <input
                      type="checkbox"
                      checked={draft.enabled}
                      onChange={(event) => setEnabled(info.name, event.target.checked)}
                      className="size-4 accent-emerald-400"
                      aria-label={`启用 ${info.name}`}
                    />
                    <span
                      className={cn(
                        'flex size-8 items-center justify-center rounded-lg border',
                        draft.enabled
                          ? 'border-emerald-200/60 dark:border-emerald-900/60 bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300'
                          : 'border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900 text-neutral-500',
                      )}
                    >
                      {engineIcon(info.name)}
                    </span>
                    <span className="font-mono text-sm font-medium text-neutral-900 dark:text-neutral-100">
                      {info.name}
                    </span>
                  </label>

                  <div className="flex flex-wrap items-center gap-1">
                    {info.capabilities.map((capability) => (
                      <Badge key={`${info.name}-${capability}`} variant="outline">
                        {CAPABILITY_LABELS[capability] ?? capability}
                      </Badge>
                    ))}
                    {draft.enabled ? (
                      <Badge variant="success">启用中</Badge>
                    ) : (
                      <Badge variant="secondary">已停用</Badge>
                    )}
                  </div>

                  <div className="ml-auto flex flex-wrap items-center gap-2">
                    <span
                      className={cn(
                        'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px]',
                        !health
                          ? 'border-neutral-200 dark:border-neutral-800 text-neutral-500'
                          : health.ok
                            ? 'border-emerald-200/60 dark:border-emerald-900/60 bg-emerald-50 dark:bg-emerald-950/30 text-emerald-700 dark:text-emerald-300'
                            : 'border-red-200/60 dark:border-red-900/60 bg-red-50 dark:bg-red-950/30 text-red-700 dark:text-red-300',
                      )}
                      title={health?.message || undefined}
                    >
                      <HeartPulse className="size-3" />
                      {!health ? '未检查' : health.ok ? '健康' : '异常'}
                      {health?.message ? (
                        <span className="max-w-48 truncate text-[10px] opacity-80">
                          · {health.message}
                        </span>
                      ) : null}
                    </span>
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      onClick={() => toggleExpanded(info.name)}
                      aria-label={isExpanded ? `收起 ${info.name} 配置` : `展开 ${info.name} 配置`}
                    >
                      <ChevronDown
                        className={cn(
                          'size-4 transition-transform',
                          isExpanded ? 'rotate-0' : '-rotate-90',
                        )}
                      />
                    </Button>
                  </div>
                </div>

                <div className="px-5 pb-3">
                  <p className="text-[11px] leading-5 text-neutral-500">{description}</p>
                </div>

                {isExpanded ? (
                  <div className="border-t border-neutral-200/70 dark:border-neutral-800/70 bg-white dark:bg-neutral-950/40 px-5 py-4">
                    {info.name === 'es_bm25' ? (
                      <div className="grid gap-4 sm:grid-cols-2">
                        <Field
                          label="ES 地址"
                          htmlFor={`engine-${info.name}-url`}
                          hint="默认 http://localhost:7212"
                        >
                          <Input
                            id={`engine-${info.name}-url`}
                            value={configString(draft.config, 'url', 'http://localhost:7212')}
                            onChange={(event) =>
                              setConfig(info.name, 'url', event.target.value)
                            }
                            placeholder="http://localhost:7212"
                          />
                        </Field>
                        <Field
                          label="索引前缀"
                          htmlFor={`engine-${info.name}-prefix`}
                          hint="每个知识库的索引名为 {prefix}-{kb_id}"
                        >
                          <Input
                            id={`engine-${info.name}-prefix`}
                            value={configString(draft.config, 'index_prefix', 'ragstudio')}
                            onChange={(event) =>
                              setConfig(info.name, 'index_prefix', event.target.value)
                            }
                            placeholder="ragstudio"
                          />
                        </Field>
                      </div>
                    ) : null}

                    {info.name === 'pg_vector' ? (
                      <div className="grid gap-4 sm:grid-cols-2">
                        <Field
                          label="batch_size"
                          htmlFor={`engine-${info.name}-batch`}
                          hint="批量 embedding 的条数，范围 1–256"
                        >
                          <Input
                            id={`engine-${info.name}-batch`}
                            type="number"
                            min={1}
                            max={256}
                            value={configNumber(draft.config, 'batch_size', 32)}
                            onChange={(event) =>
                              setConfig(
                                info.name,
                                'batch_size',
                                Number(event.target.value) || 32,
                              )
                            }
                          />
                        </Field>
                      </div>
                    ) : null}

                    {info.name === 'pg_bm25' ? (
                      <p className="flex items-center gap-1.5 text-xs text-neutral-500">
                        <Info className="size-3.5" />
                        该引擎无需额外配置，启用后即可参与关键词召回。
                      </p>
                    ) : null}

                    {info.name !== 'es_bm25' &&
                    info.name !== 'pg_vector' &&
                    info.name !== 'pg_bm25' ? (
                      <p className="text-xs text-neutral-500">
                        该引擎暂无可视化配置，保留原有配置：{' '}
                        <Mono>{JSON.stringify(draft.config)}</Mono>
                      </p>
                    ) : null}

                    {health ? (
                      <p className="mt-3 text-[11px] text-neutral-500 dark:text-neutral-600">
                        健康检查：{health.ok ? 'ok' : 'failed'}
                        {health.message ? ` · ${health.message}` : ''}
                      </p>
                    ) : null}
                  </div>
                ) : null}
              </Card>
            )
          })}
        </div>
      )}
    </div>
  )
}
