import {
  createContext,
  useContext,
  useState,
  type ComponentProps,
  type ReactNode,
} from 'react'
import { cn } from '@/lib/utils'

interface CollapsibleContextValue {
  open: boolean
  toggle: () => void
}

const CollapsibleContext = createContext<CollapsibleContextValue | null>(null)

function useCollapsible() {
  const context = useContext(CollapsibleContext)
  if (!context) {
    throw new Error('Collapsible 组件必须在 <Collapsible> 内使用')
  }
  return context
}

interface CollapsibleProps extends ComponentProps<'div'> {
  open?: boolean
  defaultOpen?: boolean
  onOpenChange?: (open: boolean) => void
  children?: ReactNode
}

export function Collapsible({
  open: controlledOpen,
  defaultOpen = false,
  onOpenChange,
  className,
  children,
  ...props
}: CollapsibleProps) {
  const [uncontrolledOpen, setUncontrolledOpen] = useState(defaultOpen)
  const open = controlledOpen ?? uncontrolledOpen

  function toggle() {
    const next = !open
    if (controlledOpen === undefined) setUncontrolledOpen(next)
    onOpenChange?.(next)
  }

  return (
    <CollapsibleContext.Provider value={{ open, toggle }}>
      <div className={cn(className)} {...props}>
        {children}
      </div>
    </CollapsibleContext.Provider>
  )
}

export function CollapsibleTrigger({
  className,
  onClick,
  children,
  ...props
}: ComponentProps<'button'>) {
  const collapsible = useCollapsible()
  return (
    <button
      type="button"
      aria-expanded={collapsible.open}
      data-state={collapsible.open ? 'open' : 'closed'}
      onClick={(event) => {
        collapsible.toggle()
        onClick?.(event)
      }}
      className={cn(
        'outline-none focus-visible:ring-2 focus-visible:ring-neutral-500',
        className,
      )}
      {...props}
    >
      {children}
    </button>
  )
}

export function CollapsibleContent({
  className,
  children,
  ...props
}: ComponentProps<'div'>) {
  const collapsible = useCollapsible()
  if (!collapsible.open) return null
  return (
    <div className={cn(className)} {...props}>
      {children}
    </div>
  )
}
