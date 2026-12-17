import { useEffect, useState } from 'react'
import {
  CheckCircle2,
  FileCode2,
  FileDiff,
  FileJson,
  FileText,
  Folder,
  Hammer,
  Loader2,
  RefreshCw,
} from 'lucide-react'
import type { Build } from '@shared/types'
import {
  getDraftDiff,
  getDraftFile,
  getDraftFiles,
  type DraftDiff,
  type DraftFileContent,
  type DraftFileInfo,
} from '@/api/builder'
import { ApiClientError, getErrorMessage } from '@/api/client'
import { Button } from '@/components/ui/button'
import { formatDuration } from '@/lib/format'
import { cn } from '@/lib/utils'
import type { BuildMode, BuildPhase } from './types'

type CodeTab = 'code' | 'diff'

interface CodePanelProps {
  agentId?: string
  canBuild: boolean
  buildPhase: BuildPhase
  buildMode: BuildMode
  build: Build | null
  dirty: boolean
  draftDiff: DraftDiff | null
  draftVersion: number
  showDiffVersion: number
  onBuild: () => void
}

export function CodePanel({
  agentId,
  canBuild,
  buildPhase,
  buildMode,
  build,
  dirty,
  draftDiff,
  draftVersion,
  showDiffVersion,
  onBuild,
}: CodePanelProps) {
  const [codeTab, setCodeTab] = useState<CodeTab>('code')
  const [files, setFiles] = useState<DraftFileInfo[]>([])
  const [selectedPath, setSelectedPath] = useState<string | null>(null)
  const [fileContent, setFileContent] = useState<DraftFileContent | null>(null)
  const [fileContentLoading, setFileContentLoading] = useState(false)
  const [fileContentError, setFileContentError] = useState<string | null>(null)
  const [filesLoading, setFilesLoading] = useState(true)
  const [filesError, setFilesError] = useState<string | null>(null)
  const [diff, setDiff] = useState<DraftDiff | null>(draftDiff)
  const [diffLoading, setDiffLoading] = useState(true)
  const [diffError, setDiffError] = useState<string | null>(null)

  const isBuilding = buildPhase === 'building'
  const isFailed = buildPhase === 'failed' || buildPhase === 'timeout'
  const buildDisabledReason = !canBuild
    ? '请先在右侧确认需求，才能构建草稿'
    : isBuilding
      ? '构建进行中，请稍候'
      : undefined
  const buildLabel = isBuilding
    ? '构建中…'
    : buildPhase === 'success'
      ? dirty
        ? '重新构建'
        : '重新构建'
      : isFailed
        ? '重试构建'
        : 'Build 草稿'

  useEffect(() => {
    if (draftDiff) setDiff(draftDiff)
  }, [draftDiff])

  useEffect(() => {
    if (showDiffVersion > 0) setCodeTab('diff')
  }, [showDiffVersion])

  useEffect(() => {
    if (!agentId) {
      setFilesLoading(false)
      setDiffLoading(false)
      setFilesError('缺少 Agent ID')
      return
    }

    let cancelled = false
    setFilesLoading(true)
    setFilesError(null)
    setDiffLoading(true)
    setDiffError(null)

    getDraftFiles(agentId)
      .then((items) => {
        if (cancelled) return
        setFiles(items)
        setSelectedPath((prev) => {
          if (prev && items.some((file) => file.path === prev)) return prev
          return items[0]?.path ?? null
        })
      })
      .catch((err: unknown) => {
        if (!cancelled) setFilesError(draftErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setFilesLoading(false)
      })

    getDraftDiff(agentId)
      .then((value) => {
        if (!cancelled) setDiff(value)
      })
      .catch((err: unknown) => {
        if (cancelled) return
        setDiff(null)
        setDiffError(draftErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setDiffLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [agentId, draftVersion])

  useEffect(() => {
    if (!agentId || !selectedPath) {
      setFileContent(null)
      setFileContentError(null)
      return
    }

    let cancelled = false
    setFileContentLoading(true)
    setFileContentError(null)

    getDraftFile(agentId, selectedPath)
      .then((value) => {
        if (!cancelled) setFileContent(value)
      })
      .catch((err: unknown) => {
        if (!cancelled) setFileContentError(draftErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setFileContentLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [agentId, selectedPath, draftVersion])

  return (
    <section className="flex min-h-[520px] flex-col overflow-hidden rounded-xl border border-neutral-800 bg-neutral-900/30 xl:min-h-0">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-800 px-3 py-2">
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setCodeTab('code')}
            className={cn(
              'inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors',
              codeTab === 'code'
                ? 'bg-neutral-800 text-neutral-100'
                : 'text-neutral-500 hover:text-neutral-300',
            )}
          >
            <FileCode2 className="size-3.5" />
            代码
          </button>
          <button
            type="button"
            onClick={() => setCodeTab('diff')}
            className={cn(
              'inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors',
              codeTab === 'diff'
                ? 'bg-neutral-800 text-neutral-100'
                : 'text-neutral-500 hover:text-neutral-300',
            )}
          >
            <FileDiff className="size-3.5" />
            Diff
            {dirty ? (
              <span className="size-1.5 rounded-full bg-amber-400" />
            ) : null}
          </button>
        </div>

        <div className="flex items-center gap-2">
          {!canBuild ? (
            <span className="text-[10px] text-amber-400/80">需先确认需求</span>
          ) : null}
          <Button
            size="sm"
            variant={
              buildPhase === 'success' && !dirty ? 'outline' : 'default'
            }
            onClick={onBuild}
            disabled={!canBuild || isBuilding}
            title={buildDisabledReason}
          >
            {isBuilding ? (
              <Loader2 className="size-3.5 animate-spin" />
            ) : buildPhase === 'success' || isFailed ? (
              <RefreshCw className="size-3.5" />
            ) : (
              <Hammer className="size-3.5" />
            )}
            {buildLabel}
          </Button>
        </div>
      </div>

      {codeTab === 'code' ? (
        <div className="grid min-h-0 flex-1 grid-cols-1 sm:grid-cols-[10.5rem_minmax(0,1fr)]">
          <aside className="min-h-0 overflow-y-auto border-b border-neutral-800 p-2 sm:border-b-0 sm:border-r">
            <p className="flex items-center gap-1.5 px-2 py-1 text-[10px] font-medium uppercase tracking-wider text-neutral-600">
              <Folder className="size-3" />
              workspace
            </p>
            {filesLoading ? (
              <p className="px-2 py-2 text-[11px] text-neutral-600">
                正在加载文件…
              </p>
            ) : files.length === 0 ? (
              <p className="px-2 py-2 text-[11px] leading-5 text-neutral-600">
                还没有代码，先上传模板。
              </p>
            ) : (
              <div className="space-y-0.5">
                {files.map((file) => {
                  const active = file.path === selectedPath
                  return (
                    <button
                      key={file.path}
                      type="button"
                      onClick={() => setSelectedPath(file.path)}
                      className={cn(
                        'flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-[11px] transition-colors',
                        active
                          ? 'bg-neutral-800 text-neutral-100'
                          : 'text-neutral-500 hover:bg-neutral-900 hover:text-neutral-300',
                      )}
                    >
                      <FileIcon path={file.path} />
                      <span className="truncate">{file.path}</span>
                    </button>
                  )
                })}
              </div>
            )}
          </aside>

          <div className="min-h-0 overflow-hidden bg-neutral-950/50">
            {filesLoading ? (
              <div className="flex h-full items-center justify-center gap-2 text-xs text-neutral-500">
                <Loader2 className="size-4 animate-spin" />
                正在加载文件列表…
              </div>
            ) : filesError ? (
              <EmptyState message={filesError} />
            ) : files.length === 0 ? (
              <EmptyState message="还没有代码，先上传模板。" />
            ) : fileContentLoading ? (
              <div className="flex h-full items-center justify-center gap-2 text-xs text-neutral-500">
                <Loader2 className="size-4 animate-spin" />
                正在加载文件内容…
              </div>
            ) : fileContentError ? (
              <EmptyState message={fileContentError} />
            ) : fileContent ? (
              <div className="flex h-full min-h-0 flex-col">
                <div className="flex items-center justify-between border-b border-neutral-800 px-3 py-1.5 text-[10px] text-neutral-600">
                  <span className="truncate font-mono text-neutral-400">
                    {fileContent.path}
                  </span>
                  <span>只读</span>
                </div>
                <pre className="max-h-[420px] min-h-0 flex-1 overflow-auto p-3 text-[11px] leading-5 text-neutral-300 xl:max-h-none">
                  <code>{fileContent.content}</code>
                </pre>
              </div>
            ) : (
              <EmptyState message="选择左侧文件查看内容。" />
            )}
          </div>
        </div>
      ) : (
        <div className="min-h-0 flex-1">
          <DiffView
            diff={diff}
            loading={diffLoading}
            error={diffError}
          />
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-neutral-800 px-4 py-2 font-mono text-[11px] text-neutral-600">
        <span>
          {codeTab === 'code'
            ? `${files.length} 个文件 · 只读`
            : `${diff?.files.length ?? 0} 个文件变更`}
        </span>
        {buildPhase === 'success' ? (
          <span className="inline-flex flex-wrap items-center gap-1 text-emerald-400">
            <CheckCircle2 className="size-3" />
            构建成功{buildMode === 'mock' ? '（Mock）' : ''}
            {buildMode === 'mock'
              ? ' · 2000 ms'
              : build?.duration_ms !== null &&
                  build?.duration_ms !== undefined
                ? ` · ${formatDuration(build.duration_ms)}`
                : ''}
            {dirty ? (
              <span className="text-amber-400">· 代码有变更</span>
            ) : null}
          </span>
        ) : isFailed ? (
          <span className="inline-flex items-center gap-1 text-red-400">
            {buildPhase === 'timeout' ? '轮询超时' : '构建失败'}
          </span>
        ) : isBuilding ? (
          <span className="inline-flex items-center gap-1 text-amber-400">
            <Loader2 className="size-3 animate-spin" />
            {buildMode === 'mock' ? 'Mock 构建中…' : '每 2s 轮询'}
          </span>
        ) : (
          <span>未构建</span>
        )}
      </div>
    </section>
  )
}

function FileIcon({ path }: { path: string }) {
  if (path.endsWith('.json')) {
    return <FileJson className="size-3.5 shrink-0 text-amber-400/70" />
  }
  if (path.endsWith('.md') || path.endsWith('.lock')) {
    return <FileText className="size-3.5 shrink-0 text-neutral-500" />
  }
  return <FileCode2 className="size-3.5 shrink-0 text-sky-400/70" />
}

function EmptyState({ message }: { message: string }) {
  return (
    <div className="flex h-full items-center justify-center px-6 text-center">
      <p className="max-w-xs text-xs leading-5 text-neutral-600">{message}</p>
    </div>
  )
}

function DiffView({
  diff,
  loading,
  error,
}: {
  diff: DraftDiff | null
  loading: boolean
  error: string | null
}) {
  if (loading) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-xs text-neutral-500">
        <Loader2 className="size-4 animate-spin" />
        正在加载 diff…
      </div>
    )
  }
  if (error) return <EmptyState message={error} />
  if (!diff || (!diff.patch.trim() && diff.files.length === 0)) {
    return <EmptyState message="本轮无代码变更。" />
  }

  const lines = diff.patch.split('\n')
  if (lines.length > 0 && lines[lines.length - 1] === '') lines.pop()

  return (
    <div className="flex h-full min-h-0 flex-col">
      {diff.files.length > 0 ? (
        <div className="flex flex-wrap gap-1.5 border-b border-neutral-800 px-3 py-2">
          {diff.files.map((file) => (
            <span
              key={file.path}
              className="inline-flex items-center gap-2 rounded border border-neutral-800 bg-neutral-900/60 px-2 py-1 font-mono text-[10px]"
              title={file.status}
            >
              <span className="max-w-52 truncate text-neutral-400">
                {file.path}
              </span>
              <span className="text-emerald-400">+{file.additions}</span>
              <span className="text-red-400">-{file.deletions}</span>
            </span>
          ))}
        </div>
      ) : null}
      <div className="max-h-[420px] min-h-0 flex-1 overflow-auto bg-neutral-950/60 py-2 font-mono text-[11px] leading-5 xl:max-h-none">
        <div className="min-w-max">
          {lines.map((line, index) => {
            const kind = diffLineKind(line)
            return (
              <div
                key={`${index}-${line}`}
                className={cn('flex px-3', diffLineClass(kind))}
              >
                <span className="w-7 shrink-0 select-none pr-2 text-right text-neutral-700">
                  {index + 1}
                </span>
                <span className="whitespace-pre">{line || ' '}</span>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}

type DiffLineKind = 'meta' | 'hunk' | 'add' | 'del' | 'context'

function diffLineKind(line: string): DiffLineKind {
  if (
    line.startsWith('+++') ||
    line.startsWith('---') ||
    line.startsWith('diff --git') ||
    line.startsWith('index ')
  ) {
    return 'meta'
  }
  if (line.startsWith('@@')) return 'hunk'
  if (line.startsWith('+')) return 'add'
  if (line.startsWith('-')) return 'del'
  return 'context'
}

function diffLineClass(kind: DiffLineKind): string {
  switch (kind) {
    case 'add':
      return 'bg-emerald-950/30 text-emerald-300'
    case 'del':
      return 'bg-red-950/30 text-red-300'
    case 'hunk':
      return 'bg-sky-950/20 text-sky-400'
    case 'meta':
      return 'text-neutral-500'
    default:
      return 'text-neutral-400'
  }
}

function draftErrorMessage(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.status === 409 || error.status === 404) {
      return '还没有代码，先上传模板。'
    }
    if (error.status === 502) {
      return 'Builder Runtime 未启动（sidecar 4100 不可用）。'
    }
  }
  return getErrorMessage(error)
}
