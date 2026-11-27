import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { GraduationCap, HeartHandshake, Users } from 'lucide-react'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { Alert, Spinner, cls } from '../components/ui'

const ROLES = [
  { value: 'student', label: 'Student', help: 'Upload material, take quizzes, get a plan', icon: GraduationCap },
  { value: 'teacher', label: 'Teacher', help: 'Create classes and see where students struggle', icon: Users },
  { value: 'parent', label: 'Parent', help: "Follow a child's progress, read-only", icon: HeartHandshake },
]

export default function Register() {
  const { register } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState({ name: '', email: '', password: '', invite_code: '', role: 'student' })
  const [inviteRequired, setInviteRequired] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api('/api/auth/config')
      .then((c) => setInviteRequired(Boolean(c.invite_required)))
      .catch(() => {})
  }, [])

  const update = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const user = await register(form)
      navigate(user.role === 'teacher' ? '/classes' : user.role === 'parent' ? '/family' : '/')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-full items-center justify-center bg-gradient-to-br from-indigo-50 via-slate-50 to-emerald-50 p-4">
      <div className="w-full max-w-md">
        <div className="mb-6 text-center">
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Create your account</h1>
          <p className="mt-1 text-sm text-slate-500">Your uploads, quiz attempts and progress are saved to your account.</p>
        </div>
        <form onSubmit={submit} className="card space-y-4">
          <fieldset>
            <legend className="label">I am a</legend>
            <div className="grid grid-cols-3 gap-2">
              {ROLES.map(({ value, label, help, icon: Icon }) => (
                <label
                  key={value}
                  className={cls(
                    'flex cursor-pointer flex-col items-center gap-1 rounded-lg border p-3 text-center text-xs',
                    form.role === value ? 'border-indigo-400 bg-indigo-50' : 'border-slate-200 hover:bg-slate-50',
                  )}
                  title={help}
                >
                  <input type="radio" name="role" value={value} className="sr-only" checked={form.role === value} onChange={update('role')} />
                  <Icon className={cls('h-5 w-5', form.role === value ? 'text-indigo-600' : 'text-slate-400')} aria-hidden="true" />
                  <span className="font-medium text-slate-800">{label}</span>
                </label>
              ))}
            </div>
            <p className="mt-1 text-xs text-slate-500">{ROLES.find((r) => r.value === form.role)?.help}</p>
          </fieldset>
          <div>
            <label className="label" htmlFor="name">
              Name
            </label>
            <input id="name" className="input" value={form.name} onChange={update('name')} autoComplete="name" />
          </div>
          <div>
            <label className="label" htmlFor="email">
              Email
            </label>
            <input id="email" className="input" type="email" value={form.email} onChange={update('email')} autoComplete="email" required />
          </div>
          <div>
            <label className="label" htmlFor="password">
              Password (6+ characters)
            </label>
            <input
              id="password"
              className="input"
              type="password"
              value={form.password}
              onChange={update('password')}
              autoComplete="new-password"
              minLength={6}
              required
            />
          </div>
          {inviteRequired && (
            <div>
              <label className="label" htmlFor="invite">
                Invite code
              </label>
              <input id="invite" className="input" value={form.invite_code} onChange={update('invite_code')} required />
            </div>
          )}
          {error && <Alert>{error}</Alert>}
          <button className="btn-primary w-full" type="submit" disabled={busy}>
            {busy && <Spinner />} Create account
          </button>
          <p className="text-center text-sm text-slate-500">
            Already registered?{' '}
            <Link className="font-medium text-indigo-600 hover:underline" to="/login">
              Log in
            </Link>
          </p>
        </form>
      </div>
    </div>
  )
}
