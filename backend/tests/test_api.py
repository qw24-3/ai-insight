from types import SimpleNamespace
from io import BytesIO

from app.database import SessionLocal
from app.models import Product, Review, SalesRecord
from app.schemas import ReviewAnalysis
from app.services.review_analysis import ReviewAnalysisError, _parse_analysis, _rating_sentiment, _response_format
from app.services.knowledge_base import RetrievedChunk, extract_uploaded_content, retrieve_chunks
from app.services.data_tools import TOOL_DEFINITIONS, DataToolError, execute_data_tool
from app.services.data_assistant import DataAssistantAnswer, DataAssistantError, answer_data_question
from app.seed import reset_and_seed


def test_seed_data_has_required_volume_and_sku001_pattern():
    db = SessionLocal()
    try:
        assert db.query(Product).count() == 20
        assert db.query(SalesRecord).count() == 1800
        assert db.query(Review).count() >= 500
        sku001 = db.query(Product).filter_by(sku="SKU001").one()
        negative_reviews = db.query(Review).filter(Review.product_id == sku001.id, Review.rating <= 2).count()
        assert negative_reviews >= 12
    finally:
        db.close()


def test_dashboard_returns_database_aggregates(client):
    response = client.get("/api/dashboard")
    assert response.status_code == 200
    data = response.json()
    assert data["metrics"]["product_count"] == 20
    assert len(data["sales_trend"]) == 30
    assert len(data["top_products"]) == 10
    assert any(item["sku"] == "SKU001" for item in data["declining_products"])


def test_product_listing_search_filter_and_pagination(client):
    response = client.get("/api/products", params={"keyword": "耳机", "category": "数码", "page": 1, "page_size": 2})
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 2
    assert len(data["items"]) == 2
    assert {item["sku"] for item in data["items"]} == {"SKU001", "SKU002"}


def test_product_detail_and_not_found(client):
    detail = client.get("/api/products/1")
    assert detail.status_code == 200
    data = detail.json()
    assert data["sku"] == "SKU001"
    assert len(data["sales_trend"]) == 30
    assert len(data["recent_reviews"]) == 12
    assert client.get("/api/products/9999").status_code == 404


def test_invalid_product_query_parameters_are_rejected(client):
    assert client.get("/api/products", params={"page": 0}).status_code == 422
    assert client.get("/api/products", params={"page_size": 99}).status_code == 422


def test_review_analysis_endpoint_returns_structured_data(client, monkeypatch):
    def fake_analysis(db, product):
        assert product.sku == "SKU001"
        return ReviewAnalysis(
            positive_points=["音质表现稳定"], negative_points=["长时间佩戴不舒服"],
            common_issues=["佩戴舒适度"], sentiment="中性", suggestions=["优化耳塞尺寸设计"],
        )

    monkeypatch.setattr("app.main.analyze_reviews", fake_analysis)
    response = client.post("/api/products/1/review-analysis")
    assert response.status_code == 200
    assert response.json()["negative_points"] == ["长时间佩戴不舒服"]


def test_invalid_llm_json_is_rejected():
    try:
        _parse_analysis('{"sentiment": "unknown"}')
    except ReviewAnalysisError as exc:
        assert "格式不正确" in exc.detail
    else:
        raise AssertionError("invalid structured output should fail")


def test_structured_output_mode_supports_deepseek_json_object():
    assert _response_format("json_object") == {"type": "json_object"}
    assert _response_format("json_schema")["type"] == "json_schema"


def test_review_analysis_parser_accepts_common_deepseek_variants():
    parsed = _parse_analysis('''```json
    {"positive_points":"音质好", "negative_points":["佩戴不舒服"], "common_issues":"舒适度", "sentiment":"负面", "suggestions":"优化耳塞"}
    ```''')
    assert parsed.sentiment == "消极"
    assert parsed.positive_points == ["音质好"]
    assert parsed.suggestions == ["优化耳塞"]


def test_rating_based_sentiment_is_deterministic():
    negative_reviews = [SimpleNamespace(rating=rating) for rating in [1, 2, 2, 4, 5]]
    neutral_reviews = [SimpleNamespace(rating=rating) for rating in [2, 3, 3, 4, 5]]
    positive_reviews = [SimpleNamespace(rating=rating) for rating in [4, 4, 5, 5, 3]]
    assert _rating_sentiment(negative_reviews) == "消极"
    assert _rating_sentiment(neutral_reviews) == "中性"
    assert _rating_sentiment(positive_reviews) == "积极"


def test_knowledge_retrieval_finds_after_sales_policy():
    db = SessionLocal()
    try:
        chunks = retrieve_chunks(db, "耳机拆封后还能七天无理由退货吗？")
        assert chunks
        assert chunks[0].document_name in {"售后政策.md", "常见问题FAQ.md"}
        assert "拆" in chunks[0].content
    finally:
        db.close()


def test_knowledge_query_api_returns_answer_and_sources(client, monkeypatch):
    def fake_answer(db, question):
        assert "退款" in question
        return "退款验收后通常 3 至 5 个工作日到账。", [
            RetrievedChunk(document_name="退款说明.md", chunk_index=0, content="原路退款通常在 3 至 5 个工作日到账。", score=0.8)
        ]

    monkeypatch.setattr("app.main.answer_knowledge_question", fake_answer)
    response = client.post("/api/knowledge/query", json={"question": "退款一般多久到账？"})
    assert response.status_code == 200
    assert response.json()["sources"][0]["document_name"] == "退款说明.md"


def test_review_analysis_reports_missing_model_configuration(client, monkeypatch):
    def unavailable_analysis(db, product):
        raise ReviewAnalysisError("尚未配置 LLM_API_KEY，暂时无法进行 AI 评论分析。", status_code=503)

    monkeypatch.setattr("app.main.analyze_reviews", unavailable_analysis)
    response = client.post("/api/products/1/review-analysis")
    assert response.status_code == 503
    assert "LLM_API_KEY" in response.json()["detail"]


def test_uploaded_text_document_is_indexed_listed_and_deleted(client, monkeypatch, tmp_path):
    monkeypatch.setattr("app.services.knowledge_base.UPLOADS_DIR", tmp_path / "uploads")
    response = client.post(
        "/api/knowledge/documents",
        files={"file": ("差旅报销说明.txt", "差旅住宿费报销需要保留发票，标准上限为每晚 500 元。", "text/plain")},
    )
    assert response.status_code == 201
    document = response.json()
    assert document["name"] == "差旅报销说明.txt"

    listing = client.get("/api/knowledge/documents")
    assert listing.status_code == 200
    assert any(item["id"] == document["id"] for item in listing.json())

    db = SessionLocal()
    try:
        chunks = retrieve_chunks(db, "住宿费报销的上限是多少？")
        assert any(chunk.document_name == "差旅报销说明.txt" for chunk in chunks)
    finally:
        db.close()

    assert client.delete(f"/api/knowledge/documents/{document['id']}").status_code == 204
    assert all(item["id"] != document["id"] for item in client.get("/api/knowledge/documents").json())


def test_upload_rejects_unsupported_or_duplicate_files(client, monkeypatch, tmp_path):
    monkeypatch.setattr("app.services.knowledge_base.UPLOADS_DIR", tmp_path / "uploads")
    assert client.post("/api/knowledge/documents", files={"file": ("notes.xlsx", b"not supported", "application/octet-stream")}).status_code == 415
    first = client.post("/api/knowledge/documents", files={"file": ("制度.md", "# 制度\n请假需提前申请。", "text/markdown")})
    assert first.status_code == 201
    duplicate = client.post("/api/knowledge/documents", files={"file": ("制度.md", "# 新制度", "text/markdown")})
    assert duplicate.status_code == 409
    assert client.delete(f"/api/knowledge/documents/{first.json()['id']}").status_code == 204


def test_docx_and_text_extraction(tmp_path):
    from docx import Document

    docx_path = tmp_path / "会议纪要.docx"
    document = Document()
    document.add_paragraph("会议决定下周提交项目计划。")
    document.save(docx_path)
    assert "项目计划" in extract_uploaded_content(docx_path)

    text_path = tmp_path / "gbk.txt"
    text_path.write_bytes("公司制度说明".encode("gb18030"))
    assert extract_uploaded_content(text_path) == "公司制度说明"


def test_data_tool_definitions_match_required_phase_four_tools():
    names = {item["function"]["name"] for item in TOOL_DEFINITIONS}
    assert names == {"get_product_info", "get_sales_summary", "get_sales_trend", "get_top_products", "get_product_reviews", "get_inventory"}


def test_data_tools_query_real_database_data():
    db = SessionLocal()
    try:
        product = execute_data_tool(db, "get_product_info", {"product_query": "SKU001"})
        summary = execute_data_tool(db, "get_sales_summary", {"product_query": "SKU001", "days": 30})
        trend = execute_data_tool(db, "get_sales_trend", {"product_query": "SKU001", "days": 7})
        top_products = execute_data_tool(db, "get_top_products", {"limit": 3, "days": 30})
        reviews = execute_data_tool(db, "get_product_reviews", {"product_query": "SKU001", "limit": 5})
        inventory = execute_data_tool(db, "get_inventory", {"product_query": "SKU001"})
        assert product["sku"] == "SKU001"
        assert summary["quantity"] > 0 and summary["days"] == 30
        assert len(trend["trend"]) == 7
        assert len(top_products["products"]) == 3
        assert len(reviews["reviews"]) == 5
        assert inventory["inventory"] == product["inventory"]
    finally:
        db.close()


def test_data_tool_dispatcher_rejects_invalid_names_and_arguments(client):
    db = SessionLocal()
    try:
        try:
            execute_data_tool(db, "drop_all_tables", {})
        except DataToolError as exc:
            assert exc.status_code == 404
        else:
            raise AssertionError("unknown tool should be rejected")
    finally:
        db.close()
    assert client.post("/api/data-tools/get_sales_summary", json={"arguments": {"product_query": "SKU001", "days": 91}}).status_code == 422
    assert client.post("/api/data-tools/get_inventory", json={"arguments": {"product_query": "NOT-FOUND"}}).status_code == 404


def test_data_tool_api_executes_a_whitelisted_tool(client):
    response = client.post("/api/data-tools/get_sales_summary", json={"arguments": {"product_query": "SKU001", "days": 30}})
    assert response.status_code == 200
    assert response.json()["product"]["sku"] == "SKU001"
    assert response.json()["quantity"] > 0


def test_data_assistant_runs_tool_calling_loop(client, monkeypatch):
    calls = []
    responses = [
        {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [{"id": "call_sales", "type": "function", "function": {"name": "get_sales_summary", "arguments": '{"product_query":"SKU001","days":30}'}}]}}]},
        {"choices": [{"message": {"role": "assistant", "content": "SKU001 最近 30 天销量稳定，具体销量和销售额见已查询数据。"}}]},
    ]

    class FakeResponse:
        def __init__(self, data): self.data = data
        def raise_for_status(self): pass
        def json(self): return self.data

    def fake_post(*args, **kwargs):
        calls.append(kwargs["json"])
        return FakeResponse(responses[len(calls) - 1])

    monkeypatch.setattr("app.services.data_assistant.LLM_API_KEY", "test-key")
    monkeypatch.setattr("app.services.data_assistant.httpx.post", fake_post)
    db = SessionLocal()
    try:
        answer = answer_data_question(db, "SKU001 最近 30 天卖得怎么样？")
    finally:
        db.close()
    assert answer.tools_used == ["销售汇总"]
    assert "SKU001" in answer.answer
    assert calls[0]["tools"] == TOOL_DEFINITIONS
    assert any(message["role"] == "tool" and "quantity" in message["content"] for message in calls[1]["messages"])


def test_data_assistant_api_and_missing_key(client, monkeypatch):
    monkeypatch.setattr("app.main.answer_data_question", lambda db, question: DataAssistantAnswer(answer=f"已查询：{question}", tools_used=["商品库存"]))
    response = client.post("/api/assistant/chat", json={"question": "SKU001 库存多少？"})
    assert response.status_code == 200
    assert response.json()["tools_used"] == ["商品库存"]

    monkeypatch.setattr("app.services.data_assistant.LLM_API_KEY", "")
    db = SessionLocal()
    try:
        try:
            answer_data_question(db, "查询销量")
        except DataAssistantError as exc:
            assert exc.status_code == 503
        else:
            raise AssertionError("missing key should be reported")
    finally:
        db.close()


def test_data_assistant_clarifies_vague_questions_without_calling_model(monkeypatch):
    monkeypatch.setattr("app.services.data_assistant.LLM_API_KEY", "test-key")
    monkeypatch.setattr("app.services.data_assistant.httpx.post", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("model should not be called")))
    db = SessionLocal()
    try:
        answer = answer_data_question(db, "趋势")
    finally:
        db.close()
    assert "补充" in answer.answer
    assert answer.tools_used == []


def test_sales_decline_analysis_uses_real_context_and_has_local_fallback(monkeypatch):
    requests = []

    class FakeResponse:
        def raise_for_status(self): pass
        def json(self): return {"choices": [{"message": {"content": "SKU001 近期销量下降，库存正常，低分评论可能是需要持续关注的因素。"}}]}

    def fake_post(*args, **kwargs):
        requests.append(kwargs["json"])
        return FakeResponse()

    monkeypatch.setattr("app.services.data_assistant.LLM_API_KEY", "test-key")
    monkeypatch.setattr("app.services.data_assistant.httpx.post", fake_post)
    db = SessionLocal()
    try:
        answer = answer_data_question(db, "帮我分析一下SKU001最近销量下降的原因")
    finally:
        db.close()
    assert answer.tools_used == ["销售趋势", "商品信息", "商品库存", "商品评论"]
    assert "SKU001" in answer.answer
    prompt = requests[0]["messages"][1]["content"]
    assert "sales_comparison" in prompt and "negative_rate" in prompt

    class EmptyResponse:
        def raise_for_status(self): pass
        def json(self): return {"choices": [{"message": {"content": ""}}]}

    monkeypatch.setattr("app.services.data_assistant.httpx.post", lambda *args, **kwargs: EmptyResponse())
    db = SessionLocal()
    try:
        fallback = answer_data_question(db, "分析 SKU001 销量下降原因")
    finally:
        db.close()
    assert "数据依据" in fallback.answer


def _taobao_style_workbook_bytes() -> bytes:
    from openpyxl import Workbook

    workbook = Workbook()
    products = workbook.active
    products.title = "商品导出"
    products.append(["商品ID", "商家编码", "商品标题", "商品类目", "一口价", "总库存", "商品状态", "创建时间"])
    products.append([10001, "TB001", "云朵护颈枕", "家居", 159, 80, "在售", "2026-08-01 10:00:00"])
    products.append([10002, "TB002", "旅行收纳包", "服饰", 69, 120, "在售", "2026-08-02 10:00:00"])
    orders = workbook.create_sheet("订单明细导出")
    orders.append(["订单编号", "下单时间", "买家昵称", "商品ID", "商家编码", "商品名称", "SKU规格", "商品单价", "购买数量", "商品实付金额", "订单状态"])
    orders.append(["202608010001", "2026-08-10 09:30:00", "买家A", 10001, "TB001", "云朵护颈枕", "默认", 159, 2, 318, "交易成功"])
    orders.append(["202608010002", "2026-08-10 11:30:00", "买家B", 10001, "TB001", "云朵护颈枕", "默认", 159, 1, 159, "交易成功"])
    orders.append(["202608010003", "2026-08-10 11:40:00", "买家C", 10002, "TB002", "旅行收纳包", "默认", 69, 1, 69, "交易关闭"])
    reviews = workbook.create_sheet("评价导出")
    reviews.append(["评价编号", "订单编号", "商品ID", "商家编码", "商品名称", "评价等级", "评价内容", "评价时间"])
    reviews.append(["R001", "202608010001", 10001, "TB001", "云朵护颈枕", "好评", "柔软舒服。", "2026-08-12 12:00:00"])
    payload = BytesIO()
    workbook.save(payload)
    return payload.getvalue()


def test_data_import_preview_and_commit_replaces_only_business_data(client):
    workbook = _taobao_style_workbook_bytes()
    preview = client.post("/api/data-import/preview", files={"file": ("淘宝数据.xlsx", workbook, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}, data={"import_type": "auto"})
    assert preview.status_code == 200
    data = preview.json()
    assert data["summary"] == {"products": 2, "orders": 3, "reviews": 1}
    assert {item["kind"] for item in data["sheets"]} == {"products", "orders", "reviews"}
    assert client.post("/api/data-import/commit", files={"file": ("淘宝数据.xlsx", workbook)}, data={"import_type": "auto", "replace_existing": "false"}).status_code == 400
    try:
        commit = client.post("/api/data-import/commit", files={"file": ("淘宝数据.xlsx", workbook)}, data={"import_type": "auto", "replace_existing": "true"})
        assert commit.status_code == 200
        assert commit.json()["products"] == 2
        assert commit.json()["sales_records"] == 1
        assert commit.json()["skipped_orders"] == 1
        dashboard = client.get("/api/dashboard").json()
        assert dashboard["metrics"]["product_count"] == 2
        assert dashboard["metrics"]["total_orders"] == 2
        assert dashboard["metrics"]["total_revenue"] == 477
        assert client.get("/api/products", params={"page": 1, "page_size": 10}).json()["items"][0]["sku"] == "TB001"
    finally:
        reset_and_seed()


def test_data_import_accepts_gbk_csv_with_selected_type(client):
    content = "商家编码,商品标题,商品类目,一口价,总库存\nCSV001,测试商品,家居,88,12\n".encode("gb18030")
    response = client.post("/api/data-import/preview", files={"file": ("商品导出.csv", content, "text/csv")}, data={"import_type": "products"})
    assert response.status_code == 200
    assert response.json()["summary"]["products"] == 1
