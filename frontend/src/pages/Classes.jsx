import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Copy, Plus, Trash2, Users } from 'lucide-react'
import { api, copyText, fmtDate } from '../lib/api'
import { Alert, EmptyState, PageHeader, Spinner } from '../components/ui'

export default function Classes() {
  const [classes, setClasses] = useState(null)
  const [form, setForm] = useState({ name: '', subject: 'General' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(null)

  const load = useCallback(() => api('/api/classes').then(setClasses).catch((e) => setError(e.message)), [])
  useEffect(() => {
    load()
  }, [load])

  const create = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await api('/api/classes', { method: 'POST', body: form })
      setForm({ name: '', subject: form.subject })
      load()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const remove = async (c) => {
    if (!confirm(`Delete class ${c.name}? Students keep their own data; only the class grouping is removed.`)) return
    await api(`/api/classes/${c.id}`, { method: 'DELETE' })
    load()
  }

  return (
    <div>
      <PageHeader
        title="My Classes"
        subtitle="Create a class, share its code, and see which topics the whole class struggles with. Students join from their Settings page."
      />
      <div className="grid gap-6 lg:grid-cols-3">
        <form onSubmit={create} className="card space-y-3">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <Plus className="h-4 w-4 text-indigo-600" aria-hidden="true" /> New class
          </h2>
          <div>
            <label className="label" htmlFor="cname">
              Class name
            </label>
            <input id="cname" className="input" placeholder="e.g. Class 10 B Biology" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required minLength={2} />
          </div>
          <div>
            <label className="label" htmlFor="csubj">
              Subject
            </label>
            <input id="csubj" className="input" placeholder="Biology" value={form.subject} onChange={(e) => setForm({ ...form, subject: e.target.value })} />
          </div>
          <button className="btn-primary w-full" type="submit" disabled={busy}>
            {busy && <Spinner />} Create class
          </button>
          {error && <Alert>{error}</Alert>}
        </form>

        <div className="lg:col-span-2">
          {classes === null ? (
            <div className="flex items-center gap-2 text-sm text-slate-500">
              <Spinner /> Loading...
            </div>
          ) : classes.length === 0 ? (
            <EmptyState icon={Users} title="No classes yet" body="Create a class on the left, then give students the 6-character code." />
          ) : (
            <ul className="space-y-3">
              {classes.map((c) => (
                <li key={c.id} className="card flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <Link to={`/classes/${c.id}`} className="text-base font-semibold text-indigo-700 hover:underline">
                      {c.name}
                    </Link>
                    <div className="text-xs text-slate-500">
                      {c.subject}, {c.student_count} student(s), created {fmtDate(c.created_at)}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <code className="rounded-lg bg-slate-100 px-3 py-1.5 font-mono text-base tracking-widest text-slate-900">{c.code}</code>
                    <button
                      className="btn-secondary"
                      onClick={async () => {
                        await copyText(c.code)
                        setCopied(c.id)
                        setTimeout(() => setCopied(null), 1500)
                      }}
                    >
                      <Copy className="h-4 w-4" aria-hidden="true" /> {copied === c.id ? 'Copied' : 'Copy code'}
                    </button>
                    <Link to={`/classes/${c.id}`} className="btn-primary">
                      Analytics
                    </Link>
                    <button className="btn-ghost text-red-600" onClick={() => remove(c)} aria-label={`Delete ${c.name}`}>
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  )
}
