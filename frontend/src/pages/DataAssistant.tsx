import { FormEvent, useEffect, useRef, useState } from 'react'
import { api } from '../api'
import type { DataAssistantAnswer } from '../types'

const EXAMPLE_QUESTIONS = [
  'SKU001 最近 30 天卖得怎么样？',
  '最近销量最高的 5 个商品是什么？',
  'SKU001 最近主要有什么差评？',
  'SKU001 现在还有多少库存？',
  '帮我分析一下 SKU001 最近销量下降的原因。',
]

type ChatMessage = { role: 'user' | 'assistant'; content: string; tools_used?: string[] }

export function DataAssistant() {
  const [question, setQuestion] = useState('')
  const [loading, setLoading] = useState(false)
  const messageEndRef = useRef<HTMLDivElement>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([
    { role: 'assistant', content: '你好，我可以查询商品、销量、趋势、Top 商品、评论和库存。试着问我一个经营数据问题。' },
  ])

  useEffect(() => { messageEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [messages, loading])

  const ask = async (event?: FormEvent, preset?: string) => {
    event?.preventDefault()
    const text = (preset ?? question).trim()
    if (text.length < 2 || loading) return
    setMessages((items) => [...items, { role: 'user', content: text }])
    setQuestion(''); setLoading(true)
    try {
      const result: DataAssistantAnswer = await api.askDataAssistant(text)
      setMessages((items) => [...items, { role: 'assistant', content: result.answer, tools_used: result.tools_used }])
    } catch (err) {
      setMessages((items) => [...items, { role: 'assistant', content: `本次查询失败：${err instanceof Error ? err.message : '请稍后重试。'}` }])
    } finally { setLoading(false) }
  }

  return <>
    <section className="page-heading"><div><p className="eyebrow">AI 数据助手</p><h1>用自然语言查询经营数据</h1><p>AI 会调用受限的数据工具，从本地数据库读取真实结果后回答；也支持销量下降综合分析。</p></div></section>
    <section className="assistant-shell panel">
      <div className="assistant-intro"><span>✦</span><div><strong>企业经营数据问答</strong><p>可查询商品、销量、趋势、Top 商品、评论和库存。</p></div></div>
      <div className="chat-messages" aria-live="polite">
        {messages.map((message, index) => <article className={`chat-message ${message.role}`} key={`${message.role}-${index}`}><p>{message.content}</p>{message.tools_used?.length ? <div className="tool-chips"><small>已查询：</small>{message.tools_used.map((tool) => <span key={tool}>{tool}</span>)}</div> : null}</article>)}
        {loading && <article className="chat-message assistant typing"><span className="spinner" />正在查询真实业务数据…</article>}
        <div ref={messageEndRef} />
      </div>
      <div className="assistant-examples">{EXAMPLE_QUESTIONS.map((item) => <button key={item} onClick={() => ask(undefined, item)} disabled={loading}>{item}</button>)}</div>
      <form className="assistant-form" onSubmit={ask}><textarea value={question} onChange={(event) => setQuestion(event.target.value)} rows={3} placeholder="例如：SKU001 最近 30 天卖得怎么样？" /><button className="primary-button" type="submit" disabled={loading || question.trim().length < 2}>{loading ? '查询中…' : '发送问题'}</button></form>
    </section>
  </>
}
