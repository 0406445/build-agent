import { RotateCw, Upload } from 'lucide-react'
import { cn } from '@/lib/utils'

interface FileDropOverlayProps {
  active: boolean
  busy?: boolean
  className?: string
}

/** 拖拽文件 / 文件夹悬停在放置区域时的提示层，需放在 relative 容器内 */
export function FileDropOverlay({ active, busy, className }: FileDropOverlayProps) {
  if (!active) return null
  return (
    <div
      className={cn(
        'pointer-events-none absolute inset-0 z-40 flex items-center justify-center rounded-[inherit] border-2 border-dashed border-emerald-500/60 bg-neutral-950/85',
        className,
      )}
      aria-hidden="true"
    >
      <div className="flex flex-col items-center gap-2 px-4 text-center">
        {busy ? (
          <RotateCw className="size-6 animate-spin text-emerald-400" />
        ) : (
          <Upload className="size-6 text-emerald-400" />
        )}
        <p className="text-sm font-medium text-neutral-100">
          {busy ? '正在读取文件…' : '松开以添加文件或文件夹'}
        </p>
        <p className="text-[11px] text-neutral-500">
          将作为当前对话的附件，最多 300 个文件 / 50MB
        </p>
      </div>
    </div>
  )
}
