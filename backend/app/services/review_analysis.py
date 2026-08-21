"""OpenAI-compatible structured review analysis service."""
import json
import hashlib

import httpx
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, LLM_STRUCTURED_OUTPUT_MODE
from app.models import Product, Review
from app.schemas import ReviewAnalysis


class ReviewAnalysisError(Exception):
    def __init__(self, detail: str, status_code: int = 502):
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


_analysis_cache: dict[str, ReviewAnalysis] = {}


def _cache_key(product: Product, reviews: list[Review]) -> str:
    review_snapshot = "|".join(f"{review.id}:{review.rating}:{review.reviewed_at.isoformat()}:{review.content}" for review in reviews)
    raw_key = f"{product.id}:{LLM_MODEL}:{LLM_STRUCTURED_OUTPUT_MODE}:{review_snapshot}"
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def _rating_sentiment(reviews: list[Review]) -> str:
    """Keep the high-level sentiment deterministic and grounded in review ratings."""
    ratings = [review.rating for review in reviews]
    negative_rate = sum(rating <= 2 for rating in ratings) / len(ratings)
    positive_rate = sum(rating >= 4 for rating in ratings) / len(ratings)
    if negative_rate >= 0.35:
        return "消极"
    if positive_rate >= 0.60 and negative_rate < 0.15:
        return "积极"
    return "中性"


def _parse_analysis(raw_content: str) -> ReviewAnalysis:
    try:
        content = raw_content.strip()
        if content.startswith("```"):
            content = content.split("\n", 1)[1].rsplit("```", 1)[0].strip()
        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            raise ValueError("analysis response is not an object")
        sentiment_aliases = {"正面": "积极", "positive": "积极", "负面": "消极", "negative": "消极", "neutral": "中性"}
        parsed["sentiment"] = sentiment_aliases.get(str(parsed.get("sentiment", "")).lower(), parsed.get("sentiment"))
        for key in ("positive_points", "negative_points", "common_issues", "suggestions"):
            if isinstance(parsed.get(key), str):
                parsed[key] = [parsed[key]]
        return ReviewAnalysis.model_validate(parsed)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ReviewAnalysisError("模型返回的评论分析格式不正确，请稍后重试。") from exc


def _response_format(mode: str) -> dict:
    if mode == "json_object":
        return {"type": "json_object"}
    if mode == "json_schema":
        return {"type": "json_schema", "json_schema": {"name": "review_analysis", "strict": True, "schema": ReviewAnalysis.model_json_schema()}}
    raise ReviewAnalysisError("LLM_STRUCTURED_OUTPUT_MODE 仅支持 json_schema 或 json_object。", status_code=500)


def analyze_reviews(db: Session, product: Product) -> ReviewAnalysis:
    reviews = db.scalars(
        select(Review).where(Review.product_id == product.id).order_by(Review.reviewed_at.desc()).limit(50)
    ).all()
    if not reviews:
        raise ReviewAnalysisError("该商品暂无评论，无法进行 AI 分析。", status_code=422)
    cache_key = _cache_key(product, reviews)
    if cached_analysis := _analysis_cache.get(cache_key):
        return cached_analysis
    if not LLM_API_KEY:
        raise ReviewAnalysisError("尚未配置 LLM_API_KEY，暂时无法进行 AI 评论分析。", status_code=503)

    review_text = "\n".join(f"- 评分 {review.rating}/5：{review.content}" for review in reviews)
    json_example = json.dumps(
        {"positive_points": ["优点"], "negative_points": ["缺点"], "common_issues": ["问题"], "sentiment": "中性", "suggestions": ["建议"]},
        ensure_ascii=False,
    )
    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": f"你是企业电商评论分析助手。只能依据提供的评论总结，不能编造原因或事实。必须仅返回合法中文 JSON，不要添加 Markdown 或额外文字。JSON 字段及示例：{json_example}"},
            {"role": "user", "content": f"请分析商品“{product.name}”（{product.sku}）的近期用户评论。\n\n评论：\n{review_text}"},
        ],
        "temperature": 0,
        "max_tokens": 800,
        "response_format": _response_format(LLM_STRUCTURED_OUTPUT_MODE),
    }
    for attempt in range(2):
        try:
            response = httpx.post(
                f"{LLM_BASE_URL}/chat/completions",
                headers={"Authorization": f"Bearer {LLM_API_KEY}", "Content-Type": "application/json"}, json=payload, timeout=60,
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
        except httpx.HTTPError as exc:
            raise ReviewAnalysisError("调用大模型服务失败，请检查网络、模型配置和 API Key。") from exc
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise ReviewAnalysisError("模型服务返回异常，请稍后重试。") from exc
        try:
            analysis = _parse_analysis(content)
            stable_analysis = analysis.model_copy(update={"sentiment": _rating_sentiment(reviews)})
            _analysis_cache[cache_key] = stable_analysis
            return stable_analysis
        except ReviewAnalysisError:
            if attempt == 1:
                raise
    raise ReviewAnalysisError("模型返回的评论分析格式不正确，请稍后重试。")
