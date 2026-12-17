import { useRef, type InputHTMLAttributes } from 'react'
import { FolderOpen, Paperclip, X } from 'lucide-react'
import type { PendingAttachment } from '@/api/attachments'
import { cn } from '@/lib/utils'

interface AttachmentPickerProps {
  pending: PendingAttachment[]
  onChange: (pending: PendingAttachment[]) => void
  disabled?: boolean
  className?: string
}

function humanSize(size: number): string {
  if (size >= 1024 * 1024) return `${(size / 1024 / 1024).toFixed(1)} MB`
  if (size >= 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${size} B`
}

export function AttachmentPicker({
  pending,
  onChange,
  disabled,
  className,
}: AttachmentPickerProps) {
  const fileRef = useRef<HTMLInputElement | null>(null)
  const folderRef = useRef<HTMLInputElement | null>(null)

  function addFiles(list: FileList | null) {
    if (!list || list.length === 0) return
    const next = [...pending]
    const seen = new Set(next.map((item) => `${item.path}:${item.file.size}`))
    for (const file of Array.from(list)) {
      const path =
        (file as File & { webkitRelativePath?: string }).webkitRelativePath ||
        file.name
      const key = `${path}:${file.size}`
      if (seen.has(key)) continue
      seen.add(key)
      next.push({ file, path })
    }
    onChange(next.slice(0, 300))
  }

  function remove(index: number) {
    onChange(pending.filter((_, current) => current !== index))
  }

  const total = pending.reduce((sum, item) => sum + item.file.size, 0)

  return (
    <div className={cn('space-y-1.5', className)}>
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          disabled={disabled}
          onClick={() => fileRef.current?.click()}
          className="inline-flex items-center gap-1 rounded-md border border-neutral-800 px-2 py-1 text-[10px] text-neutral-400 transition-colors hover:border-neutral-700 hover:text-neutral-200 disabled:opacity-50"
        >
          <Paperclip className="size-3" />
          文件
        </button>
        <button
          type="button"
          disabled={disabled}
          onClick={() => folderRef.current?.click()}
          className="inline-flex items-center gap-1 rounded-md border border-neutral-800 px-2 py-1 text-[10px] text-neutral-400 transition-colors hover:border-neutral-700 hover:text-neutral-200 disabled:opacity-50"
        >
          <FolderOpen className="size-3" />
          文件夹
        </button>
        {pending.length > 0 ? (
          <span className="text-[10px] text-neutral-600">
            {pending.length} 个 · {humanSize(total)}
          </span>
        ) : null}
        <input
          ref={fileRef}
          type="file"
          multiple
          className="hidden"
          onChange={(event) => {
            addFiles(event.target.files)
            event.target.value = ''
          }}
        />
        <input
          ref={folderRef}
          type="file"
          multiple
          className="hidden"
          {...({
            webkitdirectory: '',
            directory: '',
          } as InputHTMLAttributes<HTMLInputElement>)}
          onChange={(event) => {
            addFiles(event.target.files)
            event.target.value = ''
          }}
        />
      </div>
      {pending.length > 0 ? (
        <div className="flex max-h-24 flex-wrap gap-1 overflow-y-auto">
          {pending.map((item, index) => (
            <span
              key={`${item.path}-${index}`}
              className="inline-flex max-w-full items-center gap-1 rounded border border-neutral-800 bg-neutral-900/60 px-1.5 py-0.5 text-[10px] text-neutral-400"
              title={`${item.path} (${humanSize(item.file.size)})`}
            >
              <span className="max-w-[220px] truncate">{item.path}</span>
              <span className="shrink-0 text-neutral-600">
                {humanSize(item.file.size)}
              </span>
              <button
                type="button"
                disabled={disabled}
                onClick={() => remove(index)}
                className="shrink-0 text-neutral-600 hover:text-red-300 disabled:opacity-50"
                aria-label={`移除 ${item.path}`}
              >
                <X className="size-2.5" />
              </button>
            </span>
          ))}
        </div>
      ) : null}
    </div>
  )
}
