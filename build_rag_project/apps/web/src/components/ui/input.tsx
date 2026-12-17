import type { ComponentProps } from 'react'
import { cn } from '@/lib/utils'

export function Input({ className, type = 'text', ...props }: ComponentProps<'input'>) {
  return (
    <input
      type={type}
      className={cn(
        'flex h-9 w-full rounded-md border border-neutral-200 dark:border-neutral-800 bg-white dark:bg-neutral-950/70 px-3 py-1 text-sm text-neutral-900 dark:text-neutral-100 shadow-sm outline-none transition-colors placeholder:text-neutral-500 dark:placeholder:text-neutral-600 focus-visible:border-emerald-300 dark:focus-visible:border-emerald-700 focus-visible:ring-2 focus-visible:ring-emerald-200/50 dark:focus-visible:ring-emerald-900/50 disabled:cursor-not-allowed disabled:opacity-50',
        className,
      )}
      {...props}
    />
  )
}
