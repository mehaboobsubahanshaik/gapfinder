import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bell, CalendarPlus, Copy, KeyRound, Link2, RefreshCw, Users } from 'lucide-react'
import { API_BASE, api, copyText, downloadFile, getToken, ROLE_LABELS } from '../lib/api'
import { useAuth } from '../lib/auth'
import { Alert, PageHeader, Spinner } from '../components/ui'

export default function SettingsPage() {
  const { user } = useAuth()
  return (
    <div>
      <PageHeader title="Settings" subtitle="Your account, classes, family links, reminders and integrations." />
      <div className="grid gap-6 lg:grid-cols-2">
        <section className="card">
          <h2 className="text-sm font-semibold text-slate-900">Account</h2>
          <dl className="mt-2 grid grid-cols-3 gap-y-1 text-sm">
            <dt className="text-slate-500">Name</dt>
            <dd className="col-span-2 text-slate-800">{user.name}</dd>
            <dt className="text-slate-500">Email</dt>
            <dd className="col-span-2 text-slate-800">{user.email}</dd>
            <dt className="text-slate-500">Role</dt>
            <dd className="col-span-2 text-slate-800">{ROLE_LABELS[user.role]}</dd>
          </dl>
        </section>
        {user.role === 'student' && <StudentClasses />}
        {user.role === 'student' && <ShareWithParent />}
        {user.role === 'student' && <Reminders />}
        {user.role === 'teacher' && <LmsAccess user={user} />}
        {user.role === 'parent' && <LinkChild />}
      </div>
    </div>
  )
}

function StudentClasses() {
  const [classes, setClasses] = useState([])
  const [code, setCode] = useState('')
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => api('/api/classes/mine').then(setClasses).catch((e) => setError(e.message)), [])
  useEffect(() => {
    load()
  }, [load])

  const join = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    setMsg('')
    try {
      const c = await api('/api/classes/join', { method: 'POST', body: { code: code.trim() } })
      setMsg(`Joined ${c.name}. Your teacher can now see your topic-level results.`)
      setCode('')
      load()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const leave = async (id) => {
    if (!confirm('Leave this class? Your teacher will no longer see your results.')) return
    await api(`/api/classes/leave/${id}`, { method: 'DELETE' })
    load()
  }

  return (
    <section className="card">
      <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
        <Users className="h-4 w-4 text-indigo-600" aria-hidden="true" /> My classes
      </h2>
      <p className="mt-1 text-xs text-slate-500">Join with the code your teacher shares. Teachers see topic-level results for the whole class, never your files or answers.</p>
      {classes.length > 0 && (
        <ul className="mt-3 divide-y divide-slate-100 text-sm">
          {classes.map((c) => (
            <li key={c.id} className="flex items-center justify-between py-2">
              <span>
                <span className="font-medium text-slate-800">{c.name}</span>
                <span className="ml-2 text-xs text-slate-500">
                  {c.subject}, {c.teacher}, code {c.code}
                </span>
              </span>
              <button className="btn-ghost text-xs text-red-600" onClick={() => leave(c.id)}>
                Leave
              </button>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={join} className="mt-3 flex gap-2">
        <input className="input uppercase" placeholder="Class code, e.g. BIO101" value={code} onChange={(e) => setCode(e.target.value)} maxLength={12} required aria-label="Class code" />
        <button className="btn-primary" type="submit" disabled={busy}>
          {busy && <Spinner />} Join
        </button>
      </form>
      {msg && <Alert kind="success" className="mt-2">{msg}</Alert>}
      {error && <Alert className="mt-2">{error}</Alert>}
    </section>
  )
}

function ShareWithParent() {
  const [code, setCode] = useState('')
  const [parents, setParents] = useState([])
  const [copied, setCopied] = useState(false)
  const [error, setError] = useState('')

  const load = useCallback(() => {
    api('/api/family/share-code').then((d) => setCode(d.share_code)).catch((e) => setError(e.message))
    api('/api/family/parents').then(setParents).catch(() => {})
  }, [])
  useEffect(() => {
    load()
  }, [load])

  const rotate = async () => {
    if (!confirm('Generate a new code? Parents already linked stay linked; the old code stops working.')) return
    const d = await api('/api/family/share-code/rotate', { method: 'POST' })
    setCode(d.share_code)
  }

  return (
    <section className="card">
      <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
        <Link2 className="h-4 w-4 text-indigo-600" aria-hidden="true" /> Share progress with a parent
      </h2>
      <p className="mt-1 text-xs text-slate-500">A parent creates a Parent account and enters this code. They see your gap tiers, scores and upcoming reviews, read-only.</p>
      <div className="mt-3 flex items-center gap-2">
        <code className="rounded-lg bg-slate-100 px-3 py-2 font-mono text-lg tracking-widest text-slate-900">{code || '...'}</code>
        <button
          className="btn-secondary"
          onClick={async () => {
            setCopied(await copyText(code))
            setTimeout(() => setCopied(false), 1500)
          }}
        >
          <Copy className="h-4 w-4" aria-hidden="true" /> {copied ? 'Copied' : 'Copy'}
        </button>
        <button className="btn-ghost" onClick={rotate} title="Generate a new code">
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
      {parents.length > 0 && <p className="mt-3 text-xs text-slate-600">Linked parents: {parents.map((p) => p.name || p.email).join(', ')}</p>}
      {error && <Alert className="mt-2">{error}</Alert>}
    </section>
  )
}

function Reminders() {
  const [enabled, setEnabled] = useState(() => {
    try {
      return localStorage.getItem('gapfinder_notify') === '1'
    } catch {
      return false
    }
  })
  const [status, setStatus] = useState('')
  const token = getToken()
  const feed = `${API_BASE || window.location.origin}/api/reviews/calendar.ics?token=${token}`

  const toggle = async () => {
    if (enabled) {
      localStorage.setItem('gapfinder_notify', '0')
      setEnabled(false)
      return
    }
    if (!('Notification' in window)) return setStatus('This browser does not support notifications.')
    const perm = await Notification.requestPermission()
    if (perm === 'granted') {
      localStorage.setItem('gapfinder_notify', '1')
      setEnabled(true)
      setStatus('Enabled. When you open GapFinder with reviews due, a reminder pops up.')
    } else setStatus('Permission was not granted.')
  }

  return (
    <section className="card">
      <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
        <Bell className="h-4 w-4 text-indigo-600" aria-hidden="true" /> Spaced-repetition reminders
      </h2>
      <p className="mt-1 text-xs text-slate-500">
        After every quiz each topic gets a review date: weak topics tomorrow, medium in 3 days, strong in 7 days doubling with each pass. Get reminded two ways:
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <button className="btn-secondary" onClick={toggle}>
          <Bell className="h-4 w-4" aria-hidden="true" /> {enabled ? 'Browser reminders: on' : 'Enable browser reminders'}
        </button>
        <button className="btn-secondary" onClick={() => downloadFile(`/api/reviews/calendar.ics?token=${token}`, 'gapfinder-reviews.ics')}>
          <CalendarPlus className="h-4 w-4" aria-hidden="true" /> Download calendar (.ics)
        </button>
      </div>
      <p className="mt-2 break-all text-xs text-slate-500">
        Calendar apps can also subscribe to this feed URL (keep it private):{' '}
        <button className="text-indigo-700 hover:underline" onClick={() => copyText(feed).then(() => setStatus('Feed URL copied.'))}>
          copy feed URL
        </button>
      </p>
      {status && <p className="mt-2 text-xs text-slate-600">{status}</p>}
      <p className="mt-2 text-xs text-slate-500">
        Due reviews are listed on the <Link to="/gap-report" className="text-indigo-700 hover:underline">Gap Report</Link>.
      </p>
    </section>
  )
}

function LmsAccess({ user }) {
  const [key, setKey] = useState(null) // full key, only right after generation
  const [masked, setMasked] = useState(null)
  const [error, setError] = useState('')
  const base = API_BASE || window.location.origin
  const code = user.classes?.[0]?.code || 'CLASSCODE'

  useEffect(() => {
    api('/api/lms/key').then((d) => setMasked(d.has_key ? d.masked : null)).catch((e) => setError(e.message))
  }, [])

  const generate = async () => {
    if (masked && !confirm('Rotate the key? Existing LMS connections using the old key will stop working.')) return
    const d = await api('/api/lms/key', { method: 'POST' })
    setKey(d.api_key)
    setMasked(d.masked)
  }
  const remove = async () => {
    if (!confirm('Delete the API key?')) return
    await api('/api/lms/key', { method: 'DELETE' })
    setKey(null)
    setMasked(null)
  }

  return (
    <section className="card lg:col-span-2">
      <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
        <KeyRound className="h-4 w-4 text-indigo-600" aria-hidden="true" /> LMS integration (API key)
      </h2>
      <p className="mt-1 text-xs text-slate-500">
        Moodle, Canvas, Google Classroom scripts or any LMS connector can pull your class gradebooks and analytics with this key. Keep it secret; rotate it any time.
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <code className="rounded-lg bg-slate-100 px-3 py-2 font-mono text-sm text-slate-900">{key || masked || 'no key yet'}</code>
        {key && (
          <button className="btn-secondary" onClick={() => copyText(key)}>
            <Copy className="h-4 w-4" aria-hidden="true" /> Copy
          </button>
        )}
        <button className="btn-primary" onClick={generate}>
          {masked ? 'Rotate key' : 'Generate key'}
        </button>
        {masked && (
          <button className="btn-danger" onClick={remove}>
            Delete
          </button>
        )}
      </div>
      {key && <Alert kind="warn" className="mt-2">Copy the key now. For safety it is shown in full only once.</Alert>}
      <h3 className="mt-4 text-xs font-semibold uppercase tracking-wide text-slate-500">Endpoints (header X-API-Key)</h3>
      <pre className="prompt mt-1">{`GET ${base}/api/lms/classes
GET ${base}/api/lms/analytics?class_code=${code}
GET ${base}/api/lms/gradebook?class_code=${code}        # JSON rows
GET ${base}/api/lms/gradebook.csv?class_code=${code}    # CSV: student_email, topic, accuracy_pct, status, ...

curl -H "X-API-Key: <your key>" "${base}/api/lms/gradebook.csv?class_code=${code}"`}</pre>
      {error && <Alert className="mt-2">{error}</Alert>}
    </section>
  )
}

function LinkChild() {
  const [code, setCode] = useState('')
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const link = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    setMsg('')
    try {
      const r = await api('/api/family/link', { method: 'POST', body: { share_code: code.trim() } })
      setMsg(`Linked to ${r.name}. Open My Children to see their progress.`)
      setCode('')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card">
      <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
        <Link2 className="h-4 w-4 text-indigo-600" aria-hidden="true" /> Link a child
      </h2>
      <p className="mt-1 text-xs text-slate-500">Ask your child for the share code shown in their Settings page.</p>
      <form onSubmit={link} className="mt-3 flex gap-2">
        <input className="input uppercase" placeholder="Share code" value={code} onChange={(e) => setCode(e.target.value)} maxLength={16} required aria-label="Share code" />
        <button className="btn-primary" type="submit" disabled={busy}>
          {busy && <Spinner />} Link
        </button>
      </form>
      {msg && (
        <Alert kind="success" className="mt-2">
          {msg} <Link to="/family" className="underline">My Children</Link>
        </Alert>
      )}
      {error && <Alert className="mt-2">{error}</Alert>}
    </section>
  )
}
