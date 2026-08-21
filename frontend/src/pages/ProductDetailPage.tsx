import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api'
import { ErrorNotice, Loading, Empty } from '../components/StateNotice'
import type { ProductDetail, ReviewAnalysis } from '../types'
import { formatCurrency, formatDate, formatNumber } from '../utils'

export function ProductDetailPage() {
  const { id } = useParams()
  const [product, setProduct] = useState<ProductDetail | null>(null)
  const [error, setError] = useState('')
  const [analysis, setAnalysis] = useState<ReviewAnalysis | null>(null)
  const [analysisError, setAnalysisError] = useState('')
  const [analysisLoading, setAnalysisLoading] = useState(false)

  useEffect(() => {
    setAnalysis(null); setAnalysisError(''); setError('')
    const productId = Number(id)
    if (!Number.isInteger(productId) || productId <= 0) { setError('商品编号无效'); return }
    api.product(productId).then(setProduct).catch((err: Error) => setError(err.message))
  }, [id])

  const runAnalysis = async () => {
    if (!product || analysisLoading) return
    setAnalysisLoading(true); setAnalysisError(''); setAnalysis(null)
    try { setAnalysis(await api.analyzeReviews(product.id)) }
    catch (err) { setAnalysisError(err instanceof Error ? err.message : 'AI 评论分析失败，请稍后重试。') }
    finally { setAnalysisLoading(false) }
  }

  if (error) return <><Link className="back-link" to="/products">← 返回商品列表</Link><ErrorNotice message={error} /></>
  if (!product) return <Loading />
  return <>
    <Link className="back-link" to="/products">← 返回商品列表</Link>
    <section className="detail-hero"><div><p className="eyebrow">{product.sku}</p><h1>{product.name}</h1><p>{product.category} · {product.status} · 上架于 {product.listed_at}</p></div><div className="price">{formatCurrency(product.price)}<small>当前售价</small></div></section>
    <section className="stat-grid detail-stats"><Metric label="近 30 天销量" value={formatNumber(product.sales_summary_30d.quantity)} /><Metric label="近 30 天销售额" value={formatCurrency(product.sales_summary_30d.revenue)} /><Metric label="近 30 天订单数" value={formatNumber(product.sales_summary_30d.order_count)} /><Metric label="当前库存" value={formatNumber(product.inventory)} /></section>
    <section className="two-column detail-columns"><article className="panel chart-panel"><div className="panel-heading"><div><h2>销售趋势</h2><p>近 30 天每日销量</p></div></div>{product.sales_trend.length ? <ResponsiveContainer width="100%" height={280}><LineChart data={product.sales_trend}><CartesianGrid strokeDasharray="3 3" stroke="#e6eaf0" /><XAxis dataKey="date" tickFormatter={formatDate} minTickGap={28} /><YAxis /><Tooltip labelFormatter={formatDate} formatter={(value) => [formatNumber(Number(value)), '销量']} /><Line type="monotone" dataKey="quantity" stroke="#5163e8" strokeWidth={3} dot={false} /></LineChart></ResponsiveContainer> : <Empty message="暂无销售数据" />}</article>
      <article className="panel rating-panel"><p className="eyebrow">用户评价</p><strong>{product.average_rating ?? '—'} <small>/ 5.0</small></strong><div className="stars">{'★'.repeat(Math.round(product.average_rating ?? 0))}<span>{'★'.repeat(5 - Math.round(product.average_rating ?? 0))}</span></div><p>基于 {formatNumber(product.review_count)} 条用户评论</p></article></section>
    <section className="panel"><div className="panel-heading"><div><h2>最近评论</h2><p>展示最新 12 条用户反馈</p></div></div>{product.recent_reviews.length ? <div className="review-list">{product.recent_reviews.map((review) => <article className="review" key={review.id}><div><span className="review-rating">{'★'.repeat(review.rating)}<i>{'★'.repeat(5 - review.rating)}</i></span><time>{new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date(review.reviewed_at))}</time></div><p>{review.content}</p></article>)}</div> : <Empty message="该商品暂无评论" />}</section>
    <section className="panel analysis-panel"><div className="panel-heading"><div><p className="eyebrow">AI 评论分析</p><h2>从近期反馈中提取可行动洞察</h2><p>好评点、差评点和建议由 AI 总结；整体情绪按真实评分稳定计算。</p></div><button className="primary-button" onClick={runAnalysis} disabled={analysisLoading || !product.review_count}>{analysisLoading ? '正在分析…' : analysis ? '重新分析' : '分析用户评论'}</button></div>
      {analysisLoading && <div className="analysis-loading"><span className="spinner" />正在读取评论并生成结构化分析…</div>}
      {analysisError && <p className="analysis-error">{analysisError}</p>}
      {analysis && <div className="analysis-result"><div className="sentiment"><span>整体情绪</span><strong className={`sentiment-${analysis.sentiment}`}>{analysis.sentiment}</strong></div><AnalysisGroup title="主要好评点" items={analysis.positive_points} tone="positive" /><AnalysisGroup title="主要差评点" items={analysis.negative_points} tone="negative" /><AnalysisGroup title="高频问题" items={analysis.common_issues} tone="neutral" /><AnalysisGroup title="AI 改进建议" items={analysis.suggestions} tone="suggestion" /></div>}
    </section>
  </>
}

function Metric({ label, value }: { label: string; value: string }) { return <article className="stat-card"><p>{label}</p><strong>{value}</strong></article> }
function AnalysisGroup({ title, items, tone }: { title: string; items: string[]; tone: string }) { return <article className={`analysis-group ${tone}`}><h3>{title}</h3>{items.length ? <ul>{items.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}</ul> : <p>暂无明确结论</p>}</article> }
