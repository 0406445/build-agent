import { cva, type VariantProps } from 'class-variance-authority'
import type { ComponentProps } from 'react'
import { cn } from '@/lib/utils'

const badgeVariants = cva(
  'inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium transition-colors',
  {
    variants: {
      variant: {
        default: 'border-transparent bg-neutral-100 text-neutral-950',
        secondary: 'border-transparent bg-neutral-800 text-neutral-300',
        outline: 'border-neutral-700 text-neutral-300',
        success: 'border-emerald-900/60 bg-emerald-950/60 text-emerald-300',
        warning: 'border-amber-900/60 bg-amber-950/60 text-amber-300',
        destructive: 'border-red-900/60 bg-red-950/60 text-red-300',
      },
    },
    defaultVariants: {
      variant: 'default',
    },
  },
)

export type BadgeProps = ComponentProps<'span'> &
  VariantProps<typeof badgeVariants>

export function Badge({ className, variant, ...props }: BadgeProps) {
  return (
    <span className={cn(badgeVariants({ variant }), className)} {...props} />
  )
}

export { badgeVariants }
