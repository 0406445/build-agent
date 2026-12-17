import { useRef, useState, type FormEvent } from 'react'
import {
  AlertTriangle,
  ArrowDownWideNarrow,
  Boxes,
  Clock,
  FileSearch,
  Gauge,
  Layers,
  Loader2,
  Search,
  ShieldAlert,
  Sparkles,
  SquareStack,
  Terminal,
  Timer,
  Wand2,
} from 'lucide-react'
import { getErrorMessage } from '@/api/client'
import { testRetrieval } from '@/api/retrieval'
import type {
  EngineHitGroup,
  FusedHit,
  RetrievalResponse,
  RetrievalTimings,
} from '@/api/types'
import { EmptyState, InlineError, Notice } from '@/components/feedback/AsyncState'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Field, Mono } from '@/components/ui/meta'
import { Input } from '@/components/ui/input'
import { formatScore } from '@/lib/format'

const REWRITE_SOURCE_LABELS: Record<string, string> = {
  off: '未启用',
  llm: 'LLM',
  cache: '缓存',
  fallback: '回退',
}

function engineTimingEntries(timings: RetrievalTimings | undefined): Array<[string, number]> {
  if (!timings?.engines) return []
  return Object.entries(timings.engines).filter(
    (entry): entry is [string, number] => typeof entry[1] === 'number',
  )
}

export function RetrievalTab({ kbId }: { kbId: string }) {
  const [query, setQuery] = useState('')
  const [topK, setTopK] = useState(8)
  const [rewrite, setRewrite] = useState(false)
  const [multiQuery, setMultiQuery] = useState(false)
  const [hyde, setHyde] = useState(false)
  const [compression, setCompression] = useState(false)
  const [minScore, setMinScore] = useState(0)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<RetrievalResponse | null>(null)
  const abortRef = useRef<AbortController | null>(null)

  async function runQuery() {
    const trimmed = query.trim()
    if (!trimmed) {
      setError('请输入查询内容')
      return
    }

    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    setRunning(true)
    setError(null)
    setResult(null)

    try {
      const response = await testRetrieval(
        kbId,
        {
          query: trimmed,
          top_k: Math.min(50, Math.max(1, Math.round(topK))),
          rewrite,
          multi_query: multiQuery,
          hyde,
          compression,
          min_score: Math.min(1, Math.max(0, minScore)),
        },
        controller.signal,
      )
      setResult(response)
    } catch (err: unknown) {
      if (controller.signal.aborted) return
      setError(getErrorMessage(err))
    } finally {
      if (!controller.signal.aborted) setRunning(false)
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void runQuery()
  }

  const stages = result?.stages
  const chunkHitGroups: EngineHitGroup[] = stages?.chunk_hits ?? []
  const fused: FusedHit[] = stages?.fused ?? []
  const context = stages?.context ?? []
  const reranked = stages?.reranked ?? []
  const rewriteInfo = stages?.rewrite
  const timings = stages?.timings
  const fusionInfo = stages?.fusion
  const compressionInfo = stages?.compression
  const refused = stages?.refused === true
  const engineTimings = engineTimingEntries(timings)
  const hasAnyHit =
    fused.length > 0 || chunkHitGroups.some((group) => group.hits.length > 0)

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="p-5">
          <form onSubmit={handleSubmit} className="flex flex-wrap items-end gap-3">
            <Field
              label="查询"
              htmlFor="retrieval-query"
              className="min-w-64 flex-1"
              hint="输入自然语言问题或关键词，观察各阶段命中结果。"
            >
              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-neutral-500 dark:text-neutral-600" />
                <Input
                  id="retrieval-query"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="例如：退款多久到账"
                  className="pl-9"
                  autoFocus
                />
              </div>
            </Field>

            <Field label="top_k" htmlFor="retrieval-topk" className="w-28">
              <Input
                id="retrieval-topk"
                type="number"
                min={1}
                max={50}
                value={topK}
                onChange={(event) => setTopK(Number(event.target.value) || 1)}
              />
            </Field>

            <Button type="submit" disabled={running || !query.trim()}>
              {running ? <Loader2 className="size-4 animate-spin" /> : <Sparkles className="size-4" />}
              {running ? '检索中…' : '运行召回测试'}
            </Button>
          </form>

          <div className="mt-4 rounded-lg border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/40 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="flex items-center gap-1.5 text-[11px] font-medium text-neutral-700 dark:text-neutral-300">
                <Wand2 className="size-3.5 text-emerald-600/80 dark:text-emerald-400/80" />
                高级检索选项
              </p>
              <span className="text-[10px] text-neutral-500 dark:text-neutral-600">
                改写 / 多查询 / HyDE 会调用 LLM；失败时自动回退原 query。
              </span>
            </div>
            <div className="mt-2.5 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
              <label className="flex cursor-pointer items-start gap-2 rounded-md border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/40 p-2.5">
                <input
                  type="checkbox"
                  checked={rewrite}
                  onChange={(event) => setRewrite(event.target.checked)}
                  className="mt-0.5 size-3.5 accent-emerald-400"
                />
                <span>
                  <span className="block text-[11px] font-medium text-neutral-700 dark:text-neutral-300">
                    rewrite
                  </span>
                  <span className="block text-[10px] leading-4 text-neutral-500 dark:text-neutral-600">
                    查询改写 + 多路召回
                  </span>
                </span>
              </label>
              <label className="flex cursor-pointer items-start gap-2 rounded-md border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/40 p-2.5">
                <input
                  type="checkbox"
                  checked={multiQuery}
                  onChange={(event) => setMultiQuery(event.target.checked)}
                  className="mt-0.5 size-3.5 accent-emerald-400"
                />
                <span>
                  <span className="block text-[11px] font-medium text-neutral-700 dark:text-neutral-300">
                    multi_query
                  </span>
                  <span className="block text-[10px] leading-4 text-neutral-500 dark:text-neutral-600">
                    使用全部改写变体
                  </span>
                </span>
              </label>
              <label className="flex cursor-pointer items-start gap-2 rounded-md border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/40 p-2.5">
                <input
                  type="checkbox"
                  checked={hyde}
                  onChange={(event) => setHyde(event.target.checked)}
                  className="mt-0.5 size-3.5 accent-emerald-400"
                />
                <span>
                  <span className="block text-[11px] font-medium text-neutral-700 dark:text-neutral-300">
                    HyDE
                  </span>
                  <span className="block text-[10px] leading-4 text-neutral-500 dark:text-neutral-600">
                    生成假设回答再检索
                  </span>
                </span>
              </label>
              <label className="flex cursor-pointer items-start gap-2 rounded-md border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/40 p-2.5">
                <input
                  type="checkbox"
                  checked={compression}
                  onChange={(event) => setCompression(event.target.checked)}
                  className="mt-0.5 size-3.5 accent-emerald-400"
                />
                <span>
                  <span className="block text-[11px] font-medium text-neutral-700 dark:text-neutral-300">
                    compression
                  </span>
                  <span className="block text-[10px] leading-4 text-neutral-500 dark:text-neutral-600">
                    抽取式压缩上下文
                  </span>
                </span>
              </label>
            </div>
            <div className="mt-2.5 flex flex-wrap items-end gap-3">
              <Field
                label="min_score"
                htmlFor="retrieval-minscore"
                hint="0–1；高于该相关度才返回，用于拒答判定"
                className="w-40"
              >
                <Input
                  id="retrieval-minscore"
                  type="number"
                  min={0}
                  max={1}
                  step={0.01}
                  value={minScore}
                  onChange={(event) => setMinScore(Number(event.target.value) || 0)}
                />
              </Field>
              <div className="pb-1 text-[10px] text-neutral-500 dark:text-neutral-600">
                当前：{rewrite || multiQuery || hyde ? '开启查询增强' : '仅原 query'} · min_score{' '}
                {Math.min(1, Math.max(0, minScore)).toFixed(2)}
              </div>
            </div>
          </div>

          {error ? (
            <div className="mt-3">
              <InlineError message={error} onRetry={() => void runQuery()} />
            </div>
          ) : null}
        </CardContent>
      </Card>

      {!result && !running && !error ? (
        <EmptyState
          icon={<FileSearch className="size-6" />}
          title="还没有召回结果"
          description="输入问题并运行测试，这里会展示 chunk_hits（按引擎）、fused 融合结果与最终 context。"
        />
      ) : null}

      {running ? (
        <Card className="border-dashed bg-neutral-50 dark:bg-neutral-900/30">
          <CardContent className="flex items-center gap-2 p-6 text-xs text-neutral-600 dark:text-neutral-400">
            <Loader2 className="size-4 animate-spin text-emerald-600 dark:text-emerald-400" />
            正在调用检索编排…
          </CardContent>
        </Card>
      ) : null}

      {result ? (
        <div className="space-y-4">
          <Card>
            <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
              <div className="flex min-w-0 flex-wrap items-center gap-2 text-xs text-neutral-600 dark:text-neutral-400">
                <Badge variant="accent">
                  <Search className="size-3" />
                  {result.query}
                </Badge>
                <Badge variant="secondary">
                  <Clock className="size-3" />
                  {timings?.total_ms ?? result.latency_ms} ms
                </Badge>
                <Badge variant="outline">
                  <Layers className="size-3" />
                  {chunkHitGroups.length} 个结果组
                </Badge>
                <Badge variant="outline">
                  <SquareStack className="size-3" />
                  fused {fused.length}
                </Badge>
                <Badge variant="outline">
                  <Boxes className="size-3" />
                  context {context.length}
                </Badge>
                {rewriteInfo?.enabled ? (
                  <Badge variant="info">
                    <Wand2 className="size-3" />
                    {rewriteInfo.queries?.length ?? 1} 条 query
                  </Badge>
                ) : null}
              </div>
              {refused ? (
                <Badge variant="warning">
                  <ShieldAlert className="size-3" />
                  已拒答
                </Badge>
              ) : !hasAnyHit ? (
                <Badge variant="warning">
                  <Gauge className="size-3" />
                  没有命中切片
                </Badge>
              ) : null}
            </CardContent>
          </Card>

          {rewriteInfo && (rewriteInfo.enabled || (rewriteInfo.queries?.length ?? 0) > 1) ? (
            <Card>
              <CardContent className="p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="flex items-center gap-1.5 text-xs font-semibold text-neutral-800 dark:text-neutral-200">
                    <Wand2 className="size-3.5 text-emerald-600/80 dark:text-emerald-400/80" />
                    查询改写
                  </h3>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant="secondary">
                      {REWRITE_SOURCE_LABELS[rewriteInfo.source ?? ''] ??
                        rewriteInfo.source ??
                        '未知'}
                    </Badge>
                    {timings ? <Badge variant="outline">rewrite {timings.rewrite_ms} ms</Badge> : null}
                  </div>
                </div>
                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  {(rewriteInfo.queries ?? []).map((item, index) => (
                    <span
                      key={`${item}-${index}`}
                      className="inline-flex items-center gap-1.5 rounded-md border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/60 px-2 py-1 text-[11px] text-neutral-700 dark:text-neutral-300"
                    >
                      <span className="font-mono text-[10px] text-neutral-500 dark:text-neutral-600">
                        {index === 0 ? '原' : `变体${index}`}
                      </span>
                      {item}
                    </span>
                  ))}
                </div>
                {rewriteInfo.hyde ? (
                  <div className="mt-2 rounded-md border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/60 p-2.5">
                    <p className="text-[10px] font-medium text-neutral-500">HyDE 假设文档</p>
                    <p className="mt-1 whitespace-pre-wrap break-words text-[11px] leading-5 text-neutral-600 dark:text-neutral-400">
                      {rewriteInfo.hyde}
                    </p>
                  </div>
                ) : null}
                {rewriteInfo.error ? (
                  <div className="mt-2">
                    <Notice variant="warning">
                      查询改写回退原 query：{rewriteInfo.error}
                    </Notice>
                  </div>
                ) : null}
              </CardContent>
            </Card>
          ) : null}

          {timings ? (
            <Card>
              <CardContent className="p-4">
                <h3 className="flex items-center gap-1.5 text-xs font-semibold text-neutral-800 dark:text-neutral-200">
                  <Timer className="size-3.5 text-emerald-600/80 dark:text-emerald-400/80" />
                  耗时
                </h3>
                <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                  <Badge variant="accent">total {timings.total_ms ?? result.latency_ms} ms</Badge>
                  <Badge variant="outline">rewrite {timings.rewrite_ms ?? 0} ms</Badge>
                  <Badge variant="outline">fusion {timings.fusion_ms ?? 0} ms</Badge>
                  {engineTimings.map(([engine, ms]) => (
                    <Badge key={`timing-${engine}`} variant="secondary">
                      {engine} {ms} ms
                    </Badge>
                  ))}
                </div>
                {compressionInfo?.enabled ? (
                  <p className="mt-2 text-[10px] text-neutral-500 dark:text-neutral-600">
                    compression：{compressionInfo.chars_before ?? 0} →{' '}
                    {compressionInfo.chars_after ?? 0} 字
                  </p>
                ) : null}
                {fusionInfo ? (
                  <p className="mt-1 text-[10px] text-neutral-500 dark:text-neutral-600">
                    fusion：{fusionInfo.strategy ?? 'rrf'} · k={fusionInfo.k ?? 60} · lists{' '}
                    {fusionInfo.lists ?? 0} · queries {fusionInfo.queries ?? 0} · candidates{' '}
                    {fusionInfo.candidates ?? 0} · min_score {fusionInfo.min_score ?? 0}
                  </p>
                ) : null}
              </CardContent>
            </Card>
          ) : null}

          {refused ? (
            <EmptyState
              icon={<ShieldAlert className="size-6" />}
              title="知识库没有相关内容"
              description={`没有切片达到 min_score=${(fusionInfo?.min_score ?? minScore).toFixed(2)} 的相关度阈值，检索已拒答。可以降低阈值或换一种问法。`}
            />
          ) : null}

          {!refused && hasAnyHit ? (
            <div className="grid gap-4 xl:grid-cols-2">
            <Card>
              <CardContent className="p-4">
                <div className="flex items-center justify-between">
                  <h3 className="flex items-center gap-1.5 text-xs font-semibold text-neutral-800 dark:text-neutral-200">
                    <Layers className="size-3.5 text-emerald-600/80 dark:text-emerald-400/80" />
                    chunk_hits · 按引擎
                  </h3>
                  <Badge variant="secondary">{chunkHitGroups.length}</Badge>
                </div>

                {chunkHitGroups.length === 0 ? (
                  <p className="mt-3 text-xs text-neutral-500">没有引擎返回结果。</p>
                ) : (
                  <div className="mt-3 space-y-2">
                    {chunkHitGroups.map((group, groupIndex) => (
                      <details
                        key={`${group.engine}-${group.query ?? ''}-${groupIndex}`}
                        open={!group.query || group.query === result.query}
                        className="rounded-lg border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/40"
                      >
                        <summary className="flex cursor-pointer flex-wrap items-center gap-2 px-3 py-2 text-[11px]">
                          <span className="font-mono text-emerald-700 dark:text-emerald-300">{group.engine}</span>
                          {group.query ? (
                            <span className="max-w-full truncate text-neutral-500">
                              query: {group.query}
                            </span>
                          ) : null}
                          <span className="ml-auto flex items-center gap-1.5">
                            {group.error ? <Badge variant="destructive">error</Badge> : null}
                            <Badge variant="outline">{group.hits.length} hits</Badge>
                          </span>
                        </summary>
                        {group.error ? (
                          <p className="border-t border-neutral-200/60 dark:border-neutral-800/60 px-3 py-2 text-[10px] text-red-700/80 dark:text-red-300/80">
                            {group.error}
                          </p>
                        ) : null}
                        {group.hits.length === 0 ? (
                          <p className="border-t border-neutral-200/60 dark:border-neutral-800/60 px-3 py-3 text-[11px] text-neutral-500 dark:text-neutral-600">
                            该引擎没有命中。
                          </p>
                        ) : (
                          <ul className="divide-y divide-neutral-200/60 dark:divide-neutral-800/60 border-t border-neutral-200/60 dark:border-neutral-800/60">
                            {group.hits.map((hit, index) => (
                              <li
                                key={`${group.engine}-${group.query ?? ''}-${hit.chunk_id}-${index}`}
                                className="px-3 py-2.5"
                              >
                                <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-neutral-500">
                                  <span className="font-mono text-neutral-500 dark:text-neutral-600">#{index + 1}</span>
                                  <Badge variant="secondary">
                                    score {formatScore(hit.score)}
                                  </Badge>
                                  <Mono>{hit.chunk_id.slice(0, 8)}</Mono>
                                  <Mono>doc {hit.document_id.slice(0, 8)}</Mono>
                                </div>
                                <p className="mt-1 line-clamp-3 whitespace-pre-wrap break-words text-[11px] leading-5 text-neutral-600 dark:text-neutral-400">
                                  {hit.content}
                                </p>
                              </li>
                            ))}
                          </ul>
                        )}
                      </details>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardContent className="p-4">
                <div className="flex items-center justify-between">
                  <h3 className="flex items-center gap-1.5 text-xs font-semibold text-neutral-800 dark:text-neutral-200">
                    <ArrowDownWideNarrow className="size-3.5 text-emerald-600/80 dark:text-emerald-400/80" />
                    fused · 融合排序
                  </h3>
                  <Badge variant="secondary">{fused.length}</Badge>
                </div>

                {fused.length === 0 ? (
                  <p className="mt-3 text-xs text-neutral-500">没有融合结果。</p>
                ) : (
                  <ol className="mt-3 space-y-2">
                    {fused.map((item, index) => (
                      <li
                        key={item.chunk_id}
                        className="rounded-lg border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/40 px-3 py-2.5"
                      >
                        <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-neutral-500">
                          <span className="flex size-5 items-center justify-center rounded-full bg-neutral-100 dark:bg-neutral-800 font-mono text-neutral-700 dark:text-neutral-300">
                            {index + 1}
                          </span>
                          <Badge variant="accent">rel {formatScore(item.score)}</Badge>
                          {typeof item.rrf === 'number' ? (
                            <Badge variant="secondary">rrf {formatScore(item.rrf)}</Badge>
                          ) : null}
                          <Mono>{item.chunk_id.slice(0, 8)}</Mono>
                          {item.sources.map((source) => (
                            <Badge key={`${item.chunk_id}-${source}`} variant="outline">
                              {source}
                            </Badge>
                          ))}
                        </div>
                        {item.engine_scores && Object.keys(item.engine_scores).length > 0 ? (
                          <div className="mt-1 flex flex-wrap items-center gap-1 text-[10px] text-neutral-500 dark:text-neutral-600">
                            <span>engine_scores:</span>
                            {Object.entries(item.engine_scores).map(([engine, score]) => (
                              <Mono key={`${item.chunk_id}-es-${engine}`}>
                                {engine} {formatScore(score)}
                              </Mono>
                            ))}
                          </div>
                        ) : null}
                        {item.content ? (
                          <p className="mt-1.5 line-clamp-3 whitespace-pre-wrap break-words text-[11px] leading-5 text-neutral-600 dark:text-neutral-400">
                            {item.content}
                          </p>
                        ) : null}
                      </li>
                    ))}
                  </ol>
                )}
              </CardContent>
            </Card>
            </div>
          ) : null}

          {!refused && reranked.length > 0 ? (
            <Card>
              <CardContent className="p-4">
                <h3 className="flex items-center gap-1.5 text-xs font-semibold text-neutral-800 dark:text-neutral-200">
                  <Gauge className="size-3.5 text-emerald-600/80 dark:text-emerald-400/80" />
                  reranked · 重排
                </h3>
                <ul className="mt-3 space-y-2">
                  {reranked.map((hit, index) => (
                    <li
                      key={`${hit.chunk_id}-${index}`}
                      className="rounded-lg border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/40 px-3 py-2"
                    >
                      <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-neutral-500">
                        <span className="font-mono">#{index + 1}</span>
                        <Badge variant="secondary">score {formatScore(hit.score)}</Badge>
                        <Mono>{hit.chunk_id.slice(0, 8)}</Mono>
                      </div>
                      <p className="mt-1 whitespace-pre-wrap break-words text-[11px] leading-5 text-neutral-600 dark:text-neutral-400">
                        {hit.content}
                      </p>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          ) : null}

          {!refused ? (
            <Card>
              <CardContent className="p-4">
                <div className="flex items-center justify-between">
                  <h3 className="flex items-center gap-1.5 text-xs font-semibold text-neutral-800 dark:text-neutral-200">
                    <Boxes className="size-3.5 text-emerald-600/80 dark:text-emerald-400/80" />
                    context · 最终上下文
                  </h3>
                  <Badge variant="secondary">{context.length}</Badge>
                </div>

                {context.length === 0 ? (
                  <p className="mt-3 text-xs text-neutral-500">
                    没有可用上下文。确认文档已完成处理，或尝试更换查询词。
                  </p>
                ) : (
                  <ol className="mt-3 space-y-2">
                    {context.map((item, index) => (
                      <li
                        key={`${item.chunk_id}-${index}`}
                        className="rounded-lg border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/40 p-3"
                      >
                        <div className="mb-1.5 flex items-center gap-2 text-[10px] text-neutral-500">
                          <span className="flex size-5 items-center justify-center rounded-full bg-emerald-50 dark:bg-emerald-950 font-mono text-emerald-700 dark:text-emerald-300">
                            {index + 1}
                          </span>
                          <Mono>{item.chunk_id.slice(0, 8)}</Mono>
                        </div>
                        <p className="whitespace-pre-wrap break-words text-xs leading-5 text-neutral-700 dark:text-neutral-300">
                          {item.content}
                        </p>
                      </li>
                    ))}
                  </ol>
                )}
              </CardContent>
            </Card>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
