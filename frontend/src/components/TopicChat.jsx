import { useEffect, useRef, useState } from 'react'
import { Send, X } from 'lucide-react'
import { api } from '../lib/api'
import { Alert, CitationBadge, Spinner, cls } from './ui'

/**
 * "Explain this topic" side panel. Every answer comes from the same retrieve-then-generate
 * pipeline as the quiz, and the retrieved chunks are shown under the answer so the grounding
 * is visible.
 */
export default function TopicChat({ initialTopicId, onClose }) {
  const [topics, setTopics] = useState([])
  const [topicId, setTopicId] = useState(initialTopicId || '')
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const bottomRef = useRef(null)

  useEffect(() => {
    api('/api/topics')
      .then((d) => {
        setTopics(d.topics)
        if (!initialTopicId && d.topics.length) setTopicId(d.topics[0].id)
      })
      .catch((e) => setError(e.message))
  }, [initialTopicId])

  useEffect(() => {
    if (!topicId) return
    setError('')
    api(`/api/chat/${topicId}`)
      .then((h) => setMessages(h.map((m) => ({ role: m.role, content: m.content, citations: m.citations }))))
      .catch(() => setMessages([]))
  }, [topicId])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, busy])

  const send = async (e) => {
    e?.preventDefault()
    const text = input.trim()
    if (!text || !topicId || busy) return
    setInput('')
    setError('')
    setMessages((m) => [...m, { role: 'user', content: text }])
    setBusy(true)
    try {
      const res = await api('/api/chat', { method: 'POST', body: { topic_id: Number(topicId), message: text } })
      setMessages((m) => [...m, { role: 'assistant', content: res.answer, citations: res.citations, retrieved: res.retrieved }])
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const topic = topics.find((t) => t.id === Number(topicId))

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-slate-900/30" onClick={onClose}>
      <aside
        className="flex h-full w-full max-w-md flex-col bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-label="Explain this topic"
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">Explain this topic</h2>
            <p className="text-xs text-slate-500">Answers only from your uploaded material</p>
          </div>
          <button className="btn-ghost px-2 py-1" onClick={onClose} aria-label="Close chat">
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="border-b border-slate-200 px-4 py-2">
          <label className="label" htmlFor="chat-topic">
            Topic
          </label>
          <select id="chat-topic" className="input" value={topicId} onChange={(e) => setTopicId(e.target.value)}>
            {topics.length === 0 && <option value="">No topics yet - build the topic map first</option>}
            {topics.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
                {new Set(topics.map((x) => x.subject || 'General')).size > 1 ? ` (${t.subject || 'General'})` : ''}
              </option>
            ))}
          </select>
        </div>
        <div className="flex-1 space-y-3 overflow-y-auto px-4 py-3">
          {messages.length === 0 && topic && (
            <div className="rounded-lg bg-slate-50 p-3 text-sm text-slate-600">
              Ask anything about <strong>{topic.name}</strong>, for example "Explain the light reaction in simple words" or "Why is double circulation needed?".
            </div>
          )}
          {messages.map((m, i) => (
            <div key={i} className={cls('flex', m.role === 'user' ? 'justify-end' : 'justify-start')}>
              <div className={cls('min-w-0 max-w-[90%] rounded-xl px-3 py-2 text-sm', m.role === 'user' ? 'bg-indigo-600 text-white' : 'bg-slate-100 text-slate-800')}>
                <div className="whitespace-pre-wrap">{m.content}</div>
                {m.role === 'assistant' && m.citations?.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1">
                    {m.citations.map((c) => (
                      <CitationBadge key={c} citation={c} />
                    ))}
                  </div>
                )}
                {m.retrieved?.length > 0 && (
                  <details className="mt-2 text-xs text-slate-600">
                    <summary className="cursor-pointer font-medium">Retrieved {m.retrieved.length} chunk(s) used for this answer</summary>
                    <ul className="mt-1 space-y-1">
                      {m.retrieved.map((r, j) => (
                        <li key={j} className="rounded border border-slate-200 bg-white p-2">
                          <div className="font-medium text-indigo-700">{r.citation}</div>
                          <div className="mt-0.5 line-clamp-4">{r.content}</div>
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </div>
            </div>
          ))}
          {busy && (
            <div className="flex items-center gap-2 text-xs text-slate-500">
              <Spinner /> Looking through your notes...
            </div>
          )}
          {error && <Alert>{error}</Alert>}
          <div ref={bottomRef} />
        </div>
        <form onSubmit={send} className="flex gap-2 border-t border-slate-200 p-3">
          <input
            className="input"
            placeholder={topicId ? 'Ask a question about this topic' : 'Build a topic map first'}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={!topicId || busy}
            aria-label="Your question"
          />
          <button className="btn-primary" type="submit" disabled={!topicId || busy || !input.trim()} aria-label="Send">
            <Send className="h-4 w-4" />
          </button>
        </form>
      </aside>
    </div>
  )
}
