"""LLM orchestration for the Phase 5 read-only business data assistant."""
from dataclasses import dataclass
import json
import re
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL
from app.services.data_tools import DataToolError, TOOL_DEFINITIONS, execute_data_tool
from app.models import Product


class DataAssistantError(Exception):
    def __init__(self, detail: str, status_code: int = 502):
        self.detail = detail
        self.status_code = status_code
        super().__init__(detail)


TOOL_LABELS = {
    "get_product_info": "商品信息",
    "get_sales_summary": "销售汇总",
    "get_sales_trend": "销售趋势",
    "get_top_products": "销量 Top 商品",
    "get_product_reviews": "商品评论",
    "get_inventory": "商品库存",
}


@dataclass
class DataAssistantAnswer:
    answer: str
    tools_used: list[str]


def _clarification_answer(question: str) -> DataAssistantAnswer | None:
    normalized = re.sub(r"[\s，。？?！!、]", "", question)
    vague_questions = {"趋势", "销量", "库存", "评论", "数据", "商品", "销售", "top", "TOP"}
    if normalized in vague_questions or len(normalized) <= 2:
        return DataAssistantAnswer(
            answer="请补充要查询的商品和时间范围，例如“SKU001 最近 30 天销售趋势怎么样？”。",
            tools_used=[],
        )
    return None


def _is_decline_analysis_question(question: str) -> bool:
    normalized = re.sub(r"\s+", "", question)
    return "销量下降" in normalized or ("下降" in normalized and any(word in normalized for word in ("原因", "为什么", "分析")))


def _product_query_from_question(db: Session, question: str) -> str | None:
    sku_match = re.search(r"SKU\d{3}", question, flags=re.IGNORECASE)
    if sku_match:
        return sku_match.group(0).upper()
    product_names = db.scalars(select(Product.name)).all()
    return next((name for name in product_names if name in question), None)


def _local_decline_summary(context: dict[str, Any]) -> str:
    comparison = context["sales_comparison"]
    product = context["product"]
    review = context["recent_review_snapshot"]
    decline_text = f"下降 {abs(comparison['change_rate'])}%" if comparison["change_rate"] < 0 else f"增长 {comparison['change_rate']}%"
    low_rating_text = "暂无低分评论" if not review["negative_comments"] else "；".join(review["negative_comments"])
    inventory_note = "库存正常，暂时没有缺货证据。" if product["inventory"] > 0 else "库存为 0，存在缺货影响的可能。"
    return (
        f"{product['sku']} 最近 14 天销量为 {comparison['recent_quantity']} 件，较此前 14 天 {decline_text}。\n\n"
        f"数据依据：当前售价 ¥{product['price']}，库存 {product['inventory']} 件，{inventory_note}\n"
        f"近期 {review['sample_size']} 条评论中有 {review['negative_count']} 条低分评论（{review['negative_rate']}%），主要反馈：{low_rating_text}\n\n"
        "建议：优先跟进低分评论提及的问题，并持续观察未来 7 天销量与低分评论占比。"
    )


def _answer_sales_decline_question(db: Session, question: str) -> DataAssistantAnswer:
    product_query = _product_query_from_question(db, question)
    if product_query is None:
        return DataAssistantAnswer(
            answer="请说明要分析的商品，例如“帮我分析一下 SKU001 最近销量下降的原因”。",
            tools_used=[],
        )
    try:
        product = execute_data_tool(db, "get_product_info", {"product_query": product_query})
        inventory = execute_data_tool(db, "get_inventory", {"product_query": product_query})
        trend = execute_data_tool(db, "get_sales_trend", {"product_query": product_query, "days": 30})
        review_data = execute_data_tool(db, "get_product_reviews", {"product_query": product_query, "limit": 20})
    except DataToolError as exc:
        return DataAssistantAnswer(answer=exc.detail, tools_used=[])

    recent_rows = trend["trend"][-14:]
    previous_rows = trend["trend"][-28:-14]
    recent_quantity = sum(row["quantity"] for row in recent_rows)
    previous_quantity = sum(row["quantity"] for row in previous_rows)
    change_rate = round(((recent_quantity - previous_quantity) / previous_quantity) * 100, 1) if previous_quantity else 0.0
    reviews = review_data["reviews"]
    negative_comments = list(dict.fromkeys(row["content"] for row in reviews if row["rating"] <= 2))[:3]
    negative_count = sum(row["rating"] <= 2 for row in reviews)
    context = {
        "product": {"sku": product["sku"], "name": product["name"], "price": product["price"], "inventory": inventory["inventory"], "status": inventory["status"]},
        "sales_comparison": {"period": "最近 14 天 vs 此前 14 天", "recent_quantity": recent_quantity, "previous_quantity": previous_quantity, "change_rate": change_rate},
        "recent_review_snapshot": {"sample_size": len(reviews), "negative_count": negative_count, "negative_rate": round((negative_count / len(reviews)) * 100, 1) if reviews else 0, "negative_comments": negative_comments},
    }
    tools_used = ["销售趋势", "商品信息", "商品库存", "商品评论"]
    prompt = (
        "请仅根据下列真实业务数据，分析商品近期销量变化。必须写明销量对比数据；"
        "原因只能表达为‘可能因素’并对应给出的证据，不能杜撰促销、竞品、质量批次等不存在的数据。不要使用 Markdown 表格。"
        "库存大于 0 时只能说当前没有缺货证据。最后给出 2 至 3 条可执行建议。\n\n"
        f"数据：\n{json.dumps(context, ensure_ascii=False)}\n\n用户问题：{question}"
    )
    try:
        response = httpx.post(
            f"{LLM_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {LLM_API_KEY}", "Content-Type": "application/json"},
            json={"model": LLM_MODEL, "messages": [{"role": "system", "content": "你是严谨的企业经营分析助手，只能依据给定数据作答。"}, {"role": "user", "content": prompt}], "temperature": 0, "max_tokens": 800},
            timeout=60,
        )
        response.raise_for_status()
        content = str(response.json()["choices"][0]["message"].get("content") or "").strip()
        if content:
            return DataAssistantAnswer(answer=content, tools_used=tools_used)
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        pass
    return DataAssistantAnswer(answer=_local_decline_summary(context), tools_used=tools_used)


def _tool_result(db: Session, tool_name: str, raw_arguments: Any) -> dict[str, Any]:
    try:
        arguments = json.loads(raw_arguments or "{}")
        if not isinstance(arguments, dict):
            raise ValueError("arguments must be an object")
    except (TypeError, json.JSONDecodeError, ValueError):
        return {"error": "工具参数格式不正确，无法执行本次查询。"}
    try:
        return execute_data_tool(db, tool_name, arguments)
    except DataToolError as exc:
        return {"error": exc.detail}


def answer_data_question(db: Session, question: str) -> DataAssistantAnswer:
    if clarification := _clarification_answer(question):
        return clarification
    if not LLM_API_KEY:
        raise DataAssistantError("尚未配置 LLM_API_KEY，暂时无法使用 AI 数据助手。", status_code=503)
    if _is_decline_analysis_question(question):
        return _answer_sales_decline_question(db, question)

    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "你是 AI Insight 的企业数据助手。必须先调用合适的数据工具，再基于工具返回的真实数据回答。"
                "不能编造商品、销量、库存、评论或日期；工具报错或查无数据时要如实说明。"
                "当用户询问销量下降原因时，必须至少查询销售趋势、商品信息、库存和评论，再说明可能因素与证据。"
                "用简洁中文回答，金额使用人民币元，适当列出关键数字。不要使用 Markdown 表格，优先使用短段落或编号列表。"
            ),
        },
        {"role": "user", "content": question},
    ]
    tools_used: list[str] = []

    for _ in range(4):
        payload = {
            "model": LLM_MODEL,
            "messages": messages,
            "tools": TOOL_DEFINITIONS,
            "tool_choice": "auto",
            "temperature": 0,
            "max_tokens": 800,
        }
        try:
            response = httpx.post(
                f"{LLM_BASE_URL}/chat/completions",
                headers={"Authorization": f"Bearer {LLM_API_KEY}", "Content-Type": "application/json"},
                json=payload,
                timeout=60,
            )
            response.raise_for_status()
            message = response.json()["choices"][0]["message"]
        except httpx.HTTPError as exc:
            raise DataAssistantError("调用大模型服务失败，请检查网络、模型配置和 API Key。") from exc
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise DataAssistantError("模型服务返回异常，请稍后重试。") from exc

        tool_calls = message.get("tool_calls") or []
        if not tool_calls:
            content = str(message.get("content") or "").strip()
            if not content:
                return DataAssistantAnswer(
                    answer="我没有收到可展示的模型回答。请补充商品和时间范围后再试，例如“SKU001 最近 30 天销售趋势怎么样？”。",
                    tools_used=tools_used,
                )
            return DataAssistantAnswer(answer=content, tools_used=tools_used)

        messages.append({"role": "assistant", "content": message.get("content"), "tool_calls": tool_calls})
        for tool_call in tool_calls:
            function = tool_call.get("function") or {}
            tool_name = function.get("name")
            tool_call_id = tool_call.get("id")
            if not isinstance(tool_name, str) or not isinstance(tool_call_id, str):
                raise DataAssistantError("模型返回的工具调用格式不正确，请稍后重试。")
            result = _tool_result(db, tool_name, function.get("arguments"))
            label = TOOL_LABELS.get(tool_name, tool_name)
            if label not in tools_used:
                tools_used.append(label)
            messages.append({"role": "tool", "tool_call_id": tool_call_id, "name": tool_name, "content": json.dumps(result, ensure_ascii=False, default=str)})

    raise DataAssistantError("本次问题需要的查询步骤过多，请换一种更具体的问法。")
