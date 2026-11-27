import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, fmtDate, fmtDay } from '../lib/api'
import { Alert, PageHeader, ProgressBar, Spinner, StatusPill } from '../components/ui'

export default function ChildOverview() {
  const { studentId } = useParams()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api(`/api/family/children/${studentId}`).then(setData).catch((e) => setError(e.message))
  }, [studentId])

  if (error) return <Alert>{error}</Alert>
  if (!data)
    return (
      <div className="flex items-center gap-2 text-sm text-slate-500">
        <Spinner /> Loading...
      </div>
    )

  const { summary, topics, untested, attempts, reviews } = data
  const tiers = ['Weak', 'Medium', 'Strong']
  const chart = attempts.map((a) => ({ attempt: `#${a.attempt_no}`, score: a.score_pct }))

  return (
    <div>
      <PageHeader
        title={summary.name}
        subtitle={`${summary.attempts} graded attempt(s), ${summary.topics_tested} of ${summary.topics_total} topics tested${summary.last_active ? `, last active ${fmtDate(summary.last_active)}` : ''}`}
        actions={
          <Link to="/family" className="btn-secondary">
            Back to My Children
          </Link>
        }
      />

      <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Tile label="Latest score" value={summary.latest_score == null ? '-' : `${summary.latest_score}%`} sub={summary.first_score != null && summary.attempts > 1 ? `first attempt ${summary.first_score}%` : ''} />
        <Tile label="Weak topics" value={summary.weak} tone="text-red-700" />
        <Tile label="Strong topics" value={summary.strong} tone="text-emerald-700" />
        <Tile label="Reviews due" value={summary.due_reviews} />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="min-w-0 space-y-6 lg:col-span-2">
          {tiers.map((tier) => {
            const items = topics.filter((t) => t.status === tier)
            if (items.length === 0) return null
            return (
              <section key={tier}>
                <h2 className="mb-2 flex items-center gap-2 text-sm font-semibold text-slate-900">
                  <StatusPill status={tier} />
                </h2>
                <div className="space-y-2">
                  {items.map((t) => (
                    <article key={t.topic_id} className="card py-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-medium text-slate-900">
                          {t.topic} <span className="text-xs font-normal text-slate-500">{t.subject}</span>
                        </span>
                        <span className="text-sm font-semibold tabular-nums">{t.accuracy_pct}%</span>
                      </div>
                      <ProgressBar value={t.accuracy_pct} status={t.status} className="mt-2 max-w-xs" />
                      <p className="mt-2 text-sm text-slate-700">{t.reason}</p>
                    </article>
                  ))}
                </div>
              </section>
            )
          })}
          {topics.length === 0 && (
            <section className="card">
              <p className="text-sm text-slate-500">No quiz taken yet. Results appear here after the first diagnostic quiz.</p>
            </section>
          )}
          {untested.length > 0 && (
            <section className="card">
              <h2 className="text-sm font-semibold text-slate-900">Not tested yet</h2>
              <div className="mt-2 flex flex-wrap gap-1">
                {untested.map((u) => (
                  <span key={u.topic} className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-600">
                    {u.topic}
                  </span>
                ))}
              </div>
            </section>
          )}
        </div>

        <aside className="min-w-0 space-y-6">
          <section className="card">
            <h2 className="text-sm font-semibold text-slate-900">Score per attempt</h2>
            {chart.length === 0 ? (
              <p className="mt-2 text-sm text-slate-500">No attempts yet.</p>
            ) : (
              <div className="mt-2 h-44">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chart} margin={{ top: 8, right: 8, bottom: 0, left: -20 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="attempt" tick={{ fontSize: 11 }} />
                    <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} unit="%" />
                    <Tooltip formatter={(v) => [`${v}%`, 'Score']} />
                    <Line type="monotone" dataKey="score" stroke="#4f46e5" strokeWidth={2} dot={{ r: 3 }} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </section>
          <section className="card">
            <h2 className="text-sm font-semibold text-slate-900">Upcoming reviews</h2>
            {reviews.length === 0 ? (
              <p className="mt-2 text-sm text-slate-500">None scheduled yet.</p>
            ) : (
              <ul className="mt-2 space-y-1.5 text-sm">
                {reviews.map((r) => (
                  <li key={r.topic_id} className="flex items-center justify-between gap-2">
                    <span className="truncate">{r.topic}</span>
                    <span className={r.due ? 'font-semibold text-red-700' : 'text-slate-500'}>{r.due ? 'due now' : fmtDay(r.next_review_at)}</span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </aside>
      </div>
    </div>
  )
}

function Tile({ label, value, sub, tone = 'text-slate-900' }) {
  return (
    <div className="card py-4">
      <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</div>
      <div className={`mt-1 text-2xl font-bold ${tone}`}>{value}</div>
      {sub && <div className="text-xs text-slate-500">{sub}</div>}
    </div>
  )
}
