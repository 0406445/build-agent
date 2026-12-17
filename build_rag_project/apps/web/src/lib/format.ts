const dateTimeFormatter = new Intl.DateTimeFormat('zh-CN', {
  dateStyle: 'medium',
  timeStyle: 'short',
})

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return dateTimeFormatter.format(date)
}

export function formatShortId(value: string, tail = 6): string {
  if (value.length <= tail) return value
  return value.slice(-tail)
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return '—'
  if (bytes < 1024) return `${bytes} B`
  const units = ['KB', 'MB', 'GB']
  let size = bytes / 1024
  let unit = units[0]
  for (let i = 1; i < units.length && size >= 1024; i += 1) {
    size /= 1024
    unit = units[i]
  }
  return `${size.toFixed(size >= 10 ? 0 : 1)} ${unit}`
}

export function formatScore(score: number): string {
  if (!Number.isFinite(score)) return '—'
  return score.toFixed(4)
}

/** 美元成本；极小值保留更多小数，避免显示成 $0.000000。 */
export function formatCost(cost: number | undefined): string {
  if (typeof cost !== 'number' || !Number.isFinite(cost)) return '—'
  if (cost === 0) return '$0'
  if (cost < 0.000001) return `$${cost.toFixed(8)}`
  return `$${cost.toFixed(6)}`
}

/** 把未知值安全地转成可展示文本。 */
export function stringifyValue(value: unknown): string {
  if (typeof value === 'string') return value
  if (value === null) return 'null'
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

/** 编辑标注值：优先按 JSON 解析，失败时保留原始字符串。 */
export function parseEditedValue(input: string): unknown {
  const trimmed = input.trim()
  if (!trimmed) return ''
  try {
    return JSON.parse(trimmed) as unknown
  } catch {
    return input
  }
}
