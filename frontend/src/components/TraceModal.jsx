import { useEffect, useState } from 'react'
import { Database, Sparkles } from 'lucide-react'
import { api } from '../lib/api'
import { Alert, Modal, Spinner } from './ui'

/** Shows Stage A (what was retrieved) and Stage B (what the model was asked) for one question. */
export default function TraceModal({ questionId, onClose }) {
  const [trace, setTrace] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api(`/api/quiz/questions/${questionId}/trace`).then(setTrace).catch((e) => setError(e.message))
  }, [questionId])

  return (
    <Modal title="How this question was made" onClose={onClose} wide>
      {error && <Alert>{error}</Alert>}
      {!trace && !error && (
        <div className="flex items-center gap-2 text-sm text-slate-500">
          <Spinner /> Loading...
        </div>
      )}
      {trace && (
        <div className="grid gap-5 md:grid-cols-2">
          <section className="rounded-xl border border-slate-200 bg-slate-50 p-4">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <Database className="h-4 w-4 text-indigo-600" aria-hidden="true" /> Passages retrieved from your files
            </h3>
            <dl className="mt-3 space-y-1 text-xs text-slate-600">
              <div>
                <dt className="inline font-medium text-slate-800">Query: </dt>
                <dd className="inline">{trace.retrieval.query}</dd>
              </div>
              <div>
                <dt className="inline font-medium text-slate-800">Store: </dt>
                <dd className="inline">
                  {trace.retrieval.vector_store}, embeddings: {trace.retrieval.embedding_provider}
                </dd>
              </div>
              <div>
                <dt className="inline font-medium text-slate-800">Filter: </dt>
                <dd className="inline font-mono">{JSON.stringify(trace.retrieval.filter)}</dd>
              </div>
              <div>
                <dt className="inline font-medium text-slate-800">Top-k: </dt>
                <dd className="inline">{trace.retrieval.top_k}</dd>
              </div>
            </dl>
            <ol className="mt-3 space-y-2">
              {trace.retrieval.chunks.map((c, i) => (
                <li key={i} className="rounded-lg border border-slate-200 bg-white p-3 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-indigo-700">{c.citation}</span>
                    {typeof c.similarity === 'number' && <span className="text-slate-400">sim {c.similarity.toFixed(2)}</span>}
                  </div>
                  <p className="mt-1 whitespace-pre-wrap text-slate-700">{c.content}</p>
                </li>
              ))}
            </ol>
          </section>
          <section className="rounded-xl border border-slate-200 bg-slate-50 p-4">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <Sparkles className="h-4 w-4 text-indigo-600" aria-hidden="true" /> Prompt sent to the model ({trace.generation.model})
            </h3>
            <p className="mt-1 text-xs text-slate-600">Only the passages on the left were given to the model, inside this prompt:</p>
            <pre className="prompt mt-2">{trace.generation.prompt}</pre>
            <h4 className="mt-3 text-xs font-semibold uppercase tracking-wide text-slate-500">Structured output</h4>
            <pre className="prompt mt-1">{JSON.stringify(trace.generation.output, null, 2)}</pre>
          </section>
        </div>
      )}
    </Modal>
  )
}
