from datetime import date, datetime
from typing import Any, Literal
from pydantic import BaseModel, Field


class ProductListItem(BaseModel):
    id: int
    sku: str
    name: str
    category: str
    price: float
    inventory: int
    status: str


class ProductListResponse(BaseModel):
    items: list[ProductListItem]
    total: int
    page: int
    page_size: int


class TrendPoint(BaseModel):
    date: date
    quantity: int
    revenue: float
    order_count: int


class RecentReview(BaseModel):
    id: int
    content: str
    rating: int = Field(ge=1, le=5)
    reviewed_at: datetime


class ProductDetail(ProductListItem):
    listed_at: date
    sales_summary_30d: dict[str, float | int]
    average_rating: float | None
    review_count: int
    sales_trend: list[TrendPoint]
    recent_reviews: list[RecentReview]


class ReviewAnalysis(BaseModel):
    """Structured LLM output for product review analysis."""

    positive_points: list[str] = Field(description="用户明确提及的主要好评点")
    negative_points: list[str] = Field(description="用户明确提及的主要差评点")
    common_issues: list[str] = Field(description="重复出现、值得关注的问题")
    sentiment: Literal["积极", "中性", "消极"] = Field(description="评论整体情绪")
    suggestions: list[str] = Field(description="基于评论证据给出的可执行改进建议")


class KnowledgeQuery(BaseModel):
    question: str = Field(min_length=2, max_length=500)


class KnowledgeSource(BaseModel):
    document_name: str
    chunk_index: int
    excerpt: str
    score: float


class KnowledgeAnswer(BaseModel):
    answer: str
    sources: list[KnowledgeSource]


class KnowledgeDocumentItem(BaseModel):
    id: int
    name: str
    size_bytes: int
    uploaded_at: datetime


class DataToolRequest(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)


class DataAssistantQuestion(BaseModel):
    question: str = Field(min_length=2, max_length=500)


class DataAssistantAnswer(BaseModel):
    answer: str
    tools_used: list[str]


class ImportFieldMapping(BaseModel):
    source: str
    target: str


class ImportSheetPreview(BaseModel):
    name: str
    kind: Literal["products", "orders", "reviews"]
    total_rows: int
    mapping: list[ImportFieldMapping]
    sample_rows: list[dict[str, str]]
    warnings: list[str]


class DataImportPreview(BaseModel):
    filename: str
    sheets: list[ImportSheetPreview]
    summary: dict[str, int]
    warnings: list[str]


class DataImportResult(BaseModel):
    message: str
    products: int
    sales_records: int
    reviews: int
    skipped_orders: int
