from datetime import timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models import Product, Review, SalesRecord


def _latest_sales_date(db: Session):
    return db.scalar(select(func.max(SalesRecord.date)))


def dashboard_data(db: Session) -> dict:
    latest_date = _latest_sales_date(db)
    if latest_date is None:
        return {"metrics": {"product_count": 0, "total_revenue": 0, "total_orders": 0, "inventory": 0}, "sales_trend": [], "top_products": [], "declining_products": [], "high_negative_rate_products": []}

    product_metrics = db.execute(
        select(func.count(Product.id), func.coalesce(func.sum(Product.inventory), 0))
    ).one()
    sales_metrics = db.execute(
        select(func.coalesce(func.sum(SalesRecord.revenue), 0), func.coalesce(func.sum(SalesRecord.order_count), 0))
    ).one()
    start_date = latest_date - timedelta(days=29)
    trend_rows = db.execute(
        select(SalesRecord.date, func.sum(SalesRecord.quantity), func.sum(SalesRecord.revenue), func.sum(SalesRecord.order_count))
        .where(SalesRecord.date >= start_date)
        .group_by(SalesRecord.date).order_by(SalesRecord.date)
    ).all()
    top_rows = db.execute(
        select(Product.id, Product.sku, Product.name, func.sum(SalesRecord.quantity).label("quantity"), func.sum(SalesRecord.revenue).label("revenue"))
        .join(SalesRecord).group_by(Product.id).order_by(func.sum(SalesRecord.quantity).desc()).limit(10)
    ).all()

    recent_start, previous_start = latest_date - timedelta(days=13), latest_date - timedelta(days=27)
    recent_qty = func.coalesce(func.sum(case((SalesRecord.date >= recent_start, SalesRecord.quantity), else_=0)), 0)
    previous_qty = func.coalesce(func.sum(case((SalesRecord.date.between(previous_start, recent_start - timedelta(days=1)), SalesRecord.quantity), else_=0)), 0)
    decline_rows = db.execute(
        select(Product.id, Product.sku, Product.name, recent_qty.label("recent"), previous_qty.label("previous"))
        .join(SalesRecord).group_by(Product.id).having(previous_qty > 0).order_by((recent_qty - previous_qty).asc()).limit(5)
    ).all()
    negative_rate = (func.sum(case((Review.rating <= 2, 1), else_=0)) * 100.0 / func.count(Review.id))
    negative_rows = db.execute(
        select(Product.id, Product.sku, Product.name, func.count(Review.id), negative_rate.label("negative_rate"))
        .join(Review).group_by(Product.id).having(func.count(Review.id) >= 5).order_by(negative_rate.desc()).limit(5)
    ).all()

    return {
        "metrics": {"product_count": int(product_metrics[0]), "total_revenue": float(sales_metrics[0]), "total_orders": int(sales_metrics[1]), "inventory": int(product_metrics[1])},
        "sales_trend": [{"date": row[0], "quantity": int(row[1]), "revenue": float(row[2]), "order_count": int(row[3])} for row in trend_rows],
        "top_products": [{"id": row[0], "sku": row[1], "name": row[2], "quantity": int(row[3]), "revenue": float(row[4])} for row in top_rows],
        "declining_products": [{"id": row[0], "sku": row[1], "name": row[2], "recent_quantity": int(row[3]), "previous_quantity": int(row[4]), "decline_rate": round((float(row[4] - row[3]) / row[4]) * 100, 1)} for row in decline_rows if row[3] < row[4]],
        "high_negative_rate_products": [{"id": row[0], "sku": row[1], "name": row[2], "review_count": int(row[3]), "negative_rate": round(float(row[4]), 1)} for row in negative_rows],
    }


def product_detail_data(db: Session, product: Product) -> dict:
    latest_date = _latest_sales_date(db)
    trend_rows = []
    summary = {"quantity": 0, "revenue": 0.0, "order_count": 0}
    if latest_date:
        start_date = latest_date - timedelta(days=29)
        trend_rows = db.execute(select(SalesRecord).where(SalesRecord.product_id == product.id, SalesRecord.date >= start_date).order_by(SalesRecord.date)).scalars().all()
        summary_row = db.execute(select(func.coalesce(func.sum(SalesRecord.quantity), 0), func.coalesce(func.sum(SalesRecord.revenue), 0), func.coalesce(func.sum(SalesRecord.order_count), 0)).where(SalesRecord.product_id == product.id, SalesRecord.date >= start_date)).one()
        summary = {"quantity": int(summary_row[0]), "revenue": float(summary_row[1]), "order_count": int(summary_row[2])}
    rating_row = db.execute(select(func.avg(Review.rating), func.count(Review.id)).where(Review.product_id == product.id)).one()
    reviews = db.execute(select(Review).where(Review.product_id == product.id).order_by(Review.reviewed_at.desc()).limit(12)).scalars().all()
    return {
        "id": product.id, "sku": product.sku, "name": product.name, "category": product.category, "price": float(product.price), "inventory": product.inventory, "status": product.status, "listed_at": product.listed_at,
        "sales_summary_30d": summary, "average_rating": round(float(rating_row[0]), 1) if rating_row[0] is not None else None, "review_count": int(rating_row[1]),
        "sales_trend": [{"date": row.date, "quantity": row.quantity, "revenue": float(row.revenue), "order_count": row.order_count} for row in trend_rows],
        "recent_reviews": [{"id": row.id, "content": row.content, "rating": row.rating, "reviewed_at": row.reviewed_at} for row in reviews],
    }
