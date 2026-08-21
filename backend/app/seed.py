"""Create deterministic Phase 1 demo data with meaningful SKU001 trends."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
import random

from app.database import Base, engine, SessionLocal
from app.models import Product, Review, SalesRecord

PRODUCTS = [
    ("SKU001", "无线蓝牙耳机", "数码", 129, 324), ("SKU002", "降噪头戴耳机", "数码", 299, 186),
    ("SKU003", "机械键盘", "数码", 259, 141), ("SKU004", "智能手环", "数码", 199, 418),
    ("SKU005", "便携充电宝", "数码", 159, 267), ("SKU006", "保温随行杯", "家居", 89, 562),
    ("SKU007", "香薰加湿器", "家居", 139, 208), ("SKU008", "护颈记忆枕", "家居", 179, 346),
    ("SKU009", "简约台灯", "家居", 119, 192), ("SKU010", "厨房电子秤", "家居", 69, 415),
    ("SKU011", "轻薄防晒衣", "服饰", 149, 278), ("SKU012", "运动速干T恤", "服饰", 99, 509),
    ("SKU013", "通勤双肩包", "服饰", 219, 157), ("SKU014", "羊毛针织开衫", "服饰", 239, 131),
    ("SKU015", "儿童积木套装", "母婴", 189, 221), ("SKU016", "婴儿湿巾", "母婴", 49, 680),
    ("SKU017", "儿童保温水杯", "母婴", 109, 303), ("SKU018", "犬用自动饮水机", "宠物", 169, 174),
    ("SKU019", "猫抓板套装", "宠物", 79, 390), ("SKU020", "宠物梳毛器", "宠物", 59, 457),
]

POSITIVE = ["质量很好，和描述一致。", "使用体验不错，性价比很高。", "做工精细，物流也很快。", "功能实用，会推荐给朋友。"]
NEUTRAL = ["整体还可以，符合日常使用需求。", "价格合适，包装比较完整。"]
NEGATIVE = ["细节还有提升空间，希望后续优化。", "使用时偶尔不太方便。"]
SKU001_NEGATIVE = ["戴久了耳朵疼，佩戴不太舒服。", "耳塞尺寸不够贴合，长时间佩戴有压迫感。", "蓝牙偶尔会断开，影响使用。", "包装边角有一点破损。"]


def reset_and_seed() -> None:
    random.seed(20260819)
    Path(engine.url.database).parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    today = date.today()
    start_date = today - timedelta(days=89)
    session = SessionLocal()
    try:
        products = []
        for index, (sku, name, category, price, inventory) in enumerate(PRODUCTS):
            product = Product(sku=sku, name=name, category=category, price=Decimal(str(price)), inventory=inventory, listed_at=today - timedelta(days=150 + index * 8), status="在售")
            session.add(product)
            products.append(product)
        session.flush()
        for product_index, product in enumerate(products):
            base_quantity = 20 + (product_index % 7) * 5
            for day_index in range(90):
                if product.sku == "SKU001":
                    quantity = max(10, 38 + random.randint(-3, 3) - max(day_index - 59, 0) * 0.72)
                else:
                    quantity = max(5, base_quantity + random.randint(-6, 6) + (day_index % 9 - 4) * 0.35)
                quantity = int(round(quantity))
                session.add(SalesRecord(product_id=product.id, date=start_date + timedelta(days=day_index), quantity=quantity, revenue=Decimal(quantity) * product.price, order_count=max(1, round(quantity * random.uniform(0.74, 0.93)))))
            for review_index in range(26):
                recent_sku001 = product.sku == "SKU001" and review_index >= 14
                if recent_sku001:
                    content, rating = random.choice(SKU001_NEGATIVE), random.choice([1, 2])
                    review_day = today - timedelta(days=random.randint(0, 29))
                else:
                    roll = random.random()
                    if roll < 0.68:
                        content, rating = random.choice(POSITIVE), random.choice([4, 5])
                    elif roll < 0.86:
                        content, rating = random.choice(NEUTRAL), 3
                    else:
                        content, rating = random.choice(NEGATIVE), random.choice([1, 2])
                    review_day = today - timedelta(days=random.randint(0, 89))
                reviewed_at = datetime.combine(review_day, time(hour=random.randint(8, 21), minute=random.randint(0, 59)))
                session.add(Review(product_id=product.id, content=content, rating=rating, reviewed_at=reviewed_at))
        session.commit()
    finally:
        session.close()


if __name__ == "__main__":
    reset_and_seed()
    print("Demo data created: 20 products, 1,800 sales records, 520 reviews.")
