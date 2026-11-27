import { useEffect, useState } from 'react'
import { Link, useOutletContext } from 'react-router-dom'
import { MessageSquareText, RefreshCw, Stethoscope } from 'lucide-react'
import { api } from '../lib/api'
import { Alert, EmptyState, PageHeader, ProgressBar, Spinner, StatusPill, cls } from '../components/ui'
import ReviewsCard from '../components/ReviewsCard'

const TIER_HELP = {
  Weak: 'Below 50% accuracy, or never tested but frequent in past papers. Needs serious work.',
  Medium: '50-79% accuracy. Partly understood.',
  Strong: '80% or above. Already good.',
  Untested: 'No quiz questions answered yet and not seen in past papers.',
}

export default function GapReport() {
  const { openChat } = useOutletContext()
  const [report, setReport] = useState(null)
  const [subject, setSubject] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    api(`/api/gap-report${subject ? `?subject=${encodeURIComponent(subject)}` : ''}`)
      .then(setReport)
      .catch((e) => setError(e.message))
  }, [subject])

  if (error) return <Alert>{error}</Alert>
  if (!report)
    return (
      <div className="flex items-center gap-2 text-sm text-slate-500">
        <Spinner /> Loading...
      </div>
    )

  if (report.topics.length === 0)
    return (
      <div>
        <PageHeader title="Gap Report" subtitle="Your diagnosis: which topics are weak, medium and strong, and why." />
        <EmptyState
          icon={Stethoscope}
          title="No diagnosis yet"
          body="Upload your syllabus and study material, build the topic map, then take a diagnostic quiz. The gap report appears here."
          action={
            <Link to="/" className="btn-primary">
              Start with your materials
            </Link>
          }
        />
      </div>
    )

  const tiers = ['Weak', 'Medium', 'Strong', 'Untested']
  const multiSubject = (report.subjects || []).length > 1

  return (
    <div>
      <PageHeader
        title="Gap Report"
        subtitle={
          report.attempts_count > 0
            ? `Diagnosis after ${report.attempts_count} graded attempt(s). Each topic uses your most recent attempt on it.`
            : 'Topics come from your syllabus. Take a diagnostic quiz to turn this into a real diagnosis.'
        }
        actions={
          <>
            <Link to="/quiz" className="btn-primary">
              <RefreshCw className="h-4 w-4" aria-hidden="true" /> {report.attempts_count > 0 ? 'Re-test' : 'Take diagnostic quiz'}
            </Link>
            <Link to="/plan" className="btn-secondary">
              Revision plan
            </Link>
          </>
        }
      />

      {multiSubject && (
        <div className="mb-4 flex flex-wrap items-center gap-2" role="tablist" aria-label="Subject">
          <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">Subject</span>
          {['', ...report.subjects].map((s) => (
            <button
              key={s || 'all'}
              role="tab"
              aria-selected={subject === s}
              onClick={() => setSubject(s)}
              className={cls('rounded-full border px-3 py-1 text-xs font-medium', subject === s ? 'border-indigo-500 bg-indigo-600 text-white' : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50')}
            >
              {s || 'All subjects'}
            </button>
          ))}
        </div>
      )}

      <ReviewsCard />

      <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {tiers.map((t) => (
          <div key={t} className="card py-4" title={TIER_HELP[t]}>
            <StatusPill status={t} />
            <div className="mt-2 text-3xl font-bold text-slate-900">{report.summary[t] || 0}</div>
            <div className="text-xs text-slate-500">topic(s)</div>
          </div>
        ))}
      </div>

      {tiers.map((tier) => {
        const items = report.topics.filter((t) => t.status === tier)
        if (items.length === 0) return null
        return (
          <section key={tier} className="mb-8">
            <h2 className="mb-2 flex items-center gap-2 text-sm font-semibold text-slate-900">
              <StatusPill status={tier} /> <span className="font-normal text-slate-500">{TIER_HELP[tier]}</span>
            </h2>
            <div className="space-y-3">
              {items.map((t) => (
                <article key={t.topic_id} className="card">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-base font-semibold text-slate-900">{t.name}</h3>
                        {multiSubject && <span className="rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-600">{t.subject}</span>}
                        {t.past_paper_frequency > 0 && (
                          <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-xs text-indigo-700" title="Questions in your past papers">
                            {t.past_paper_frequency} in past papers
                          </span>
                        )}
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-600" title="(1 - accuracy) x exam weightage">
                          priority {t.priority_score.toFixed(2)}
                        </span>
                      </div>
                      <div className="mt-2 flex items-center gap-3">
                        <ProgressBar value={t.accuracy_pct} status={t.status} className="max-w-xs" />
                        <span className={cls('text-sm font-semibold tabular-nums', t.attempted ? 'text-slate-800' : 'text-slate-400')}>
                          {t.attempted ? `${t.accuracy_pct}% (${t.correct}/${t.total})` : 'not tested'}
                        </span>
                      </div>
                      <p className="mt-2 text-sm text-slate-700">
                        <span className="font-medium text-slate-900">Diagnosis: </span>
                        {t.reason}
                      </p>
                    </div>
                    <div className="flex shrink-0 flex-col gap-2">
                      <button className="btn-secondary" onClick={() => openChat(t.topic_id)}>
                        <MessageSquareText className="h-4 w-4" aria-hidden="true" /> Explain this topic
                      </button>
                      <Link to={`/quiz?topic=${t.topic_id}`} className="btn-ghost text-indigo-700">
                        Re-test this topic
                      </Link>
                    </div>
                  </div>
                </article>
              ))}
            </div>
          </section>
        )
      })}
    </div>
  )
}
