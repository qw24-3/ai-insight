import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api'
import { ErrorNotice, Loading, Empty } from '../components/StateNotice'
import { StatCard } from '../components/StatCard'
import type { DashboardData } from '../types'
import { formatCurrency, formatDate, formatNumber } from '../utils'

export function Dashboard() {
  const [data, setData] = useState<DashboardData | null>(null)
  const [error, setError] = useState('')
  useEffect(() => { api.dashboard().then(setData).catch((err: Error) => setError(err.message)) }, [])
  if (error) return <ErrorNotice message={error} />
  if (!data) return <Loading />
  return <>
    <section className="page-heading"><div><p className="eyebrow">运营概览</p><h1>数据看板</h1><p>基于本地 Demo 数据的实时经营概览</p></div></section>
    <section className="stat-grid">
      <StatCard label="商品总数" value={formatNumber(data.metrics.product_count)} hint="当前在售商品" />
      <StatCard label="总销售额" value={formatCurrency(data.metrics.total_revenue)} hint="90 天累计" />
      <StatCard label="总订单数" value={formatNumber(data.metrics.total_orders)} hint="90 天累计" />
      <StatCard label="当前库存" value={formatNumber(data.metrics.inventory)} hint="全商品可用库存" />
    </section>
    <section className="panel chart-panel"><div className="panel-heading"><div><h2>近 30 天销售趋势</h2><p>每日全商品销量</p></div></div>
      {data.sales_trend.length ? <ResponsiveContainer width="100%" height={290}><LineChart data={data.sales_trend}><CartesianGrid strokeDasharray="3 3" stroke="#e6eaf0" /><XAxis dataKey="date" tickFormatter={formatDate} minTickGap={28} /><YAxis /><Tooltip labelFormatter={formatDate} formatter={(value) => [formatNumber(Number(value)), '销量']} /><Line type="monotone" dataKey="quantity" stroke="#5163e8" strokeWidth={3} dot={false} /></LineChart></ResponsiveContainer> : <Empty message="暂无销售趋势数据" />}
    </section>
    <section className="two-column">
      <article className="panel"><div className="panel-heading"><div><h2>销量 Top 10 商品</h2><p>按 90 天累计销量排序</p></div><Link to="/products">查看商品</Link></div>
        <DataTable headers={['商品', '销量', '销售额']} rows={data.top_products.map((item) => [<Link to={`/products/${item.id}`}>{item.name}<small>{item.sku}</small></Link>, formatNumber(item.quantity), formatCurrency(item.revenue)])} empty="暂无销量数据" />
      </article>
      <article className="panel"><div className="panel-heading"><div><h2>销量下降明显</h2><p>近 14 天对比前 14 天</p></div></div>
        <DataTable headers={['商品', '近期销量', '下降幅度']} rows={data.declining_products.map((item) => [<Link to={`/products/${item.id}`}>{item.name}<small>{item.sku}</small></Link>, formatNumber(item.recent_quantity), <span className="danger">↓ {item.decline_rate}%</span>])} empty="暂无下降趋势商品" />
      </article>
    </section>
    <section className="panel"><div className="panel-heading"><div><h2>差评率较高的商品</h2><p>评分 1–2 星占全部评论的比例</p></div></div>
      <DataTable headers={['商品', '评论数', '差评率']} rows={data.high_negative_rate_products.map((item) => [<Link to={`/products/${item.id}`}>{item.name}<small>{item.sku}</small></Link>, formatNumber(item.review_count), <span className="danger">{item.negative_rate}%</span>])} empty="暂无评论数据" />
    </section>
  </>
}

function DataTable({ headers, rows, empty }: { headers: string[]; rows: React.ReactNode[][]; empty: string }) {
  if (!rows.length) return <Empty message={empty} />
  return <div className="table-wrap"><table><thead><tr>{headers.map((header) => <th key={header}>{header}</th>)}</tr></thead><tbody>{rows.map((row, index) => <tr key={index}>{row.map((cell, cellIndex) => <td key={cellIndex}>{cell}</td>)}</tr>)}</tbody></table></div>
}
