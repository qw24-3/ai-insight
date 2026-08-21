"""Bounded business-data tools prepared for the Phase 5 LLM assistant.

The LLM never writes SQL.  It can only select one of these functions and pass
validated arguments; every result below is queried from the application DB.
"""
from datetime import timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import Product, Review, SalesRecord


class DataToolError(Exception):
    def __init__(self, detail: str, status_code: int = 422):
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "get_product_info",
            "description": "根据 SKU 或商品名称查询商品基础信息。",
            "parameters": {"type": "object", "properties": {"product_query": {"type": "string", "description": "商品 SKU 或名称"}}, "required": ["product_query"], "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_sales_summary",
            "description": "查询某商品最近指定天数的销量、销售额和订单数。",
            "parameters": {"type": "object", "properties": {"product_query": {"type": "string"}, "days": {"type": "integer", "minimum": 1, "maximum": 90, "default": 30}}, "required": ["product_query"], "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_sales_trend",
            "description": "查询某商品最近指定天数的逐日销售趋势。",
            "parameters": {"type": "object", "properties": {"product_query": {"type": "string"}, "days": {"type": "integer", "minimum": 1, "maximum": 90, "default": 30}}, "required": ["product_query"], "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_top_products",
            "description": "查询指定时间范围内销量排名前 N 的商品。",
            "parameters": {"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5}, "days": {"type": "integer", "minimum": 1, "maximum": 90, "default": 30}}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_product_reviews",
            "description": "查询某商品最近的用户评论和评分。",
            "parameters": {"type": "object", "properties": {"product_query": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 10}}, "required": ["product_query"], "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_inventory",
            "description": "查询某商品当前库存和在售状态。",
            "parameters": {"type": "object", "properties": {"product_query": {"type": "string"}}, "required": ["product_query"], "additionalProperties": False},
        },
    },
]


def _integer(value: Any, name: str, default: int, minimum: int, maximum: int) -> int:
    if value is None:
        return default
    if isinstance(value, bool):
        raise DataToolError(f"{name} 必须是 {minimum} 到 {maximum} 之间的整数。")
    try:
        converted = int(value)
    except (TypeError, ValueError) as exc:
        raise DataToolError(f"{name} 必须是 {minimum} 到 {maximum} 之间的整数。") from exc
    if converted < minimum or converted > maximum:
        raise DataToolError(f"{name} 必须是 {minimum} 到 {maximum} 之间的整数。")
    return converted


def _product(db: Session, product_query: Any) -> Product:
    query_text = str(product_query or "").strip()
    if not query_text:
        raise DataToolError("请提供商品 SKU 或商品名称。")
    product = db.scalar(select(Product).where(Product.sku.ilike(query_text)))
    if product is None:
        product = db.scalar(
            select(Product).where(or_(Product.name.ilike(query_text), Product.name.ilike(f"%{query_text}%"))).order_by(Product.id)
        )
    if product is None:
        raise DataToolError(f"未找到商品“{query_text}”。", status_code=404)
    return product


def _latest_sales_date(db: Session):
    latest = db.scalar(select(func.max(SalesRecord.date)))
    if latest is None:
        raise DataToolError("当前没有可查询的销售数据。", status_code=404)
    return latest


def _window(db: Session, days: Any) -> tuple[object, int]:
    validated_days = _integer(days, "days", default=30, minimum=1, maximum=90)
    latest = _latest_sales_date(db)
    return latest - timedelta(days=validated_days - 1), validated_days


def get_product_info(db: Session, product_query: Any) -> dict[str, Any]:
    product = _product(db, product_query)
    return {"sku": product.sku, "name": product.name, "category": product.category, "price": float(product.price), "inventory": product.inventory, "status": product.status, "listed_at": product.listed_at.isoformat()}


def get_sales_summary(db: Session, product_query: Any, days: Any = None) -> dict[str, Any]:
    product = _product(db, product_query)
    start, validated_days = _window(db, days)
    row = db.execute(
        select(func.coalesce(func.sum(SalesRecord.quantity), 0), func.coalesce(func.sum(SalesRecord.revenue), 0), func.coalesce(func.sum(SalesRecord.order_count), 0))
        .where(SalesRecord.product_id == product.id, SalesRecord.date >= start)
    ).one()
    return {"product": {"sku": product.sku, "name": product.name}, "days": validated_days, "quantity": int(row[0]), "revenue": float(row[1]), "order_count": int(row[2])}


def get_sales_trend(db: Session, product_query: Any, days: Any = None) -> dict[str, Any]:
    product = _product(db, product_query)
    start, validated_days = _window(db, days)
    rows = db.execute(
        select(SalesRecord.date, SalesRecord.quantity, SalesRecord.revenue, SalesRecord.order_count)
        .where(SalesRecord.product_id == product.id, SalesRecord.date >= start)
        .order_by(SalesRecord.date)
    ).all()
    return {"product": {"sku": product.sku, "name": product.name}, "days": validated_days, "trend": [{"date": row[0].isoformat(), "quantity": int(row[1]), "revenue": float(row[2]), "order_count": int(row[3])} for row in rows]}


def get_top_products(db: Session, limit: Any = None, days: Any = None) -> dict[str, Any]:
    validated_limit = _integer(limit, "limit", default=5, minimum=1, maximum=10)
    start, validated_days = _window(db, days)
    rows = db.execute(
        select(Product.sku, Product.name, func.sum(SalesRecord.quantity), func.sum(SalesRecord.revenue), func.sum(SalesRecord.order_count))
        .join(SalesRecord)
        .where(SalesRecord.date >= start)
        .group_by(Product.id)
        .order_by(func.sum(SalesRecord.quantity).desc())
        .limit(validated_limit)
    ).all()
    return {"days": validated_days, "products": [{"rank": index, "sku": row[0], "name": row[1], "quantity": int(row[2]), "revenue": float(row[3]), "order_count": int(row[4])} for index, row in enumerate(rows, start=1)]}


def get_product_reviews(db: Session, product_query: Any, limit: Any = None) -> dict[str, Any]:
    product = _product(db, product_query)
    validated_limit = _integer(limit, "limit", default=10, minimum=1, maximum=20)
    rows = db.scalars(select(Review).where(Review.product_id == product.id).order_by(Review.reviewed_at.desc()).limit(validated_limit)).all()
    return {"product": {"sku": product.sku, "name": product.name}, "reviews": [{"rating": row.rating, "content": row.content, "reviewed_at": row.reviewed_at.isoformat()} for row in rows]}


def get_inventory(db: Session, product_query: Any) -> dict[str, Any]:
    product = _product(db, product_query)
    return {"sku": product.sku, "name": product.name, "inventory": product.inventory, "status": product.status}


def execute_data_tool(db: Session, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    """Single safe dispatcher used by the later LLM tool-calling loop."""
    handlers = {
        "get_product_info": get_product_info,
        "get_sales_summary": get_sales_summary,
        "get_sales_trend": get_sales_trend,
        "get_top_products": get_top_products,
        "get_product_reviews": get_product_reviews,
        "get_inventory": get_inventory,
    }
    handler = handlers.get(tool_name)
    if handler is None:
        raise DataToolError("不支持的数据查询工具。", status_code=404)
    if not isinstance(arguments or {}, dict):
        raise DataToolError("工具参数格式不正确。")
    try:
        return handler(db, **(arguments or {}))
    except TypeError as exc:
        raise DataToolError("工具参数不符合要求。") from exc
