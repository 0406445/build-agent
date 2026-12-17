import { useState, type FormEvent } from 'react'
import {
  ArrowRight,
  BookMarked,
  CheckCircle2,
  Database,
  Layers,
  Loader2,
  MessageSquare,
  Plus,
  X,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { getErrorMessage } from '@/api/client'
import { createKb, listKbs } from '@/api/kbs'
import type { Kb } from '@/api/types'
import { EmptyState, ErrorState, Notice, Spinner } from '@/components/feedback/AsyncState'
import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Field } from '@/components/ui/meta'
import { Input } from '@/components/ui/input'
import { useAsyncData } from '@/hooks/useAsyncData'
import { formatDateTime } from '@/lib/format'

export function KbsPage() {
  const { data, loading, error, reload } = useAsyncData<Kb[]>(
    (signal) => listKbs(signal),
    [],
  )
  const [formOpen, setFormOpen] = useState(false)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [created, setCreated] = useState<Kb | null>(null)

  const kbs = data ?? []

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const trimmed = name.trim()
    if (!trimmed) {
      setFormError('请输入知识库名称')
      return
    }
    setSubmitting(true)
    setFormError(null)
    try {
      const kb = await createKb({ name: trimmed, description: description.trim() })
      setCreated(kb)
      setName('')
      setDescription('')
      setFormOpen(false)
      reload()
    } catch (err: unknown) {
      setFormError(getErrorMessage(err))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="mx-auto w-full max-w-6xl p-6">
      <PageHeader
        title="知识库"
        description="知识库是数据边界：上传文档、清洗切片、标注与召回测试都在库内完成。"
        actions={
          <Button
            onClick={() => {
              setFormOpen((open) => !open)
              setFormError(null)
            }}
            variant={formOpen ? 'outline' : 'default'}
          >
            {formOpen ? <X className="size-4" /> : <Plus className="size-4" />}
            {formOpen ? '取消' : '新建知识库'}
          </Button>
        }
      />

      {created ? (
        <Notice variant="success" className="mt-5" onDismiss={() => setCreated(null)}>
          <span className="inline-flex flex-wrap items-center gap-2">
            <CheckCircle2 className="size-3.5" />
            已创建知识库「{created.name}」。
            <Link
              to={`/kbs/${created.id}`}
              className="inline-flex items-center gap-1 rounded border border-emerald-300/60 dark:border-emerald-800/60 px-2 py-0.5 text-emerald-800 dark:text-emerald-200 transition-colors hover:bg-emerald-50 dark:hover:bg-emerald-950/40"
            >
              打开
              <ArrowRight className="size-3" />
            </Link>
          </span>
        </Notice>
      ) : null}

      {formOpen ? (
        <Card className="mt-5 border-neutral-300/80 dark:border-neutral-700/80 bg-neutral-50 dark:bg-neutral-900/80">
          <CardContent className="p-5">
            <form onSubmit={handleCreate} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="名称" htmlFor="kb-name" required hint="例如：客服知识库、产品手册">
                  <Input
                    id="kb-name"
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    placeholder="知识库名称"
                    autoFocus
                    maxLength={120}
                  />
                </Field>
                <Field label="描述" htmlFor="kb-description" hint="可选，说明数据来源与用途">
                  <Input
                    id="kb-description"
                    value={description}
                    onChange={(event) => setDescription(event.target.value)}
                    placeholder="例如：电商售后政策与 FAQ"
                  />
                </Field>
              </div>

              {formError ? <Notice variant="error">{formError}</Notice> : null}

              <div className="flex items-center justify-end gap-2">
                <Button variant="ghost" onClick={() => setFormOpen(false)}>
                  取消
                </Button>
                <Button type="submit" disabled={submitting || !name.trim()}>
                  {submitting ? <Spinner /> : <Plus className="size-4" />}
                  创建知识库
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      ) : null}

      <div className="mt-6 flex flex-wrap items-center gap-2 text-xs text-neutral-500">
        <Badge variant="outline">
          <Database className="size-3" />共 {kbs.length} 个库
        </Badge>
        <span>每个库独立维护文档、切片、标注与召回配置。</span>
      </div>

      <div className="mt-4">
        {loading && !data ? <KbSkeleton /> : null}

        {!loading && error ? <ErrorState message={error} onRetry={reload} /> : null}

        {!loading && !error && kbs.length === 0 ? (
          <EmptyState
            icon={<BookMarked className="size-6" />}
            title="还没有知识库"
            description="先创建一个知识库，再上传 Markdown / TXT / PDF / DOCX / ZIP 文档或文件夹。"
            action={
              <Button onClick={() => setFormOpen(true)}>
                <Plus className="size-4" />
                新建知识库
              </Button>
            }
          />
        ) : null}

        {!error && kbs.length > 0 ? (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {kbs.map((kb) => (
              <div
                key={kb.id}
                className="group flex flex-col rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/50 p-5 transition-colors hover:border-neutral-300 dark:hover:border-neutral-700 hover:bg-neutral-50 dark:hover:bg-neutral-900"
              >
                <Link to={`/kbs/${kb.id}`} className="block">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex size-10 shrink-0 items-center justify-center rounded-lg border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950 text-emerald-700 dark:text-emerald-300">
                      <Layers className="size-5" />
                    </div>
                    {loading ? (
                      <Loader2 className="size-4 animate-spin text-neutral-500 dark:text-neutral-600" />
                    ) : null}
                    <ArrowRight className="size-4 text-neutral-500 dark:text-neutral-600 transition-transform group-hover:translate-x-0.5 group-hover:text-neutral-700 dark:group-hover:text-neutral-300" />
                  </div>
                  <h2 className="mt-4 truncate text-base font-medium text-neutral-900 dark:text-neutral-100">
                    {kb.name}
                  </h2>
                  <p className="mt-1 line-clamp-2 min-h-10 text-xs leading-5 text-neutral-500">
                    {kb.description || '暂无描述'}
                  </p>
                </Link>
                <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-neutral-200/80 dark:border-neutral-800/80 pt-3 text-[11px] text-neutral-500 dark:text-neutral-600">
                  <span>创建于 {formatDateTime(kb.created_at)}</span>
                  <span className="font-mono">{kb.id.slice(0, 8)}</span>
                </div>
                <div className="mt-3 flex items-center gap-2">
                  <Link
                    to={`/kbs/${kb.id}`}
                    className="inline-flex h-8 flex-1 items-center justify-center gap-1.5 rounded-md border border-neutral-300 dark:border-neutral-700 px-3 text-xs text-neutral-700 dark:text-neutral-300 transition-colors hover:bg-neutral-100 dark:hover:bg-neutral-800 hover:text-neutral-900 dark:hover:text-neutral-100"
                  >
                    查看详情
                  </Link>
                  <Link
                    to={`/kbs/${kb.id}?tab=chat`}
                    className="inline-flex h-8 flex-1 items-center justify-center gap-1.5 rounded-md bg-emerald-400 px-3 text-xs font-medium text-emerald-950 transition-colors hover:bg-emerald-300"
                  >
                    <MessageSquare className="size-3.5" />
                    问答
                  </Link>
                </div>
              </div>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  )
}

function KbSkeleton() {
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {[0, 1, 2].map((index) => (
        <div
          key={index}
          className="h-44 animate-pulse rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/40"
        />
      ))}
    </div>
  )
}
