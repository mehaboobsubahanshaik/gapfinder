// Thin fetch wrapper. In local dev VITE_API_URL is empty and Vite proxies /api to FastAPI.
const BASE = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')
export const API_BASE = BASE

export const TOKEN_KEY = 'gapfinder_token'

export function getToken() {
  try {
    return localStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export function setToken(token) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token)
    else localStorage.removeItem(TOKEN_KEY)
  } catch {
    /* storage unavailable */
  }
}

export class ApiError extends Error {
  constructor(message, status, data) {
    super(message)
    this.status = status
    this.data = data
  }
}

export async function api(path, { method = 'GET', body, formData, signal } = {}) {
  const headers = {}
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  let payload
  if (formData) payload = formData
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }
  let res
  try {
    res = await fetch(`${BASE}${path}`, { method, headers, body: payload, signal })
  } catch (err) {
    throw new ApiError('Cannot reach the server. Is the backend running?', 0, null)
  }
  if (res.status === 204) return null
  const text = await res.text()
  let data = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = { detail: text }
  }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`
    if (typeof data?.detail === 'string') msg = data.detail
    else if (Array.isArray(data?.detail)) msg = data.detail.map((d) => d.msg || JSON.stringify(d)).join('; ')
    if (res.status === 401 && token) setToken(null)
    throw new ApiError(msg, res.status, data)
  }
  return data
}

/** Download an authenticated endpoint (CSV, ICS, JSON) as a file. */
export async function downloadFile(path, filename) {
  const headers = {}
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  const res = await fetch(`${BASE}${path}`, { headers })
  if (!res.ok) throw new ApiError(`Download failed (${res.status})`, res.status, null)
  const blob = await res.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    return false
  }
}

export const DOC_TYPE_LABELS = { syllabus: 'Syllabus', notes: 'Study Material', past_paper: 'Past Papers' }

export const ROLE_LABELS = { student: 'Student', teacher: 'Teacher', parent: 'Parent' }

export const STATUS_STYLES = {
  Weak: { pill: 'bg-red-100 text-red-800 ring-red-200', bar: 'bg-red-500', dot: 'bg-red-500', text: 'text-red-700' },
  Medium: { pill: 'bg-amber-100 text-amber-800 ring-amber-200', bar: 'bg-amber-500', dot: 'bg-amber-500', text: 'text-amber-700' },
  Strong: { pill: 'bg-emerald-100 text-emerald-800 ring-emerald-200', bar: 'bg-emerald-500', dot: 'bg-emerald-500', text: 'text-emerald-700' },
  Untested: { pill: 'bg-slate-100 text-slate-700 ring-slate-200', bar: 'bg-slate-400', dot: 'bg-slate-400', text: 'text-slate-600' },
}

export function fmtDate(iso) {
  if (!iso) return ''
  const d = new Date(iso.endsWith('Z') || iso.includes('+') ? iso : iso + 'Z')
  return d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

export function fmtDay(iso) {
  if (!iso) return ''
  const d = new Date(iso.endsWith('Z') || iso.includes('+') ? iso : iso + 'Z')
  return d.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })
}
