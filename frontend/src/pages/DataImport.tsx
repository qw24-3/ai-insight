import { ChangeEvent, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import type { DataImportPreview, DataImportResult, ImportKind } from '../types'

const KIND_LABELS: Record<ImportKind, string> = { products: '商品', orders: '订单明细', reviews: '评价' }

export function DataImport() {
  const [file, setFile] = useState<File | null>(null)
  const [importType, setImportType] = useState('auto')
  const [preview, setPreview] = useState<DataImportPreview | null>(null)
  const [result, setResult] = useState<DataImportResult | null>(null)
  const [confirmed, setConfirmed] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  function chooseFile(event: ChangeEvent<HTMLInputElement>) {
    const selected = event.target.files?.[0] ?? null
    setFile(selected)
    setPreview(null)
    setResult(null)
    setConfirmed(false)
    setError('')
  }

  async function previewFile() {
    if (!file) return setError('请先选择一个 .xlsx 或 .csv 文件。')
    setLoading(true); setError(''); setResult(null)
    try {
      setPreview(await api.previewImport(file, importType))
    } catch (err) {
      setPreview(null)
      setError(err instanceof Error ? err.message : '文件解析失败，请重试。')
    } finally { setLoading(false) }
  }

  async function commitFile() {
    if (!file || !confirmed) return
    setLoading(true); setError('')
    try {
      setResult(await api.commitImport(file, importType))
    } catch (err) {
      setError(err instanceof Error ? err.message : '导入失败，请重试。')
    } finally { setLoading(false) }
  }

  return <div className="import-page">
    <section className="page-heading">
      <div><p className="eyebrow">本地经营数据</p><h1>Excel / CSV 数据导入</h1><p>把店铺导出的商品、订单和评价数据导入到本地看板中。</p></div>
    </section>

    <section className="panel import-guide">
      <div className="import-guide-icon">1</div>
      <div><h2>先解析预览，再确认替换</h2><p>支持淘宝店铺常见导出字段；订单明细会自动按“日期 + 商品”汇总为销售趋势。导入只会替换本地商品、销售和评论数据，不会删除企业知识库中的文件。</p></div>
    </section>

    <section className="panel">
      <div className="panel-heading"><div><h2>选择店铺数据文件</h2><p>Excel 可同时包含商品、订单明细和评价三个工作表；CSV 请先选择它对应的数据类型。</p></div></div>
      <div className="import-controls">
        <label className="file-picker"><input type="file" accept=".xlsx,.csv" onChange={chooseFile} />选择文件</label>
        <span className="file-name">{file?.name ?? '尚未选择文件'}</span>
        <select value={importType} onChange={event => { setImportType(event.target.value); setPreview(null); setResult(null) }} disabled={loading}>
          <option value="auto">自动识别（Excel 推荐）</option>
          <option value="products">商品数据（CSV）</option>
          <option value="orders">订单明细（CSV）</option>
          <option value="reviews">评价数据（CSV）</option>
        </select>
        <button className="primary-button" disabled={loading || !file} onClick={previewFile}>{loading ? '正在解析…' : '解析并预览'}</button>
      </div>
      <p className="import-hint">文件大小不超过 10 MB。当前不连接淘宝账号或在线店铺 API；你可以直接使用商家后台导出的本地表格。</p>
    </section>

    {error && <p className="import-error">{error}</p>}

    {preview && <section className="import-preview">
      <section className="panel preview-summary">
        <div><p className="eyebrow">识别结果</p><h2>{preview.filename}</h2></div>
        <div className="summary-chips">
          {(Object.entries(preview.summary) as [ImportKind, number][]).map(([kind, count]) => <span key={kind}>{KIND_LABELS[kind]} <strong>{count}</strong> 条</span>)}
        </div>
        {preview.warnings.map(item => <p className="import-warning" key={item}>提示：{item}</p>)}
      </section>

      {preview.sheets.map(sheet => <section className="panel" key={sheet.name}>
        <div className="panel-heading"><div><h2>{sheet.name} <span className="category-chip">{KIND_LABELS[sheet.kind]}</span></h2><p>已识别 {sheet.total_rows} 行有效数据</p></div></div>
        <div className="mapping-list">{sheet.mapping.map(item => <span key={`${item.source}-${item.target}`}>{item.source}<b>→</b>{item.target}</span>)}</div>
        {sheet.warnings.map(item => <p className="import-warning" key={item}>提示：{item}</p>)}
        {sheet.sample_rows.length > 0 && <div className="table-wrap import-table"><table><thead><tr>{Object.keys(sheet.sample_rows[0]).map(header => <th key={header}>{header}</th>)}</tr></thead><tbody>{sheet.sample_rows.map((row, index) => <tr key={index}>{Object.entries(row).map(([key, value]) => <td key={key}>{value}</td>)}</tr>)}</tbody></table></div>}
      </section>)}

      <section className="panel import-confirm">
        <label><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} />我已确认：导入将替换当前本地 Demo 的商品、销售和评论数据；企业知识库文件不会删除。</label>
        <button className="primary-button danger-primary" disabled={!confirmed || loading} onClick={commitFile}>{loading ? '正在导入…' : '确认导入并替换数据'}</button>
      </section>
    </section>}

    {result && <section className="panel import-success"><h2>导入完成</h2><p>{result.message}</p><div className="summary-chips"><span>商品 <strong>{result.products}</strong> 个</span><span>销售日记录 <strong>{result.sales_records}</strong> 条</span><span>评价 <strong>{result.reviews}</strong> 条</span></div>{result.skipped_orders > 0 && <p>已跳过 {result.skipped_orders} 条未完成订单。</p>}<Link className="primary-button" to="/">查看更新后的数据看板</Link></section>}
  </div>
}
