import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bell, CalendarPlus, CheckCircle2, Repeat } from 'lucide-react'
import { api, downloadFile, fmtDay, getToken } from '../lib/api'
import { Alert, StatusPill } from './ui'

/** Spaced-repetition reminders: what is due now and what comes next. */
export default function ReviewsCard() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  const load = useCallback(() => api('/api/reviews').then(setData).catch((e) => setError(e.message)), [])
  useEffect(() => {
    load()
  }, [load])

  // Browser notification when reviews are due (opt-in from Settings)
  useEffect(() => {
    if (!data || data.due.length === 0) return
    let enabled = false
    try {
      enabled = localStorage.getItem('gapfinder_notify') === '1'
    } catch {
      /* ignore */
    }
    if (enabled && 'Notification' in window && Notification.permission === 'granted') {
      const key = `gapfinder_notified_${new Date().toDateString()}`
      if (!sessionStorage.getItem(key)) {
        sessionStorage.setItem(key, '1')
        new Notification('GapFinder: revision due', { body: `${data.due.length} topic(s) to revise today: ${data.due.map((d) => d.topic).slice(0, 3).join(', ')}` })
      }
    }
  }, [data])

  const done = async (topicId) => {
    await api(`/api/reviews/${topicId}/done`, { method: 'POST' })
    load()
  }

  if (error) return <Alert>{error}</Alert>
  if (!data || data.total === 0) return null

  return (
    <section className="card mb-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <Repeat className="h-4 w-4 text-indigo-600" aria-hidden="true" /> Spaced repetition
          <span className="text-xs font-normal text-slate-500">weak topics come back in 1 day, medium in 3, strong in 7 and then double</span>
        </h2>
        <div className="flex gap-2">
          <button className="btn-ghost text-xs" onClick={() => downloadFile(`/api/reviews/calendar.ics?token=${getToken()}`, 'gapfinder-reviews.ics')}>
            <CalendarPlus className="h-4 w-4" aria-hidden="true" /> Add to calendar
          </button>
          <Link to="/settings" className="btn-ghost text-xs">
            <Bell className="h-4 w-4" aria-hidden="true" /> Reminders
          </Link>
        </div>
      </div>
      <div className="mt-3 grid gap-4 md:grid-cols-2">
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wide text-red-700">Due now ({data.due.length})</h3>
          {data.due.length === 0 ? (
            <p className="mt-1 text-sm text-slate-500">Nothing due today.</p>
          ) : (
            <ul className="mt-1 space-y-1.5">
              {data.due.map((r) => (
                <li key={r.topic_id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-red-100 bg-red-50/50 px-3 py-1.5 text-sm">
                  <span className="flex items-center gap-2">
                    <span className="font-medium text-slate-900">{r.topic}</span>
                    <StatusPill status={r.status} />
                  </span>
                  <span className="flex gap-1">
                    <Link to={`/quiz?topic=${r.topic_id}`} className="btn-ghost px-2 py-1 text-xs text-indigo-700">
                      Re-test
                    </Link>
                    <button className="btn-ghost px-2 py-1 text-xs" onClick={() => done(r.topic_id)} title="I revised this today">
                      <CheckCircle2 className="h-4 w-4" aria-hidden="true" /> Revised
                    </button>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Coming up</h3>
          {data.upcoming.length === 0 ? (
            <p className="mt-1 text-sm text-slate-500">-</p>
          ) : (
            <ul className="mt-1 space-y-1 text-sm">
              {data.upcoming.slice(0, 6).map((r) => (
                <li key={r.topic_id} className="flex items-center justify-between gap-2">
                  <span className="truncate">
                    {r.topic} <span className="text-xs text-slate-400">every {r.interval_days}d</span>
                  </span>
                  <span className="shrink-0 text-xs text-slate-500">{fmtDay(r.next_review_at)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </section>
  )
}
