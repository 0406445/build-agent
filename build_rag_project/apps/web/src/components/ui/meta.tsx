import type { ComponentProps, ReactNode } from 'react'
import type { DocumentStatus, LabelSource, LabelStatus } from '@shared/types'
import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'

const documentStatusMeta: Record<
  DocumentStatus,
  { label: string; variant: 'secondary' | 'info' | 'warning' | 'success' | 'destructive' }
> = {
  uploaded: { label: '待处理', variant: 'secondary' },
  parsing: { label: '解析中', variant: 'info' },
  parsed: { label: '已解析', variant: 'info' },
  cleaning: { label: '清洗中', variant: 'info' },
  chunked: { label: '已切片', variant: 'info' },
  indexing: { label: '索引中', variant: 'warning' },
  ready: { label: '就绪', variant: 'success' },
  failed: { label: '失败', variant: 'destructive' },
}

export function documentStatusLabel(status: DocumentStatus): string {
  return documentStatusMeta[status]?.label ?? status
}

export function isDocumentInFlight(status: DocumentStatus): boolean {
  return status === 'parsing' || status === 'cleaning' || status === 'chunked' || status === 'indexing'
}

export function DocumentStatusBadge({ status }: { status: DocumentStatus }) {
  const meta = documentStatusMeta[status] ?? { label: status, variant: 'secondary' as const }
  return <Badge variant={meta.variant}>{meta.label}</Badge>
}

const labelStatusMeta: Record<
  LabelStatus,
  { label: string; variant: 'secondary' | 'success' | 'destructive' }
> = {
  pending: { label: '待审核', variant: 'secondary' },
  approved: { label: '已通过', variant: 'success' },
  rejected: { label: '已驳回', variant: 'destructive' },
}

export function LabelStatusBadge({ status }: { status: LabelStatus }) {
  const meta = labelStatusMeta[status] ?? { label: status, variant: 'secondary' as const }
  return <Badge variant={meta.variant}>{meta.label}</Badge>
}

export function LabelSourceBadge({ source }: { source: LabelSource }) {
  return (
    <Badge variant={source === 'human' ? 'accent' : 'outline'}>
      {source === 'human' ? '人工' : '模型'}
    </Badge>
  )
}

interface FieldProps {
  label: string
  htmlFor?: string
  hint?: string
  required?: boolean
  className?: string
  children: ReactNode
}

export function Field({ label, htmlFor, hint, required, className, children }: FieldProps) {
  return (
    <div className={cn('space-y-1.5', className)}>
      <label htmlFor={htmlFor} className="block text-xs font-medium text-neutral-700 dark:text-neutral-300">
        {label}
        {required ? <span className="ml-0.5 text-emerald-600 dark:text-emerald-400">*</span> : null}
      </label>
      {children}
      {hint ? <p className="text-[11px] leading-4 text-neutral-500 dark:text-neutral-600">{hint}</p> : null}
    </div>
  )
}

export function Mono({ className, ...props }: ComponentProps<'code'>) {
  return (
    <code
      className={cn(
        'rounded bg-neutral-50 dark:bg-neutral-900 px-1.5 py-0.5 font-mono text-[11px] text-neutral-600 dark:text-neutral-400',
        className,
      )}
      {...props}
    />
  )
}
