import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { ChevronRight, FileText, Map, Trash2, UploadCloud } from 'lucide-react'
import { api, DOC_TYPE_LABELS, fmtDate } from '../lib/api'
import { Alert, EmptyState, PageHeader, Spinner, cls } from '../components/ui'

const LOOP = ['Upload', 'Topic map', 'Diagnostic quiz', 'Gap report', 'Revision plan', 'Re-test']

const TYPES = [
  { value: 'syllabus', title: 'Syllabus', help: 'The list of units and topics. Used to build the topic map.' },
  { value: 'notes', title: 'Study Material', help: 'Textbook chapters and notes. Quiz questions and explanations are grounded in these.' },
  { value: 'past_paper', title: 'Past Papers', help: 'Old exam papers. Questions are matched to topics to measure exam weightage.' },
]

export default function Upload() {
  const [docs, setDocs] = useState([])
  const [topics, setTopics] = useState(null)
  const [docType, setDocType] = useState('syllabus')
  const [subject, setSubject] = useState('')
  const [subjects, setSubjects] = useState([])
  const [file, setFile] = useState(null)
  const [busy, setBusy] = useState(false)
  const [building, setBuilding] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const fileRef = useRef(null)

  const load = useCallback(async () => {
    try {
      const [d, t, s] = await Promise.all([api('/api/documents'), api('/api/topics'), api('/api/documents/subjects')])
      setDocs(d)
      setTopics(t)
      setSubjects(s.subjects || [])
      setSubject((cur) => cur || (s.subjects && s.subjects[0]) || 'General')
    } catch (e) {
      setError(e.message)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const upload = async (e) => {
    e.preventDefault()
    if (!file) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('doc_type', docType)
      fd.append('subject', (subject || 'General').trim())
      const d = await api('/api/documents/upload', { method: 'POST', formData: fd })
      setNotice(`Indexed ${d.filename}: ${d.chunk_count} chunks over ${d.page_count} page(s), ${d.sections.length} section heading(s) detected.`)
      setFile(null)
      if (fileRef.current) fileRef.current.value = ''
      await load()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const remove = async (id) => {
    if (!confirm('Remove this document and its indexed chunks?')) return
    try {
      await api(`/api/documents/${id}`, { method: 'DELETE' })
      await load()
    } catch (err) {
      setError(err.message)
    }
  }

  const build = async (subj) => {
    setBuilding(subj)
    setError('')
    setNotice('')
    try {
      const t = await api(`/api/topics/build?subject=${encodeURIComponent(subj)}`, { method: 'POST' })
      setTopics(t)
      const n = t.topics.filter((x) => x.subject === subj).length
      setNotice(`Topic map for ${subj} built: ${n} topics, ${t.past_questions_mapped} past-paper questions mapped in total.`)
    } catch (err) {
      setError(err.message)
    } finally {
      setBuilding(false)
    }
  }

  const docSubjects = [...new Set([...docs.map((d) => d.subject || 'General'), ...(topics?.topics || []).map((t) => t.subject || 'General')])].sort()

  const counts = docs.reduce((acc, d) => ({ ...acc, [d.doc_type]: (acc[d.doc_type] || 0) + 1 }), {})
  const hasTopics = Boolean(topics && topics.topics.length > 0)

  return (
    <div>
      <PageHeader title="Materials & Topic Map" subtitle="Start here: upload your material, build the topic map, then take the diagnostic quiz." />

      <section className="card mb-6 flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:gap-4">
        <span className="shrink-0 text-xs font-semibold uppercase tracking-wide text-slate-500">The core loop</span>
        <ol className="flex flex-wrap items-center gap-1 text-xs">
          {LOOP.map((step, i) => (
            <li key={step} className="flex items-center gap-1">
              <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 font-medium text-indigo-800">{step}</span>
              {i < LOOP.length - 1 && <ChevronRight className="h-3 w-3 text-slate-300" aria-hidden="true" />}
            </li>
          ))}
        </ol>
        <span className="text-xs text-slate-500 sm:ml-auto">Plan updates after every re-test.</span>
      </section>

      <div className="grid gap-6 lg:grid-cols-5">
        <form onSubmit={upload} className="card space-y-4 lg:col-span-2">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <UploadCloud className="h-4 w-4 text-indigo-600" aria-hidden="true" /> Upload a file (PDF or .txt)
          </h2>
          <fieldset className="space-y-2">
            <legend className="label">Document type</legend>
            {TYPES.map((t) => (
              <label
                key={t.value}
                className={cls(
                  'flex cursor-pointer items-start gap-3 rounded-lg border p-3 text-sm',
                  docType === t.value ? 'border-indigo-400 bg-indigo-50' : 'border-slate-200 hover:bg-slate-50',
                )}
              >
                <input type="radio" name="doc_type" className="mt-0.5" value={t.value} checked={docType === t.value} onChange={() => setDocType(t.value)} />
                <span>
                  <span className="font-medium text-slate-900">{t.title}</span>
                  {counts[t.value] ? <span className="ml-2 rounded-full bg-emerald-100 px-2 py-0.5 text-xs text-emerald-800">{counts[t.value]} uploaded</span> : null}
                  <span className="block text-xs text-slate-500">{t.help}</span>
                </span>
              </label>
            ))}
          </fieldset>
          <div>
            <label className="label" htmlFor="subject">
              Subject
            </label>
            <input id="subject" className="input" list="subject-options" value={subject} onChange={(e) => setSubject(e.target.value)} placeholder="e.g. Biology" maxLength={120} />
            <datalist id="subject-options">
              {subjects.map((s) => (
                <option key={s} value={s} />
              ))}
            </datalist>
            <p className="mt-1 text-xs text-slate-500">Type a new subject name to start another subject. Each subject gets its own topic map.</p>
          </div>
          <div>
            <label className="label" htmlFor="file">
              File
            </label>
            <input id="file" ref={fileRef} className="input" type="file" accept=".pdf,.txt,.md" onChange={(e) => setFile(e.target.files?.[0] || null)} />
            <p className="mt-1 text-xs text-slate-500">No files handy? Use the PDFs in the project's sample_pdfs folder.</p>
          </div>
          <button className="btn-primary w-full" type="submit" disabled={!file || busy}>
            {busy ? <Spinner /> : <UploadCloud className="h-4 w-4" aria-hidden="true" />} {busy ? 'Uploading and indexing...' : 'Upload & index'}
          </button>
          {notice && <Alert kind="success">{notice}</Alert>}
          {error && <Alert>{error}</Alert>}
        </form>

        <div className="space-y-6 lg:col-span-3">
          <section className="card">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <FileText className="h-4 w-4 text-indigo-600" aria-hidden="true" /> Your documents
            </h2>
            {docs.length === 0 ? (
              <p className="mt-3 text-sm text-slate-500">Nothing uploaded yet. Start with the syllabus.</p>
            ) : (
              <div className="mt-3 overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="text-xs uppercase tracking-wide text-slate-500">
                    <tr>
                      <th className="py-2 pr-3">File</th>
                      <th className="py-2 pr-3">Type</th>
                      <th className="py-2 pr-3">Subject</th>
                      <th className="py-2 pr-3">Pages</th>
                      <th className="py-2 pr-3">Chunks</th>
                      <th className="py-2 pr-3">Sections</th>
                      <th className="py-2 pr-3">Uploaded</th>
                      <th className="py-2" />
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {docs.map((d) => (
                      <tr key={d.id}>
                        <td className="max-w-[220px] truncate py-2 pr-3 font-medium text-slate-800" title={d.filename}>
                          {d.filename}
                        </td>
                        <td className="py-2 pr-3">{DOC_TYPE_LABELS[d.doc_type]}</td>
                        <td className="py-2 pr-3 text-slate-600">{d.subject}</td>
                        <td className="py-2 pr-3">{d.page_count}</td>
                        <td className="py-2 pr-3">{d.chunk_count}</td>
                        <td className="py-2 pr-3">
                          {d.sections.length > 0 ? (
                            <details>
                              <summary className="cursor-pointer text-indigo-700">{d.sections.length}</summary>
                              <ul className="mt-1 max-h-40 space-y-0.5 overflow-y-auto text-xs text-slate-600">
                                {d.sections.map((s) => (
                                  <li key={s}>{s}</li>
                                ))}
                              </ul>
                            </details>
                          ) : (
                            <span className="text-slate-400">0</span>
                          )}
                        </td>
                        <td className="whitespace-nowrap py-2 pr-3 text-xs text-slate-500">{fmtDate(d.uploaded_at)}</td>
                        <td className="py-2 text-right">
                          <button className="btn-ghost px-2 py-1 text-red-600" onClick={() => remove(d.id)} aria-label={`Delete ${d.filename}`}>
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="card">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <Map className="h-4 w-4 text-indigo-600" aria-hidden="true" /> Topic map & exam weightage
            </h2>
            <p className="mt-1 text-xs text-slate-500">
              Per subject, the syllabus is turned into topics and subtopics; each past-paper question is matched to its closest topic by embedding similarity. More past-paper
              hits = higher exam weightage = higher priority in your plan.
            </p>
            {docs.length === 0 ? (
              <div className="mt-4">
                <EmptyState icon={Map} title="No topic map yet" body="Upload at least a syllabus (study material also works), then build the topic map for that subject." />
              </div>
            ) : (
              docSubjects.map((subj) => {
                const items = (topics?.topics || []).filter((t) => (t.subject || 'General') === subj)
                const maxFreq = Math.max(1, ...items.map((x) => x.past_paper_frequency))
                const hasDocs = docs.some((d) => (d.subject || 'General') === subj)
                return (
                  <div key={subj} className="mt-4 rounded-lg border border-slate-200 p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-sm font-semibold text-slate-900">
                        {subj} <span className="text-xs font-normal text-slate-500">{items.length} topic(s)</span>
                      </h3>
                      <button className="btn-primary" onClick={() => build(subj)} disabled={Boolean(building) || !hasDocs}>
                        {building === subj && <Spinner />} {items.length ? 'Rebuild topic map' : 'Build topic map'}
                      </button>
                    </div>
                    {items.length === 0 ? (
                      <p className="mt-2 text-sm text-slate-500">No topics yet for {subj}. Click Build topic map.</p>
                    ) : (
                      <ul className="mt-2 divide-y divide-slate-100">
                        {items.map((t) => (
                          <li key={t.id} className="py-3">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="font-medium text-slate-900">{t.name}</div>
                              <div className="flex items-center gap-2 text-xs text-slate-500">
                                <span>{t.past_paper_frequency} past-paper question(s)</span>
                                <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono">weight {t.exam_weightage.toFixed(1)}</span>
                              </div>
                            </div>
                            <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                              <div className="h-full rounded-full bg-indigo-500" style={{ width: `${(100 * t.past_paper_frequency) / maxFreq}%` }} />
                            </div>
                            {t.description && <p className="mt-1 text-xs text-slate-500">{t.description}</p>}
                            {t.subtopics.length > 0 && (
                              <div className="mt-1.5 flex flex-wrap gap-1">
                                {t.subtopics.map((s) => (
                                  <span key={s.id} className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-600">
                                    {s.name}
                                  </span>
                                ))}
                              </div>
                            )}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )
              })
            )}
            {hasTopics && (
              <div className="mt-4 flex justify-end">
                <Link to="/quiz" className="btn-primary">
                  Take the diagnostic quiz
                </Link>
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  )
}
