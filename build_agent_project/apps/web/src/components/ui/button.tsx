import {
  cloneElement,
  isValidElement,
  type ComponentProps,
  type ReactElement,
} from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

const buttonVariants = cva(
  'inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-md text-sm font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-neutral-500 focus-visible:ring-offset-2 focus-visible:ring-offset-neutral-950 disabled:pointer-events-none disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:shrink-0',
  {
    variants: {
      variant: {
        default: 'bg-neutral-100 text-neutral-950 hover:bg-neutral-300',
        secondary: 'bg-neutral-800 text-neutral-100 hover:bg-neutral-700',
        outline:
          'border border-neutral-700 bg-transparent text-neutral-200 hover:bg-neutral-800',
        ghost: 'text-neutral-400 hover:bg-neutral-800 hover:text-neutral-100',
        destructive: 'bg-red-600 text-white hover:bg-red-500',
        link: 'text-neutral-100 underline-offset-4 hover:underline',
      },
      size: {
        default: 'h-9 px-4 py-2',
        sm: 'h-8 rounded-md px-3 text-xs',
        lg: 'h-10 rounded-md px-6',
        icon: 'size-9',
        'icon-sm': 'size-8',
        'icon-xs': 'size-6 rounded',
      },
    },
    defaultVariants: {
      variant: 'default',
      size: 'default',
    },
  },
)

export type ButtonProps = ComponentProps<'button'> &
  VariantProps<typeof buttonVariants> & {
    asChild?: boolean
  }

export function Button({
  className,
  variant,
  size,
  type = 'button',
  asChild = false,
  children,
  ...props
}: ButtonProps) {
  const classes = cn(buttonVariants({ variant, size }), className)

  if (asChild && isValidElement(children)) {
    const child = children as ReactElement<{ className?: string }>
    return cloneElement(child, {
      ...props,
      className: cn(classes, child.props.className),
    } as Record<string, unknown>)
  }

  return (
    <button type={type} className={classes} {...props}>
      {children}
    </button>
  )
}

export { buttonVariants }
