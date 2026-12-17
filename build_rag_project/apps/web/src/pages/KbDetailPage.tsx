import { ArrowLeft, Calendar, Database, Hash, Sparkles } from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { getKb } from '@/api/kbs'
import type { Kb } from '@/api/types'
import { ErrorState, LoadingState } from '@/components/feedback/AsyncState'
import { ChatTab } from '@/components/kbs/ChatTab'
import { DocumentsTab } from '@/components/kbs/DocumentsTab'
import { EnginesTab } from '@/components/kbs/EnginesTab'
import { EvaluationTab } from '@/components/kbs/EvaluationTab'
import { LabelsTab } from '@/components/kbs/LabelsTab'
import { RetrievalTab } from '@/components/kbs/RetrievalTab'
import { Tabs } from '@/components/ui/tabs'
import { useAsyncData } from '@/hooks/useAsyncData'
import { formatDateTime } from '@/lib/format'

type TabValue = 'documents' | 'labels' | 'engines' | 'retrieval' | 'eval' | 'chat'

const TAB_VALUES: TabValue[] = [
  'documents',
  'labels',
  'engines',
  'retrieval',
  'eval',
  'chat',
]

function normalizeTab(value: string | null): TabValue {
  return TAB_VALUES.includes(value as TabValue) ? (value as TabValue) : 'documents'
}

export function KbDetailPage() {
  const { kbId = '' } = useParams()
  const [searchParams, setSearchParams] = useSearchParams()
  const tab = normalizeTab(searchParams.get('tab'))

  const { data: kb, loading, error, reload } = useAsyncData<Kb>(
    (signal) => getKb(kbId, signal),
    [kbId],
    { enabled: kbId.length > 0 },
  )

  function changeTab(next: TabValue) {
    const params = new URLSearchParams(searchParams)
    if (next === 'documents') params.delete('tab')
    else params.set('tab', next)
    if (next !== 'chat') params.delete('conversation')
    setSearchParams(params, { replace: true })
  }

  if (!kbId) {
    return (
      <div className="p-6">
        <ErrorState message="缺少知识库 ID" />
      </div>
    )
  }

  return (
    <div className="mx-auto w-full max-w-6xl p-6">
      <Link
        to="/kbs"
        className="inline-flex items-center gap-1.5 text-xs text-neutral-500 transition-colors hover:text-neutral-800 dark:hover:text-neutral-200"
      >
        <ArrowLeft className="size-3.5" />
        返回知识库列表
      </Link>

      {loading && !kb ? (
        <div className="mt-4">
          <LoadingState label="正在加载知识库…" />
        </div>
      ) : null}

      {error ? (
        <div className="mt-4">
          <ErrorState message={error} onRetry={reload} />
        </div>
      ) : null}

      {kb ? (
        <>
          <div className="mt-3 flex flex-wrap items-start justify-between gap-4">
            <div className="min-w-0 space-y-1.5">
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="truncate text-2xl font-semibold tracking-tight text-neutral-900 dark:text-neutral-50">
                  {kb.name}
                </h1>
                <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200/60 dark:border-emerald-900/60 bg-emerald-50 dark:bg-emerald-950/40 px-2 py-0.5 text-[11px] text-emerald-700 dark:text-emerald-300">
                  <span className="size-1.5 rounded-full bg-emerald-400" />
                  可用
                </span>
              </div>
              <p className="max-w-3xl text-sm leading-6 text-neutral-600 dark:text-neutral-400">
                {kb.description || '暂无描述。'}
              </p>
              <div className="flex flex-wrap items-center gap-3 pt-1 text-[11px] text-neutral-500 dark:text-neutral-600">
                <span className="inline-flex items-center gap-1">
                  <Calendar className="size-3" />
                  {formatDateTime(kb.created_at)}
                </span>
                <span className="inline-flex items-center gap-1 font-mono">
                  <Hash className="size-3" />
                  {kb.id}
                </span>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="flex items-center gap-2 rounded-lg border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900/50 px-3 py-2 text-xs text-neutral-600 dark:text-neutral-400">
                <Database className="size-4 text-emerald-600/80 dark:text-emerald-400/80" />
                知识库边界
              </div>
              <Link
                to={`/kbs/${kb.id}/build`}
                className="inline-flex items-center gap-2 rounded-lg border border-emerald-200/70 dark:border-emerald-900/70 bg-emerald-50 dark:bg-emerald-950/40 px-3 py-2 text-xs font-medium text-emerald-700 dark:text-emerald-300 transition-colors hover:bg-emerald-100 dark:hover:bg-emerald-950/70"
              >
                <Sparkles className="size-4" />
                Build 向导
              </Link>
            </div>
          </div>

          <Tabs
            className="mt-6"
            value={tab}
            onChange={changeTab}
            items={[
              { value: 'documents', label: '文档' },
              { value: 'labels', label: '标注' },
              { value: 'engines', label: '引擎' },
              { value: 'retrieval', label: '召回测试' },
              { value: 'eval', label: '评测' },
              { value: 'chat', label: '问答' },
            ]}
          />

          <div className="mt-5">
            {tab === 'documents' ? <DocumentsTab kbId={kb.id} /> : null}
            {tab === 'labels' ? <LabelsTab kbId={kb.id} /> : null}
            {tab === 'engines' ? <EnginesTab kbId={kb.id} /> : null}
            {tab === 'retrieval' ? <RetrievalTab kbId={kb.id} /> : null}
            {tab === 'eval' ? <EvaluationTab kbId={kb.id} /> : null}
            {tab === 'chat' ? <ChatTab kbId={kb.id} /> : null}
          </div>
        </>
      ) : null}
    </div>
  )
}
