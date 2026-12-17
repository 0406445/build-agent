import { useEffect, useState, type ReactNode } from 'react'
import {
  BarChart3,
  CheckCircle2,
  ClipboardList,
  FileText,
  FlaskConical,
  Loader2,
  Play,
  Plus,
  Sparkles,
  Target,
  X,
} from 'lucide-react'
import { getErrorMessage } from '@/api/client'
import { listChunks, listDocuments } from '@/api/documents'
import {
  addEvalCase,
  createEvalSet,
  getEvalSet,
  listEvalSets,
  runEvalSet,
} from '@/api/eval'
import type {
  ChunkRecord,
  DocumentRecord,
  EvalCaseRecord,
  EvalCaseResult,
  EvalSetDetail,
  EvalSetRecord,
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
import { Select } from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'
import { useAsyncData } from '@/hooks/useAsyncData'
import { formatDateTime } from '@/lib/format'
import { cn } from '@/lib/utils'

const EMPTY_SETS: EvalSetRecord[] = []

function parseExpectedIds(input: string): string[] {
  return Array.from(
    new Set(
      input
        .split(/[\s,，;；]+/)
        .map((item) => item.trim())
        .filter(Boolean),
    ),
  )
}

function metricText(value: number | undefined, digits = 4): string {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '—'
}

function metricPercent(value: number | undefined): string {
  return typeof value === 'number' && Number.isFinite(value)
    ? `${(value * 100).toFixed(1)}%`
    : '—'
}

export function EvaluationTab({ kbId }: { kbId: string }) {
  const setsQuery = useAsyncData<EvalSetRecord[]>(
    (signal) => listEvalSets(kbId, signal),
    [kbId],
  )

  const [selectedSetId, setSelectedSetId] = useState('')
  const detailQuery = useAsyncData<EvalSetDetail>(
    (signal) => getEvalSet(selectedSetId, signal),
    [selectedSetId],
    { enabled: selectedSetId.length > 0 },
  )

  const [createOpen, setCreateOpen] = useState(false)
  const [newSetName, setNewSetName] = useState('')
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)

  const [caseFormOpen, setCaseFormOpen] = useState(true)
  const [question, setQuestion] = useState('')
  const [expectedText, setExpectedText] = useState('')
  const [expectedAnswer, setExpectedAnswer] = useState('')
  const [adding, setAdding] = useState(false)
  const [caseError, setCaseError] = useState<string | null>(null)

  const [runLoading, setRunLoading] = useState(false)
  const [runError, setRunError] = useState<string | null>(null)
  const [selectedRunId, setSelectedRunId] = useState('')
  const [notice, setNotice] = useState<string | null>(null)

  const [pickerOpen, setPickerOpen] = useState(false)
  const [pickerDocs, setPickerDocs] = useState<DocumentRecord[]>([])
  const [pickerDocsLoading, setPickerDocsLoading] = useState(false)
  const [pickerDocId, setPickerDocId] = useState('')
  const [pickerChunks, setPickerChunks] = useState<ChunkRecord[]>([])
  const [pickerChunksLoading, setPickerChunksLoading] = useState(false)
  const [pickerSelected, setPickerSelected] = useState<string[]>([])
  const [pickerError, setPickerError] = useState<string | null>(null)

  const sets = setsQuery.data ?? EMPTY_SETS

  useEffect(() => {
    const list = setsQuery.data ?? EMPTY_SETS
    if (list.length === 0) {
      setSelectedSetId((prev) => (prev ? '' : prev))
      return
    }
    setSelectedSetId((prev) =>
      list.some((item) => item.id === prev) ? prev : list[0].id,
    )
  }, [setsQuery.data])

  useEffect(() => {
    const runs = detailQuery.data?.runs ?? []
    setSelectedRunId((prev) =>
      runs.some((item) => item.id === prev) ? prev : (runs[0]?.id ?? ''),
    )
  }, [detailQuery.data])

  useEffect(() => {
    if (!pickerOpen || !pickerDocId) {
      setPickerChunks([])
      return
    }
    let cancelled = false
    setPickerChunksLoading(true)
    setPickerChunks([])
    setPickerError(null)
    listChunks(pickerDocId)
      .then((list) => {
        if (!cancelled) setPickerChunks(list)
      })
      .catch((err: unknown) => {
        if (!cancelled) setPickerError(getErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setPickerChunksLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [pickerOpen, pickerDocId])

  async function handleCreateSet() {
    const name = newSetName.trim()
    if (!name) {
      setCreateError('请输入评测集名称')
      return
    }
    setCreating(true)
    setCreateError(null)
    setNotice(null)
    try {
      const created = await createEvalSet(kbId, name)
      setNewSetName('')
      setCreateOpen(false)
      setSelectedSetId(created.id)
      setNotice(`已创建评测集「${created.name}」。`)
      setsQuery.reload()
    } catch (err: unknown) {
      setCreateError(getErrorMessage(err))
    } finally {
      setCreating(false)
    }
  }

  async function handleAddCase() {
    if (!selectedSetId) return
    const trimmed = question.trim()
    if (!trimmed) {
      setCaseError('请输入问题')
      return
    }
    setAdding(true)
    setCaseError(null)
    setNotice(null)
    try {
      const expectedIds = parseExpectedIds(expectedText)
      await addEvalCase(selectedSetId, {
        question: trimmed,
        expected_chunk_ids: expectedIds,
        expected_answer: expectedAnswer.trim() || null,
      })
      setQuestion('')
      setExpectedText('')
      setExpectedAnswer('')
      setNotice(
        expectedIds.length > 0
          ? `用例已添加，期望 ${expectedIds.length} 个 chunk。`
          : '用例已添加，但未设置期望 chunk，指标会为 0。',
      )
      detailQuery.reload()
    } catch (err: unknown) {
      setCaseError(getErrorMessage(err))
    } finally {
      setAdding(false)
    }
  }

  async function handleRun() {
    if (!selectedSetId) return
    setRunLoading(true)
    setRunError(null)
    setNotice(null)
    try {
      const run = await runEvalSet(selectedSetId)
      setSelectedRunId(run.id)
      setNotice(
        `评测完成：hit ${metricText(run.metrics.hit)} · MRR ${metricText(run.metrics.mrr)} · nDCG ${metricText(run.metrics.ndcg)}`,
      )
      detailQuery.reload()
    } catch (err: unknown) {
      setRunError(getErrorMessage(err))
    } finally {
      setRunLoading(false)
    }
  }

  async function openPicker() {
    setPickerOpen(true)
    setPickerSelected([])
    setPickerError(null)
    setPickerChunks([])
    setPickerDocId('')
    setPickerDocs([])
    setPickerDocsLoading(true)
    try {
      const docs = await listDocuments(kbId)
      const ready = docs.filter((item) => item.status === 'ready')
      setPickerDocs(ready)
      if (ready[0]) setPickerDocId(ready[0].id)
    } catch (err: unknown) {
      setPickerError(getErrorMessage(err))
    } finally {
      setPickerDocsLoading(false)
    }
  }

  function togglePickerChunk(chunkId: string) {
    setPickerSelected((prev) =>
      prev.includes(chunkId) ? prev.filter((item) => item !== chunkId) : [...prev, chunkId],
    )
  }

  function applyPickedChunks() {
    const merged = Array.from(new Set([...parseExpectedIds(expectedText), ...pickerSelected]))
    setExpectedText(merged.join(', '))
    setPickerOpen(false)
    setPickerSelected([])
  }

  const detail = detailQuery.data
  const activeDetail = detail && detail.eval_set.id === selectedSetId ? detail : null
  const cases = activeDetail?.cases ?? []
  const runs = activeDetail?.runs ?? []
  const selectedRun = runs.find((item) => item.id === selectedRunId) ?? runs[0] ?? null
  const caseResults = selectedRun?.details.cases ?? []
  const topK = selectedRun?.details.k ?? 5

  return (
    <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
      {/* 左侧：评测集列表 */}
      <div className="space-y-3">
        <Card>
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <h3 className="flex items-center gap-1.5 text-xs font-semibold text-neutral-800 dark:text-neutral-200">
                <FlaskConical className="size-4 text-emerald-600/80 dark:text-emerald-400/80" />
                评测集
              </h3>
              <Button
                size="icon-sm"
                variant="ghost"
                onClick={() => {
                  setCreateOpen((open) => !open)
                  setCreateError(null)
                }}
                aria-label="新建评测集"
              >
                {createOpen ? <X className="size-4" /> : <Plus className="size-4" />}
              </Button>
            </div>

            {createOpen ? (
              <div className="mt-3 space-y-2">
                <Input
                  value={newSetName}
                  onChange={(event) => setNewSetName(event.target.value)}
                  placeholder="评测集名称"
                  maxLength={120}
                  autoFocus
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') {
                      event.preventDefault()
                      void handleCreateSet()
                    }
                  }}
                />
                {createError ? <InlineError message={createError} /> : null}
                <Button
                  size="sm"
                  className="w-full"
                  onClick={() => void handleCreateSet()}
                  disabled={creating || !newSetName.trim()}
                >
                  {creating ? <Spinner /> : <Plus className="size-3.5" />}
                  创建
                </Button>
              </div>
            ) : null}

            <div className="mt-3 space-y-1.5">
              {setsQuery.loading && sets.length === 0 ? (
                <div className="flex items-center gap-2 px-1 py-2 text-[11px] text-neutral-500">
                  <Loader2 className="size-3.5 animate-spin" />
                  加载评测集…
                </div>
              ) : null}

              {setsQuery.error ? (
                <InlineError message={setsQuery.error} onRetry={setsQuery.reload} />
              ) : null}

              {!setsQuery.loading && !setsQuery.error && sets.length === 0 ? (
                <p className="px-1 py-2 text-[11px] leading-5 text-neutral-500 dark:text-neutral-600">
                  还没有评测集。点击右上角 + 新建一个。
                </p>
              ) : null}

              {sets.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setSelectedSetId(item.id)}
                  className={cn(
                    'w-full rounded-md px-2.5 py-2 text-left transition-colors',
                    item.id === selectedSetId
                      ? 'bg-neutral-100 dark:bg-neutral-800 text-neutral-900 dark:text-neutral-100'
                      : 'text-neutral-600 dark:text-neutral-400 hover:bg-neutral-50 dark:hover:bg-neutral-900 hover:text-neutral-800 dark:hover:text-neutral-200',
                  )}
                >
                  <p className="truncate text-xs">{item.name}</p>
                  <p className="mt-0.5 text-[10px] text-neutral-500 dark:text-neutral-600">
                    {formatDateTime(item.created_at)}
                  </p>
                </button>
              ))}
            </div>
          </CardContent>
        </Card>

        <Notice variant="info" className="text-[11px]">
          评测使用当前知识库启用的引擎召回，按 hit@k / MRR / nDCG 计算。期望 chunk 越多，指标越严格。
        </Notice>
      </div>

      {/* 右侧：评测详情 */}
      <div className="min-w-0 space-y-4">
        {!selectedSetId ? (
          <EmptyState
            icon={<FlaskConical className="size-6" />}
            title="选择一个评测集"
            description="从左侧选择已有评测集，或新建一个开始评测。"
          />
        ) : null}

        {selectedSetId && detailQuery.loading && !activeDetail ? (
          <LoadingState label="正在加载评测集…" />
        ) : null}

        {selectedSetId && detailQuery.error ? (
          <ErrorState message={detailQuery.error} onRetry={detailQuery.reload} />
        ) : null}

        {selectedSetId && activeDetail ? (
          <>
            <Card>
              <CardContent className="flex flex-wrap items-start justify-between gap-3 p-5">
                <div className="min-w-0 space-y-1">
                  <h2 className="truncate text-base font-semibold text-neutral-900 dark:text-neutral-100">
                    {activeDetail.eval_set.name}
                  </h2>
                  <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-neutral-500 dark:text-neutral-600">
                    <span>{formatDateTime(activeDetail.eval_set.created_at)}</span>
                    <span>·</span>
                    <Mono>{activeDetail.eval_set.id.slice(0, 8)}</Mono>
                    <Badge variant="outline">{cases.length} 个用例</Badge>
                    <Badge variant="outline">{runs.length} 次运行</Badge>
                  </div>
                </div>
                <Button
                  onClick={() => void handleRun()}
                  disabled={runLoading || cases.length === 0}
                  title={cases.length === 0 ? '请先添加用例' : undefined}
                >
                  {runLoading ? <Spinner /> : <Play className="size-4" />}
                  {runLoading ? '评测中…' : '运行评测'}
                </Button>
              </CardContent>
            </Card>

            {notice ? (
              <Notice variant="success" onDismiss={() => setNotice(null)}>
                {notice}
              </Notice>
            ) : null}
            {runError ? <InlineError message={runError} /> : null}

            {selectedRun ? (
              <>
                <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
                  <MetricCard
                    label={`hit@${topK}`}
                    value={selectedRun.metrics.hit}
                    icon={<Target className="size-4" />}
                  />
                  <MetricCard
                    label="MRR"
                    value={selectedRun.metrics.mrr}
                    icon={<BarChart3 className="size-4" />}
                  />
                  <MetricCard
                    label="nDCG"
                    value={selectedRun.metrics.ndcg}
                    icon={<Sparkles className="size-4" />}
                  />
                  <MetricCard
                    label="answer relevancy"
                    value={selectedRun.metrics.answer_relevancy}
                    icon={<FlaskConical className="size-4" />}
                  />
                  <MetricCard
                    label="faithfulness"
                    value={selectedRun.metrics.faithfulness}
                    icon={<ClipboardList className="size-4" />}
                  />
                  <MetricCard
                    label="answer F1"
                    value={selectedRun.metrics.answer_f1}
                    icon={<CheckCircle2 className="size-4" />}
                  />
                </div>

                <Card>
                  <CardContent className="p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="flex items-center gap-1.5 text-xs font-semibold text-neutral-800 dark:text-neutral-200">
                        <ClipboardList className="size-4 text-emerald-600/80 dark:text-emerald-400/80" />
                        本次结果
                        <Badge
                          variant={
                            selectedRun.status === 'succeeded'
                              ? 'success'
                              : selectedRun.status === 'failed'
                                ? 'destructive'
                                : 'warning'
                          }
                        >
                          {selectedRun.status}
                        </Badge>
                      </h3>
                      <span className="text-[10px] text-neutral-500 dark:text-neutral-600">
                        {formatDateTime(selectedRun.finished_at ?? selectedRun.created_at)} · 运行{' '}
                        <Mono>{selectedRun.id.slice(0, 8)}</Mono>
                      </span>
                    </div>

                    {selectedRun.details.error ? (
                      <div className="mt-3">
                        <InlineError message={selectedRun.details.error} />
                      </div>
                    ) : null}

                    {caseResults.length === 0 && !selectedRun.details.error ? (
                      <p className="mt-3 text-xs text-neutral-500">
                        该次运行没有用例结果（评测集可能为空）。
                      </p>
                    ) : null}

                    <div className="mt-3 space-y-3">
                      {caseResults.map((result) => (
                        <CaseResultCard key={result.case_id} result={result} />
                      ))}
                    </div>
                  </CardContent>
                </Card>
              </>
            ) : (
              <Notice variant="info">
                还没有运行记录。添加用例后点击「运行评测」，这里会展示 hit@k / MRR / nDCG 与每个 case 的排名。
              </Notice>
            )}

            <Card>
              <CardContent className="p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="flex items-center gap-1.5 text-xs font-semibold text-neutral-800 dark:text-neutral-200">
                    <ClipboardList className="size-4 text-emerald-600/80 dark:text-emerald-400/80" />
                    用例
                    <Badge variant="secondary">{cases.length}</Badge>
                  </h3>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setCaseFormOpen((open) => !open)}
                  >
                    {caseFormOpen ? <X className="size-3.5" /> : <Plus className="size-3.5" />}
                    {caseFormOpen ? '收起表单' : '添加用例'}
                  </Button>
                </div>

                {caseFormOpen ? (
                  <div className="mt-3 space-y-3 rounded-lg border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/40 p-3">
                    <Field label="问题" htmlFor="eval-question" required>
                      <Textarea
                        id="eval-question"
                        value={question}
                        onChange={(event) => setQuestion(event.target.value)}
                        placeholder="例如：退款多久到账"
                        className="min-h-14"
                      />
                    </Field>

                    <Field
                      label="期望 chunk ID"
                      htmlFor="eval-expected"
                      hint="支持逗号 / 空格 / 换行分隔；可从文档选择。"
                    >
                      <div className="flex flex-wrap items-start gap-2">
                        <Textarea
                          id="eval-expected"
                          value={expectedText}
                          onChange={(event) => setExpectedText(event.target.value)}
                          placeholder="chunk_id_1, chunk_id_2"
                          className="min-h-14 flex-1 font-mono text-[11px]"
                        />
                        <Button variant="outline" size="sm" onClick={() => void openPicker()}>
                          <FileText className="size-3.5" />
                          从文档选择
                        </Button>
                      </div>
                    </Field>

                    <Field label="期望答案" htmlFor="eval-answer" hint="可选，当前指标只评估检索。">
                      <Input
                        id="eval-answer"
                        value={expectedAnswer}
                        onChange={(event) => setExpectedAnswer(event.target.value)}
                        placeholder="可选"
                      />
                    </Field>

                    {caseError ? <InlineError message={caseError} /> : null}

                    <div className="flex justify-end">
                      <Button
                        size="sm"
                        onClick={() => void handleAddCase()}
                        disabled={adding || !question.trim()}
                      >
                        {adding ? <Spinner /> : <Plus className="size-3.5" />}
                        添加用例
                      </Button>
                    </div>
                  </div>
                ) : null}

                <div className="mt-3 space-y-2">
                  {cases.length === 0 ? (
                    <p className="rounded-lg border border-dashed border-neutral-200 dark:border-neutral-800 px-3 py-4 text-xs text-neutral-500">
                      还没有用例。添加「问题 + 期望 chunk」后即可运行评测。
                    </p>
                  ) : (
                    cases.map((item: EvalCaseRecord) => (
                      <div
                        key={item.id}
                        className="rounded-lg border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/40 p-3"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="text-xs font-medium text-neutral-800 dark:text-neutral-200">{item.question}</p>
                          <Mono>{item.id.slice(0, 8)}</Mono>
                        </div>
                        <div className="mt-1.5 flex flex-wrap items-center gap-1">
                          {item.expected_chunk_ids.length === 0 ? (
                            <span className="text-[10px] text-amber-600/80 dark:text-amber-400/80">未设置期望 chunk</span>
                          ) : (
                            item.expected_chunk_ids.map((chunkId) => (
                              <Mono key={`${item.id}-${chunkId}`} title={chunkId}>
                                {chunkId.slice(0, 8)}
                              </Mono>
                            ))
                          )}
                        </div>
                        {item.expected_answer ? (
                          <p className="mt-1.5 text-[11px] leading-5 text-neutral-500">
                            期望答案：{item.expected_answer}
                          </p>
                        ) : null}
                      </div>
                    ))
                  )}
                </div>
              </CardContent>
            </Card>

            <Card>
              <CardContent className="p-4">
                <div className="flex items-center justify-between">
                  <h3 className="flex items-center gap-1.5 text-xs font-semibold text-neutral-800 dark:text-neutral-200">
                    <BarChart3 className="size-4 text-emerald-600/80 dark:text-emerald-400/80" />
                    运行历史
                  </h3>
                  <Badge variant="secondary">{runs.length}</Badge>
                </div>

                {runs.length === 0 ? (
                  <p className="mt-3 text-xs text-neutral-500">还没有运行记录。</p>
                ) : (
                  <div className="mt-3 space-y-1.5">
                    {runs.map((run) => (
                      <button
                        key={run.id}
                        type="button"
                        onClick={() => setSelectedRunId(run.id)}
                        className={cn(
                          'flex w-full flex-wrap items-center justify-between gap-2 rounded-md border px-3 py-2 text-left transition-colors',
                          run.id === selectedRun?.id
                            ? 'border-emerald-200/60 dark:border-emerald-900/60 bg-emerald-50 dark:bg-emerald-950/20'
                            : 'border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/40 hover:bg-neutral-50 dark:hover:bg-neutral-900',
                        )}
                      >
                        <span className="flex items-center gap-2 text-[11px] text-neutral-600 dark:text-neutral-400">
                          {run.status === 'succeeded' ? (
                            <CheckCircle2 className="size-3.5 text-emerald-600 dark:text-emerald-400" />
                          ) : (
                            <Loader2 className="size-3.5 text-amber-600 dark:text-amber-400" />
                          )}
                          {formatDateTime(run.created_at)}
                          <Mono>{run.id.slice(0, 8)}</Mono>
                        </span>
                        <span className="flex items-center gap-1.5 text-[10px] text-neutral-500">
                          hit {metricText(run.metrics.hit, 2)} · mrr{' '}
                          {metricText(run.metrics.mrr, 2)} · ndcg{' '}
                          {metricText(run.metrics.ndcg, 2)}
                          {run.id === selectedRun?.id ? (
                            <Badge variant="accent">查看中</Badge>
                          ) : null}
                        </span>
                      </button>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          </>
        ) : null}
      </div>

      {pickerOpen ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 dark:bg-black/70 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="从文档选择期望 chunk"
          onClick={(event) => {
            if (event.target === event.currentTarget) setPickerOpen(false)
          }}
        >
          <div className="flex max-h-[85vh] w-full max-w-2xl flex-col overflow-hidden rounded-xl border border-neutral-300 dark:border-neutral-700 bg-white dark:bg-neutral-950 shadow-2xl">
            <div className="flex items-center justify-between border-b border-neutral-200 dark:border-neutral-800 px-4 py-3">
              <h3 className="flex items-center gap-2 text-sm font-medium text-neutral-900 dark:text-neutral-100">
                <FileText className="size-4 text-emerald-600/80 dark:text-emerald-400/80" />
                从文档选择期望 chunk
              </h3>
              <Button
                size="icon-sm"
                variant="ghost"
                onClick={() => setPickerOpen(false)}
                aria-label="关闭"
              >
                <X className="size-4" />
              </Button>
            </div>

            <div className="border-b border-neutral-200 dark:border-neutral-800 px-4 py-3">
              <Field label="文档" htmlFor="picker-doc">
                <Select
                  id="picker-doc"
                  value={pickerDocId}
                  onChange={(event) => setPickerDocId(event.target.value)}
                  disabled={pickerDocsLoading || pickerDocs.length === 0}
                >
                  {pickerDocs.length === 0 ? (
                    <option value="">暂无已就绪文档</option>
                  ) : (
                    pickerDocs.map((doc) => (
                      <option key={doc.id} value={doc.id}>
                        {doc.filename}
                      </option>
                    ))
                  )}
                </Select>
              </Field>
            </div>

            <div className="min-h-0 flex-1 overflow-y-auto p-4">
              {pickerDocsLoading ? (
                <p className="flex items-center gap-2 text-xs text-neutral-500">
                  <Loader2 className="size-3.5 animate-spin" />
                  加载文档…
                </p>
              ) : null}
              {pickerError ? <InlineError message={pickerError} /> : null}
              {!pickerDocsLoading && pickerDocs.length === 0 && !pickerError ? (
                <p className="text-xs text-neutral-500">
                  当前知识库没有已就绪的文档，请先在「文档」标签处理文档。
                </p>
              ) : null}
              {pickerChunksLoading ? (
                <p className="flex items-center gap-2 text-xs text-neutral-500">
                  <Loader2 className="size-3.5 animate-spin" />
                  加载切片…
                </p>
              ) : null}
              {!pickerChunksLoading && pickerDocId && pickerChunks.length === 0 ? (
                <p className="text-xs text-neutral-500">该文档没有切片。</p>
              ) : null}

              <div className="space-y-2">
                {pickerChunks.map((chunk) => {
                  const checked = pickerSelected.includes(chunk.id)
                  return (
                    <label
                      key={chunk.id}
                      className={cn(
                        'flex cursor-pointer gap-2.5 rounded-lg border p-2.5 transition-colors',
                        checked
                          ? 'border-emerald-300/70 dark:border-emerald-800/70 bg-emerald-50 dark:bg-emerald-950/20'
                          : 'border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/40 hover:bg-neutral-50 dark:hover:bg-neutral-900',
                      )}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => togglePickerChunk(chunk.id)}
                        className="mt-0.5 size-4 shrink-0 accent-emerald-400"
                      />
                      <span className="min-w-0 flex-1">
                        <span className="flex flex-wrap items-center gap-1.5 text-[10px] text-neutral-500">
                          <Badge variant="outline">#{chunk.ordinal + 1}</Badge>
                          {chunk.heading ? (
                            <span className="text-neutral-600 dark:text-neutral-400">{chunk.heading}</span>
                          ) : null}
                          <span>{chunk.tokens} tokens</span>
                          <Mono>{chunk.id.slice(0, 8)}</Mono>
                        </span>
                        <span className="mt-1 line-clamp-3 block whitespace-pre-wrap break-words text-[11px] leading-5 text-neutral-600 dark:text-neutral-400">
                          {chunk.content}
                        </span>
                      </span>
                    </label>
                  )
                })}
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-neutral-200 dark:border-neutral-800 px-4 py-3">
              <span className="text-[11px] text-neutral-500">
                已选 {pickerSelected.length} 个 chunk
              </span>
              <div className="flex items-center gap-2">
                <Button variant="ghost" size="sm" onClick={() => setPickerOpen(false)}>
                  取消
                </Button>
                <Button
                  size="sm"
                  onClick={applyPickedChunks}
                  disabled={pickerSelected.length === 0}
                >
                  <CheckCircle2 className="size-3.5" />
                  添加到期望 chunk
                </Button>
              </div>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}

function MetricCard({
  label,
  value,
  icon,
}: {
  label: string
  value: number | undefined
  icon: ReactNode
}) {
  return (
    <Card>
      <CardContent className="p-4">
        <div className="flex items-center justify-between text-[11px] text-neutral-500">
          <span className="flex items-center gap-1.5">
            <span className="text-emerald-600/80 dark:text-emerald-400/80">{icon}</span>
            {label}
          </span>
          <span>{metricPercent(value)}</span>
        </div>
        <p className="mt-2 font-mono text-2xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-50">
          {metricText(value)}
        </p>
      </CardContent>
    </Card>
  )
}

function CaseResultCard({ result }: { result: EvalCaseResult }) {
  const expected = new Set(result.expected)
  return (
    <div className="rounded-lg border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/40 p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-xs font-medium text-neutral-800 dark:text-neutral-200">{result.question}</p>
          {result.answer ? (
            <p className="mt-1 line-clamp-2 whitespace-pre-wrap break-words text-[10px] leading-4 text-neutral-500">
              {result.answer}
            </p>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-1">
          <Badge variant={result.metrics.hit === 1 ? 'success' : 'secondary'}>
            hit {metricText(result.metrics.hit, 2)}
          </Badge>
          <Badge variant="outline">mrr {metricText(result.metrics.mrr, 2)}</Badge>
          <Badge variant="outline">ndcg {metricText(result.metrics.ndcg, 2)}</Badge>
          {typeof result.metrics.answer_relevancy === 'number' ? (
            <Badge variant="info">rel {metricText(result.metrics.answer_relevancy, 2)}</Badge>
          ) : null}
          {typeof result.metrics.faithfulness === 'number' ? (
            <Badge variant="info">faith {metricText(result.metrics.faithfulness, 2)}</Badge>
          ) : null}
        </div>
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-1">
        <span className="text-[10px] text-neutral-500 dark:text-neutral-600">期望：</span>
        {result.expected.length === 0 ? (
          <span className="text-[10px] text-amber-600/80 dark:text-amber-400/80">未设置</span>
        ) : (
          result.expected.map((chunkId) => (
            <Mono key={`expected-${result.case_id}-${chunkId}`} title={chunkId}>
              {chunkId.slice(0, 8)}
            </Mono>
          ))
        )}
      </div>

      <div className="mt-2">
        <p className="text-[10px] text-neutral-500 dark:text-neutral-600">召回排序：</p>
        {result.ranked.length === 0 ? (
          <p className="mt-1 text-[11px] text-neutral-500">没有召回结果。</p>
        ) : (
          <ol className="mt-1 space-y-1">
            {result.ranked.map((chunkId, index) => {
              const matched = expected.has(chunkId)
              return (
                <li
                  key={`ranked-${result.case_id}-${chunkId}-${index}`}
                  className={cn(
                    'flex items-center gap-2 rounded border px-2 py-1 text-[11px]',
                    matched
                      ? 'border-emerald-200/60 dark:border-emerald-900/60 bg-emerald-50 dark:bg-emerald-950/20 text-emerald-800 dark:text-emerald-200'
                      : 'border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/50 text-neutral-500',
                  )}
                >
                  <span className="w-5 shrink-0 font-mono text-neutral-500 dark:text-neutral-600">#{index + 1}</span>
                  <Mono className={matched ? 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-800 dark:text-emerald-200' : undefined}>
                    {chunkId}
                  </Mono>
                  {matched ? (
                    <Badge variant="success" className="ml-auto">
                      命中
                    </Badge>
                  ) : null}
                </li>
              )
            })}
          </ol>
        )}
      </div>
    </div>
  )
}
