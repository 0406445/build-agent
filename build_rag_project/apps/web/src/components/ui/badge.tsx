import { cva, type VariantProps } from 'class-variance-authority'
import type { ComponentProps } from 'react'
import { cn } from '@/lib/utils'

const badgeVariants = cva(
  'inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium transition-colors',
  {
    variants: {
      variant: {
        default: 'border-transparent bg-neutral-100 text-neutral-950',
        secondary: 'border-transparent bg-neutral-100 dark:bg-neutral-800 text-neutral-700 dark:text-neutral-300',
        outline: 'border-neutral-300 dark:border-neutral-700 text-neutral-700 dark:text-neutral-300',
        accent: 'border-emerald-200/70 dark:border-emerald-900/70 bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300',
        success: 'border-emerald-200/60 dark:border-emerald-900/60 bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300',
        warning: 'border-amber-200/60 dark:border-amber-900/60 bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300',
        info: 'border-sky-200/60 dark:border-sky-900/60 bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300',
        destructive: 'border-red-200/60 dark:border-red-900/60 bg-red-50 dark:bg-red-950/60 text-red-700 dark:text-red-300',
      },
    },
    defaultVariants: {
      variant: 'default',
    },
  },
)

export type BadgeProps = ComponentProps<'span'> & VariantProps<typeof badgeVariants>

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />
}

export { badgeVariants }
