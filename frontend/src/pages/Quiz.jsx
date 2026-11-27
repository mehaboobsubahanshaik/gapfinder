import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { CheckCircle2, ClipboardList, Eye, XCircle } from 'lucide-react'
import { api, fmtDate } from '../lib/api'
import TraceModal from '../components/TraceModal'
import { Alert, CitationBadge, EmptyState, PageHeader, Spinner, cls } from '../components/ui'

export default function Quiz() {
  const { attemptId } = useParams()
  const navigate = useNavigate()
  if (attemptId) return <AttemptView attemptId={Number(attemptId)} onBack={() => navigate('/quiz')} />
  return <QuizStart />
}

function QuizStart() {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [topics, setTopics] = useState(null)
  const [attempts, setAttempts] = useState([])
  const [selected, setSelected] = useState(() => (params.get('topic') ? [Number(params.get('topic'))] : []))
  const [perTopic, setPerTopic] = useState(2)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    Promise.all([api('/api/topics'), api('/api/quiz/attempts')])
      .then(([t, a]) => {
        setTopics(t.topics)
        setAttempts(a)
      })
      .catch((e) => setError(e.message))
  }, [])

  const toggle = (id) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]))

  const start = async () => {
    setBusy(true)
    setError('')
    try {
      const att = await api('/api/quiz/start', { method: 'POST', body: { topic_ids: selected, questions_per_topic: perTopic } })
      navigate(`/quiz/${att.id}`)
    } catch (e) {
      setError(e.message)
      setBusy(false)
    }
  }

  if (topics === null && !error)
    return (
      <div className="flex items-center gap-2 text-sm text-slate-500">
        <Spinner /> Loading...
      </div>
    )

  return (
    <div>
      <PageHeader
        title="Diagnostic Quiz"
        subtitle="Every question is generated from your own study material and carries a citation to the exact section it came from."
      />
      {error && <Alert className="mb-4">{error}</Alert>}
      {topics && topics.length === 0 ? (
        <EmptyState
          icon={ClipboardList}
          title="No topics to test yet"
          body="Upload your syllabus and study material, build the topic map, and the quiz will be ready."
          action={
            <Link to="/" className="btn-primary">
              Go to Materials
            </Link>
          }
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="card space-y-4 lg:col-span-2">
            <div>
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-900">Topics to test</h2>
                <div className="flex gap-2 text-xs">
                  <button className="text-indigo-600 hover:underline" onClick={() => setSelected(topics.map((t) => t.id))}>
                    All
                  </button>
                  <button className="text-indigo-600 hover:underline" onClick={() => setSelected([])}>
                    None
                  </button>
                </div>
              </div>
              <p className="text-xs text-slate-500">Leave empty to let GapFinder pick the weakest and most-examined topics (max 8 per sitting).</p>
              {[...new Set(topics.map((t) => t.subject || 'General'))].sort().map((subj, _, arr) => (
                <div key={subj} className="mt-3">
                  {arr.length > 1 && <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{subj}</div>}
                  <div className="flex flex-wrap gap-2">
                    {topics
                      .filter((t) => (t.subject || 'General') === subj)
                      .map((t) => (
                        <button
                          key={t.id}
                          type="button"
                          onClick={() => toggle(t.id)}
                          className={cls(
                            'rounded-full border px-3 py-1 text-sm',
                            selected.includes(t.id) ? 'border-indigo-500 bg-indigo-600 text-white' : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50',
                          )}
                          aria-pressed={selected.includes(t.id)}
                        >
                          {t.name}
                          {t.past_paper_frequency > 0 && <span className="ml-1 opacity-70">({t.past_paper_frequency} in past papers)</span>}
                        </button>
                      ))}
                  </div>
                </div>
              ))}
            </div>
            <div className="flex flex-wrap items-end gap-4">
              <div>
                <label className="label" htmlFor="per-topic">
                  Questions per topic
                </label>
                <select id="per-topic" className="input w-28" value={perTopic} onChange={(e) => setPerTopic(Number(e.target.value))}>
                  {[1, 2, 3, 4].map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </select>
              </div>
              <button className="btn-primary" onClick={start} disabled={busy}>
                {busy ? <Spinner /> : <ClipboardList className="h-4 w-4" aria-hidden="true" />}
                {busy ? 'Generating questions from your notes...' : 'Start quiz'}
              </button>
            </div>
            {busy && <p className="text-xs text-slate-500">This can take up to a minute when several topics are selected.</p>}
          </div>
          <div className="card">
            <h2 className="text-sm font-semibold text-slate-900">Previous attempts</h2>
            {attempts.length === 0 ? (
              <p className="mt-2 text-sm text-slate-500">No attempts yet.</p>
            ) : (
              <ul className="mt-2 divide-y divide-slate-100 text-sm">
                {attempts.map((a) => (
                  <li key={a.id} className="flex items-center justify-between py-2">
                    <div>
                      <Link to={`/quiz/${a.id}`} className="font-medium text-indigo-700 hover:underline">
                        Attempt #{a.id}
                      </Link>
                      <div className="text-xs text-slate-500">{fmtDate(a.created_at)}</div>
                    </div>
                    <div className="text-right">
                      {a.status === 'graded' ? (
                        <span className="font-semibold text-slate-900">{a.score_pct}%</span>
                      ) : (
                        <span className="rounded bg-amber-100 px-2 py-0.5 text-xs text-amber-800">in progress</span>
                      )}
                      <div className="text-xs text-slate-500">
                        {a.correct_count}/{a.total_questions}
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

function AttemptView({ attemptId, onBack }) {
  const [attempt, setAttempt] = useState(null)
  const [answers, setAnswers] = useState({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [trace, setTrace] = useState(null)

  const load = useCallback(() => api(`/api/quiz/attempts/${attemptId}`).then(setAttempt).catch((e) => setError(e.message)), [attemptId])
  useEffect(() => {
    load()
  }, [load])

  const graded = attempt?.status === 'graded'
  const unanswered = useMemo(() => (attempt ? attempt.questions.filter((q) => !(answers[q.id] || '').trim()).length : 0), [attempt, answers])

  const submit = async () => {
    if (unanswered > 0 && !confirm(`${unanswered} question(s) are blank and will be marked wrong. Submit anyway?`)) return
    setBusy(true)
    setError('')
    try {
      const res = await api(`/api/quiz/attempts/${attemptId}/submit`, {
        method: 'POST',
        body: { answers: attempt.questions.map((q) => ({ question_id: q.id, answer: answers[q.id] || '' })) },
      })
      setAttempt(res)
      window.scrollTo({ top: 0, behavior: 'smooth' })
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  if (!attempt)
    return error ? (
      <Alert>{error}</Alert>
    ) : (
      <div className="flex items-center gap-2 text-sm text-slate-500">
        <Spinner /> Loading...
      </div>
    )

  const byTopic = attempt.questions.reduce((acc, q) => {
    ;(acc[q.topic_name] = acc[q.topic_name] || []).push(q)
    return acc
  }, {})

  return (
    <div>
      <PageHeader
        title={graded ? `Attempt #${attempt.id}: ${attempt.score_pct}%` : `Attempt #${attempt.id}`}
        subtitle={
          graded
            ? `${attempt.correct_count} of ${attempt.total_questions} correct. Each answer below explains why it is right or wrong, with its source.`
            : `${attempt.total_questions} questions across ${Object.keys(byTopic).length} topics. Answer what you can; blanks count as wrong.`
        }
        actions={
          <>
            <button className="btn-secondary" onClick={onBack}>
              Back to attempts
            </button>
            {graded && (
              <Link to="/gap-report" className="btn-primary">
                See gap report
              </Link>
            )}
          </>
        }
      />
      {error && <Alert className="mb-4">{error}</Alert>}

      <div className="space-y-6">
        {Object.entries(byTopic).map(([topic, qs]) => (
          <section key={topic}>
            <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500">{topic}</h2>
            <div className="space-y-4">
              {qs.map((q, idx) => (
                <QuestionCard
                  key={q.id}
                  q={q}
                  index={attempt.questions.indexOf(q) + 1}
                  graded={graded}
                  value={answers[q.id] || ''}
                  onChange={(v) => setAnswers((a) => ({ ...a, [q.id]: v }))}
                  onTrace={() => setTrace(q.id)}
                />
              ))}
            </div>
          </section>
        ))}
      </div>

      {!graded && (
        <div className="sticky bottom-0 mt-6 flex items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white/95 p-4 shadow-lg backdrop-blur">
          <span className="text-sm text-slate-600">{unanswered === 0 ? 'All questions answered.' : `${unanswered} unanswered`}</span>
          <button className="btn-primary" onClick={submit} disabled={busy}>
            {busy && <Spinner />} {busy ? 'Checking your answers...' : 'Submit answers'}
          </button>
        </div>
      )}

      {trace && <TraceModal questionId={trace} onClose={() => setTrace(null)} />}
    </div>
  )
}

function QuestionCard({ q, index, graded, value, onChange, onTrace }) {
  const ok = q.is_correct
  return (
    <article className={cls('card', graded && (ok ? 'border-emerald-200' : 'border-red-200'))}>
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 flex-1 items-start gap-3">
          {graded ? (
            ok ? (
              <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" aria-label="Correct" />
            ) : (
              <XCircle className="mt-0.5 h-5 w-5 shrink-0 text-red-600" aria-label="Incorrect" />
            )
          ) : (
            <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-slate-100 text-xs font-semibold text-slate-600">{index}</span>
          )}
          <div className="min-w-0 flex-1">
            <p className="text-sm font-medium text-slate-900">{q.question}</p>
            <div className="mt-1.5 flex flex-wrap items-center gap-2">
              <CitationBadge citation={q.citation} />
              <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] uppercase tracking-wide text-slate-500">{q.question_type === 'mcq' ? 'Multiple choice' : 'Short answer'}</span>
            </div>
          </div>
        </div>
        <button className="btn-ghost shrink-0 px-2 py-1 text-xs" onClick={onTrace} title="Show retrieval and generation trace">
          <Eye className="h-4 w-4" aria-hidden="true" /> Trace
        </button>
      </div>

      <div className="mt-3 pl-8">
        {q.question_type === 'mcq' ? (
          <div className="space-y-1.5">
            {q.options.map((opt, i) => {
              const letter = String.fromCharCode(65 + i)
              const chosen = graded ? q.student_answer === opt : value === opt
              const isCorrect = graded && q.correct_answer === opt
              return (
                <label
                  key={i}
                  className={cls(
                    'flex cursor-pointer items-start gap-2 rounded-lg border px-3 py-2 text-sm',
                    graded
                      ? isCorrect
                        ? 'border-emerald-300 bg-emerald-50'
                        : chosen
                          ? 'border-red-300 bg-red-50'
                          : 'border-slate-200'
                      : chosen
                        ? 'border-indigo-400 bg-indigo-50'
                        : 'border-slate-200 hover:bg-slate-50',
                  )}
                >
                  <input type="radio" className="mt-0.5" name={`q-${q.id}`} value={opt} checked={chosen} disabled={graded} onChange={() => onChange(opt)} />
                  <span>
                    <span className="mr-1 font-semibold text-slate-500">{letter}.</span>
                    {opt}
                  </span>
                </label>
              )
            })}
          </div>
        ) : graded ? (
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm">
            <span className="text-xs font-semibold uppercase text-slate-500">Your answer: </span>
            {q.student_answer || <em className="text-slate-400">blank</em>}
          </div>
        ) : (
          <textarea className="input" rows={3} placeholder="Write a one or two sentence answer" value={value} onChange={(e) => onChange(e.target.value)} />
        )}

        {graded && (
          <div className="mt-3 space-y-2 text-sm">
            <div className={cls('rounded-lg px-3 py-2', ok ? 'bg-emerald-50 text-emerald-900' : 'bg-red-50 text-red-900')}>
              <span className="font-semibold">{ok ? 'Correct. ' : 'Incorrect. '}</span>
              {q.feedback}
            </div>
            {!ok && q.question_type !== 'mcq' && (
              <div className="rounded-lg bg-slate-50 px-3 py-2 text-slate-700">
                <span className="text-xs font-semibold uppercase text-slate-500">Model answer: </span>
                {q.correct_answer}
              </div>
            )}
            <div className="text-slate-600">
              <span className="text-xs font-semibold uppercase text-slate-500">Why: </span>
              {q.explanation} <CitationBadge citation={q.citation} className="ml-1 align-middle" />
            </div>
          </div>
        )}
      </div>
    </article>
  )
}
