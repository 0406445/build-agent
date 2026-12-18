const dateTimeFormatter = new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

const timeFormatter = new Intl.DateTimeFormat('zh-CN', {
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

const timeWithSecondsFormatter = new Intl.DateTimeFormat('zh-CN', {
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hourCycle: 'h23',
})

const shortDateTimeFormatter = new Intl.DateTimeFormat('zh-CN', {
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})

/** 格式化后端返回的 ISO-8601 时间；无法解析时原样返回。 */
export function formatDateTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return dateTimeFormatter.format(date)
}

/** 聊天消息时间：当天只显示 HH:mm，跨天显示 MM/DD HH:mm；可要求显示秒。 */
export function formatMessageTime(
  value?: string | null,
  options?: { seconds?: boolean },
): string {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const now = new Date()
  const sameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate()
  if (options?.seconds) {
    if (!sameDay) {
      const day = shortDateTimeFormatter.format(date)
      return `${day}:${String(date.getSeconds()).padStart(2, '0')}`
    }
    return timeWithSecondsFormatter.format(date)
  }
  return (sameDay ? timeFormatter : shortDateTimeFormatter).format(date)
}

/** 格式化构建耗时（毫秒）。 */
export function formatDuration(ms: number | null): string {
  if (ms === null) return '—'
  return `${ms} ms`
}
