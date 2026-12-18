import { useCallback, useEffect, useRef, useState, type DragEvent } from 'react'
import type { PendingAttachment } from '@/api/attachments'
import { collectDroppedFiles, hasFileDrag } from '@/lib/attachments'

export interface DroppedFilesInfo {
  truncated: boolean
  skippedLarge: string[]
}

interface UseFileDropOptions {
  disabled?: boolean
  onFiles: (items: PendingAttachment[], info: DroppedFilesInfo) => void
}

/**
 * 让任意容器支持拖入文件 / 文件夹。
 * 把返回的 dropProps 展开到目标元素上，并在容器内渲染 FileDropOverlay。
 */
export function useFileDrop({ disabled = false, onFiles }: UseFileDropOptions) {
  const [dragActive, setDragActive] = useState(false)
  const [dropping, setDropping] = useState(false)
  const depthRef = useRef(0)
  const disabledRef = useRef(disabled)
  disabledRef.current = disabled
  const onFilesRef = useRef(onFiles)
  onFilesRef.current = onFiles

  useEffect(() => {
    if (!disabled) return
    depthRef.current = 0
    setDragActive(false)
  }, [disabled])

  // 文件拖到页面其他区域时阻止浏览器直接打开文件（只拦截文件拖拽，不影响文本拖拽）
  useEffect(() => {
    function preventFileNavigation(event: globalThis.DragEvent) {
      if (!hasFileDrag(event.dataTransfer)) return
      event.preventDefault()
    }
    window.addEventListener('dragover', preventFileNavigation)
    window.addEventListener('drop', preventFileNavigation)
    return () => {
      window.removeEventListener('dragover', preventFileNavigation)
      window.removeEventListener('drop', preventFileNavigation)
    }
  }, [])

  const onDragEnter = useCallback((event: DragEvent<HTMLElement>) => {
    if (disabledRef.current || !hasFileDrag(event.dataTransfer)) return
    event.preventDefault()
    depthRef.current += 1
    setDragActive(true)
  }, [])

  const onDragOver = useCallback((event: DragEvent<HTMLElement>) => {
    if (disabledRef.current || !hasFileDrag(event.dataTransfer)) return
    event.preventDefault()
    event.dataTransfer.dropEffect = 'copy'
  }, [])

  const onDragLeave = useCallback((event: DragEvent<HTMLElement>) => {
    if (disabledRef.current) return
    if (depthRef.current === 0) return
    event.preventDefault()
    depthRef.current -= 1
    if (depthRef.current <= 0) {
      depthRef.current = 0
      setDragActive(false)
    }
  }, [])

  const onDrop = useCallback((event: DragEvent<HTMLElement>) => {
    if (disabledRef.current || !hasFileDrag(event.dataTransfer)) return
    event.preventDefault()
    event.stopPropagation()
    depthRef.current = 0
    setDragActive(false)
    const dataTransfer = event.dataTransfer
    setDropping(true)
    void collectDroppedFiles(dataTransfer)
      .then((result) => {
        onFilesRef.current(result.items, {
          truncated: result.truncated,
          skippedLarge: result.skippedLarge,
        })
      })
      .catch(() => {
        onFilesRef.current([], { truncated: false, skippedLarge: [] })
      })
      .finally(() => setDropping(false))
  }, [])

  return {
    dragActive,
    dropping,
    dropProps: { onDragEnter, onDragOver, onDragLeave, onDrop },
  }
}
