import type { ComponentProps } from 'react'
import { cn } from '@/lib/utils'

export function Input({
  className,
  type = 'text',
  ...props
}: ComponentProps<'input'>) {
  return (
    <input
      type={type}
      className={cn(
        'flex h-9 w-full rounded-md border border-neutral-800 bg-neutral-950/60 px-3 py-1 text-sm text-neutral-100 shadow-sm outline-none transition-colors placeholder:text-neutral-600 focus-visible:border-neutral-600 focus-visible:ring-2 focus-visible:ring-neutral-800 disabled:cursor-not-allowed disabled:opacity-50',
        className,
      )}
      {...props}
    />
  )
}
