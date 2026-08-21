import { FormEvent, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { Empty, ErrorNotice, Loading } from '../components/StateNotice'
import type { ProductListResponse } from '../types'
import { formatCurrency, formatNumber } from '../utils'

const PAGE_SIZE = 8

export function Products() {
  const [keywordInput, setKeywordInput] = useState('')
  const [keyword, setKeyword] = useState('')
  const [category, setCategory] = useState('')
  const [categories, setCategories] = useState<string[]>([])
  const [page, setPage] = useState(1)
  const [data, setData] = useState<ProductListResponse | null>(null)
  const [error, setError] = useState('')
  const load = () => { setData(null); setError(''); api.products({ keyword, category, page, pageSize: PAGE_SIZE }).then(setData).catch((err: Error) => setError(err.message)) }
  useEffect(() => { api.categories().then(setCategories).catch(() => setCategories([])) }, [])
  useEffect(load, [keyword, category, page])
  const submit = (event: FormEvent) => { event.preventDefault(); setPage(1); setKeyword(keywordInput.trim()) }
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1
  return <>
    <section className="page-heading"><div><p className="eyebrow">商品资产</p><h1>商品管理</h1><p>浏览、搜索并查看每件商品的经营数据</p></div></section>
    <form className="filter-bar" onSubmit={submit}><input aria-label="搜索商品" value={keywordInput} onChange={(event) => setKeywordInput(event.target.value)} placeholder="搜索商品名称或 SKU" /><select aria-label="按分类筛选" value={category} onChange={(event) => { setCategory(event.target.value); setPage(1) }}><option value="">全部分类</option>{categories.map((item) => <option key={item} value={item}>{item}</option>)}</select><button type="submit">搜索</button></form>
    {error ? <ErrorNotice message={error} /> : !data ? <Loading /> : data.items.length === 0 ? <Empty message="没有找到符合条件的商品，请调整搜索条件。" /> : <section className="panel"><div className="table-wrap"><table className="products-table"><thead><tr><th>商品</th><th>分类</th><th>价格</th><th>库存</th><th>状态</th><th /></tr></thead><tbody>{data.items.map((item) => <tr key={item.id}><td><strong>{item.name}</strong><small>{item.sku}</small></td><td><span className="category-chip">{item.category}</span></td><td>{formatCurrency(item.price)}</td><td>{formatNumber(item.inventory)}</td><td><span className="status">{item.status}</span></td><td><Link className="text-link" to={`/products/${item.id}`}>查看详情 →</Link></td></tr>)}</tbody></table></div><footer className="pagination"><span>共 {data.total} 件商品</span><div><button disabled={page === 1} onClick={() => setPage(page - 1)}>上一页</button><span>{page} / {pages}</span><button disabled={page === pages} onClick={() => setPage(page + 1)}>下一页</button></div></footer></section>}
  </>
}
