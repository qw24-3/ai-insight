import { ChangeEvent, FormEvent, useEffect, useState } from 'react'
import { api } from '../api'
import { Empty, ErrorNotice, Loading } from '../components/StateNotice'
import type { KnowledgeAnswer, KnowledgeDocument } from '../types'

const EXAMPLE_QUESTIONS = [
  '耳机支持 7 天无理由退货吗？',
  '商品拆封后还能退货吗？',
  '退款一般多久可以到账？',
]

export function KnowledgeBase() {
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState<KnowledgeAnswer | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([])
  const [documentsLoading, setDocumentsLoading] = useState(true)
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState('')
  const [deletingId, setDeletingId] = useState<number | null>(null)

  const loadDocuments = async () => {
    setDocumentsLoading(true)
    try { setDocuments(await api.knowledgeDocuments()) }
    catch (err) { setUploadError(err instanceof Error ? err.message : '文件列表加载失败，请稍后重试。') }
    finally { setDocumentsLoading(false) }
  }

  useEffect(() => { void loadDocuments() }, [])

  const upload = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file || uploading) return
    setUploading(true); setUploadError('')
    try {
      await api.uploadKnowledgeDocument(file)
      await loadDocuments()
    } catch (err) { setUploadError(err instanceof Error ? err.message : '文件上传失败，请稍后重试。') }
    finally { setUploading(false) }
  }

  const removeDocument = async (document: KnowledgeDocument) => {
    if (!window.confirm(`确定删除“${document.name}”吗？删除后将不能再作为问答依据。`)) return
    setDeletingId(document.id); setUploadError('')
    try {
      await api.deleteKnowledgeDocument(document.id)
      setDocuments((items) => items.filter((item) => item.id !== document.id))
    } catch (err) { setUploadError(err instanceof Error ? err.message : '文件删除失败，请稍后重试。') }
    finally { setDeletingId(null) }
  }

  const ask = async (event?: FormEvent, preset?: string) => {
    event?.preventDefault()
    const text = (preset ?? question).trim()
    if (text.length < 2 || loading) return
    setQuestion(text); setLoading(true); setError(''); setAnswer(null)
    try { setAnswer(await api.queryKnowledge(text)) }
    catch (err) { setError(err instanceof Error ? err.message : '知识库查询失败，请稍后重试。') }
    finally { setLoading(false) }
  }

  return <>
    <section className="page-heading"><div><p className="eyebrow">企业知识库</p><h1>政策与文件问答</h1><p>上传自己的办公资料后，系统会从相关文件中检索依据，再由 AI 生成回答。</p></div></section>
    <section className="panel upload-panel"><div className="panel-heading"><div><p className="eyebrow">我的文件</p><h2>上传后即可参与问答</h2><p>支持 PDF、Word（.docx）、TXT、Markdown，单个文件不超过 10 MB。</p></div><label className="primary-button upload-button">{uploading ? '正在上传…' : '上传文件'}<input type="file" accept=".pdf,.docx,.txt,.md" onChange={upload} disabled={uploading} /></label></div>{uploadError && <p className="analysis-error">{uploadError}</p>}{documentsLoading ? <Loading /> : documents.length ? <div className="uploaded-file-list">{documents.map((document) => <article className="uploaded-file" key={document.id}><div><strong>{document.name}</strong><span>{(document.size_bytes / 1024).toFixed(1)} KB · 上传于 {new Date(document.uploaded_at).toLocaleDateString('zh-CN')}</span></div><button className="text-button danger-button" onClick={() => removeDocument(document)} disabled={deletingId === document.id}>{deletingId === document.id ? '删除中…' : '删除'}</button></article>)}</div> : <p className="upload-empty">还没有上传文件。预置政策资料仍可直接问答。</p>}</section>
    <section className="knowledge-hero"><div><span className="knowledge-icon">⌁</span><div><h2>向企业知识库提问</h2><p>回答只会依据预置政策资料和你已上传的文件生成，并显示参考来源。</p></div></div><form onSubmit={ask}><textarea value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="例如：商品拆封后还能退货吗？" rows={3} /><button className="primary-button" type="submit" disabled={loading || question.trim().length < 2}>{loading ? '正在检索…' : '开始问答'}</button></form><div className="example-questions">{EXAMPLE_QUESTIONS.map((item) => <button key={item} onClick={() => ask(undefined, item)} disabled={loading}>{item}</button>)}</div></section>
    {loading && <Loading />}
    {error && <ErrorNotice message={error} />}
    {answer && <section className="knowledge-result"><article className="panel answer-card"><p className="eyebrow">AI 回答</p><p className="answer-text">{answer.answer}</p></article><article className="panel"><div className="panel-heading"><div><p className="eyebrow">参考来源</p><h2>检索到的企业文档</h2></div></div>{answer.sources.length ? <div className="source-list">{answer.sources.map((source) => <article className="source-card" key={`${source.document_name}-${source.chunk_index}`}><strong>{source.document_name}</strong><span>相关度 {Math.round(source.score * 100)}%</span><p>{source.excerpt}</p></article>)}</div> : <Empty message="未检索到可作为回答依据的企业文档。" />}</article></section>}
  </>
}
