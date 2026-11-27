import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { Alert, Spinner } from '../components/ui'
import { Brand } from '../components/Layout'

export default function Login() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [config, setConfig] = useState(null)

  useEffect(() => {
    api('/api/auth/config').then(setConfig).catch(() => setConfig(null))
  }, [])

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await login(email, password)
      navigate('/')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const demoAccounts = config?.demo_accounts || [{ role: 'student', email: 'student@demo.com', password: 'demo123' }]
  const useDemo = (acct) => {
    setEmail(acct.email)
    setPassword(acct.password)
  }

  return (
    <div className="flex min-h-full items-center justify-center bg-gradient-to-br from-indigo-50 via-slate-50 to-emerald-50 p-4">
      <div className="w-full max-w-md">
        <div className="mb-6 flex flex-col items-center text-center">
          <Brand compact />
          <p className="mt-3 text-sm text-slate-500">A study doctor: it tests you, finds what you don't know, and prescribes a revision plan.</p>
        </div>
        <form onSubmit={submit} className="card space-y-4">
          {config && config.llm_ready === false && (
            <Alert kind="warn">The server has no API key configured yet. You can log in, but quizzes and plans will not work until GEMINI_API_KEY is set.</Alert>
          )}
          <div>
            <label className="label" htmlFor="email">
              Email
            </label>
            <input id="email" className="input" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          </div>
          <div>
            <label className="label" htmlFor="password">
              Password
            </label>
            <input
              id="password"
              className="input"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>
          {error && <Alert>{error}</Alert>}
          <button className="btn-primary w-full" type="submit" disabled={busy}>
            {busy && <Spinner />} Log in
          </button>
          <div>
            <p className="mb-1 text-center text-xs text-slate-500">Demo accounts (password demo123)</p>
            <div className="grid grid-cols-3 gap-2">
              {demoAccounts.map((a) => (
                <button key={a.role} type="button" className="btn-secondary capitalize" onClick={() => useDemo(a)}>
                  {a.role}
                </button>
              ))}
            </div>
          </div>
          <p className="text-center text-sm text-slate-500">
            New here?{' '}
            <Link className="font-medium text-indigo-600 hover:underline" to="/register">
              Create an account
            </Link>
          </p>
        </form>
      </div>
    </div>
  )
}
