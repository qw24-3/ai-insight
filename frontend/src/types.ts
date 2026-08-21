export interface TrendPoint {
  date: string
  quantity: number
  revenue: number
  order_count: number
}

export interface ProductListItem {
  id: number
  sku: string
  name: string
  category: string
  price: number
  inventory: number
  status: string
}

export interface ProductListResponse {
  items: ProductListItem[]
  total: number
  page: number
  page_size: number
}

export interface Review {
  id: number
  content: string
  rating: number
  reviewed_at: string
}

export interface ProductDetail extends ProductListItem {
  listed_at: string
  sales_summary_30d: { quantity: number; revenue: number; order_count: number }
  average_rating: number | null
  review_count: number
  sales_trend: TrendPoint[]
  recent_reviews: Review[]
}

export interface ReviewAnalysis {
  positive_points: string[]
  negative_points: string[]
  common_issues: string[]
  sentiment: '积极' | '中性' | '消极'
  suggestions: string[]
}

export interface KnowledgeSource {
  document_name: string
  chunk_index: number
  excerpt: string
  score: number
}

export interface KnowledgeAnswer {
  answer: string
  sources: KnowledgeSource[]
}

export interface KnowledgeDocument {
  id: number
  name: string
  size_bytes: number
  uploaded_at: string
}

export interface DataAssistantAnswer {
  answer: string
  tools_used: string[]
}

export type ImportKind = 'products' | 'orders' | 'reviews'

export interface ImportSheetPreview {
  name: string
  kind: ImportKind
  total_rows: number
  mapping: Array<{ source: string; target: string }>
  sample_rows: Array<Record<string, string>>
  warnings: string[]
}

export interface DataImportPreview {
  filename: string
  sheets: ImportSheetPreview[]
  summary: Record<ImportKind, number>
  warnings: string[]
}

export interface DataImportResult {
  message: string
  products: number
  sales_records: number
  reviews: number
  skipped_orders: number
}

export interface DashboardData {
  metrics: { product_count: number; total_revenue: number; total_orders: number; inventory: number }
  sales_trend: TrendPoint[]
  top_products: Array<{ id: number; sku: string; name: string; quantity: number; revenue: number }>
  declining_products: Array<{ id: number; sku: string; name: string; recent_quantity: number; previous_quantity: number; decline_rate: number }>
  high_negative_rate_products: Array<{ id: number; sku: string; name: string; review_count: number; negative_rate: number }>
}
