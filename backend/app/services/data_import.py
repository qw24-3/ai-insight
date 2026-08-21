"""Parse e-commerce spreadsheets and replace the local demo business dataset safely."""

from __future__ import annotations

import csv
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO, StringIO
from typing import Any, Iterable, Literal

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Product, Review, SalesRecord

ImportKind = Literal["products", "orders", "reviews"]
MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_ROWS_PER_SHEET = 20_000
SUCCESS_ORDER_STATUSES = {"交易成功", "交易完成", "已完成", "已付款", "已发货", "成功"}


class DataImportError(Exception):
    def __init__(self, detail: str, status_code: int = 400):
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


PRODUCT_HEADERS = {
    "sku": {"商家编码", "sku", "SKU", "商品编码"},
    "name": {"商品标题", "商品名称", "标题", "name"},
    "category": {"商品类目", "分类", "类目", "category"},
    "price": {"一口价", "单价", "价格", "price"},
    "inventory": {"总库存", "当前库存", "库存", "inventory"},
    "status": {"商品状态", "状态", "status"},
    "listed_at": {"创建时间", "上架时间", "创建日期", "listed_at"},
}
ORDER_HEADERS = {
    "order_id": {"订单编号", "订单号", "order_id"},
    "ordered_at": {"下单时间", "订单创建时间", "日期", "ordered_at"},
    "sku": {"商家编码", "sku", "SKU", "商品编码"},
    "name": {"商品名称", "商品标题", "name"},
    "quantity": {"购买数量", "数量", "销量", "quantity"},
    "paid_amount": {"商品实付金额", "实付金额", "销售额", "付款金额", "paid_amount"},
    "status": {"订单状态", "交易状态", "status"},
}
REVIEW_HEADERS = {
    "review_id": {"评价编号", "评论ID", "review_id"},
    "order_id": {"订单编号", "订单号", "order_id"},
    "sku": {"商家编码", "sku", "SKU", "商品编码"},
    "name": {"商品名称", "商品标题", "name"},
    "rating": {"评价等级", "评分", "星级", "rating"},
    "content": {"评价内容", "评论内容", "content"},
    "reviewed_at": {"评价时间", "评论时间", "日期", "reviewed_at"},
}
REQUIRED_FIELDS: dict[ImportKind, set[str]] = {
    "products": {"sku", "name", "category", "price", "inventory"},
    "orders": {"order_id", "ordered_at", "sku", "quantity", "paid_amount"},
    "reviews": {"sku", "rating", "content", "reviewed_at"},
}
DISPLAY_NAMES = {
    "products": "商品", "orders": "订单明细", "reviews": "评价",
    "sku": "商品 SKU", "name": "商品名称", "category": "商品分类", "price": "商品价格",
    "inventory": "库存", "status": "状态", "listed_at": "创建时间", "order_id": "订单编号",
    "ordered_at": "下单时间", "quantity": "购买数量", "paid_amount": "实付金额",
    "review_id": "评价编号", "rating": "评分", "content": "评价内容", "reviewed_at": "评价时间",
}


def _normalise_header(value: Any) -> str:
    return str(value or "").replace("\ufeff", "").strip().lower().replace(" ", "")


def _header_mapping(headers: list[Any], kind: ImportKind) -> dict[str, int]:
    definitions = {"products": PRODUCT_HEADERS, "orders": ORDER_HEADERS, "reviews": REVIEW_HEADERS}[kind]
    normalised = {_normalise_header(header): index for index, header in enumerate(headers) if _normalise_header(header)}
    mapping: dict[str, int] = {}
    for field, aliases in definitions.items():
        for alias in aliases:
            if _normalise_header(alias) in normalised:
                mapping[field] = normalised[_normalise_header(alias)]
                break
    return mapping


def _detect_kind(headers: list[Any], forced_kind: str = "auto") -> ImportKind | None:
    if forced_kind in {"products", "orders", "reviews"}:
        return forced_kind  # type: ignore[return-value]
    candidates: list[tuple[int, ImportKind]] = []
    for kind in ("products", "orders", "reviews"):
        mapping = _header_mapping(headers, kind)
        candidates.append((len(REQUIRED_FIELDS[kind].intersection(mapping)), kind))
    score, kind = max(candidates, key=lambda item: item[0])
    return kind if score >= 3 else None


def _text(value: Any) -> str:
    return str(value or "").strip()


def _number(value: Any, field_name: str) -> Decimal:
    text = _text(value).replace(",", "").replace("¥", "").replace("￥", "")
    if not text:
        raise DataImportError(f"{field_name}不能为空")
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise DataImportError(f"{field_name}必须是数字，当前值为“{text}”") from exc


def _integer(value: Any, field_name: str) -> int:
    decimal_value = _number(value, field_name)
    if decimal_value != decimal_value.to_integral_value() or decimal_value < 0:
        raise DataImportError(f"{field_name}必须是非负整数")
    return int(decimal_value)


def _datetime(value: Any, field_name: str) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time())
    text = _text(value)
    for format_string in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(text, format_string)
        except ValueError:
            continue
    raise DataImportError(f"{field_name}格式无法识别，请使用如 2026-08-20 14:30:00 的格式")


def _rating(value: Any) -> int:
    text = _text(value)
    named_ratings = {"好评": 5, "中评": 3, "差评": 1, "积极": 5, "中性": 3, "消极": 1}
    if text in named_ratings:
        return named_ratings[text]
    result = _integer(value, "评分")
    if not 1 <= result <= 5:
        raise DataImportError("评分必须在 1 到 5 之间")
    return result


def _read_csv(content: bytes) -> list[tuple[str, list[Any], list[list[Any]]]]:
    for encoding in ("utf-8-sig", "gb18030", "utf-8"):
        try:
            text = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise DataImportError("CSV 编码无法识别，请保存为 UTF-8 或 GBK 编码")
    rows = list(csv.reader(StringIO(text)))
    if not rows:
        raise DataImportError("文件为空")
    return [("CSV 数据", rows[0], rows[1:])]


def _read_xlsx(content: bytes) -> list[tuple[str, list[Any], list[list[Any]]]]:
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        raise DataImportError("Excel 文件无法读取，请确认它是未加密的 .xlsx 文件") from exc
    sheets: list[tuple[str, list[Any], list[list[Any]]]] = []
    try:
        for worksheet in workbook.worksheets:
            rows = list(worksheet.iter_rows(values_only=True))
            if not rows or not any(value is not None for value in rows[0]):
                continue
            sheets.append((worksheet.title, list(rows[0]), [list(row) for row in rows[1:] if any(value is not None for value in row)]))
    finally:
        workbook.close()
    if not sheets:
        raise DataImportError("Excel 中没有可读取的数据工作表")
    return sheets


def _rows_as_records(rows: Iterable[list[Any]], mapping: dict[str, int], kind: ImportKind) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    required = REQUIRED_FIELDS[kind]
    for row_number, row in enumerate(rows, start=2):
        if len(records) >= MAX_ROWS_PER_SHEET:
            raise DataImportError(f"单个工作表最多支持 {MAX_ROWS_PER_SHEET:,} 行数据")
        item = {field: row[index] if index < len(row) else None for field, index in mapping.items()}
        missing = [DISPLAY_NAMES[field] for field in required if not _text(item.get(field))]
        if missing:
            raise DataImportError(f"第 {row_number} 行缺少必填字段：{'、'.join(missing)}")
        try:
            if kind == "products":
                item["sku"] = _text(item["sku"])
                item["name"] = _text(item["name"])
                item["category"] = _text(item["category"])
                item["price"] = _number(item["price"], "商品价格")
                item["inventory"] = _integer(item["inventory"], "库存")
                item["status"] = _text(item.get("status")) or "在售"
                item["listed_at"] = _datetime(item["listed_at"], "创建时间").date() if _text(item.get("listed_at")) else date.today()
            elif kind == "orders":
                item["order_id"] = _text(item["order_id"])
                item["sku"] = _text(item["sku"])
                item["ordered_at"] = _datetime(item["ordered_at"], "下单时间")
                item["quantity"] = _integer(item["quantity"], "购买数量")
                item["paid_amount"] = _number(item["paid_amount"], "实付金额")
                item["status"] = _text(item.get("status"))
            else:
                item["sku"] = _text(item["sku"])
                item["rating"] = _rating(item["rating"])
                item["content"] = _text(item["content"])
                item["reviewed_at"] = _datetime(item["reviewed_at"], "评价时间")
        except DataImportError as exc:
            raise DataImportError(f"第 {row_number} 行：{exc.detail}") from exc
        records.append(item)
    return records


def _parse_file(filename: str, content: bytes, import_type: str = "auto") -> tuple[dict[ImportKind, list[dict[str, Any]]], list[dict[str, Any]]]:
    if not filename:
        raise DataImportError("请选择需要导入的文件")
    if len(content) > MAX_FILE_SIZE:
        raise DataImportError("文件不能超过 10 MB", status_code=413)
    suffix = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if suffix == "xlsx":
        source_sheets = _read_xlsx(content)
    elif suffix == "csv":
        source_sheets = _read_csv(content)
    else:
        raise DataImportError("仅支持 .xlsx 和 .csv 文件", status_code=415)

    parsed: dict[ImportKind, list[dict[str, Any]]] = {"products": [], "orders": [], "reviews": []}
    previews: list[dict[str, Any]] = []
    for sheet_name, headers, rows in source_sheets:
        kind = _detect_kind(headers, import_type if suffix == "csv" else "auto")
        if kind is None:
            continue
        mapping = _header_mapping(headers, kind)
        missing = REQUIRED_FIELDS[kind] - mapping.keys()
        if missing:
            labels = "、".join(DISPLAY_NAMES[field] for field in missing)
            raise DataImportError(f"“{sheet_name}”缺少 {DISPLAY_NAMES[kind]} 必填字段：{labels}")
        records = _rows_as_records(rows, mapping, kind)
        parsed[kind].extend(records)
        previews.append({
            "name": sheet_name,
            "kind": kind,
            "total_rows": len(records),
            "mapping": [{"source": str(headers[index]), "target": DISPLAY_NAMES[field]} for field, index in mapping.items()],
            "sample_rows": [_display_record(item, kind) for item in records[:5]],
            "warnings": _warnings(kind, records),
        })
    if not previews:
        raise DataImportError("未识别到商品、订单或评价数据。请使用模板中的字段名，CSV 请先选择数据类型。")
    return parsed, previews


def _display_record(record: dict[str, Any], kind: ImportKind) -> dict[str, str]:
    fields = {
        "products": ("sku", "name", "category", "price", "inventory", "status"),
        "orders": ("order_id", "ordered_at", "sku", "quantity", "paid_amount", "status"),
        "reviews": ("sku", "rating", "content", "reviewed_at"),
    }[kind]
    return {DISPLAY_NAMES[field]: _format_value(record.get(field)) for field in fields if field in record}


def _format_value(value: Any) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    return _text(value)


def _warnings(kind: ImportKind, records: list[dict[str, Any]]) -> list[str]:
    if kind == "orders":
        skipped = sum(1 for item in records if item.get("status") and item["status"] not in SUCCESS_ORDER_STATUSES)
        return [f"将跳过 {skipped} 条未完成或已关闭的订单。"] if skipped else []
    if not records:
        return ["该工作表没有有效数据行。"]
    return []


def preview_data_import(filename: str, content: bytes, import_type: str = "auto") -> dict[str, Any]:
    parsed, sheets = _parse_file(filename, content, import_type)
    warnings: list[str] = []
    if not parsed["products"]:
        warnings.append("当前文件未包含商品数据。确认替换模式下必须导入至少一条商品记录。")
    if not parsed["orders"]:
        warnings.append("未识别到订单数据，导入后看板销售额、订单数和趋势将显示为 0。")
    return {"filename": filename, "sheets": sheets, "summary": {kind: len(rows) for kind, rows in parsed.items()}, "warnings": warnings}


def commit_data_import(db: Session, filename: str, content: bytes, import_type: str = "auto") -> dict[str, Any]:
    parsed, _ = _parse_file(filename, content, import_type)
    products = parsed["products"]
    if not products:
        raise DataImportError("为避免数据不完整，替换本地数据时至少需要包含商品数据。")
    skus = [item["sku"] for item in products]
    if len(skus) != len(set(skus)):
        raise DataImportError("商品数据中存在重复的商家编码（SKU），请先在表格中去重。")

    product_skus = set(skus)
    unknown_order_skus = sorted({item["sku"] for item in parsed["orders"] if item["sku"] not in product_skus})
    unknown_review_skus = sorted({item["sku"] for item in parsed["reviews"] if item["sku"] not in product_skus})
    unknown = unknown_order_skus + unknown_review_skus
    if unknown:
        raise DataImportError(f"订单或评价中存在商品表未包含的 SKU：{'、'.join(unknown[:5])}")

    try:
        for product in db.scalars(select(Product)).all():
            db.delete(product)
        db.flush()

        product_by_sku: dict[str, Product] = {}
        for item in products:
            product = Product(**item)
            db.add(product)
            product_by_sku[item["sku"]] = product
        db.flush()

        sales_by_day: dict[tuple[str, date], dict[str, Any]] = defaultdict(lambda: {"quantity": 0, "revenue": Decimal("0"), "orders": set()})
        skipped_orders = 0
        for item in parsed["orders"]:
            if item.get("status") and item["status"] not in SUCCESS_ORDER_STATUSES:
                skipped_orders += 1
                continue
            key = (item["sku"], item["ordered_at"].date())
            summary = sales_by_day[key]
            summary["quantity"] += item["quantity"]
            summary["revenue"] += item["paid_amount"]
            summary["orders"].add(item["order_id"])
        for (sku, day), summary in sales_by_day.items():
            db.add(SalesRecord(product_id=product_by_sku[sku].id, date=day, quantity=summary["quantity"], revenue=summary["revenue"], order_count=len(summary["orders"])))

        for item in parsed["reviews"]:
            db.add(Review(product_id=product_by_sku[item["sku"]].id, content=item["content"], rating=item["rating"], reviewed_at=item["reviewed_at"]))
        db.commit()
    except DataImportError:
        raise
    except Exception as exc:
        db.rollback()
        raise DataImportError("导入失败，当前本地数据未被替换，请检查文件后重试。", status_code=500) from exc
    return {
        "message": "导入完成，数据看板已切换为该文件的数据。",
        "products": len(products),
        "sales_records": len(sales_by_day),
        "reviews": len(parsed["reviews"]),
        "skipped_orders": skipped_orders,
    }
