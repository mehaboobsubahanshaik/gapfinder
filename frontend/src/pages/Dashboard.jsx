import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { LineChart as LineIcon, TrendingUp } from 'lucide-react'
import { api, fmtDate } from '../lib/api'
import { Alert, EmptyState, PageHeader, Spinner } from '../components/ui'

const PALETTE = ['#4f46e5', '#0891b2', '#d97706', '#dc2626', '#059669', '#7c3aed', '#db2777', '#65a30d']

export default function Dashboard() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api('/api/dashboard').then(setData).catch((e) => setError(e.message))
  }, [])

  const overall = useMemo(
    () => (data ? data.attempts.map((a, i) => ({ attempt: `#${i + 1}`, score: a.score_pct, id: a.id })) : []),
    [data],
  )

  const perTopic = useMemo(() => {
    if (!data) return []
    const rows = data.attempts.map((a, i) => ({ attempt: `#${i + 1}`, attempt_no: i + 1 }))
    const names = Object.fromEntries(data.topics.map((t) => [t.id, t.name]))
    for (const s of data.series) {
      const row = rows[s.attempt_no - 1]
      if (row && names[s.topic_id]) row[names[s.topic_id]] = s.accuracy_pct
    }
    return rows
  }, [data])

  const topicNames = useMemo(() => {
    if (!data) return []
    const used = new Set(data.series.map((s) => s.topic_id))
    return data.topics.filter((t) => used.has(t.id)).map((t) => t.name)
  }, [data])

  if (error) return <Alert>{error}</Alert>
  if (!data)
    return (
      <div className="flex items-center gap-2 text-sm text-slate-500">
        <Spinner /> Loading...
      </div>
    )

  if (data.attempts.length === 0)
    return (
      <div>
        <PageHeader title="Progress" subtitle="Score improvements across attempts, overall and per topic." />
        <EmptyState
          icon={LineIcon}
          title="No graded attempts yet"
          body="Take a diagnostic quiz, then re-test after revising. Attempt-over-attempt improvement shows up here."
          action={
            <Link to="/quiz" className="btn-primary">
              Take a quiz
            </Link>
          }
        />
      </div>
    )

  const best = data.best_improvement

  return (
    <div>
      <PageHeader title="Progress" subtitle="Score improvements across attempts, overall and per topic." />

      <div className="mb-6 grid gap-3 sm:grid-cols-3">
        <Stat label="Graded attempts" value={data.attempts.length} />
        <Stat label="Latest score" value={`${data.attempts[data.attempts.length - 1].score_pct}%`} />
        <Stat
          label="Biggest improvement"
          value={best && best.delta > 0 ? `+${best.delta} pts` : '-'}
          sub={best && best.delta > 0 ? `${best.name}: ${best.from_pct}% to ${best.to_pct}% (attempt ${best.from_attempt} to ${best.to_attempt})` : 'Re-test a topic to measure improvement'}
          icon={TrendingUp}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="card">
          <h2 className="text-sm font-semibold text-slate-900">Overall score per attempt</h2>
          <div className="mt-3 h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={overall} margin={{ top: 8, right: 16, bottom: 0, left: -16 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="attempt" tick={{ fontSize: 12 }} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 12 }} unit="%" />
                <Tooltip formatter={(v) => [`${v}%`, 'Score']} />
                <Line type="monotone" dataKey="score" stroke="#4f46e5" strokeWidth={2.5} dot={{ r: 4 }} activeDot={{ r: 6 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </section>
        <section className="card">
          <h2 className="text-sm font-semibold text-slate-900">Accuracy per topic</h2>
          <p className="text-xs text-slate-500">A topic only has a point on attempts that tested it.</p>
          <div className="mt-3 h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={perTopic} margin={{ top: 8, right: 16, bottom: 0, left: -16 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="attempt" tick={{ fontSize: 12 }} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 12 }} unit="%" />
                <Tooltip formatter={(v) => `${v}%`} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                {topicNames.map((name, i) => (
                  <Line key={name} type="monotone" dataKey={name} stroke={PALETTE[i % PALETTE.length]} strokeWidth={2} dot={{ r: 3 }} connectNulls />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </section>
      </div>

      <section className="card mt-6">
        <h2 className="text-sm font-semibold text-slate-900">Attempt history</h2>
        <table className="mt-2 w-full text-left text-sm">
          <thead className="text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="py-2 pr-3">Attempt</th>
              <th className="py-2 pr-3">Date</th>
              <th className="py-2 pr-3">Correct</th>
              <th className="py-2 pr-3">Score</th>
              <th className="py-2" />
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {data.attempts.map((a, i) => (
              <tr key={a.id}>
                <td className="py-2 pr-3 font-medium">#{i + 1}</td>
                <td className="py-2 pr-3 text-slate-600">{fmtDate(a.created_at)}</td>
                <td className="py-2 pr-3">
                  {a.correct_count}/{a.total_questions}
                </td>
                <td className="py-2 pr-3 font-semibold">{a.score_pct}%</td>
                <td className="py-2 text-right">
                  <Link to={`/quiz/${a.id}`} className="text-indigo-700 hover:underline">
                    Review
                  </Link>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  )
}

function Stat({ label, value, sub, icon: Icon }) {
  return (
    <div className="card py-4">
      <div className="flex items-center justify-between">
        <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</div>
        {Icon && <Icon className="h-4 w-4 text-emerald-600" aria-hidden="true" />}
      </div>
      <div className="mt-1 text-2xl font-bold text-slate-900">{value}</div>
      {sub && <div className="mt-0.5 text-xs text-slate-500">{sub}</div>}
    </div>
  )
}
