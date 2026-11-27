import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { HeartHandshake, Link2 } from 'lucide-react'
import { api, fmtDate } from '../lib/api'
import { Alert, EmptyState, PageHeader, Spinner, StatusPill } from '../components/ui'

export default function Family() {
  const [children, setChildren] = useState(null)
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(() => api('/api/family/children').then(setChildren).catch((e) => setError(e.message)), [])
  useEffect(() => {
    load()
  }, [load])

  const link = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await api('/api/family/link', { method: 'POST', body: { share_code: code.trim() } })
      setCode('')
      load()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const unlink = async (c) => {
    if (!confirm(`Stop following ${c.name}?`)) return
    await api(`/api/family/children/${c.student_id}`, { method: 'DELETE' })
    load()
  }

  return (
    <div>
      <PageHeader title="My Children" subtitle="A read-only view of each linked student: gap tiers, scores over time and upcoming reviews. You never see their files or answers." />
      <form onSubmit={link} className="card mb-6 flex flex-wrap items-end gap-3">
        <div className="min-w-56 flex-1">
          <label className="label" htmlFor="share">
            Share code from your child's Settings page
          </label>
          <input id="share" className="input uppercase" value={code} onChange={(e) => setCode(e.target.value)} placeholder="e.g. STUDENT1" maxLength={16} required />
        </div>
        <button className="btn-primary" type="submit" disabled={busy}>
          {busy ? <Spinner /> : <Link2 className="h-4 w-4" aria-hidden="true" />} Link child
        </button>
        {error && <Alert className="w-full">{error}</Alert>}
      </form>

      {children === null ? (
        <div className="flex items-center gap-2 text-sm text-slate-500">
          <Spinner /> Loading...
        </div>
      ) : children.length === 0 ? (
        <EmptyState icon={HeartHandshake} title="No children linked yet" body="Enter the share code above. Your child finds it under Settings to Share progress with a parent." />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          {children.map((c) => (
            <article key={c.student_id} className="card">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h2 className="text-base font-semibold text-slate-900">{c.name}</h2>
                  <p className="text-xs text-slate-500">{c.email}</p>
                </div>
                <button className="btn-ghost text-xs text-red-600" onClick={() => unlink(c)}>
                  Unlink
                </button>
              </div>
              <dl className="mt-3 grid grid-cols-3 gap-2 text-center">
                <div className="rounded-lg bg-slate-50 p-2">
                  <dt className="text-[11px] uppercase text-slate-500">Attempts</dt>
                  <dd className="text-lg font-bold text-slate-900">{c.attempts}</dd>
                </div>
                <div className="rounded-lg bg-slate-50 p-2">
                  <dt className="text-[11px] uppercase text-slate-500">Latest</dt>
                  <dd className="text-lg font-bold text-slate-900">{c.latest_score == null ? '-' : `${c.latest_score}%`}</dd>
                </div>
                <div className="rounded-lg bg-slate-50 p-2">
                  <dt className="text-[11px] uppercase text-slate-500">Reviews due</dt>
                  <dd className="text-lg font-bold text-slate-900">{c.due_reviews}</dd>
                </div>
              </dl>
              <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
                <StatusPill status="Weak" /> {c.weak}
                <StatusPill status="Medium" /> {c.medium}
                <StatusPill status="Strong" /> {c.strong}
                <span className="ml-auto text-slate-500">{c.last_active ? `active ${fmtDate(c.last_active)}` : 'no quiz yet'}</span>
              </div>
              <Link to={`/family/${c.student_id}`} className="btn-primary mt-4 w-full">
                View progress
              </Link>
            </article>
          ))}
        </div>
      )}
    </div>
  )
}
