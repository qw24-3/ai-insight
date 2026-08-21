from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.config import FRONTEND_ORIGIN
from app.database import get_db
from app.models import Product
from app.schemas import DataAssistantAnswer, DataAssistantQuestion, DataImportPreview, DataImportResult, DataToolRequest, KnowledgeAnswer, KnowledgeDocumentItem, KnowledgeQuery, KnowledgeSource, ProductDetail, ProductListItem, ProductListResponse, ReviewAnalysis
from app.services.analytics import dashboard_data, product_detail_data
from app.services.data_assistant import DataAssistantError, answer_data_question
from app.services.data_import import DataImportError, commit_data_import, preview_data_import
from app.services.data_tools import DataToolError, TOOL_DEFINITIONS, execute_data_tool
from app.services.knowledge_base import KnowledgeBaseError, answer_knowledge_question, delete_uploaded_document, list_uploaded_documents, upload_knowledge_document
from app.services.review_analysis import ReviewAnalysisError, analyze_reviews

app = FastAPI(title="AI Insight API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=[FRONTEND_ORIGIN], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
DbSession = Annotated[Session, Depends(get_db)]


@app.get("/api/health")
def health_check():
    return {"status": "ok"}


@app.get("/api/dashboard")
def get_dashboard(db: DbSession):
    return dashboard_data(db)


@app.get("/api/categories")
def get_categories(db: DbSession):
    return db.scalars(select(Product.category).distinct().order_by(Product.category)).all()


@app.get("/api/products", response_model=ProductListResponse)
def get_products(db: DbSession, keyword: str | None = Query(default=None, max_length=100), category: str | None = Query(default=None, max_length=60), page: int = Query(default=1, ge=1), page_size: int = Query(default=10, ge=1, le=50)):
    query = select(Product)
    if keyword:
        pattern = f"%{keyword.strip()}%"
        query = query.where(or_(Product.name.ilike(pattern), Product.sku.ilike(pattern)))
    if category:
        query = query.where(Product.category == category)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    products = db.scalars(query.order_by(Product.id).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [ProductListItem(id=p.id, sku=p.sku, name=p.name, category=p.category, price=float(p.price), inventory=p.inventory, status=p.status) for p in products], "total": total, "page": page, "page_size": page_size}


@app.get("/api/products/{product_id}", response_model=ProductDetail)
def get_product(product_id: int, db: DbSession):
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="未找到该商品")
    return product_detail_data(db, product)


@app.post("/api/products/{product_id}/review-analysis", response_model=ReviewAnalysis)
def get_review_analysis(product_id: int, db: DbSession):
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="未找到该商品")
    try:
        return analyze_reviews(db, product)
    except ReviewAnalysisError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@app.post("/api/knowledge/query", response_model=KnowledgeAnswer)
def query_knowledge_base(payload: KnowledgeQuery, db: DbSession):
    try:
        answer, sources = answer_knowledge_question(db, payload.question)
        return {
            "answer": answer,
            "sources": [KnowledgeSource(document_name=item.document_name, chunk_index=item.chunk_index, excerpt=item.content[:240], score=item.score) for item in sources],
        }
    except KnowledgeBaseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@app.get("/api/knowledge/documents", response_model=list[KnowledgeDocumentItem])
def get_uploaded_knowledge_documents(db: DbSession):
    return list_uploaded_documents(db)


@app.post("/api/knowledge/documents", response_model=KnowledgeDocumentItem, status_code=201)
async def upload_knowledge_file(db: DbSession, file: UploadFile = File(...)):
    try:
        return upload_knowledge_document(db, file.filename, await file.read())
    except KnowledgeBaseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@app.delete("/api/knowledge/documents/{document_id}", status_code=204)
def remove_uploaded_knowledge_document(document_id: int, db: DbSession):
    try:
        delete_uploaded_document(db, document_id)
    except KnowledgeBaseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@app.get("/api/data-tools")
def get_data_tools():
    """Expose the OpenAI Compatible schemas that Phase 5 will pass to the LLM."""
    return TOOL_DEFINITIONS


@app.post("/api/data-tools/{tool_name}")
def run_data_tool(tool_name: str, payload: DataToolRequest, db: DbSession):
    try:
        return execute_data_tool(db, tool_name, payload.arguments)
    except DataToolError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@app.post("/api/assistant/chat", response_model=DataAssistantAnswer)
def chat_with_data_assistant(payload: DataAssistantQuestion, db: DbSession):
    try:
        return answer_data_question(db, payload.question)
    except DataAssistantError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@app.post("/api/data-import/preview", response_model=DataImportPreview)
async def preview_import_file(file: UploadFile = File(...), import_type: str = Form("auto")):
    try:
        return preview_data_import(file.filename or "", await file.read(), import_type)
    except DataImportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@app.post("/api/data-import/commit", response_model=DataImportResult)
async def commit_import_file(db: DbSession, file: UploadFile = File(...), import_type: str = Form("auto"), replace_existing: bool = Form(False)):
    if not replace_existing:
        raise HTTPException(status_code=400, detail="请先勾选确认：该操作会替换当前本地商品、销售和评论数据。")
    try:
        return commit_data_import(db, file.filename or "", await file.read(), import_type)
    except DataImportError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
