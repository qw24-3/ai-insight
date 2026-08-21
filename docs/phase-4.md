# Phase 4 - Tool Calling 数据工具

本阶段只实现可被大模型调用的受限数据工具，不实现聊天页面（该页面属于 Phase 5）。

## 工具清单

- `get_product_info`：SKU 或商品名称查询基础信息。
- `get_sales_summary`：查询最近 1 至 90 天销量、销售额、订单数。
- `get_sales_trend`：查询逐日销售趋势。
- `get_top_products`：查询最近 1 至 90 天销量 Top 1 至 10。
- `get_product_reviews`：查询最近 1 至 20 条评论。
- `get_inventory`：查询库存与在售状态。

工具定义采用 OpenAI Compatible Function Calling 格式。每项查询都通过 SQLAlchemy 从 SQLite 读取真实数据；模型未来只能选择工具和传入参数，不能执行任意 SQL 或修改数据。

为便于验证，后端提供：

- `GET /api/data-tools`：查看可用工具定义。
- `POST /api/data-tools/{tool_name}`：以 JSON 参数手动执行一个工具。
