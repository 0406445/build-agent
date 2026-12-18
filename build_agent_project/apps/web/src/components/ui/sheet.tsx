import {
  createContext,
  useContext,
  useId,
  useRef,
  type ComponentProps,
  type ReactNode,
} from 'react'
import { createPortal } from 'react-dom'
import { cn } from '@/lib/utils'
import { useOverlay } from './use-overlay'

const SheetTitleIdContext = createContext<string | undefined>(undefined)

interface SheetProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  className?: string
  children: ReactNode
}

export function Sheet({
  open,
  onOpenChange,
  className,
  children,
}: SheetProps) {
  const titleId = useId()
  const panelRef = useRef<HTMLElement>(null)

  useOverlay(open, () => onOpenChange(false), panelRef)

  if (!open) return null

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-sm"
      onMouseDown={() => onOpenChange(false)}
    >
      <aside
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        onMouseDown={(event) => event.stopPropagation()}
        className={cn(
          'relative flex h-full w-full max-w-md flex-col border-l border-neutral-800 bg-neutral-950 text-neutral-100 shadow-2xl outline-none',
          className,
        )}
      >
        <SheetTitleIdContext.Provider value={titleId}>
          {children}
        </SheetTitleIdContext.Provider>
      </aside>
    </div>,
    document.body,
  )
}

export function SheetHeader({
  className,
  ...props
}: ComponentProps<'div'>) {
  return (
    <div
      className={cn(
        'flex shrink-0 items-center justify-between gap-3 border-b border-neutral-800 px-4 py-3',
        className,
      )}
      {...props}
    />
  )
}

export function SheetTitle({
  className,
  ...props
}: ComponentProps<'h2'>) {
  const titleId = useContext(SheetTitleIdContext)
  return (
    <h2
      id={titleId}
      className={cn('text-sm font-medium text-neutral-200', className)}
      {...props}
    />
  )
}

export function SheetDescription({
  className,
  ...props
}: ComponentProps<'p'>) {
  return (
    <p
      className={cn('text-[10px] leading-4 text-neutral-500', className)}
      {...props}
    />
  )
}

export function SheetBody({
  className,
  ...props
}: ComponentProps<'div'>) {
  return (
    <div
      className={cn('min-h-0 flex-1 overflow-y-auto', className)}
      {...props}
    />
  )
}

export function SheetFooter({
  className,
  ...props
}: ComponentProps<'div'>) {
  return (
    <div
      className={cn(
        'flex shrink-0 items-center justify-between gap-2 border-t border-neutral-800 px-4 py-2 text-[10px] text-neutral-600',
        className,
      )}
      {...props}
    />
  )
}
