import { apiDelete, apiGet, apiPatch, apiPost, apiUpload } from './client'
import type {
  ChunkRecord,
  CleanPreview,
  DocumentBatchResult,
  DocumentDetailRecord,
  DocumentRecord,
  DocumentVersionRecord,
  ProcessDocumentResult,
} from './types'

export async function listDocuments(kbId: string, signal?: AbortSignal): Promise<DocumentRecord[]> {
  return apiGet<DocumentRecord[]>(`/kbs/${kbId}/documents`, signal)
}

export async function getDocument(
  documentId: string,
  signal?: AbortSignal,
): Promise<DocumentDetailRecord> {
  return apiGet<DocumentDetailRecord>(`/documents/${documentId}`, signal)
}

export async function uploadDocument(kbId: string, file: File): Promise<DocumentRecord> {
  const formData = new FormData()
  formData.append('file', file)
  return apiUpload<DocumentRecord>(`/kbs/${kbId}/documents`, formData)
}

/** 多文件 / 文件夹 / zip 批量上传；zip 由服务端解压。 */
export async function uploadDocumentsBatch(
  kbId: string,
  files: File[],
): Promise<DocumentBatchResult> {
  const chunkSize = 50
  const merged: DocumentBatchResult = {
    files: 0,
    created: 0,
    duplicates: 0,
    failed: 0,
    documents: [],
    results: [],
  }
  for (let start = 0; start < files.length; start += chunkSize) {
    const formData = new FormData()
    for (const file of files.slice(start, start + chunkSize)) {
      formData.append('files', file, file.webkitRelativePath || file.name)
    }
    const result = await apiUpload<DocumentBatchResult>(`/kbs/${kbId}/documents/batch`, formData)
    merged.files += result.files
    merged.created += result.created
    merged.duplicates += result.duplicates
    merged.failed += result.failed
    merged.documents.push(...result.documents)
    merged.results.push(...result.results)
  }
  return merged
}

export async function processDocument(
  documentId: string,
): Promise<ProcessDocumentResult> {
  return apiPost<ProcessDocumentResult>(`/documents/${documentId}/process`)
}

export async function listDocumentVersions(
  documentId: string,
  signal?: AbortSignal,
): Promise<DocumentVersionRecord[]> {
  return apiGet<DocumentVersionRecord[]>(`/documents/${documentId}/versions`, signal)
}

export async function deleteDocument(documentId: string): Promise<void> {
  return apiDelete(`/documents/${documentId}`)
}

export async function listChunks(
  documentId: string,
  signal?: AbortSignal,
): Promise<ChunkRecord[]> {
  return apiGet<ChunkRecord[]>(`/documents/${documentId}/chunks`, signal)
}

export async function patchChunk(
  chunkId: string,
  input: { content?: string; meta?: Record<string, unknown> },
): Promise<ChunkRecord> {
  return apiPatch<ChunkRecord>(`/chunks/${chunkId}`, input)
}

export async function deleteChunk(chunkId: string): Promise<void> {
  return apiDelete(`/chunks/${chunkId}`)
}

export async function getCleanPreview(
  documentId: string,
  signal?: AbortSignal,
): Promise<CleanPreview> {
  return apiGet<CleanPreview>(`/documents/${documentId}/clean-preview`, signal)
}
