import type { PendingAttachment } from '@/api/attachments'

/** 与后端 apps/api/app/services/attachments.py 保持一致的上传限制 */
export const MAX_ATTACHMENT_FILES = 300
export const MAX_ATTACHMENT_FILE_BYTES = 10 * 1024 * 1024
export const MAX_ATTACHMENT_TOTAL_BYTES = 50 * 1024 * 1024

/** 拖入文件夹时忽略的条目，避免把依赖 / 版本库 / 系统文件一起传上去 */
const IGNORED_ENTRY_NAMES = new Set(['.DS_Store', 'Thumbs.db', '.git', 'node_modules'])
/** 递归读取时的硬上限，防止误拖巨大目录卡死页面 */
const HARD_READ_CAP = 1000

const MIME_EXTENSIONS: Record<string, string> = {
  'image/png': 'png',
  'image/jpeg': 'jpg',
  'image/jpg': 'jpg',
  'image/webp': 'webp',
  'image/gif': 'gif',
  'image/bmp': 'bmp',
  'image/svg+xml': 'svg',
}

const GENERIC_CLIPBOARD_NAME = /^(image|blob|clipboard|untitled)(\.[a-z0-9]+)?$/i

export interface DroppedFilesResult {
  items: PendingAttachment[]
  /** 超出文件数或总大小限制，部分文件被丢弃 */
  truncated: boolean
  /** 单个文件超过 10MB 被跳过 */
  skippedLarge: string[]
}

export function hasFileDrag(dataTransfer: DataTransfer | null | undefined): boolean {
  if (!dataTransfer) return false
  const types = dataTransfer.types
  if (!types) return false
  return Array.from(types).includes('Files')
}

/** 合并待发送附件：按「路径 + 大小」去重，并限制最多 300 个 */
export function mergePendingAttachments(
  current: PendingAttachment[],
  incoming: PendingAttachment[],
): PendingAttachment[] {
  if (incoming.length === 0) return current
  const next = [...current]
  const seen = new Set(next.map((item) => `${item.path}:${item.file.size}`))
  for (const item of incoming) {
    if (next.length >= MAX_ATTACHMENT_FILES) break
    const key = `${item.path}:${item.file.size}`
    if (seen.has(key)) continue
    seen.add(key)
    next.push(item)
  }
  return next
}

function fileFromEntry(entry: FileSystemFileEntry): Promise<File | null> {
  return new Promise((resolve) => {
    try {
      entry.file(
        (file) => resolve(file),
        () => resolve(null),
      )
    } catch {
      resolve(null)
    }
  })
}

function readDirectoryEntries(entry: FileSystemDirectoryEntry): Promise<FileSystemEntry[]> {
  return new Promise((resolve) => {
    let reader: FileSystemDirectoryReader
    try {
      reader = entry.createReader()
    } catch {
      resolve([])
      return
    }
    const collected: FileSystemEntry[] = []
    const readBatch = () => {
      try {
        // readEntries 每次最多返回 100 条，必须循环读到空数组为止
        reader.readEntries(
          (batch) => {
            if (batch.length === 0) {
              resolve(collected)
              return
            }
            collected.push(...batch)
            readBatch()
          },
          () => resolve(collected),
        )
      } catch {
        resolve(collected)
      }
    }
    readBatch()
  })
}

interface WalkState {
  items: PendingAttachment[]
  hitCap: boolean
}

async function walkEntry(entry: FileSystemEntry, state: WalkState): Promise<void> {
  if (state.items.length >= HARD_READ_CAP) {
    state.hitCap = true
    return
  }
  if (entry.isFile) {
    const file = await fileFromEntry(entry as FileSystemFileEntry)
    if (!file) return
    const path = entry.fullPath.replace(/^\/+/, '') || file.name
    state.items.push({ file, path })
    return
  }
  if (!entry.isDirectory) return
  const children = await readDirectoryEntries(entry as FileSystemDirectoryEntry)
  children.sort((a, b) => a.name.localeCompare(b.name))
  for (const child of children) {
    if (IGNORED_ENTRY_NAMES.has(child.name)) continue
    await walkEntry(child, state)
    if (state.items.length >= HARD_READ_CAP) {
      state.hitCap = true
      return
    }
  }
}

function finalizePendingFiles(
  candidates: PendingAttachment[],
  hitCap: boolean,
): DroppedFilesResult {
  const result: DroppedFilesResult = {
    items: [],
    truncated: hitCap,
    skippedLarge: [],
  }
  const seen = new Set<string>()
  let total = 0
  for (const item of candidates) {
    const key = `${item.path}:${item.file.size}`
    if (seen.has(key)) continue
    if (item.file.size > MAX_ATTACHMENT_FILE_BYTES) {
      result.skippedLarge.push(item.path)
      continue
    }
    if (
      result.items.length >= MAX_ATTACHMENT_FILES ||
      total + item.file.size > MAX_ATTACHMENT_TOTAL_BYTES
    ) {
      result.truncated = true
      break
    }
    seen.add(key)
    total += item.file.size
    result.items.push(item)
  }
  return result
}

export function droppedFilesNotice(info: {
  skippedLarge: string[]
  truncated: boolean
}): string | null {
  const hints: string[] = []
  if (info.skippedLarge.length > 0) {
    const preview = info.skippedLarge.slice(0, 3).join('、')
    const more =
      info.skippedLarge.length > 3 ? ` 等 ${info.skippedLarge.length} 个` : ''
    hints.push(`已跳过超过 10MB 的文件：${preview}${more}`)
  }
  if (info.truncated) {
    hints.push('附件超出限制（最多 300 个文件 / 50MB），超出部分已忽略')
  }
  return hints.length > 0 ? hints.join('；') : null
}

/**
 * 从 drop 事件的 DataTransfer 里收集文件 / 文件夹。
 * 注意：webkitGetAsEntry 必须在事件回调同步阶段调用，所以这里在第一个 await 之前
 * 就把所有 entry 取出来，之后再异步递归读取文件夹。
 */
export async function collectDroppedFiles(dataTransfer: DataTransfer): Promise<DroppedFilesResult> {
  const entries: FileSystemEntry[] = []
  const looseFiles: File[] = []
  const items = dataTransfer.items ? Array.from(dataTransfer.items) : []
  for (const item of items) {
    if (item.kind !== 'file') continue
    let entry: FileSystemEntry | null = null
    try {
      entry = typeof item.webkitGetAsEntry === 'function' ? item.webkitGetAsEntry() : null
    } catch {
      entry = null
    }
    if (entry) {
      entries.push(entry)
      continue
    }
    const file = item.getAsFile()
    if (file) looseFiles.push(file)
  }
  if (entries.length === 0 && looseFiles.length === 0) {
    looseFiles.push(...Array.from(dataTransfer.files ?? []))
  }

  const state: WalkState = { items: [], hitCap: false }
  for (const entry of entries) {
    if (state.items.length >= HARD_READ_CAP) {
      state.hitCap = true
      break
    }
    await walkEntry(entry, state)
  }
  for (const file of looseFiles) {
    state.items.push({ file, path: file.name })
  }

  return finalizePendingFiles(state.items, state.hitCap)
}

function clipboardFileExtension(file: File): string {
  if (file.type && MIME_EXTENSIONS[file.type]) return MIME_EXTENSIONS[file.type]
  const match = (file.name || '').match(/\.([A-Za-z0-9]{1,8})$/)
  return match ? match[1].toLowerCase() : 'bin'
}

/**
 * 从 paste 事件的 DataTransfer 里同步收集文件 / 图片（例如系统截图）。
 * 必须在事件回调同步阶段调用 getAsFile。
 */
export function collectPastedFiles(dataTransfer: DataTransfer | null | undefined): DroppedFilesResult {
  if (!dataTransfer) {
    return { items: [], truncated: false, skippedLarge: [] }
  }
  const candidates: PendingAttachment[] = []
  const stamp = Date.now()
  let sequence = 0
  const addFile = (file: File) => {
    sequence += 1
    const extension = clipboardFileExtension(file)
    const original = (file.name || '').trim()
    const base =
      original && !GENERIC_CLIPBOARD_NAME.test(original)
        ? original.replace(/\.[^.]+$/, '')
        : `pasted-image-${stamp}-${sequence}`
    candidates.push({ file, path: `${base}.${extension}` })
  }
  const items = dataTransfer.items ? Array.from(dataTransfer.items) : []
  for (const item of items) {
    if (item.kind !== 'file') continue
    const file = item.getAsFile()
    if (file) addFile(file)
  }
  if (candidates.length === 0) {
    for (const file of Array.from(dataTransfer.files ?? [])) addFile(file)
  }
  return finalizePendingFiles(candidates, false)
}
