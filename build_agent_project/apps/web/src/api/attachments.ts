import { BASE, ApiClientError, getApiToken } from './client'

export interface UploadedAttachmentFile {
  path: string
  size: number
  text: boolean
  content_type: string
}

export interface UploadedAttachment {
  id: string
  agent_id: string
  created_at: string
  files: UploadedAttachmentFile[]
}

export interface PendingAttachment {
  file: File
  path: string
}

export async function uploadAttachments(
  agentId: string,
  pending: PendingAttachment[],
): Promise<UploadedAttachment> {
  if (pending.length === 0) {
    throw new Error('没有选择文件')
  }
  const form = new FormData()
  for (const item of pending) {
    form.append('files', item.file, item.file.name)
  }
  form.append('paths', JSON.stringify(pending.map((item) => item.path)))

  const headers = new Headers()
  const token = getApiToken()
  if (token) headers.set('X-API-Key', token)

  const response = await fetch(
    `${BASE}/agents/${encodeURIComponent(agentId)}/attachments`,
    { method: 'POST', headers, body: form },
  )
  const text = await response.text()
  let payload: unknown = null
  try {
    payload = text ? JSON.parse(text) : null
  } catch {
    payload = null
  }
  if (!response.ok) {
    const error =
      payload && typeof payload === 'object' && 'error' in payload
        ? (payload as { error?: { code?: string; message?: string } }).error
        : null
    throw new ApiClientError(error?.message ?? '附件上传失败', {
      status: response.status,
      code: (error?.code as ApiClientError['code']) ?? 'VALIDATION_ERROR',
    })
  }
  return payload as UploadedAttachment
}
