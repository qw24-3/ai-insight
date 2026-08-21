import type { DashboardData, DataAssistantAnswer, DataImportPreview, DataImportResult, KnowledgeAnswer, KnowledgeDocument, ProductDetail, ProductListResponse, ReviewAnalysis } from './types'

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000/api'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, init)
  if (!response.ok) {
    const body = await response.json().catch(() => null) as { detail?: string } | null
    throw new Error(body?.detail ?? '请求失败，请确认后端服务是否已启动。')
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export const api = {
  dashboard: () => request<DashboardData>('/dashboard'),
  categories: () => request<string[]>('/categories'),
  products: (params: { keyword?: string; category?: string; page: number; pageSize: number }) => {
    const search = new URLSearchParams({ page: String(params.page), page_size: String(params.pageSize) })
    if (params.keyword) search.set('keyword', params.keyword)
    if (params.category) search.set('category', params.category)
    return request<ProductListResponse>(`/products?${search.toString()}`)
  },
  product: (id: number) => request<ProductDetail>(`/products/${id}`),
  analyzeReviews: (id: number) => request<ReviewAnalysis>(`/products/${id}/review-analysis`, { method: 'POST' }),
  queryKnowledge: (question: string) => request<KnowledgeAnswer>('/knowledge/query', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question }) }),
  knowledgeDocuments: () => request<KnowledgeDocument[]>('/knowledge/documents'),
  uploadKnowledgeDocument: (file: File) => {
    const formData = new FormData()
    formData.append('file', file)
    return request<KnowledgeDocument>('/knowledge/documents', { method: 'POST', body: formData })
  },
  deleteKnowledgeDocument: (id: number) => request<void>(`/knowledge/documents/${id}`, { method: 'DELETE' }),
  askDataAssistant: (question: string) => request<DataAssistantAnswer>('/assistant/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question }) }),
  previewImport: (file: File, importType: string) => {
    const formData = new FormData()
    formData.append('file', file)
    formData.append('import_type', importType)
    return request<DataImportPreview>('/data-import/preview', { method: 'POST', body: formData })
  },
  commitImport: (file: File, importType: string) => {
    const formData = new FormData()
    formData.append('file', file)
    formData.append('import_type', importType)
    formData.append('replace_existing', 'true')
    return request<DataImportResult>('/data-import/commit', { method: 'POST', body: formData })
  },
}
