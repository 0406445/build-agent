import type { ComponentProps } from 'react'
import { cn } from '@/lib/utils'

const CHEVRON_ICON =
  "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23737373' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E\")"

export function Select({
  className,
  style,
  ...props
}: ComponentProps<'select'>) {
  return (
    <select
      style={{
        backgroundImage: CHEVRON_ICON,
        backgroundRepeat: 'no-repeat',
        backgroundPosition: 'right 0.5rem center',
        backgroundSize: '0.875rem',
        ...style,
      }}
      className={cn(
        'flex h-9 w-full appearance-none rounded-md border border-neutral-800 bg-neutral-950/60 py-1 pl-3 pr-8 text-sm text-neutral-100 shadow-sm outline-none transition-colors focus-visible:border-neutral-600 focus-visible:ring-2 focus-visible:ring-neutral-800 disabled:cursor-not-allowed disabled:opacity-50',
        className,
      )}
      {...props}
    />
  )
}
