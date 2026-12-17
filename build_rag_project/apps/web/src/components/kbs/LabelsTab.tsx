import { useEffect, useState } from 'react'
import {
  BarChart3,
  Check,
  ClipboardList,
  Loader2,
  Pencil,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Tag,
  X,
} from 'lucide-react'
import type { LabelStatus, LabelTarget } from '@shared/types'
import { getErrorMessage, isNotFound } from '@/api/client'
import { listDocuments } from '@/api/documents'
import {
  autoLabelDocument,
  bulkReviewLabels,
  generateDocumentQa,
  getLabelConsistency,
  getLabelSchema,
  listLabels,
  patchLabel,
} from '@/api/labels'
import type {
  DocumentRecord,
  LabelConsistencyRecord,
  LabelRecord,
  LabelSchemaRecord,
} from '@/api/types'
import {
  EmptyState,
  ErrorState,
  InlineError,
  Notice,
  Spinner,
} from '@/components/feedback/AsyncState'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Field, LabelSourceBadge, LabelStatusBadge, Mono } from '@/components/ui/meta'
import { Input } from '@/components/ui/input'
import { Select } from '@/components/ui/select'
import { formatDateTime, parseEditedValue, stringifyValue } from '@/lib/format'
import { useAsyncData } from '@/hooks/useAsyncData'

type StatusFilter = '' | LabelStatus
type TargetFilter = '' | LabelTarget

const REVIEWER_STORAGE_KEY = 'rag-studio-label-reviewer'

function readReviewer(): string {
  try {
    return window.localStorage.getItem(REVIEWER_STORAGE_KEY) ?? ''
  } catch {
    return ''
  }
}

function writeReviewer(value: string): void {
  try {
    if (value) window.localStorage.setItem(REVIEWER_STORAGE_KEY, value)
    else window.localStorage.removeItem(REVIEWER_STORAGE_KEY)
  } catch {
    // ignore
  }
}

export function LabelsTab({ kbId }: { kbId: string }) {
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('')
  const [targetFilter, setTargetFilter] = useState<TargetFilter>('')
  const [labelsTick, setLabelsTick] = useState(0)
  const [selectedDocId, setSelectedDocId] = useState('')
  const [autoLoading, setAutoLoading] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [interfaceMissing, setInterfaceMissing] = useState(false)
  const [busyLabelId, setBusyLabelId] = useState<string | null>(null)
  const [editingLabelId, setEditingLabelId] = useState<string | null>(null)
  const [valueDraft, setValueDraft] = useState('')
  const [reviewer, setReviewer] = useState(() => readReviewer())
  const [qaMaxChunks, setQaMaxChunks] = useState('3')
  const [qaLoading, setQaLoading] = useState(false)
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [bulkLoading, setBulkLoading] = useState(false)

  const docsQuery = useAsyncData<DocumentRecord[]>(
    (signal) => listDocuments(kbId, signal),
    [kbId],
  )

  const schemaQuery = useAsyncData<LabelSchemaRecord>(
    (signal) => getLabelSchema(signal),
    [],
  )

  const consistencyQuery = useAsyncData<LabelConsistencyRecord>(
    (signal) => getLabelConsistency(kbId, signal),
    [kbId, labelsTick],
  )

  const labelsQuery = useAsyncData<LabelRecord[]>(
    (signal) =>
      listLabels(
        {
          kb_id: kbId,
          ...(statusFilter ? { status: statusFilter } : {}),
          ...(targetFilter ? { target_type: targetFilter } : {}),
        },
        signal,
      ),
    [kbId, statusFilter, targetFilter, labelsTick],
  )

  const readyDocs = (docsQuery.data ?? []).filter((doc) => doc.status === 'ready')

  useEffect(() => {
    if (readyDocs.length === 0) {
      setSelectedDocId('')
      return
    }
    setSelectedDocId((prev) =>
      readyDocs.some((doc) => doc.id === prev) ? prev : readyDocs[0].id,
    )
  }, [docsQuery.data])

  useEffect(() => {
    if (isNotFound(labelsQuery.errorObject)) {
      setInterfaceMissing(true)
    }
  }, [labelsQuery.errorObject])

  const labels = labelsQuery.data ?? []
  const unavailable = interfaceMissing || isNotFound(labelsQuery.errorObject)
  const allSelected = labels.length > 0 && selectedIds.length === labels.length

  useEffect(() => {
    const current = new Set((labelsQuery.data ?? []).map((item) => item.id))
    setSelectedIds((prev) => prev.filter((id) => current.has(id)))
  }, [labelsQuery.data])

  function reloadLabels() {
    setLabelsTick((value) => value + 1)
  }

  function handleReviewerChange(value: string) {
    setReviewer(value)
    writeReviewer(value)
  }

  function toggleSelected(labelId: string) {
    setSelectedIds((prev) =>
      prev.includes(labelId) ? prev.filter((id) => id !== labelId) : [...prev, labelId],
    )
  }

  function toggleAll(checked: boolean) {
    setSelectedIds(checked ? labels.map((label) => label.id) : [])
  }

  async function handleGenerateQa() {
    if (!selectedDocId) {
      setActionError('请先选择一个已就绪的文档')
      return
    }
    setQaLoading(true)
    setActionError(null)
    setNotice(null)
    try {
      const chunks = Math.min(100, Math.max(1, Math.round(Number(qaMaxChunks) || 1)))
      const created = await generateDocumentQa(selectedDocId, chunks)
      setNotice(
        `已生成 ${created.length} 条 chunk QA 标注（最多 ${chunks} 个 chunk），正在刷新列表。`,
      )
      reloadLabels()
    } catch (err: unknown) {
      if (isNotFound(err)) setInterfaceMissing(true)
      setActionError(getErrorMessage(err))
    } finally {
      setQaLoading(false)
    }
  }

  async function handleBulk(status: LabelStatus) {
    if (selectedIds.length === 0) return
    setBulkLoading(true)
    setActionError(null)
    setNotice(null)
    try {
      const result = await bulkReviewLabels(selectedIds, status, reviewer)
      setNotice(
        `已批量${status === 'approved' ? '通过' : status === 'rejected' ? '驳回' : '更新'} ${result.updated} 条标注。`,
      )
      setSelectedIds([])
      reloadLabels()
    } catch (err: unknown) {
      if (isNotFound(err)) setInterfaceMissing(true)
      setActionError(getErrorMessage(err))
    } finally {
      setBulkLoading(false)
    }
  }

  function retryInterface() {
    setInterfaceMissing(false)
    setActionError(null)
    reloadLabels()
  }

  async function handleAutoLabel() {
    if (!selectedDocId) {
      setActionError('请先选择一个已就绪的文档')
      return
    }
    setAutoLoading(true)
    setActionError(null)
    setNotice(null)
    try {
      await autoLabelDocument(selectedDocId)
      setNotice('已触发文档级自动标注，正在刷新标注列表。')
      reloadLabels()
    } catch (err: unknown) {
      if (isNotFound(err)) {
        setInterfaceMissing(true)
      }
      setActionError(getErrorMessage(err))
    } finally {
      setAutoLoading(false)
    }
  }

  async function handlePatch(label: LabelRecord, status: LabelStatus, value?: unknown) {
    setBusyLabelId(label.id)
    setActionError(null)
    setNotice(null)
    try {
      await patchLabel(
        label.id,
        { status, ...(value === undefined ? {} : { value }) },
        reviewer,
      )
      setNotice(
        status === 'approved'
          ? '标注已通过。'
          : status === 'rejected'
            ? '标注已驳回。'
            : '标注已更新。',
      )
      setEditingLabelId(null)
      reloadLabels()
    } catch (err: unknown) {
      if (isNotFound(err)) setInterfaceMissing(true)
      setActionError(getErrorMessage(err))
    } finally {
      setBusyLabelId(null)
    }
  }

  function startEdit(label: LabelRecord) {
    setEditingLabelId(label.id)
    setValueDraft(stringifyValue(label.value))
    setActionError(null)
  }

  function targetName(label: LabelRecord): string {
    if (label.target_type === 'document') {
      const doc = (docsQuery.data ?? []).find((item) => item.id === label.target_id)
      return doc ? doc.filename : `文档 ${label.target_id.slice(0, 8)}`
    }
    return `Chunk ${label.target_id.slice(0, 8)}`
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="space-y-4 p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-200 dark:border-neutral-800 pb-3">
            <div className="flex flex-wrap items-center gap-1.5">
              <ShieldCheck className="size-4 text-emerald-600/80 dark:text-emerald-400/80" />
              <span className="text-xs font-medium text-neutral-700 dark:text-neutral-300">标注体系</span>
              {schemaQuery.loading ? (
                <Loader2 className="size-3.5 animate-spin text-neutral-500" />
              ) : schemaQuery.data ? (
                <Badge variant="accent">schema v{schemaQuery.data.version}</Badge>
              ) : (
                <Badge variant="secondary">schema 不可用</Badge>
              )}
              {schemaQuery.data ? (
                <Badge variant="outline">{schemaQuery.data.keys.length} 类字段</Badge>
              ) : null}
              {schemaQuery.error ? (
                <span className="text-[10px] text-amber-700/80 dark:text-amber-300/80">{schemaQuery.error}</span>
              ) : null}
            </div>
            <p className="text-[10px] text-neutral-500 dark:text-neutral-600">
              审核人可通过 <Mono>X-Reviewer</Mono> 写入标注历史
            </p>
          </div>

          <div className="flex flex-wrap items-end justify-between gap-3">
            <div className="flex flex-1 flex-wrap items-end gap-3">
              <Field label="目标文档" htmlFor="label-doc" className="min-w-56 flex-1">
                <Select
                  id="label-doc"
                  value={selectedDocId}
                  onChange={(event) => setSelectedDocId(event.target.value)}
                  disabled={readyDocs.length === 0 || unavailable}
                >
                  {readyDocs.length === 0 ? (
                    <option value="">暂无已就绪文档</option>
                  ) : (
                    readyDocs.map((doc) => (
                      <option key={doc.id} value={doc.id}>
                        {doc.filename}
                      </option>
                    ))
                  )}
                </Select>
              </Field>

              <Field label="状态" htmlFor="label-status" className="w-36">
                <Select
                  id="label-status"
                  value={statusFilter}
                  onChange={(event) => setStatusFilter(event.target.value as StatusFilter)}
                  disabled={unavailable}
                >
                  <option value="">全部</option>
                  <option value="pending">待审核</option>
                  <option value="approved">已通过</option>
                  <option value="rejected">已驳回</option>
                </Select>
              </Field>

              <Field label="对象" htmlFor="label-target" className="w-36">
                <Select
                  id="label-target"
                  value={targetFilter}
                  onChange={(event) => setTargetFilter(event.target.value as TargetFilter)}
                  disabled={unavailable}
                >
                  <option value="">全部</option>
                  <option value="document">文档</option>
                  <option value="chunk">切片</option>
                </Select>
              </Field>

              <Field
                label="审核人"
                htmlFor="label-reviewer"
                className="w-40"
                hint="保存到 localStorage"
              >
                <Input
                  id="label-reviewer"
                  value={reviewer}
                  onChange={(event) => handleReviewerChange(event.target.value)}
                  placeholder="human"
                  maxLength={120}
                />
              </Field>
            </div>

            <div className="flex flex-wrap items-end gap-2">
              <Field label="QA chunk 数" htmlFor="label-qa-max" className="w-24">
                <Input
                  id="label-qa-max"
                  type="number"
                  min={1}
                  max={100}
                  value={qaMaxChunks}
                  onChange={(event) => setQaMaxChunks(event.target.value)}
                />
              </Field>
              <Button
                variant="outline"
                size="sm"
                onClick={() => void handleGenerateQa()}
                disabled={qaLoading || !selectedDocId || unavailable}
              >
                {qaLoading ? <Spinner /> : <ClipboardList className="size-3.5" />}
                {qaLoading ? '生成中…' : '生成 QA'}
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={reloadLabels}
                disabled={labelsQuery.loading}
              >
                <RefreshCw
                  className={labelsQuery.loading ? 'size-3.5 animate-spin' : 'size-3.5'}
                />
                刷新
              </Button>
              <Button
                size="sm"
                onClick={() => void handleAutoLabel()}
                disabled={autoLoading || !selectedDocId || unavailable}
              >
                {autoLoading ? <Spinner /> : <Sparkles className="size-3.5" />}
                {autoLoading ? '标注中…' : '一键自动标注'}
              </Button>
            </div>
          </div>

          <p className="text-[11px] leading-4 text-neutral-500 dark:text-neutral-600">
            自动标注生成文档级标签；「生成 QA」按 chunk 生成问答对。可多选后批量通过 / 驳回，审核人与修改记录会写入标注历史。
          </p>

          {docsQuery.loading && !docsQuery.data ? (
            <div className="flex items-center gap-2 text-xs text-neutral-500">
              <Loader2 className="size-3.5 animate-spin" />
              正在加载文档列表…
            </div>
          ) : null}

          {docsQuery.error ? (
            <InlineError message={docsQuery.error} onRetry={docsQuery.reload} />
          ) : null}

          {!docsQuery.loading && !docsQuery.error && readyDocs.length === 0 ? (
            <Notice variant="warning">
              当前知识库还没有「就绪」文档。请先在「文档」标签上传并处理文档，然后再自动标注。
            </Notice>
          ) : null}
        </CardContent>
      </Card>

      {notice ? (
        <Notice variant="success" onDismiss={() => setNotice(null)}>
          {notice}
        </Notice>
      ) : null}

      {actionError ? <InlineError message={actionError} /> : null}

      <Card>
        <CardContent className="p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold text-neutral-800 dark:text-neutral-200">
              <BarChart3 className="size-4 text-emerald-600/80 dark:text-emerald-400/80" />
              一致性摘要
              {consistencyQuery.data ? (
                <Badge variant="secondary">{consistencyQuery.data.totals.labels} 条标注</Badge>
              ) : null}
            </h3>
            <Button
              size="sm"
              variant="ghost"
              onClick={consistencyQuery.reload}
              disabled={consistencyQuery.loading}
            >
              <RefreshCw
                className={
                  consistencyQuery.loading ? 'size-3.5 animate-spin' : 'size-3.5'
                }
              />
              刷新
            </Button>
          </div>

          {consistencyQuery.loading && !consistencyQuery.data ? (
            <div className="mt-3 flex items-center gap-2 text-[11px] text-neutral-500">
              <Loader2 className="size-3.5 animate-spin" />
              正在统计…
            </div>
          ) : null}
          {consistencyQuery.error ? (
            <div className="mt-3">
              <InlineError message={consistencyQuery.error} onRetry={consistencyQuery.reload} />
            </div>
          ) : null}

          {consistencyQuery.data ? (
            <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
              {[
                {
                  label: '分组 groups',
                  value: consistencyQuery.data.totals.groups,
                  tone: 'text-neutral-900 dark:text-neutral-100',
                },
                {
                  label: '已通过',
                  value: consistencyQuery.data.totals.approved,
                  tone: 'text-emerald-700 dark:text-emerald-300',
                },
                {
                  label: '已驳回',
                  value: consistencyQuery.data.totals.rejected,
                  tone: 'text-red-700 dark:text-red-300',
                },
                {
                  label: '待审核',
                  value: consistencyQuery.data.totals.pending,
                  tone: 'text-amber-700 dark:text-amber-300',
                },
                {
                  label: '混合 mixed',
                  value: consistencyQuery.data.totals.mixed,
                  tone: 'text-sky-700 dark:text-sky-300',
                },
                {
                  label: '冲突 conflicts',
                  value: consistencyQuery.data.totals.conflicts,
                  tone:
                    consistencyQuery.data.totals.conflicts > 0
                      ? 'text-red-700 dark:text-red-300'
                      : 'text-neutral-700 dark:text-neutral-300',
                },
              ].map((item) => (
                <div
                  key={item.label}
                  className="rounded-lg border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/40 px-3 py-2"
                >
                  <p className="text-[10px] text-neutral-500 dark:text-neutral-600">{item.label}</p>
                  <p className={`mt-0.5 font-mono text-lg ${item.tone}`}>{item.value}</p>
                </div>
              ))}
            </div>
          ) : null}
        </CardContent>
      </Card>

      {unavailable ? (
        <Card className="border-amber-200/50 dark:border-amber-900/50 bg-amber-50 dark:bg-amber-950/10">
          <CardContent className="flex flex-col items-start gap-3 p-5">
            <div className="flex items-center gap-2 text-sm font-medium text-amber-800 dark:text-amber-200">
              <Sparkles className="size-4" />
              标注接口未就绪
            </div>
            <p className="max-w-2xl text-xs leading-5 text-amber-800/70 dark:text-amber-200/70">
              后端尚未提供 <Mono>/labels</Mono> 相关接口（当前返回 404）。页面其他功能不受影响；
              接口实现后点击「重新检测」即可使用。
            </p>
            <Button variant="outline" size="sm" onClick={retryInterface}>
              <RefreshCw className="size-3.5" />
              重新检测
            </Button>
          </CardContent>
        </Card>
      ) : null}

      {!unavailable ? (
        <>
          {labelsQuery.loading && labels.length === 0 ? (
            <Card>
              <CardContent className="flex items-center gap-2 p-6 text-xs text-neutral-600 dark:text-neutral-400">
                <Loader2 className="size-4 animate-spin text-emerald-600 dark:text-emerald-400" />
                正在加载标注…
              </CardContent>
            </Card>
          ) : null}

          {labelsQuery.error && !unavailable ? (
            <ErrorState message={labelsQuery.error} onRetry={reloadLabels} />
          ) : null}

          {!labelsQuery.loading && !labelsQuery.error && labels.length === 0 ? (
            <EmptyState
              icon={<Tag className="size-6" />}
              title="暂无标注"
              description={
                readyDocs.length > 0
                  ? '选择一篇文档并点击「一键自动标注」，或调整筛选条件。'
                  : '处理完文档后即可进行自动标注。'
              }
            />
          ) : null}

          {labels.length > 0 ? (
            <Card className="overflow-hidden">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-200 dark:border-neutral-800 px-5 py-3">
                <div className="flex flex-wrap items-center gap-2 text-xs text-neutral-600 dark:text-neutral-400">
                  <label className="flex cursor-pointer items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={allSelected}
                      onChange={(event) => toggleAll(event.target.checked)}
                      className="size-3.5 accent-emerald-400"
                      aria-label="全选标注"
                    />
                    全选
                  </label>
                  <Tag className="size-4 text-neutral-500" />
                  标注列表
                  <Badge variant="secondary">{labels.length}</Badge>
                  {selectedIds.length > 0 ? (
                    <Badge variant="accent">已选 {selectedIds.length}</Badge>
                  ) : null}
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {bulkLoading ? <Loader2 className="size-3.5 animate-spin" /> : null}
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => void handleBulk('approved')}
                    disabled={bulkLoading || selectedIds.length === 0}
                  >
                    <Check className="size-3.5" />
                    批量通过
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => void handleBulk('rejected')}
                    disabled={bulkLoading || selectedIds.length === 0}
                    className="text-neutral-600 dark:text-neutral-400 hover:text-red-700 dark:hover:text-red-300"
                  >
                    <X className="size-3.5" />
                    批量驳回
                  </Button>
                  {labelsQuery.loading ? (
                    <Loader2 className="size-3.5 animate-spin text-neutral-500 dark:text-neutral-600" />
                  ) : null}
                </div>
              </div>

              <ul className="divide-y divide-neutral-200/80 dark:divide-neutral-800/80">
                {labels.map((label) => {
                  const busy = busyLabelId === label.id
                  const editing = editingLabelId === label.id
                  return (
                    <li key={label.id} className="px-5 py-4">
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <label className="mt-1 flex shrink-0 cursor-pointer items-center">
                          <input
                            type="checkbox"
                            checked={selectedIds.includes(label.id)}
                            onChange={() => toggleSelected(label.id)}
                            className="size-3.5 accent-emerald-400"
                            aria-label={`选择标注 ${label.key}`}
                          />
                        </label>
                        <div className="min-w-0 flex-1 space-y-1.5">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="rounded bg-neutral-100 dark:bg-neutral-800 px-1.5 py-0.5 font-mono text-[11px] text-emerald-700 dark:text-emerald-300">
                              {label.key}
                            </span>
                            <LabelStatusBadge status={label.status} />
                            <LabelSourceBadge source={label.source} />
                            {label.confidence !== null ? (
                              <Badge variant="outline">
                                置信度 {(label.confidence * 100).toFixed(0)}%
                              </Badge>
                            ) : null}
                            {label.schema_version ? (
                              <Badge variant="outline">schema v{label.schema_version}</Badge>
                            ) : null}
                          </div>
                          <div className="flex flex-wrap items-center gap-2 text-[11px] text-neutral-500 dark:text-neutral-600">
                            <span>{targetName(label)}</span>
                            <span>·</span>
                            <span>{label.target_type === 'document' ? '文档级' : '切片级'}</span>
                            <span>·</span>
                            <span>{formatDateTime(label.updated_at || label.created_at)}</span>
                            {label.reviewed_by ? (
                              <>
                                <span>·</span>
                                <span>审核 {label.reviewed_by}</span>
                              </>
                            ) : null}
                          </div>

                          {editing ? (
                            <div className="mt-2 space-y-2">
                              <textarea
                                value={valueDraft}
                                onChange={(event) => setValueDraft(event.target.value)}
                                className="min-h-24 w-full resize-y rounded-md border border-neutral-300 dark:border-neutral-700 bg-white dark:bg-neutral-950 p-2.5 font-mono text-[11px] leading-5 text-neutral-800 dark:text-neutral-200 outline-none focus:border-emerald-300 dark:focus:border-emerald-700"
                              />
                              <p className="text-[10px] text-neutral-500 dark:text-neutral-600">
                                支持 JSON（对象/数组/数字/布尔），非 JSON 内容按字符串保存。
                              </p>
                              <div className="flex items-center gap-1.5">
                                <Button
                                  size="sm"
                                  onClick={() =>
                                    void handlePatch(
                                      label,
                                      label.status === 'pending' ? 'approved' : label.status,
                                      parseEditedValue(valueDraft),
                                    )
                                  }
                                  disabled={busy}
                                >
                                  {busy ? (
                                    <Loader2 className="size-3.5 animate-spin" />
                                  ) : (
                                    <Check className="size-3.5" />
                                  )}
                                  保存取值
                                </Button>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  onClick={() => setEditingLabelId(null)}
                                  disabled={busy}
                                >
                                  取消
                                </Button>
                              </div>
                            </div>
                          ) : (
                            <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap break-words rounded-md border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/70 p-2.5 font-mono text-[11px] leading-5 text-neutral-700 dark:text-neutral-300">
                              {stringifyValue(label.value)}
                            </pre>
                          )}
                        </div>

                        <div className="flex shrink-0 flex-wrap items-center gap-1">
                          {label.status !== 'approved' ? (
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => void handlePatch(label, 'approved')}
                              disabled={busy}
                            >
                              {busy ? (
                                <Loader2 className="size-3.5 animate-spin" />
                              ) : (
                                <Check className="size-3.5" />
                              )}
                              通过
                            </Button>
                          ) : null}
                          {label.status !== 'rejected' ? (
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => void handlePatch(label, 'rejected')}
                              disabled={busy}
                              className="text-neutral-600 dark:text-neutral-400 hover:text-red-700 dark:hover:text-red-300"
                            >
                              <X className="size-3.5" />
                              驳回
                            </Button>
                          ) : null}
                          {!editing ? (
                            <Button
                              size="icon-sm"
                              variant="ghost"
                              onClick={() => startEdit(label)}
                              disabled={busy}
                              aria-label="编辑标注值"
                            >
                              <Pencil className="size-3.5" />
                            </Button>
                          ) : null}
                        </div>
                      </div>
                    </li>
                  )
                })}
              </ul>
            </Card>
          ) : null}
        </>
      ) : null}
    </div>
  )
}
