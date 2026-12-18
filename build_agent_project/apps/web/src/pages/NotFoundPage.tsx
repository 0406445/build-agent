import { ArrowLeft, Compass } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Button } from '@/components/ui/button'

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
      <Button asChild variant="outline">
        <Link to="/agents">
          <ArrowLeft className="size-4" />
          返回 Agents
        </Link>
      </Button>
    </div>
  )
}
