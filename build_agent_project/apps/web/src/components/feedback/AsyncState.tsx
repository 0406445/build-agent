import { AlertTriangle, Loader2, RefreshCw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'

export function LoadingState({ label = '正在加载…' }: { label?: string }) {
  return (
    <Card className="border-dashed bg-neutral-900/30">
      <CardContent className="flex flex-col items-center justify-center gap-3 px-6 py-20 text-center">
        <Loader2 className="size-6 animate-spin text-neutral-500" />
        <p className="text-sm text-neutral-400">{label}</p>
      </CardContent>
    </Card>
  )
}

interface ErrorStateProps {
  message: string
  onRetry: () => void
}

export function ErrorState({ message, onRetry }: ErrorStateProps) {
  return (
    <Card className="border-red-900/50 bg-red-950/10">
      <CardContent className="flex flex-col items-center justify-center gap-4 px-6 py-16 text-center">
        <div className="flex size-12 items-center justify-center rounded-xl border border-red-900/50 bg-red-950/30">
          <AlertTriangle className="size-6 text-red-400" />
        </div>
        <div className="space-y-1.5">
          <h2 className="text-sm font-medium text-red-200">加载失败</h2>
          <p className="mx-auto max-w-md break-words text-xs leading-5 text-red-300/80">
            {message}
          </p>
        </div>
        <Button variant="outline" onClick={onRetry}>
          <RefreshCw className="size-4" />
          重试
        </Button>
      </CardContent>
    </Card>
  )
}
