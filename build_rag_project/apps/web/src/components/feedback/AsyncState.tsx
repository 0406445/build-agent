import type { ReactNode } from 'react'
import { AlertTriangle, Inbox, Loader2, RefreshCw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { cn } from '@/lib/utils'

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn('size-4 animate-spin', className)} />
}

export function LoadingState({ label = '正在加载…' }: { label?: string }) {
  return (
    <Card className="border-dashed bg-neutral-50 dark:bg-neutral-900/30">
      <CardContent className="flex flex-col items-center justify-center gap-3 px-6 py-20 text-center">
        <Loader2 className="size-6 animate-spin text-emerald-600/80 dark:text-emerald-400/80" />
        <p className="text-sm text-neutral-600 dark:text-neutral-400">{label}</p>
      </CardContent>
    </Card>
  )
}

interface ErrorStateProps {
  message: string
  onRetry?: () => void
  title?: string
}

export function ErrorState({ message, onRetry, title = '加载失败' }: ErrorStateProps) {
  return (
    <Card className="border-red-200/50 dark:border-red-900/50 bg-red-50 dark:bg-red-950/10">
      <CardContent className="flex flex-col items-center justify-center gap-4 px-6 py-16 text-center">
        <div className="flex size-12 items-center justify-center rounded-xl border border-red-200/50 dark:border-red-900/50 bg-red-50 dark:bg-red-950/30">
          <AlertTriangle className="size-6 text-red-600 dark:text-red-400" />
        </div>
        <div className="space-y-1.5">
          <h2 className="text-sm font-medium text-red-800 dark:text-red-200">{title}</h2>
          <p className="mx-auto max-w-md break-words text-xs leading-5 text-red-700/80 dark:text-red-300/80">
            {message}
          </p>
        </div>
        {onRetry ? (
          <Button variant="outline" onClick={onRetry}>
            <RefreshCw className="size-4" />
            重试
          </Button>
        ) : null}
      </CardContent>
    </Card>
  )
}

interface EmptyStateProps {
  title: string
  description?: string
  icon?: ReactNode
  action?: ReactNode
  className?: string
}

export function EmptyState({ title, description, icon, action, className }: EmptyStateProps) {
  return (
    <Card className={cn('border-dashed bg-neutral-50 dark:bg-neutral-900/30', className)}>
      <CardContent className="flex flex-col items-center justify-center gap-3 px-6 py-16 text-center">
        <div className="flex size-12 items-center justify-center rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900 text-neutral-500">
          {icon ?? <Inbox className="size-6" />}
        </div>
        <div className="space-y-1.5">
          <h2 className="text-sm font-medium text-neutral-800 dark:text-neutral-200">{title}</h2>
          {description ? (
            <p className="mx-auto max-w-md text-xs leading-5 text-neutral-500">{description}</p>
          ) : null}
        </div>
        {action}
      </CardContent>
    </Card>
  )
}

interface NoticeProps {
  children: ReactNode
  variant?: 'info' | 'success' | 'warning' | 'error'
  className?: string
  onDismiss?: () => void
}

const noticeStyles: Record<NonNullable<NoticeProps['variant']>, string> = {
  info: 'border-sky-200/50 dark:border-sky-900/50 bg-sky-50 dark:bg-sky-950/20 text-sky-800 dark:text-sky-200',
  success: 'border-emerald-200/50 dark:border-emerald-900/50 bg-emerald-50 dark:bg-emerald-950/20 text-emerald-800 dark:text-emerald-200',
  warning: 'border-amber-200/50 dark:border-amber-900/50 bg-amber-50 dark:bg-amber-950/20 text-amber-800 dark:text-amber-200',
  error: 'border-red-200/50 dark:border-red-900/50 bg-red-50 dark:bg-red-950/20 text-red-800 dark:text-red-200',
}

export function Notice({ children, variant = 'info', className, onDismiss }: NoticeProps) {
  return (
    <div
      className={cn(
        'flex items-start gap-2.5 rounded-lg border px-3.5 py-2.5 text-xs leading-5',
        noticeStyles[variant],
        className,
      )}
    >
      <div className="flex-1 break-words">{children}</div>
      {onDismiss ? (
        <button
          type="button"
          onClick={onDismiss}
          className="shrink-0 opacity-60 transition-opacity hover:opacity-100"
          aria-label="关闭提示"
        >
          ✕
        </button>
      ) : null}
    </div>
  )
}

export function InlineError({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border border-red-200/50 dark:border-red-900/50 bg-red-50 dark:bg-red-950/20 px-3.5 py-2.5 text-xs leading-5 text-red-800 dark:text-red-200">
      <AlertTriangle className="size-4 shrink-0 text-red-600 dark:text-red-400" />
      <span className="flex-1 break-words">{message}</span>
      {onRetry ? (
        <Button variant="ghost" size="sm" onClick={onRetry} className="text-red-800 dark:text-red-200 hover:bg-red-50 dark:hover:bg-red-950/40">
          重试
        </Button>
      ) : null}
    </div>
  )
}
