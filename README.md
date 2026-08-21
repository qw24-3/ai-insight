# AI Insight — 企业智能数据分析助手

AI Insight 是一个面向企业运营人员的智能数据分析助手。本仓库已完成 **Phase 7（V1）**，并增加了 **V1.1 本地 Excel / CSV 数据导入**：以电商运营数据为例，提供数据库驱动的数据看板、商品查询、AI 评论分析、企业知识库问答、AI 数据助手和销量下降综合分析。

## 当前功能

- Dashboard：核心经营指标、近 30 天销售趋势、销量 Top 10、销量下降商品和高差评率商品。
- 商品列表：关键词搜索、分类筛选与分页。
- 商品详情：商品信息、近 30 天销量汇总、销售趋势、库存、用户评分和近期评论。
- AI 评论分析：通过 OpenAI Compatible API 对商品近期评论进行 Structured Output 总结，展示好评点、差评点、高频问题、整体情绪和改进建议。
  - 同一批评论复用本次服务运行期间的成功结果；整体情绪按评分规则稳定计算，避免模型措辞波动影响经营判断。
- 企业知识库：预置 5 份企业 Markdown 文档，并支持上传自己的 PDF、Word（.docx）、TXT、Markdown 文件（单个不超过 10 MB）。文本会自动切分并存入 SQLite；问答时先本地检索相关片段，再由 LLM 基于这些片段生成回答与来源引用。
- Tool Calling 数据工具：提供商品信息、销售汇总、销售趋势、销量 Top N、商品评论、库存六项受限工具。工具只读真实 SQLite 数据，且不允许模型执行任意 SQL。
- AI 数据助手：聊天式查询入口。DeepSeek 自动调用受限数据工具，再依据返回的真实业务数据作答，并展示本次查询的数据类型。
- 销量下降综合分析：输入“帮我分析一下 SKU001 最近销量下降的原因”，系统固定读取趋势、价格、库存和评论证据，比较最近 14 天与此前 14 天销量后生成可能因素与建议。
- 可重复生成的 Demo 数据：20 个商品、90 天销售记录和 500+ 条评论；SKU001 的近期销量下降并伴随负面评论增加。
- 本地数据导入：支持 `.xlsx` 与 `.csv`。Excel 可读取淘宝风格的商品导出、订单明细导出、评价导出工作表；先显示字段映射与前 5 行预览，确认后再替换本地 Demo 商品、销售和评论数据。

本阶段不包含登录和在线店铺 API 对接；上传的 PDF 需要本身包含可提取文字，扫描图片 PDF 暂不做 OCR。

## 界面预览

### 数据看板

![AI Insight 数据看板](docs/images/dashboard.png)

展示商品总数、销售额、订单数、库存和近 30 天销售趋势，数据由本地 SQLite 聚合得到。

### 商品管理

![AI Insight 商品管理](docs/images/products.png)

支持按商品名称或 SKU 搜索、分类筛选，并可进入单个商品的销售和评论详情。

### AI 评论分析

![AI Insight AI 评论分析](docs/images/review-analysis.png)

DeepSeek 基于真实评论输出结构化的好评点、差评点、高频问题和可执行改进建议。

### 企业知识库

![AI Insight 企业知识库](docs/images/knowledge-base.png)

支持上传 PDF、Word、TXT、Markdown 办公文件；系统先检索相关片段，再让模型基于来源内容回答问题。

### AI 数据助手

![AI Insight AI 数据助手](docs/images/data-assistant.png)

用户可以用自然语言查询商品、销量、趋势、评论和库存；模型通过受限工具读取 SQLite 中的真实业务数据。

### Excel / CSV 数据导入

![AI Insight Excel CSV 数据导入](docs/images/data-import.png)

兼容淘宝店铺常见的商品、订单、评价导出字段；导入前提供自动识别、字段映射和数据预览。

## 技术架构

- 前端：React、TypeScript、Vite、React Router、Recharts
- 后端：FastAPI、SQLAlchemy、SQLite
- 数据：本地 SQLite，由脚本自动初始化

## 运行方式

需要 Python 3.11+ 与 Node.js 20+。

### 1. 配置并启动后端

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python -m app.seed
uvicorn app.main:app --reload --port 8000
```

API 文档位于 `http://127.0.0.1:8000/docs`，健康检查为 `http://127.0.0.1:8000/api/health`。

在 `backend/.env` 中填入你的 `LLM_API_KEY`；仅浏览 Dashboard 和商品数据时可不填，AI 评论、知识库问答和 AI 数据助手需要填写。

### 2. 启动前端

另开一个终端：

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

在浏览器打开 Vite 输出的地址（通常为 `http://localhost:5173`）。前端默认请求 `http://127.0.0.1:8000/api`。

### 3. 运行测试

```powershell
cd backend
pytest

cd ..\frontend
npm run build
```

## 环境变量

后端可复制 `.env.example` 为 `.env`：

```text
DATABASE_URL=sqlite:///./app/data/ai_insight.db
FRONTEND_ORIGIN=http://localhost:5173
LLM_API_KEY=your_api_key_here
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
LLM_STRUCTURED_OUTPUT_MODE=json_schema
```

前端可复制 `.env.example` 为 `.env`：

```text
VITE_API_BASE_URL=http://127.0.0.1:8000/api
```

### 使用 DeepSeek

DeepSeek 使用 OpenAI Compatible 接口，但其 JSON Output 模式需要以下配置：

```text
LLM_API_KEY=你的DeepSeek_API_Key
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-v4-flash
LLM_STRUCTURED_OUTPUT_MODE=json_object
```

API Key 只放在 `backend/.env`，不能提交到 GitHub。

## 上传自己的知识库文件

打开“企业知识库”页面，点击“上传文件”，选择 PDF、`.docx`、`.txt` 或 `.md` 文件即可。上传成功后，文件会出现在“我的文件”列表中，并立即参与问答检索；回答下方会显示实际引用的文件名。可随时点击“删除”移除文件及其索引。

上传文件原件仅保存在本机 `backend/app/knowledge_base/uploads/`，该目录和 SQLite 数据库均不会提交到 Git。

## 导入自己的店铺数据

打开“数据导入”页面后，按以下方式操作：

1. 从淘宝商家后台导出商品、订单明细、评价表，或使用项目提供的示例工作簿。
2. 选择 `.xlsx` 或 `.csv` 文件；Excel 推荐保留“商品导出”“订单明细导出”“评价导出”三个工作表。CSV 则需要在页面选择其类型。
3. 点击“解析并预览”，确认系统识别出的字段映射和样例行。
4. 勾选确认并导入。该操作会替换本地 Demo 的商品、销售和评论数据，但不会删除企业知识库中的文件。

订单明细会按“日期 + SKU”聚合成当前系统使用的每日销售数据；只有“交易成功 / 已完成”等完成状态的订单会计入销售额和订单数。当前版本不直接登录淘宝或调用在线店铺 API，导入的是你本机下载的表格。

## 验证数据工具

启动后端后可打开 `http://127.0.0.1:8000/docs`，查看 `GET /api/data-tools` 的工具定义，或调用 `POST /api/data-tools/get_sales_summary` 并传入：

```json
{"arguments": {"product_query": "SKU001", "days": 30}}
```

AI 数据助手会将这六项工具定义发送给 DeepSeek；模型只负责决定调用哪个工具和组织结果，真实业务数据仍由本地数据库查询。

## Demo 问题

```text
SKU001 最近 30 天销量怎么样？
最近销量最高的 5 个商品是什么？
SKU001 最近有什么主要差评？
为什么 SKU001 最近销量下降？
商品拆封后支持退货吗？
```

## 关键边界

- AI 数据助手只可调用六个只读工具，不能执行任意 SQL 或修改数据库。
- 知识库回答只使用检索到的预置或已上传文件片段；命中的片段会发送给配置的 LLM 组织答案。
- 销量下降分析使用销售趋势、价格、库存和评论等真实数据；结论以“可能因素”表达，不虚构数据库中不存在的原因。
