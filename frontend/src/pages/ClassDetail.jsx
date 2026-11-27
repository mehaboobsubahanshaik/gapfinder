import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Download, Users } from 'lucide-react'
import { api, downloadFile, fmtDate } from '../lib/api'
import { Alert, PageHeader, Spinner, StatusPill } from '../components/ui'

export default function ClassDetail() {
  const { classId } = useParams()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  const load = useCallback(() => api(`/api/classes/${classId}`).then(setData).catch((e) => setError(e.message)), [classId])
  useEffect(() => {
    load()
  }, [load])

  if (error) return <Alert>{error}</Alert>
  if (!data)
    return (
      <div className="flex items-center gap-2 text-sm text-slate-500">
        <Spinner /> Loading class analytics...
      </div>
    )

  const { class: cls, overview, struggling_topics, topics, students } = data

  const removeStudent = async (s) => {
    if (!confirm(`Remove ${s.name} from ${cls.name}?`)) return
    await api(`/api/classes/${cls.id}/members/${s.student_id}`, { method: 'DELETE' })
    load()
  }

  return (
    <div>
      <PageHeader
        title={cls.name}
        subtitle={`${cls.subject}. Join code ${cls.code}. Students enter it under Settings, My classes.`}
        actions={
          <>
            <Link to="/classes" className="btn-secondary">
              Back to classes
            </Link>
            <button className="btn-secondary" onClick={() => downloadFile(`/api/classes/${cls.id}/gradebook.csv`, `gapfinder_${cls.code}_gradebook.csv`)}>
              <Download className="h-4 w-4" aria-hidden="true" /> Gradebook CSV
            </button>
            <button className="btn-secondary" onClick={() => downloadFile(`/api/classes/${cls.id}/gradebook`, `gapfinder_${cls.code}_gradebook.json`)}>
              <Download className="h-4 w-4" aria-hidden="true" /> JSON
            </button>
          </>
        }
      />

      <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Tile label="Students" value={overview.students} sub={`${overview.students_with_attempts} with attempts`} />
        <Tile label="Active last 7 days" value={overview.active_last_7_days} />
        <Tile label="Total attempts" value={overview.total_attempts} />
        <Tile label="Average latest score" value={overview.average_latest_score == null ? '-' : `${overview.average_latest_score}%`} />
      </div>

      {topics.length === 0 ? (
        <section className="card mb-6">
          <h2 className="text-sm font-semibold text-slate-900">No results yet</h2>
          <p className="mt-1 text-sm text-slate-500">
            Once students in this class take diagnostic quizzes, their latest per-topic results are aggregated here. Topics with the same name across students line up automatically.
          </p>
        </section>
      ) : (
        <>
          <section className="card mb-6">
            <h2 className="text-sm font-semibold text-slate-900">Where the class struggles most</h2>
            <p className="text-xs text-slate-500">Ranked by the share of students whose latest result on the topic is Weak.</p>
            <ol className="mt-3 space-y-2">
              {struggling_topics.map((t, i) => (
                <li key={t.topic} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 p-3">
                  <span className="flex items-center gap-2">
                    <span className="w-5 text-xs text-slate-400">{i + 1}.</span>
                    <span className="font-medium text-slate-900">{t.topic}</span>
                    <span className="text-xs text-slate-500">{t.subject}</span>
                    {t.past_paper_frequency > 0 && <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-xs text-indigo-700">{t.past_paper_frequency} in past papers</span>}
                  </span>
                  <span className="text-sm text-slate-700">
                    <span className="font-semibold text-red-700">{t.weak_share}%</span> weak, average {t.average_accuracy}%, {t.students_tested} tested
                  </span>
                </li>
              ))}
            </ol>
          </section>

          <section className="card mb-6">
            <h2 className="text-sm font-semibold text-slate-900">All topics</h2>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="py-2 pr-3">Topic</th>
                    <th className="py-2 pr-3">Tested</th>
                    <th className="py-2 pr-3">Avg accuracy</th>
                    <th className="py-2 pr-3">Weak / Medium / Strong</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {topics.map((t) => {
                    const n = t.students_tested || 1
                    return (
                      <tr key={t.topic}>
                        <td className="py-2 pr-3">
                          <div className="font-medium text-slate-800">{t.topic}</div>
                          <div className="text-xs text-slate-500">{t.subject}</div>
                        </td>
                        <td className="py-2 pr-3">{t.students_tested}</td>
                        <td className="py-2 pr-3">
                          <div className="flex items-center gap-2">
                            <div className="h-2 w-28 overflow-hidden rounded-full bg-slate-100">
                              <div className="h-full bg-indigo-500" style={{ width: `${t.average_accuracy}%` }} />
                            </div>
                            <span className="tabular-nums">{t.average_accuracy}%</span>
                          </div>
                        </td>
                        <td className="py-2 pr-3">
                          <div className="flex h-2 w-40 overflow-hidden rounded-full bg-slate-100" title={`${t.weak} weak, ${t.medium} medium, ${t.strong} strong`}>
                            <div className="bg-red-500" style={{ width: `${(100 * t.weak) / n}%` }} />
                            <div className="bg-amber-500" style={{ width: `${(100 * t.medium) / n}%` }} />
                            <div className="bg-emerald-500" style={{ width: `${(100 * t.strong) / n}%` }} />
                          </div>
                          <div className="mt-0.5 text-xs text-slate-500">
                            {t.weak} / {t.medium} / {t.strong}
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}

      <section className="card">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <Users className="h-4 w-4 text-indigo-600" aria-hidden="true" /> Students
        </h2>
        {students.length === 0 ? (
          <p className="mt-2 text-sm text-slate-500">
            Nobody has joined yet. Share the code <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono">{cls.code}</code>.
          </p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="py-2 pr-3">Student</th>
                  <th className="py-2 pr-3">Attempts</th>
                  <th className="py-2 pr-3">Latest score</th>
                  <th className="py-2 pr-3">Gap tiers</th>
                  <th className="py-2 pr-3">Reviews due</th>
                  <th className="py-2 pr-3">Last active</th>
                  <th className="py-2" />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {students.map((s) => (
                  <tr key={s.student_id}>
                    <td className="py-2 pr-3">
                      <div className="font-medium text-slate-800">{s.name}</div>
                      <div className="text-xs text-slate-500">{s.email}</div>
                    </td>
                    <td className="py-2 pr-3">{s.attempts}</td>
                    <td className="py-2 pr-3 font-semibold">{s.latest_score == null ? '-' : `${s.latest_score}%`}</td>
                    <td className="py-2 pr-3">
                      <div className="flex flex-wrap gap-1">
                        <StatusPill status="Weak" /> <span className="text-xs">{s.weak}</span>
                        <StatusPill status="Medium" /> <span className="text-xs">{s.medium}</span>
                        <StatusPill status="Strong" /> <span className="text-xs">{s.strong}</span>
                      </div>
                    </td>
                    <td className="py-2 pr-3">{s.due_reviews}</td>
                    <td className="whitespace-nowrap py-2 pr-3 text-xs text-slate-500">{s.last_active ? fmtDate(s.last_active) : 'never'}</td>
                    <td className="py-2 text-right">
                      <button className="btn-ghost text-xs text-red-600" onClick={() => removeStudent(s)}>
                        Remove
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

function Tile({ label, value, sub }) {
  return (
    <div className="card py-4">
      <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</div>
      <div className="mt-1 text-2xl font-bold text-slate-900">{value}</div>
      {sub && <div className="text-xs text-slate-500">{sub}</div>}
    </div>
  )
}
