import type { ComponentProps } from 'react'
import { Check } from 'lucide-react'
import { cn } from '@/lib/utils'

export type CheckboxProps = Omit<ComponentProps<'input'>, 'type'>

export function Checkbox({ className, ...props }: CheckboxProps) {
  return (
    <span
      className={cn(
        'relative inline-flex size-3.5 shrink-0 items-center justify-center align-middle',
        className,
      )}
    >
      <input
        type="checkbox"
        className="peer size-full cursor-pointer appearance-none rounded-[4px] border border-neutral-600 bg-neutral-950 transition-colors checked:border-neutral-100 checked:bg-neutral-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neutral-500 disabled:cursor-not-allowed disabled:opacity-50"
        {...props}
      />
      <Check
        strokeWidth={3}
        className="pointer-events-none absolute size-2.5 text-neutral-950 opacity-0 transition-opacity peer-checked:opacity-100"
      />
    </span>
  )
}
