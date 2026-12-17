import { ArrowLeft, Compass } from 'lucide-react'
import { Link } from 'react-router-dom'
import { buttonVariants } from '@/components/ui/button'
import { cn } from '@/lib/utils'

export function NotFoundPage() {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-5 p-6 text-center">
      <div className="flex size-14 items-center justify-center rounded-2xl border border-neutral-800 bg-neutral-900">
        <Compass className="size-7 text-neutral-500" />
      </div>
      <div className="space-y-1.5">
        <p className="text-3xl font-semibold tracking-tight text-neutral-100">404</p>
        <p className="text-sm text-neutral-400">这个页面不存在或已经被移动。</p>
      </div>
      <Link
        to="/agents"
        className={cn(buttonVariants({ variant: 'outline' }))}
      >
        <ArrowLeft className="size-4" />
        返回 Agents
      </Link>
    </div>
  )
}
