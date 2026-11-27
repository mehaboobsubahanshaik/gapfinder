import { AlertCircle, BookOpen, CheckCircle2, Loader2, X } from 'lucide-react'
import { STATUS_STYLES } from '../lib/api'

export function cls(...parts) {
  return parts.filter(Boolean).join(' ')
}

export function Spinner({ className = '' }) {
  return <Loader2 className={cls('h-4 w-4 animate-spin', className)} aria-hidden="true" />
}

export function Alert({ kind = 'error', children, className = '' }) {
  const styles = {
    error: 'border-red-200 bg-red-50 text-red-800',
    info: 'border-indigo-200 bg-indigo-50 text-indigo-900',
    success: 'border-emerald-200 bg-emerald-50 text-emerald-800',
    warn: 'border-amber-200 bg-amber-50 text-amber-900',
  }
  const Icon = kind === 'success' ? CheckCircle2 : AlertCircle
  return (
    <div role={kind === 'error' ? 'alert' : 'status'} className={cls('flex items-start gap-2 rounded-lg border px-3 py-2 text-sm', styles[kind], className)}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  )
}

export function StatusPill({ status, className = '' }) {
  const s = STATUS_STYLES[status] || STATUS_STYLES.Untested
  return (
    <span className={cls('inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ring-inset', s.pill, className)}>
      <span className={cls('h-1.5 w-1.5 rounded-full', s.dot)} aria-hidden="true" />
      {status}
    </span>
  )
}

export function CitationBadge({ citation, className = '' }) {
  if (!citation) return null
  return (
    <span
      title={citation}
      className={cls(
        'inline-flex min-w-0 max-w-full items-center gap-1 rounded-md border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-xs font-medium text-indigo-800',
        className,
      )}
    >
      <BookOpen className="h-3 w-3 shrink-0" aria-hidden="true" />
      <span className="truncate">{citation}</span>
    </span>
  )
}

export function ProgressBar({ value, status, className = '' }) {
  const s = STATUS_STYLES[status] || STATUS_STYLES.Untested
  const pct = Math.max(0, Math.min(100, Number(value) || 0))
  return (
    <div className={cls('h-2 w-full overflow-hidden rounded-full bg-slate-100', className)} role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
      <div className={cls('h-full rounded-full transition-all', s.bar)} style={{ width: `${pct}%` }} />
    </div>
  )
}

export function PageHeader({ title, subtitle, actions }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">{title}</h1>
        {subtitle && <p className="mt-1 max-w-2xl text-sm text-slate-500">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  )
}

export function EmptyState({ icon: Icon, title, body, action }) {
  return (
    <div className="card flex flex-col items-center py-12 text-center">
      {Icon && (
        <div className="mb-3 rounded-full bg-indigo-50 p-3 text-indigo-600">
          <Icon className="h-6 w-6" aria-hidden="true" />
        </div>
      )}
      <h3 className="text-base font-semibold text-slate-900">{title}</h3>
      {body && <p className="mt-1 max-w-md text-sm text-slate-500">{body}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function Modal({ title, onClose, children, wide = false }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4" onClick={onClose} role="dialog" aria-modal="true" aria-label={title}>
      <div
        className={cls('max-h-[90vh] w-full overflow-hidden rounded-xl bg-white shadow-xl', wide ? 'max-w-5xl' : 'max-w-2xl')}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3">
          <h2 className="text-base font-semibold text-slate-900">{title}</h2>
          <button className="btn-ghost px-2 py-1" onClick={onClose} aria-label="Close">
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="max-h-[calc(90vh-56px)] overflow-y-auto p-5">{children}</div>
      </div>
    </div>
  )
}
