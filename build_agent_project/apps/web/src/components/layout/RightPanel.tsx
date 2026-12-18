import {
  useEffect,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from 'react'
import { X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

interface RightPanelProps {
  open: boolean
  title: ReactNode
  icon?: ReactNode
  meta?: ReactNode
  headerRight?: ReactNode
  onClose: () => void
  /** localStorage key，用于分别记住每个面板的宽度 */
  widthKey: string
  defaultWidth?: number
  minWidth?: number
  maxWidth?: number
  children: ReactNode
  className?: string
}

function clampWidth(value: number, min: number, max: number): number {
  const viewportMax =
    typeof window === 'undefined' ? max : Math.max(min, window.innerWidth - 280)
  return Math.min(Math.max(value, min), Math.min(max, viewportMax))
}

export function RightPanel({
  open,
  title,
  icon,
  meta,
  headerRight,
  onClose,
  widthKey,
  defaultWidth = 560,
  minWidth = 340,
  maxWidth = 960,
  children,
  className,
}: RightPanelProps) {
  const storageKey = `builder-panel-width:${widthKey}`
  const [width, setWidth] = useState(() => {
    if (typeof window === 'undefined') return defaultWidth
    const stored = Number(window.localStorage.getItem(storageKey))
    return Number.isFinite(stored) && stored > 0
      ? clampWidth(stored, minWidth, maxWidth)
      : clampWidth(defaultWidth, minWidth, maxWidth)
  })
  const widthRef = useRef(width)
  widthRef.current = width

  useEffect(() => {
    try {
      window.localStorage.setItem(storageKey, String(width))
    } catch {
      // ignore storage errors
    }
  }, [storageKey, width])

  function startResize(event: ReactPointerEvent<HTMLDivElement>) {
    if (event.button !== 0) return
    event.preventDefault()
    const startX = event.clientX
    const startWidth = widthRef.current
    document.body.style.userSelect = 'none'
    document.body.style.cursor = 'col-resize'

    const handleMove = (moveEvent: PointerEvent) => {
      const next = clampWidth(
        startWidth + (startX - moveEvent.clientX),
        minWidth,
        maxWidth,
      )
      setWidth(next)
    }
    const handleUp = () => {
      document.body.style.userSelect = ''
      document.body.style.cursor = ''
      window.removeEventListener('pointermove', handleMove)
      window.removeEventListener('pointerup', handleUp)
    }
    window.addEventListener('pointermove', handleMove)
    window.addEventListener('pointerup', handleUp)
  }

  if (!open) return null

  return (
    <aside
      style={{ ['--rp-width' as string]: `${width}px` }}
      className={cn(
        'relative flex h-[65vh] w-full shrink-0 flex-col border-t border-neutral-800 bg-neutral-950 text-neutral-100 xl:h-full xl:w-[var(--rp-width)] xl:border-l xl:border-t-0',
        className,
      )}
    >
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="拖动调整面板宽度"
        title="拖动调整宽度，双击恢复默认"
        onPointerDown={startResize}
        onDoubleClick={() =>
          setWidth(clampWidth(defaultWidth, minWidth, maxWidth))
        }
        className="group absolute inset-y-0 left-0 z-20 hidden w-2 -translate-x-1/2 cursor-col-resize items-stretch justify-center xl:flex"
      >
        <span className="h-full w-px bg-transparent transition-colors group-hover:bg-neutral-500 group-active:bg-emerald-400" />
      </div>

      <header className="flex shrink-0 items-center justify-between gap-3 border-b border-neutral-800 px-4 py-3">
        <div className="flex min-w-0 items-center gap-2">
          {icon}
          <h2 className="truncate text-sm font-medium text-neutral-200">
            {title}
          </h2>
          {meta}
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          {headerRight}
          <Button
            variant="ghost"
            size="icon-sm"
            onClick={onClose}
            aria-label="关闭面板"
          >
            <X className="size-4" />
          </Button>
        </div>
      </header>

      <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
        {children}
      </div>
    </aside>
  )
}
