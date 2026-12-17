import { Compass, Home } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'

export function NotFoundPage() {
  return (
    <div className="flex min-h-full items-center justify-center p-6">
      <Card className="w-full max-w-md border-dashed bg-neutral-50 dark:bg-neutral-900/30">
        <CardContent className="flex flex-col items-center gap-4 px-6 py-16 text-center">
          <div className="flex size-12 items-center justify-center rounded-xl border border-neutral-200 dark:border-neutral-800 bg-neutral-50 dark:bg-neutral-900 text-neutral-500">
            <Compass className="size-6" />
          </div>
          <div className="space-y-1.5">
            <h1 className="text-lg font-semibold text-neutral-900 dark:text-neutral-100">页面不存在</h1>
            <p className="text-xs leading-5 text-neutral-500">
              你访问的地址没有对应页面，请返回知识库。
            </p>
          </div>
          <Link to="/kbs">
            <Button variant="outline">
              <Home className="size-4" />
              回到知识库
            </Button>
          </Link>
        </CardContent>
      </Card>
    </div>
  )
}
