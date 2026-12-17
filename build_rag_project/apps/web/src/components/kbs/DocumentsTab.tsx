import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type DragEvent,
  type ChangeEvent,
  type FormEvent,
} from 'react'
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  FileText,
  GitBranch,
  History,
  Loader2,
  Pencil,
  Play,
  RefreshCw,
  Save,
  Scissors,
  Trash2,
  UploadCloud,
  X,
  XCircle,
} from 'lucide-react'
import { getErrorMessage } from '@/api/client'
import {
  deleteChunk,
  deleteDocument,
  getCleanPreview,
  getDocument,
  listChunks,
  listDocumentVersions,
  listDocuments,
  patchChunk,
  processDocument,
  uploadDocument,
  uploadDocumentsBatch,
} from '@/api/documents'
import { cancelJob, getJob, listJobs } from '@/api/jobs'
import type {
  ChunkRecord,
  CleanPreview,
  DocumentDetailRecord,
  DocumentRecord,
  DocumentVersionRecord,
  JobRecord,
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
import {
  DocumentStatusBadge,
  Mono,
} from '@/components/ui/meta'
import { formatBytes, formatDateTime } from '@/lib/format'
import type { DocumentStatus } from '@shared/types'

const ACCEPT = '.md,.markdown,.txt,.pdf,.docx,.xlsx,.pptx,.html,.htm,.zip'

const DOCUMENT_STATUSES: DocumentStatus[] = [
  'uploaded',
  'parsing',
  'parsed',
  'cleaning',
  'chunked',
  'indexing',
  'ready',
  'failed',
]

const JOB_STAGE_LABELS: Record<string, string> = {
  queued: '排队',
  parse: '解析',
  clean: '清洗',
  chunk: '切片',
  index: '索引',
  retry: '重试',
  recovered: '恢复',
  cancelled: '已取消',
}

const JOB_STATUS_LABELS: Record<string, string> = {
  queued: '排队中',
  running: '处理中',
  succeeded: '已完成',
  failed: '失败',
  cancelled: '已取消',
}

function isJobActive(job: JobRecord | undefined): boolean {
  return job?.status === 'queued' || job?.status === 'running'
}

function jobPercent(job: JobRecord | undefined): number {
  const percent = job?.progress.percent
  return typeof percent === 'number' && Number.isFinite(percent)
    ? Math.min(100, Math.max(0, percent))
    : 0
}

function jobStage(job: JobRecord | undefined): string {
  const stage = job?.progress.stage
  if (!stage) return job?.status === 'queued' ? 'queued' : 'running'
  return stage
}

function asDocumentStatus(value: unknown): DocumentStatus | null {
  return typeof value === 'string' && (DOCUMENT_STATUSES as string[]).includes(value)
    ? (value as DocumentStatus)
    : null
}

export function DocumentsTab({ kbId }: { kbId: string }) {
  const [documents, setDocuments] = useState<DocumentRecord[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [tick, setTick] = useState(0)

  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [dragActive, setDragActive] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const folderInputRef = useRef<HTMLInputElement>(null)

  const [showHistory, setShowHistory] = useState(false)
  const [jobsByDoc, setJobsByDoc] = useState<Record<string, JobRecord>>({})
  const jobsRef = useRef<Record<string, JobRecord>>({})
  const pollBusyRef = useRef(false)
  const expandedIdRef = useRef<string | null>(null)

  const [expandedId, setExpandedId] = useState<string | null>(null)
  const [detail, setDetail] = useState<DocumentDetailRecord | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState<string | null>(null)
  const [chunks, setChunks] = useState<ChunkRecord[]>([])
  const [chunksLoading, setChunksLoading] = useState(false)
  const [chunksError, setChunksError] = useState<string | null>(null)
  const [cleanPreview, setCleanPreview] = useState<CleanPreview | null>(null)
  const [cleanError, setCleanError] = useState<string | null>(null)
  const [versions, setVersions] = useState<DocumentVersionRecord[]>([])
  const [versionsLoading, setVersionsLoading] = useState(false)
  const [versionsError, setVersionsError] = useState<string | null>(null)
  const detailRequestRef = useRef(0)

  const [editingChunkId, setEditingChunkId] = useState<string | null>(null)
  const [chunkDraft, setChunkDraft] = useState('')
  const [busyChunkId, setBusyChunkId] = useState<string | null>(null)
  const [chunkActionError, setChunkActionError] = useState<string | null>(null)

  const [actionError, setActionError] = useState<string | null>(null)
  const [busyDocId, setBusyDocId] = useState<string | null>(null)

  useEffect(() => {
    jobsRef.current = jobsByDoc
  }, [jobsByDoc])

  useEffect(() => {
    expandedIdRef.current = expandedId
  }, [expandedId])

  /* -------- 列表加载 -------- */
  useEffect(() => {
    const controller = new AbortController()
    let cancelled = false
    setLoading(true)
    setError(null)

    Promise.all([
      listDocuments(kbId, controller.signal),
      Promise.all([
        listJobs(
          { status: 'queued', type: 'process_document', limit: 100 },
          controller.signal,
        ),
        listJobs(
          { status: 'running', type: 'process_document', limit: 100 },
          controller.signal,
        ),
      ])
        .then(([queued, running]) => [...queued, ...running])
        .catch(() => []),
    ])
      .then(([list, activeJobs]) => {
        if (cancelled) return
        setDocuments(list)
        const docIds = new Set(list.map((doc) => doc.id))
        setJobsByDoc((prev) => {
          const next: Record<string, JobRecord> = {}
          for (const [id, job] of Object.entries(prev)) {
            if (docIds.has(id) && !isJobActive(job)) next[id] = job
          }
          for (const job of activeJobs) {
            if (job.target_id && docIds.has(job.target_id)) {
              next[job.target_id] = job
            }
          }
          return next
        })
        setLoading(false)
      })
      .catch((err: unknown) => {
        if (cancelled || controller.signal.aborted) return
        setError(getErrorMessage(err))
        setLoading(false)
      })

    return () => {
      cancelled = true
      controller.abort()
    }
  }, [kbId, tick])

  const loadDetail = useCallback(async (documentId: string) => {
    const requestId = detailRequestRef.current + 1
    detailRequestRef.current = requestId

    setDetailLoading(true)
    setDetailError(null)
    setDetail(null)
    setCleanPreview(null)
    setCleanError(null)
    setChunks([])
    setChunksError(null)
    setVersions([])
    setVersionsError(null)
    setVersionsLoading(true)

    let doc: DocumentDetailRecord
    try {
      doc = await getDocument(documentId)
    } catch (err: unknown) {
      if (detailRequestRef.current === requestId) {
        setDetailError(getErrorMessage(err))
        setDetailLoading(false)
      }
      return
    }

    if (detailRequestRef.current !== requestId) return
    setDetail(doc)
    setDetailLoading(false)
    setDocuments((prev) => prev.map((item) => (item.id === doc.id ? { ...item, ...doc } : item)))

    setChunksLoading(true)
    listChunks(documentId)
      .then((list) => {
        if (detailRequestRef.current === requestId) setChunks(list)
      })
      .catch((err: unknown) => {
        if (detailRequestRef.current === requestId) setChunksError(getErrorMessage(err))
      })
      .finally(() => {
        if (detailRequestRef.current === requestId) setChunksLoading(false)
      })

    getCleanPreview(documentId)
      .then((preview) => {
        if (detailRequestRef.current === requestId) setCleanPreview(preview)
      })
      .catch((err: unknown) => {
        if (detailRequestRef.current === requestId) setCleanError(getErrorMessage(err))
      })

    listDocumentVersions(documentId)
      .then((list) => {
        if (detailRequestRef.current === requestId) setVersions(list)
      })
      .catch((err: unknown) => {
        if (detailRequestRef.current === requestId) setVersionsError(getErrorMessage(err))
      })
      .finally(() => {
        if (detailRequestRef.current === requestId) setVersionsLoading(false)
      })
  }, [])

  /* -------- Job 轮询 -------- */
  const activeJobKey = Object.values(jobsByDoc)
    .filter(isJobActive)
    .map((job) => job.id)
    .join(',')

  useEffect(() => {
    if (!activeJobKey) return
    let stopped = false

    const timer = window.setInterval(() => {
      if (stopped || pollBusyRef.current) return
      const activeJobs = Object.values(jobsRef.current).filter(isJobActive)
      if (activeJobs.length === 0) return
      pollBusyRef.current = true

      Promise.all(activeJobs.map((job) => getJob(job.id).catch(() => null)))
        .then(async (results) => {
          if (stopped) return
          const updates = results.filter((job): job is JobRecord => job !== null)
          if (updates.length === 0) return

          setJobsByDoc((prev) => {
            const next = { ...prev }
            for (const job of updates) {
              if (job.target_id) next[job.target_id] = job
            }
            return next
          })

          setDocuments((prev) =>
            prev.map((doc) => {
              const job = updates.find((item) => item.target_id === doc.id)
              if (!job) return doc
              const progressStatus = asDocumentStatus(job.progress.document_status)
              const status =
                job.status === 'succeeded'
                  ? 'ready'
                  : job.status === 'failed' || job.status === 'cancelled'
                    ? 'failed'
                    : progressStatus
              return {
                ...doc,
                ...(status ? { status } : {}),
                ...(job.status === 'succeeded' ? { error: null } : {}),
                ...(job.status === 'failed' || job.status === 'cancelled'
                  ? { error: job.error ?? (job.status === 'cancelled' ? 'cancelled by user' : null) }
                  : {}),
              }
            }),
          )

          for (const job of updates) {
            if (isJobActive(job)) continue
            const documentId = job.target_id
            if (!documentId) continue
            try {
              const fresh = await getDocument(documentId)
              if (stopped) return
              setDocuments((prev) =>
                prev.map((item) => (item.id === documentId ? { ...item, ...fresh } : item)),
              )
            } catch {
              // 文档可能已被删除，保留 job 状态即可
            }
            if (job.status === 'succeeded') {
              if (expandedIdRef.current === documentId) {
                void loadDetail(documentId)
              }
            } else if (job.status === 'cancelled') {
              setActionError('处理已取消。')
            } else {
              setActionError(`处理失败：${job.error ?? '未知错误'}`)
            }
          }
        })
        .finally(() => {
          pollBusyRef.current = false
        })
    }, 700)

    return () => {
      stopped = true
      window.clearInterval(timer)
    }
  }, [activeJobKey, loadDetail])

  /* -------- 上传 -------- */
  function pickFile(file: File | null) {
    setUploadError(null)
    setNotice(null)
    setSelectedFile(file)
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    setDragActive(false)
    const file = event.dataTransfer.files.item(0)
    if (file) pickFile(file)
  }

  async function handleUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selectedFile) {
      setUploadError('请选择要上传的文件')
      return
    }
    setUploading(true)
    setUploadError(null)
    setNotice(null)
    try {
      if (selectedFile.name.toLowerCase().endsWith('.zip')) {
        const result = await uploadDocumentsBatch(kbId, [selectedFile])
        setSelectedFile(null)
        if (fileInputRef.current) fileInputRef.current.value = ''
        setNotice(
          `zip 上传完成：新建 ${result.created}，重复 ${result.duplicates}，失败 ${result.failed}。`,
        )
        if (result.failed) {
          setUploadError(
            result.results
              .filter((item) => item.status === 'failed')
              .slice(0, 5)
              .map((item) => `${item.filename}：${item.error ?? '未知错误'}`)
              .join('；'),
          )
        }
      } else {
        const doc = await uploadDocument(kbId, selectedFile)
        setSelectedFile(null)
        if (fileInputRef.current) fileInputRef.current.value = ''
        setNotice(
          `已上传「${doc.filename}」${doc.version > 1 ? `（v${doc.version}，旧版本保留为历史）` : ''}，点击「处理」执行解析 → 清洗 → 切片 → 索引。`,
        )
      }
      setTick((value) => value + 1)
      if (expandedIdRef.current) {
        void loadDetail(expandedIdRef.current)
      }
    } catch (err: unknown) {
      setUploadError(getErrorMessage(err))
    } finally {
      setUploading(false)
    }
  }

  async function handleFolderUpload(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? [])
    if (!files.length) return
    setUploading(true)
    setUploadError(null)
    setNotice(null)
    try {
      const result = await uploadDocumentsBatch(kbId, files)
      setNotice(
        `文件夹上传完成：新建 ${result.created}，重复 ${result.duplicates}，失败 ${result.failed}。`,
      )
      if (result.failed) {
        setUploadError(
          result.results
            .filter((item) => item.status === 'failed')
            .slice(0, 5)
            .map((item) => `${item.filename}：${item.error ?? '未知错误'}`)
            .join('；'),
        )
      }
      setTick((value) => value + 1)
    } catch (err: unknown) {
      setUploadError(getErrorMessage(err))
    } finally {
      setUploading(false)
      if (folderInputRef.current) folderInputRef.current.value = ''
    }
  }

  /* -------- 文档操作 -------- */
  async function handleProcess(doc: DocumentRecord) {
    setActionError(null)
    setBusyDocId(doc.id)
    try {
      const result = await processDocument(doc.id)
      const job =
        (await getJob(result.job_id).catch(() => null)) ??
        ({
          id: result.job_id,
          type: 'process_document',
          status: result.job_status,
          target_id: result.document_id,
          progress: { stage: result.job_status === 'queued' ? 'queued' : 'running', percent: 0 },
          payload: {},
          result: {},
          error: null,
          attempts: 0,
          cancel_requested: false,
          created_at: new Date().toISOString(),
          started_at: null,
          finished_at: null,
        } satisfies JobRecord)

      setJobsByDoc((prev) => ({ ...prev, [doc.id]: job }))
      const nextStatus =
        asDocumentStatus(job.progress.document_status) ??
        (result.job_status === 'queued' ? 'uploaded' : 'parsing')
      setDocuments((prev) =>
        prev.map((item) =>
          item.id === doc.id ? { ...item, status: nextStatus, error: null } : item,
        ),
      )
      setNotice(
        result.reused
          ? `「${doc.filename}」已有处理作业（${job.id.slice(0, 8)}），继续跟踪进度。`
          : `「${doc.filename}」已创建处理作业（${job.id.slice(0, 8)}），将自动刷新阶段与百分比。`,
      )
    } catch (err: unknown) {
      setActionError(getErrorMessage(err))
    } finally {
      setBusyDocId(null)
    }
  }

  async function handleCancelJob(doc: DocumentRecord, job: JobRecord) {
    setActionError(null)
    setBusyDocId(doc.id)
    try {
      const updated = await cancelJob(job.id)
      setJobsByDoc((prev) => ({ ...prev, [doc.id]: updated }))
      const fresh = await getDocument(doc.id).catch(() => null)
      if (fresh) {
        setDocuments((prev) =>
          prev.map((item) => (item.id === doc.id ? { ...item, ...fresh } : item)),
        )
      }
      setNotice(
        updated.status === 'cancelled'
          ? `已取消「${doc.filename}」的处理作业。`
          : updated.status === 'succeeded'
            ? `「${doc.filename}」的作业已完成，无需取消。`
            : updated.status === 'failed'
              ? `「${doc.filename}」的作业已失败，无法取消。`
              : `已请求取消「${doc.filename}」，将在当前阶段结束后停止。`,
      )
    } catch (err: unknown) {
      setActionError(getErrorMessage(err))
    } finally {
      setBusyDocId(null)
    }
  }

  async function handleDeleteDocument(doc: DocumentRecord) {
    const confirmed = window.confirm(`删除文档「${doc.filename}」及其切片和索引？`)
    if (!confirmed) return
    setActionError(null)
    setBusyDocId(doc.id)
    try {
      await deleteDocument(doc.id)
      setJobsByDoc((prev) => {
        const next = { ...prev }
        delete next[doc.id]
        return next
      })
      if (expandedId === doc.id) {
        setExpandedId(null)
        setDetail(null)
        detailRequestRef.current += 1
      }
      setDocuments((prev) => prev.filter((item) => item.id !== doc.id))
      setTick((value) => value + 1)
    } catch (err: unknown) {
      setActionError(getErrorMessage(err))
    } finally {
      setBusyDocId(null)
    }
  }

  function toggleExpand(doc: DocumentRecord) {
    if (expandedId === doc.id) {
      setExpandedId(null)
      setDetail(null)
      setChunks([])
      setCleanPreview(null)
      setVersions([])
      setVersionsError(null)
      setEditingChunkId(null)
      detailRequestRef.current += 1
      return
    }
    setExpandedId(doc.id)
    setEditingChunkId(null)
    setChunkActionError(null)
    void loadDetail(doc.id)
  }

  function handleToggleHistory(checked: boolean) {
    setShowHistory(checked)
    if (checked) return
    const current = documents.find((item) => item.id === expandedId)
    if (current && current.is_latest === false) {
      setExpandedId(null)
      setDetail(null)
      setChunks([])
      setCleanPreview(null)
      setVersions([])
      setVersionsError(null)
      setEditingChunkId(null)
      detailRequestRef.current += 1
    }
  }

  /* -------- Chunk 操作 -------- */
  function startEditChunk(chunk: ChunkRecord) {
    setEditingChunkId(chunk.id)
    setChunkDraft(chunk.content)
    setChunkActionError(null)
  }

  async function saveChunk(chunk: ChunkRecord) {
    if (!chunkDraft.trim()) {
      setChunkActionError('切片内容不能为空')
      return
    }
    setBusyChunkId(chunk.id)
    setChunkActionError(null)
    try {
      const updated = await patchChunk(chunk.id, { content: chunkDraft })
      setChunks((prev) => prev.map((item) => (item.id === chunk.id ? updated : item)))
      setEditingChunkId(null)
    } catch (err: unknown) {
      setChunkActionError(getErrorMessage(err))
    } finally {
      setBusyChunkId(null)
    }
  }

  async function removeChunk(chunk: ChunkRecord) {
    const confirmed = window.confirm(`删除第 ${chunk.ordinal + 1} 个切片？该操作会同步删除索引。`)
    if (!confirmed) return
    setBusyChunkId(chunk.id)
    setChunkActionError(null)
    try {
      await deleteChunk(chunk.id)
      setChunks((prev) => prev.filter((item) => item.id !== chunk.id))
    } catch (err: unknown) {
      setChunkActionError(getErrorMessage(err))
    } finally {
      setBusyChunkId(null)
    }
  }

  const latestDocuments = documents.filter((doc) => doc.is_latest !== false)
  const historyDocuments = documents.filter((doc) => doc.is_latest === false)
  const visibleDocuments = showHistory ? documents : latestDocuments
  const processingCount = Object.values(jobsByDoc).filter(isJobActive).length
  const readyCount = latestDocuments.filter((doc) => doc.status === 'ready').length

  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="p-5">
          <form onSubmit={handleUpload} className="space-y-3">
            <div
              onDragOver={(event) => {
                event.preventDefault()
                setDragActive(true)
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={handleDrop}
              className={`flex flex-col items-center justify-center rounded-lg border border-dashed px-4 py-7 text-center transition-colors ${
                dragActive
                  ? 'border-emerald-600 bg-emerald-50 dark:bg-emerald-950/20'
                  : 'border-neutral-300 dark:border-neutral-700 bg-white dark:bg-neutral-950/40'
              }`}
            >
              <UploadCloud className="size-7 text-neutral-500" />
              <p className="mt-2 text-sm text-neutral-700 dark:text-neutral-300">拖拽文件到这里，或选择文件</p>
              <p className="mt-1 text-[11px] text-neutral-500 dark:text-neutral-600">
                支持 MD / TXT / PDF / DOCX / XLSX / PPTX / HTML / ZIP；单文件上限 1 GB
              </p>
              <input
                ref={fileInputRef}
                type="file"
                accept={ACCEPT}
                className="hidden"
                onChange={(event) => pickFile(event.target.files?.item(0) ?? null)}
              />
              <div className="mt-3 flex flex-wrap items-center justify-center gap-2">
                <Button variant="outline" size="sm" onClick={() => fileInputRef.current?.click()}>
                  <FileText className="size-3.5" />
                  选择文件
                </Button>
                <input
                  ref={(element) => {
                    folderInputRef.current = element
                    if (element) element.setAttribute('webkitdirectory', '')
                  }}
                  type="file"
                  multiple
                  className="hidden"
                  onChange={(event) => void handleFolderUpload(event)}
                />
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => folderInputRef.current?.click()}
                  disabled={uploading}
                >
                  <UploadCloud className="size-3.5" />
                  选择文件夹
                </Button>
                {selectedFile ? (
                  <span className="inline-flex items-center gap-1.5 rounded-md border border-neutral-300 dark:border-neutral-700 bg-neutral-50 dark:bg-neutral-900 px-2 py-1 text-[11px] text-neutral-700 dark:text-neutral-300">
                    {selectedFile.name}
                    <span className="text-neutral-500 dark:text-neutral-600">{formatBytes(selectedFile.size)}</span>
                    <button
                      type="button"
                      onClick={() => pickFile(null)}
                      className="text-neutral-500 hover:text-neutral-800 dark:hover:text-neutral-200"
                      aria-label="移除文件"
                    >
                      <X className="size-3" />
                    </button>
                  </span>
                ) : null}
              </div>
            </div>

            {uploadError ? <Notice variant="error">{uploadError}</Notice> : null}

            <div className="flex items-center justify-between gap-3">
              <div className="text-[11px] text-neutral-500">
                共 {latestDocuments.length} 个最新文档 · 历史 {historyDocuments.length} · 已就绪{' '}
                {readyCount}
              </div>
              <div className="flex items-center gap-2">
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setTick((value) => value + 1)}
                  disabled={loading}
                >
                  <RefreshCw className={loading ? 'size-3.5 animate-spin' : 'size-3.5'} />
                  刷新
                </Button>
                <Button type="submit" size="sm" disabled={uploading || !selectedFile}>
                  {uploading ? <Spinner /> : <UploadCloud className="size-3.5" />}
                  {uploading ? '上传中…' : '上传文档'}
                </Button>
              </div>
            </div>
          </form>
        </CardContent>
      </Card>

      {notice ? (
        <Notice variant="success" onDismiss={() => setNotice(null)}>
          <span className="inline-flex items-center gap-1.5">
            <CheckCircle2 className="size-3.5" />
            {notice}
          </span>
        </Notice>
      ) : null}

      {actionError ? <InlineError message={actionError} /> : null}

      {loading && documents.length === 0 ? (
        <div className="space-y-2">
          {[0, 1, 2].map((index) => (
            <div
              key={index}
              className="h-16 animate-pulse rounded-lg border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/40"
            />
          ))}
        </div>
      ) : null}

      {!loading && error ? (
        <ErrorState message={error} onRetry={() => setTick((value) => value + 1)} />
      ) : null}

      {!error && !loading && documents.length === 0 ? (
        <EmptyState
          icon={<FileText className="size-6" />}
          title="还没有文档"
          description="上传第一篇文档，然后点击「处理」生成清洗文本和切片。"
        />
      ) : null}

      {documents.length > 0 ? (
        <Card className="overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-neutral-200 dark:border-neutral-800 px-5 py-3">
            <div className="flex flex-wrap items-center gap-2 text-xs text-neutral-600 dark:text-neutral-400">
              <FileText className="size-4 text-neutral-500" />
              文档列表
              {processingCount > 0 ? (
                <Badge variant="info">
                  <Loader2 className="size-3 animate-spin" />
                  {processingCount} 个处理中
                </Badge>
              ) : null}
              <Badge variant="outline">{visibleDocuments.length} 条</Badge>
            </div>
            <div className="flex items-center gap-3">
              <label className="flex cursor-pointer items-center gap-1.5 text-[11px] text-neutral-600 dark:text-neutral-400">
                <input
                  type="checkbox"
                  checked={showHistory}
                  onChange={(event) => handleToggleHistory(event.target.checked)}
                  className="size-3.5 accent-emerald-400"
                />
                <History className="size-3.5 text-neutral-500" />
                显示历史版本
                <Badge variant="secondary">{historyDocuments.length}</Badge>
              </label>
              {loading ? <Loader2 className="size-3.5 animate-spin text-neutral-500 dark:text-neutral-600" /> : null}
            </div>
          </div>

          <ul className="divide-y divide-neutral-200/80 dark:divide-neutral-800/80">
            {visibleDocuments.map((doc) => {
              const expanded = expandedId === doc.id
              const job = jobsByDoc[doc.id]
              const jobActive = isJobActive(job)
              const polling = jobActive
              const busy = busyDocId === doc.id
              return (
                <li key={doc.id}>
                  <div className="flex flex-wrap items-center gap-3 px-4 py-3 transition-colors hover:bg-neutral-50 dark:hover:bg-neutral-900/40">
                    <button
                      type="button"
                      onClick={() => toggleExpand(doc)}
                      className="flex size-7 shrink-0 items-center justify-center rounded text-neutral-500 transition-colors hover:bg-neutral-100 dark:hover:bg-neutral-800 hover:text-neutral-800 dark:hover:text-neutral-200"
                      aria-label={expanded ? '收起详情' : '展开详情'}
                    >
                      {expanded ? (
                        <ChevronDown className="size-4" />
                      ) : (
                        <ChevronRight className="size-4" />
                      )}
                    </button>

                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          onClick={() => toggleExpand(doc)}
                          className="truncate text-left text-sm font-medium text-neutral-800 dark:text-neutral-200 hover:text-neutral-900 dark:hover:text-neutral-50"
                        >
                          {doc.filename}
                        </button>
                        <DocumentStatusBadge status={doc.status} />
                        <Badge variant="outline">v{doc.version}</Badge>
                        {doc.is_latest === false ? (
                          <Badge variant="secondary">
                            <History className="size-3" />
                            历史
                          </Badge>
                        ) : null}
                        {polling && doc.status !== 'ready' && doc.status !== 'failed' ? (
                          <span className="inline-flex items-center gap-1 text-[11px] text-sky-700 dark:text-sky-300">
                            <Loader2 className="size-3 animate-spin" />
                            {JOB_STATUS_LABELS[job?.status ?? ''] ?? '处理中'}
                          </span>
                        ) : null}
                        {doc.status === 'failed' ? (
                          <Badge variant="destructive">
                            <AlertCircle className="size-3" />
                            处理失败
                          </Badge>
                        ) : null}
                      </div>
                      <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[11px] text-neutral-500 dark:text-neutral-600">
                        <span>{formatBytes(doc.size)}</span>
                        <span>·</span>
                        <span>{formatDateTime(doc.created_at)}</span>
                        {doc.processed_at ? (
                          <>
                            <span>·</span>
                            <span>处理于 {formatDateTime(doc.processed_at)}</span>
                          </>
                        ) : null}
                        {doc.content_hash ? (
                          <>
                            <span>·</span>
                            <Mono title={doc.content_hash}>
                              hash {doc.content_hash.slice(0, 8)}
                            </Mono>
                          </>
                        ) : null}
                        <span>·</span>
                        <Mono>{doc.id.slice(0, 8)}</Mono>
                      </div>
                      {doc.error ? (
                        <p className="mt-1 break-words text-[11px] leading-4 text-red-700/90 dark:text-red-300/90">
                          {doc.error}
                        </p>
                      ) : null}
                      {job ? (
                        <JobProgress
                          job={job}
                          busy={busy}
                          onCancel={() => void handleCancelJob(doc, job)}
                        />
                      ) : null}
                    </div>

                    <div className="flex shrink-0 items-center gap-1.5">
                      <Button
                        size="sm"
                        variant={doc.status === 'ready' ? 'outline' : 'secondary'}
                        onClick={() => void handleProcess(doc)}
                        disabled={busy || polling || doc.is_latest === false}
                        title={doc.is_latest === false ? '历史版本不可处理' : undefined}
                      >
                        {busy || polling ? (
                          <Loader2 className="size-3.5 animate-spin" />
                        ) : (
                          <Play className="size-3.5" />
                        )}
                        {polling
                          ? '处理中'
                          : doc.status === 'ready'
                            ? '重新处理'
                            : '处理'}
                      </Button>
                      {jobActive && job ? (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => void handleCancelJob(doc, job)}
                          disabled={busy || job.cancel_requested}
                        >
                          <XCircle className="size-3.5" />
                          {job.cancel_requested ? '取消中' : '取消'}
                        </Button>
                      ) : null}
                      <Button
                        size="icon-sm"
                        variant="ghost"
                        onClick={() => void handleDeleteDocument(doc)}
                        disabled={busy || jobActive}
                        aria-label="删除文档"
                        className="text-neutral-500 hover:text-red-700 dark:hover:text-red-300"
                      >
                        <Trash2 className="size-3.5" />
                      </Button>
                    </div>
                  </div>

                  {expanded ? (
                    <div className="border-t border-neutral-200/70 dark:border-neutral-800/70 bg-white dark:bg-neutral-950/50 px-4 py-4 sm:px-12">
                      {detailLoading ? (
                        <div className="flex items-center gap-2 py-6 text-xs text-neutral-600 dark:text-neutral-400">
                          <Loader2 className="size-4 animate-spin text-emerald-600 dark:text-emerald-400" />
                          正在加载文档详情…
                        </div>
                      ) : null}

                      {detailError ? (
                        <InlineError
                          message={detailError}
                          onRetry={() => void loadDetail(doc.id)}
                        />
                      ) : null}

                      {detail && !detailLoading ? (
                        <div className="space-y-5">
                          <section>
                            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                              <h3 className="flex items-center gap-1.5 text-xs font-semibold text-neutral-800 dark:text-neutral-200">
                                <GitBranch className="size-3.5 text-emerald-600/80 dark:text-emerald-400/80" />
                                版本历史
                                <Badge variant="secondary">{versions.length}</Badge>
                              </h3>
                              {versionsLoading ? (
                                <span className="inline-flex items-center gap-1 text-[10px] text-neutral-500">
                                  <Loader2 className="size-3 animate-spin" />
                                  加载版本…
                                </span>
                              ) : null}
                            </div>

                            {versionsError ? <InlineError message={versionsError} /> : null}

                            {!versionsError && !versionsLoading && versions.length === 0 ? (
                              <p className="rounded-lg border border-dashed border-neutral-200 dark:border-neutral-800 px-3 py-3 text-xs text-neutral-500">
                                没有版本记录。
                              </p>
                            ) : null}

                            {versions.length > 0 ? (
                              <ul className="divide-y divide-neutral-200/70 dark:divide-neutral-800/70 overflow-hidden rounded-lg border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/30">
                                {versions.map((version) => (
                                  <li
                                    key={version.id}
                                    className={
                                      version.id === detail.id
                                        ? 'flex flex-wrap items-center gap-2 bg-emerald-50 dark:bg-emerald-950/10 px-3 py-2'
                                        : 'flex flex-wrap items-center gap-2 px-3 py-2'
                                    }
                                  >
                                    <Badge variant={version.is_latest ? 'success' : 'secondary'}>
                                      v{version.version}
                                      {version.is_latest ? ' · 最新' : ' · 历史'}
                                    </Badge>
                                    <DocumentStatusBadge status={version.status} />
                                    {version.id === detail.id ? (
                                      <Badge variant="accent">当前查看</Badge>
                                    ) : null}
                                    <span className="text-[10px] text-neutral-500 dark:text-neutral-600">
                                      {formatDateTime(version.created_at)}
                                    </span>
                                    <span className="text-[10px] text-neutral-500 dark:text-neutral-600">
                                      {formatBytes(version.size)}
                                    </span>
                                    <Mono title={version.id}>{version.id.slice(0, 8)}</Mono>
                                    {version.content_hash ? (
                                      <Mono title={version.content_hash}>
                                        hash {version.content_hash.slice(0, 8)}
                                      </Mono>
                                    ) : null}
                                  </li>
                                ))}
                              </ul>
                            ) : null}
                          </section>

                          <section>
                            <h3 className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-neutral-800 dark:text-neutral-200">
                              <FileText className="size-3.5 text-emerald-600/80 dark:text-emerald-400/80" />
                              解析信息
                            </h3>
                            <div className="flex flex-wrap items-center gap-1.5">
                              {typeof detail.meta.pages === 'number' ? (
                                <Badge variant="outline">页数 {detail.meta.pages}</Badge>
                              ) : null}
                              {typeof detail.meta.tables === 'number' ? (
                                <Badge variant="outline">
                                  表格 {detail.meta.tables}
                                </Badge>
                              ) : null}
                              {typeof detail.meta.ocr_used === 'boolean' ? (
                                <Badge
                                  variant={detail.meta.ocr_used ? 'warning' : 'secondary'}
                                >
                                  OCR {detail.meta.ocr_used ? '已使用' : '未使用'}
                                </Badge>
                              ) : null}
                              {typeof detail.meta.language === 'string' ? (
                                <Badge variant="accent">
                                  语言{' '}
                                  {detail.meta.language === 'zh'
                                    ? '中文'
                                    : detail.meta.language === 'en'
                                      ? '英文'
                                      : detail.meta.language === 'mixed'
                                        ? '中英混合'
                                        : detail.meta.language}
                                </Badge>
                              ) : null}
                              {typeof detail.meta.paragraphs === 'number' ? (
                                <Badge variant="outline">
                                  段落 {detail.meta.paragraphs}
                                </Badge>
                              ) : null}
                              {typeof detail.meta.parser === 'string' ? (
                                <Mono>{detail.meta.parser}</Mono>
                              ) : null}
                            </div>
                          </section>

                          <section>
                            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                              <h3 className="flex items-center gap-1.5 text-xs font-semibold text-neutral-800 dark:text-neutral-200">
                                <Scissors className="size-3.5 text-emerald-600/80 dark:text-emerald-400/80" />
                                清洗前后 diff
                              </h3>
                              {cleanPreview ? (
                                <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-neutral-500">
                                  <Badge variant="outline">
                                    原文 {cleanPreview.raw_chars} 字
                                  </Badge>
                                  <Badge variant="accent">
                                    清洗后 {cleanPreview.cleaned_chars} 字
                                  </Badge>
                                  <Badge variant="secondary">
                                    移除 {cleanPreview.removed_lines} 行
                                  </Badge>
                                </div>
                              ) : null}
                            </div>

                            {cleanError ? <InlineError message={cleanError} /> : null}
                            {!cleanError && cleanPreview ? (
                              cleanPreview.diff ? (
                                <pre className="max-h-72 overflow-auto rounded-lg border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950 p-3 font-mono text-[11px] leading-5">
                                  {cleanPreview.diff.split('\n').map((line, index) => {
                                    const color = line.startsWith('+')
                                      ? 'text-emerald-700 dark:text-emerald-300'
                                      : line.startsWith('-')
                                        ? 'text-red-700 dark:text-red-300'
                                        : line.startsWith('@@')
                                          ? 'text-sky-700 dark:text-sky-300'
                                          : 'text-neutral-500'
                                    return (
                                      <div key={`${index}-${line.slice(0, 20)}`} className={color}>
                                        {line || ' '}
                                      </div>
                                    )
                                  })}
                                </pre>
                              ) : (
                                <p className="rounded-lg border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950 p-3 text-xs text-neutral-500">
                                  清洗前后没有差异。
                                </p>
                              )
                            ) : null}

                            {detail.cleaned_text ? (
                              <details className="mt-2 rounded-lg border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/60">
                                <summary className="cursor-pointer px-3 py-2 text-[11px] text-neutral-600 dark:text-neutral-400 hover:text-neutral-800 dark:hover:text-neutral-200">
                                  查看清洗后全文（{detail.cleaned_text.length} 字）
                                </summary>
                                <pre className="max-h-60 overflow-auto border-t border-neutral-200 dark:border-neutral-800 p-3 font-mono text-[11px] leading-5 whitespace-pre-wrap text-neutral-600 dark:text-neutral-400">
                                  {detail.cleaned_text}
                                </pre>
                              </details>
                            ) : null}
                          </section>

                          <section>
                            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                              <h3 className="flex items-center gap-1.5 text-xs font-semibold text-neutral-800 dark:text-neutral-200">
                                <FileText className="size-3.5 text-emerald-600/80 dark:text-emerald-400/80" />
                                切片
                                <Badge variant="secondary">{chunks.length}</Badge>
                              </h3>
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => void loadDetail(doc.id)}
                                disabled={chunksLoading}
                              >
                                <RefreshCw
                                  className={
                                    chunksLoading ? 'size-3.5 animate-spin' : 'size-3.5'
                                  }
                                />
                                刷新切片
                              </Button>
                            </div>

                            {chunksError ? <InlineError message={chunksError} /> : null}
                            {chunkActionError ? (
                              <InlineError message={chunkActionError} />
                            ) : null}

                            {chunksLoading && chunks.length === 0 ? (
                              <div className="flex items-center gap-2 py-4 text-xs text-neutral-500">
                                <Loader2 className="size-3.5 animate-spin" />
                                正在加载切片…
                              </div>
                            ) : null}

                            {!chunksLoading && !chunksError && chunks.length === 0 ? (
                              <p className="rounded-lg border border-dashed border-neutral-200 dark:border-neutral-800 px-3 py-4 text-xs text-neutral-500">
                                暂无切片。若文档尚未处理完成，请等待状态变为「就绪」。
                              </p>
                            ) : null}

                            <div className="space-y-2">
                              {chunks.map((chunk) => {
                                const editing = editingChunkId === chunk.id
                                const chunkBusy = busyChunkId === chunk.id
                                return (
                                  <div
                                    key={chunk.id}
                                    className="rounded-lg border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/40 p-3"
                                  >
                                    <div className="flex flex-wrap items-center justify-between gap-2">
                                      <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-neutral-500">
                                        <Badge variant="outline">#{chunk.ordinal + 1}</Badge>
                                        {chunk.heading ? (
                                          <span className="rounded bg-neutral-100 dark:bg-neutral-800 px-1.5 py-0.5 text-neutral-700 dark:text-neutral-300">
                                            {chunk.heading}
                                          </span>
                                        ) : null}
                                        <span>{chunk.tokens} tokens</span>
                                        <Mono>{chunk.id.slice(0, 8)}</Mono>
                                      </div>
                                      <div className="flex items-center gap-1">
                                        {editing ? (
                                          <>
                                            <Button
                                              size="sm"
                                              onClick={() => void saveChunk(chunk)}
                                              disabled={chunkBusy}
                                            >
                                              {chunkBusy ? (
                                                <Loader2 className="size-3.5 animate-spin" />
                                              ) : (
                                                <Save className="size-3.5" />
                                              )}
                                              保存
                                            </Button>
                                            <Button
                                              size="sm"
                                              variant="ghost"
                                              onClick={() => setEditingChunkId(null)}
                                              disabled={chunkBusy}
                                            >
                                              取消
                                            </Button>
                                          </>
                                        ) : (
                                          <>
                                            <Button
                                              size="icon-sm"
                                              variant="ghost"
                                              onClick={() => startEditChunk(chunk)}
                                              aria-label="编辑切片"
                                            >
                                              <Pencil className="size-3.5" />
                                            </Button>
                                            <Button
                                              size="icon-sm"
                                              variant="ghost"
                                              onClick={() => void removeChunk(chunk)}
                                              disabled={chunkBusy}
                                              aria-label="删除切片"
                                              className="text-neutral-500 hover:text-red-700 dark:hover:text-red-300"
                                            >
                                              {chunkBusy ? (
                                                <Loader2 className="size-3.5 animate-spin" />
                                              ) : (
                                                <Trash2 className="size-3.5" />
                                              )}
                                            </Button>
                                          </>
                                        )}
                                      </div>
                                    </div>

                                    {editing ? (
                                      <textarea
                                        value={chunkDraft}
                                        onChange={(event) => setChunkDraft(event.target.value)}
                                        className="mt-2 min-h-28 w-full resize-y rounded-md border border-neutral-300 dark:border-neutral-700 bg-white dark:bg-neutral-950 p-2.5 font-mono text-[11px] leading-5 text-neutral-800 dark:text-neutral-200 outline-none focus:border-emerald-300 dark:focus:border-emerald-700"
                                      />
                                    ) : (
                                      <p className="mt-2 whitespace-pre-wrap break-words text-xs leading-5 text-neutral-600 dark:text-neutral-400">
                                        {chunk.content}
                                      </p>
                                    )}
                                  </div>
                                )
                              })}
                            </div>
                          </section>
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                </li>
              )
            })}
          </ul>
        </Card>
      ) : null}
    </div>
  )
}

function JobProgress({
  job,
  busy,
  onCancel,
}: {
  job: JobRecord
  busy: boolean
  onCancel: () => void
}) {
  const active = isJobActive(job)
  const percent = jobPercent(job)
  const stageKey = jobStage(job)
  const stage = JOB_STAGE_LABELS[stageKey] ?? stageKey
  const failed = job.status === 'failed' || job.status === 'cancelled'

  return (
    <div className="mt-2 max-w-xl">
      <div className="flex flex-wrap items-center gap-2 text-[10px] text-neutral-500">
        <Badge variant={active ? 'info' : failed ? 'destructive' : 'success'}>
          {JOB_STATUS_LABELS[job.status] ?? job.status}
        </Badge>
        <span>{stage}</span>
        <span>{percent}%</span>
        <Mono>{job.id.slice(0, 8)}</Mono>
        {job.cancel_requested && active ? <Badge variant="warning">取消中</Badge> : null}
        {active ? (
          <Button
            size="sm"
            variant="ghost"
            onClick={onCancel}
            disabled={busy || job.cancel_requested}
            className="ml-auto h-6 px-2 text-[10px]"
          >
            <XCircle className="size-3" />
            取消
          </Button>
        ) : null}
      </div>
      <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-neutral-100 dark:bg-neutral-800">
        <div
          className={
            failed
              ? 'h-full rounded-full bg-red-500/70 transition-all'
              : active
                ? 'h-full rounded-full bg-sky-400/80 transition-all'
                : 'h-full rounded-full bg-emerald-400/80 transition-all'
          }
          style={{ width: `${percent}%` }}
        />
      </div>
      {job.error ? (
        <p className="mt-1 break-words text-[10px] leading-4 text-red-700/80 dark:text-red-300/80">{job.error}</p>
      ) : null}
    </div>
  )
}
