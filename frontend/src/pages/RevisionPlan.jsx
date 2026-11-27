import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { CalendarDays, Clock3, Sparkles } from 'lucide-react'
import { api, fmtDate } from '../lib/api'
import { Alert, CitationBadge, EmptyState, PageHeader, Spinner, StatusPill } from '../components/ui'

export default function RevisionPlan() {
  const [plan, setPlan] = useState(null)
  const [loading, setLoading] = useState(true)
  const [days, setDays] = useState(5)
  const [hours, setHours] = useState(2)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    api('/api/plan')
      .then((p) => {
        setPlan(p)
        setDays(p.days)
        setHours(p.hours_per_day)
      })
      .catch(() => setPlan(null))
      .finally(() => setLoading(false))
  }, [])

  const generate = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      setPlan(await api('/api/plan', { method: 'POST', body: { days: Number(days), hours_per_day: Number(hours) } }))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const p = plan?.plan

  return (
    <div>
      <PageHeader
        title="Revision Plan"
        subtitle="Weakest and most-examined topics first, fitted to your time. Re-take a quiz and the plan rebuilds itself: mastered topics shrink or disappear."
      />
      <form onSubmit={generate} className="card mb-6 flex flex-wrap items-end gap-4">
        <div>
          <label className="label" htmlFor="days">
            Days until exam
          </label>
          <input id="days" className="input w-28" type="number" min={1} max={60} value={days} onChange={(e) => setDays(e.target.value)} required />
        </div>
        <div>
          <label className="label" htmlFor="hours">
            Hours per day
          </label>
          <input id="hours" className="input w-28" type="number" min={0.5} max={12} step={0.5} value={hours} onChange={(e) => setHours(e.target.value)} required />
        </div>
        <button className="btn-primary" type="submit" disabled={busy}>
          {busy ? <Spinner /> : <Sparkles className="h-4 w-4" aria-hidden="true" />} {plan ? 'Regenerate plan' : 'Generate plan'}
        </button>
        {plan && (
          <span className="text-xs text-slate-500">
            Generated {fmtDate(plan.created_at)}
            {p?.updated_after_attempt ? `, updated after attempt #${p.updated_after_attempt}` : plan.attempt_id ? `, based on attempt #${plan.attempt_id}` : ', no quiz yet so only exam weightage is used'}
          </span>
        )}
        {error && <Alert className="w-full">{error}</Alert>}
      </form>

      {loading ? (
        <div className="flex items-center gap-2 text-sm text-slate-500">
          <Spinner /> Loading...
        </div>
      ) : !plan ? (
        <EmptyState
          icon={CalendarDays}
          title="No plan yet"
          body="Tell GapFinder how many days and hours you have. For the best plan, take a diagnostic quiz first so weak topics get the most time."
          action={
            <Link to="/quiz" className="btn-secondary">
              Take the quiz first
            </Link>
          }
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="min-w-0 space-y-4 lg:col-span-2">
            {p.days.map((d) => (
              <section key={d.day} className="card">
                <div className="flex items-center justify-between">
                  <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                    <CalendarDays className="h-4 w-4 text-indigo-600" aria-hidden="true" /> Day {d.day}
                  </h2>
                  <span className="flex items-center gap-1 text-xs text-slate-500">
                    <Clock3 className="h-3.5 w-3.5" aria-hidden="true" /> {d.minutes} min
                  </span>
                </div>
                {d.sessions.length === 0 ? (
                  <p className="mt-2 text-sm text-slate-500">Free day. Everything scheduled fits in the earlier days.</p>
                ) : (
                  <ol className="mt-3 space-y-3">
                    {d.sessions.map((s, i) => (
                      <li key={i} className="min-w-0 overflow-hidden rounded-lg border border-slate-200 p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <span className="font-medium text-slate-900">{s.topic}</span>
                            <StatusPill status={s.status} />
                          </div>
                          <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-700">{s.minutes} min</span>
                        </div>
                        <p className="mt-1.5 break-words text-sm text-slate-700">{s.focus}</p>
                        {s.tips?.length > 0 && (
                          <ul className="mt-1.5 list-inside list-disc text-sm text-slate-600">
                            {s.tips.map((t, j) => (
                              <li key={j}>{t}</li>
                            ))}
                          </ul>
                        )}
                        {s.citations?.length > 0 && (
                          <div className="mt-2 flex flex-wrap gap-1">
                            {s.citations.map((c) => (
                              <CitationBadge key={c} citation={c} />
                            ))}
                          </div>
                        )}
                      </li>
                    ))}
                  </ol>
                )}
              </section>
            ))}
          </div>
          <aside className="min-w-0 space-y-4">
            <section className="card">
              <h2 className="text-sm font-semibold text-slate-900">Priority order</h2>
              <p className="text-xs text-slate-500">priority = (1 - accuracy) x exam weightage</p>
              <ol className="mt-2 space-y-1.5 text-sm">
                {p.priority_order.map((t, i) => (
                  <li key={t.topic_id} className="flex items-center justify-between gap-2">
                    <span className="flex min-w-0 items-center gap-2">
                      <span className="w-4 shrink-0 text-xs text-slate-400">{i + 1}.</span>
                      <span className="truncate">{t.name}</span>
                      <StatusPill status={t.status} />
                    </span>
                    <span className="shrink-0 text-xs text-slate-500">{t.minutes ? `${t.minutes} min` : 'skipped'}</span>
                  </li>
                ))}
              </ol>
            </section>
            <section className="card">
              <h2 className="text-sm font-semibold text-slate-900">Budget</h2>
              <p className="mt-1 text-sm text-slate-700">
                {p.allocated_minutes} of {p.total_minutes} minutes scheduled over {plan.days} day(s) at {plan.hours_per_day} h/day.
              </p>
              {p.mastered?.length > 0 && (
                <p className="mt-2 text-sm text-emerald-800">
                  <span className="font-medium">Mastered (light review only): </span>
                  {p.mastered.join(', ')}
                </p>
              )}
            </section>
          </aside>
        </div>
      )}
    </div>
  )
}
