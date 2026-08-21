"""Small, local RAG pipeline for the Phase 3 enterprise knowledge base."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from math import log, sqrt
from pathlib import Path
import re
from uuid import uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL
from app.database import Base
from app.models import KnowledgeChunk, KnowledgeDocument, UploadedKnowledgeFile

DOCUMENTS_DIR = Path(__file__).resolve().parent.parent / "knowledge_base" / "documents"
UPLOADS_DIR = Path(__file__).resolve().parent.parent / "knowledge_base" / "uploads"
CHUNK_SIZE = 360
CHUNK_OVERLAP = 50
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_UPLOAD_SUFFIXES = {".pdf", ".docx", ".txt", ".md"}


class KnowledgeBaseError(Exception):
    def __init__(self, detail: str, status_code: int = 502):
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


@dataclass
class RetrievedChunk:
    document_name: str
    chunk_index: int
    content: str
    score: float


@dataclass
class UploadedDocument:
    id: int
    name: str
    size_bytes: int
    uploaded_at: object


def _split_text(text: str) -> list[str]:
    normalized = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(normalized) <= CHUNK_SIZE:
        return [normalized]
    chunks, start = [], 0
    while start < len(normalized):
        end = min(start + CHUNK_SIZE, len(normalized))
        if end < len(normalized):
            boundary = normalized.rfind("\n", start, end)
            if boundary > start + CHUNK_SIZE // 2:
                end = boundary
        chunks.append(normalized[start:end].strip())
        if end == len(normalized):
            break
        start = end - CHUNK_OVERLAP
    return [chunk for chunk in chunks if chunk]


def sync_knowledge_base(db: Session) -> None:
    """Store source documents and their chunks in SQLite; safe to run before each retrieval."""
    Base.metadata.create_all(bind=db.get_bind())
    for path in DOCUMENTS_DIR.glob("*.md"):
        content = path.read_text(encoding="utf-8").strip()
        content_hash = sha256(content.encode("utf-8")).hexdigest()
        existing = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.name == path.name))
        if existing and existing.content_hash == content_hash:
            continue
        if existing:
            db.delete(existing)
            db.flush()
        document = KnowledgeDocument(name=path.name, content_hash=content_hash, content=content)
        db.add(document)
        db.flush()
        for index, chunk in enumerate(_split_text(content)):
            db.add(KnowledgeChunk(document_id=document.id, chunk_index=index, content=chunk))
    db.commit()


def _read_text_file(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise KnowledgeBaseError("文本文件编码无法识别，请使用 UTF-8 或 GBK 编码后重试。", status_code=422)


def _extract_docx(path: Path) -> str:
    try:
        from docx import Document

        document = Document(path)
        paragraphs = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
        tables = ["\n".join(" | ".join(cell.text.strip() for cell in row.cells) for row in table.rows) for table in document.tables]
        return "\n\n".join(part for part in ["\n".join(paragraphs), *tables] if part)
    except Exception as exc:
        raise KnowledgeBaseError("Word 文件无法读取，请确认文件未损坏且为 .docx 格式。", status_code=422) from exc


def _extract_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader

        reader = PdfReader(path)
        pages = []
        for index, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                pages.append(f"[第 {index} 页]\n{text}")
        return "\n\n".join(pages)
    except Exception as exc:
        raise KnowledgeBaseError("PDF 文件无法读取，可能是扫描件、加密文件或文件已损坏。", status_code=422) from exc


def extract_uploaded_content(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".txt", ".md"}:
        return _read_text_file(path).strip()
    if suffix == ".docx":
        return _extract_docx(path).strip()
    if suffix == ".pdf":
        return _extract_pdf(path).strip()
    raise KnowledgeBaseError("仅支持 PDF、Word（.docx）、TXT 和 Markdown（.md）文件。", status_code=415)


def upload_knowledge_document(db: Session, filename: str | None, content: bytes) -> UploadedDocument:
    Base.metadata.create_all(bind=db.get_bind())
    safe_name = Path(filename or "").name.strip()
    suffix = Path(safe_name).suffix.lower()
    if not safe_name or safe_name in {".", ".."}:
        raise KnowledgeBaseError("请选择一个有效的文件。", status_code=422)
    if suffix not in ALLOWED_UPLOAD_SUFFIXES:
        raise KnowledgeBaseError("仅支持 PDF、Word（.docx）、TXT 和 Markdown（.md）文件。", status_code=415)
    if not content:
        raise KnowledgeBaseError("上传的文件为空。", status_code=422)
    if len(content) > MAX_UPLOAD_BYTES:
        raise KnowledgeBaseError("单个文件不能超过 10 MB。", status_code=413)
    duplicate = db.scalar(select(UploadedKnowledgeFile).where(UploadedKnowledgeFile.original_name == safe_name))
    if duplicate:
        raise KnowledgeBaseError("已存在同名文件，请先删除旧文件后再上传。", status_code=409)

    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid4().hex}{suffix}"
    target = UPLOADS_DIR / stored_name
    target.write_bytes(content)
    try:
        extracted = extract_uploaded_content(target)
        if not extracted:
            raise KnowledgeBaseError("未能从文件中提取到文字；扫描版 PDF 请先进行文字识别后再上传。", status_code=422)
        document = KnowledgeDocument(
            name=f"upload:{uuid4().hex}",
            content_hash=sha256(extracted.encode("utf-8")).hexdigest(),
            content=extracted,
        )
        db.add(document)
        db.flush()
        for index, chunk in enumerate(_split_text(extracted)):
            db.add(KnowledgeChunk(document_id=document.id, chunk_index=index, content=chunk))
        uploaded = UploadedKnowledgeFile(
            document_id=document.id,
            original_name=safe_name,
            stored_name=stored_name,
            size_bytes=len(content),
        )
        db.add(uploaded)
        db.commit()
        db.refresh(uploaded)
        return UploadedDocument(id=document.id, name=uploaded.original_name, size_bytes=uploaded.size_bytes, uploaded_at=uploaded.uploaded_at)
    except Exception:
        db.rollback()
        if target.exists():
            target.unlink()
        raise


def list_uploaded_documents(db: Session) -> list[UploadedDocument]:
    Base.metadata.create_all(bind=db.get_bind())
    rows = db.scalars(select(UploadedKnowledgeFile).order_by(UploadedKnowledgeFile.uploaded_at.desc())).all()
    return [UploadedDocument(id=row.document_id, name=row.original_name, size_bytes=row.size_bytes, uploaded_at=row.uploaded_at) for row in rows]


def delete_uploaded_document(db: Session, document_id: int) -> None:
    Base.metadata.create_all(bind=db.get_bind())
    uploaded = db.scalar(select(UploadedKnowledgeFile).where(UploadedKnowledgeFile.document_id == document_id))
    if uploaded is None:
        raise KnowledgeBaseError("未找到该上传文件。", status_code=404)
    stored_path = UPLOADS_DIR / uploaded.stored_name
    document = uploaded.document
    db.delete(document)
    db.commit()
    if stored_path.exists():
        stored_path.unlink()


def _terms(text: str) -> Counter[str]:
    normalized = re.sub(r"\s+", "", text.lower())
    terms = Counter(normalized)
    terms.update(normalized[index:index + 2] for index in range(max(0, len(normalized) - 1)))
    return terms


def retrieve_chunks(db: Session, question: str, limit: int = 3) -> list[RetrievedChunk]:
    sync_knowledge_base(db)
    rows = db.execute(
        select(KnowledgeDocument.name, KnowledgeChunk.chunk_index, KnowledgeChunk.content, UploadedKnowledgeFile.original_name)
        .join(KnowledgeChunk, KnowledgeChunk.document_id == KnowledgeDocument.id)
        .outerjoin(UploadedKnowledgeFile, UploadedKnowledgeFile.document_id == KnowledgeDocument.id)
    ).all()
    if not rows:
        return []
    document_terms = [_terms(row[2]) for row in rows]
    document_frequency = Counter(term for terms in document_terms for term in terms)
    total_documents = len(document_terms)
    idf = {term: log((1 + total_documents) / (1 + frequency)) + 1 for term, frequency in document_frequency.items()}
    query_terms = _terms(question)

    def vector(terms: Counter[str]) -> dict[str, float]:
        return {term: count * idf.get(term, 0) for term, count in terms.items() if term in idf}

    query_vector = vector(query_terms)
    query_norm = sqrt(sum(weight * weight for weight in query_vector.values()))
    if not query_norm:
        return []
    results = []
    for row, terms in zip(rows, document_terms):
        chunk_vector = vector(terms)
        chunk_norm = sqrt(sum(weight * weight for weight in chunk_vector.values()))
        score = sum(query_vector.get(term, 0) * weight for term, weight in chunk_vector.items()) / (query_norm * chunk_norm) if chunk_norm else 0
        if score >= 0.08:
            results.append(RetrievedChunk(document_name=row[3] or row[0], chunk_index=row[1], content=row[2], score=round(score, 3)))
    return sorted(results, key=lambda item: item.score, reverse=True)[:limit]


def answer_knowledge_question(db: Session, question: str) -> tuple[str, list[RetrievedChunk]]:
    chunks = retrieve_chunks(db, question)
    if not chunks:
        return "未在企业知识库中检索到相关政策或说明，建议联系人工客服确认。", []
    if not LLM_API_KEY:
        raise KnowledgeBaseError("尚未配置 LLM_API_KEY，暂时无法生成知识库回答。", status_code=503)
    context = "\n\n".join(f"【来源：{chunk.document_name}】\n{chunk.content}" for chunk in chunks)
    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": "你是企业知识库问答助手。只能依据给定的企业文档回答；如果文档没有说明，明确回答未找到依据。用简洁中文作答，不要编造政策。"},
            {"role": "user", "content": f"企业文档：\n{context}\n\n用户问题：{question}"},
        ],
        "temperature": 0,
        "max_tokens": 500,
    }
    try:
        response = httpx.post(
            f"{LLM_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {LLM_API_KEY}", "Content-Type": "application/json"}, json=payload, timeout=60,
        )
        response.raise_for_status()
        answer = response.json()["choices"][0]["message"]["content"].strip()
        if not answer:
            raise ValueError("empty model response")
    except httpx.HTTPError as exc:
        raise KnowledgeBaseError("调用大模型服务失败，请检查网络、模型配置和 API Key。") from exc
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise KnowledgeBaseError("模型服务返回异常，请稍后重试。") from exc
    return answer, chunks
