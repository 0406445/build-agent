const dateTimeFormatter = new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric',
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

/** 格式化构建耗时（毫秒）。 */
export function formatDuration(ms: number | null): string {
  if (ms === null) return '—'
  return `${ms} ms`
}
