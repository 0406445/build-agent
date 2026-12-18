import {
  createContext,
  useContext,
  useId,
  type ComponentProps,
  type MouseEvent,
  type ReactNode,
} from 'react'
import { cn } from '@/lib/utils'

interface TabsContextValue {
  value: string
  onValueChange: (value: string) => void
}

const TabsContext = createContext<TabsContextValue | null>(null)

function useTabs() {
  const context = useContext(TabsContext)
  if (!context) {
    throw new Error('Tabs 组件必须在 <Tabs> 内使用')
  }
  return context
}

interface TabsProps extends ComponentProps<'div'> {
  value: string
  onValueChange: (value: string) => void
}

export function Tabs({
  value,
  onValueChange,
  className,
  ...props
}: TabsProps) {
  return (
    <TabsContext.Provider value={{ value, onValueChange }}>
      <div className={cn(className)} {...props} />
    </TabsContext.Provider>
  )
}

export function TabsList({ className, ...props }: ComponentProps<'div'>) {
  return (
    <div
      role="tablist"
      className={cn(
        'inline-flex items-center gap-1 rounded-lg border border-neutral-800 bg-neutral-900/40 p-1',
        className,
      )}
      {...props}
    />
  )
}

interface TabsTriggerProps extends Omit<ComponentProps<'button'>, 'value'> {
  value: string
  children?: ReactNode
}

export function TabsTrigger({
  value,
  className,
  onClick,
  children,
  ...props
}: TabsTriggerProps) {
  const tabs = useTabs()
  const active = tabs.value === value

  function handleClick(event: MouseEvent<HTMLButtonElement>) {
    tabs.onValueChange(value)
    onClick?.(event)
  }

  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      data-state={active ? 'active' : 'inactive'}
      onClick={handleClick}
      className={cn(
        'inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors outline-none focus-visible:ring-2 focus-visible:ring-neutral-500 disabled:pointer-events-none disabled:opacity-50',
        active
          ? 'bg-neutral-800 text-neutral-100'
          : 'text-neutral-500 hover:text-neutral-300',
        className,
      )}
      {...props}
    >
      {children}
    </button>
  )
}

interface TabsContentProps extends ComponentProps<'div'> {
  value: string
}

export function TabsContent({
  value,
  className,
  ...props
}: TabsContentProps) {
  const tabs = useTabs()
  const id = useId()
  if (tabs.value !== value) return null
  return (
    <div
      role="tabpanel"
      id={id}
      className={cn(className)}
      {...props}
    />
  )
}
