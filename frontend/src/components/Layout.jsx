import { useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import {
  CalendarDays,
  ClipboardList,
  HeartHandshake,
  LineChart,
  LogOut,
  MessageSquareText,
  Settings,
  Stethoscope,
  Upload,
  Users,
} from 'lucide-react'
import { useAuth } from '../lib/auth'
import { ROLE_LABELS } from '../lib/api'
import TopicChat from './TopicChat'
import { cls } from './ui'

const STUDENT_NAV = [
  { to: '/', label: 'Materials & Topics', icon: Upload, end: true },
  { to: '/gap-report', label: 'Gap Report', icon: Stethoscope },
  { to: '/quiz', label: 'Diagnostic Quiz', icon: ClipboardList },
  { to: '/plan', label: 'Revision Plan', icon: CalendarDays },
  { to: '/dashboard', label: 'Progress', icon: LineChart },
]

const TEACHER_NAV = [
  { to: '/classes', label: 'My Classes', icon: Users },
  { to: '/materials', label: 'Materials & Topics', icon: Upload },
  { to: '/gap-report', label: 'Gap Report', icon: Stethoscope },
  { to: '/quiz', label: 'Diagnostic Quiz', icon: ClipboardList },
  { to: '/plan', label: 'Revision Plan', icon: CalendarDays },
  { to: '/dashboard', label: 'Progress', icon: LineChart },
]

const PARENT_NAV = [{ to: '/family', label: 'My Children', icon: HeartHandshake }]

const SETTINGS = { to: '/settings', label: 'Settings', icon: Settings }

export function navForRole(role) {
  const base = role === 'teacher' ? TEACHER_NAV : role === 'parent' ? PARENT_NAV : STUDENT_NAV
  return [...base, SETTINGS]
}

export function Brand({ compact = false }) {
  return (
    <div className="flex items-center gap-2">
      <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white" aria-hidden="true">
        <Stethoscope className="h-4 w-4" />
      </span>
      <div>
        <div className="text-base font-bold tracking-tight text-slate-900">GapFinder</div>
        {!compact && <div className="text-xs text-slate-500">Find what you don't know</div>}
      </div>
    </div>
  )
}

export default function Layout() {
  const { user, logout } = useAuth()
  const [chatOpen, setChatOpen] = useState(false)
  const [chatTopic, setChatTopic] = useState(null)
  const nav = navForRole(user?.role)
  const canChat = user?.role !== 'parent'

  const openChat = (topicId) => {
    if (topicId) setChatTopic(topicId)
    setChatOpen(true)
  }

  return (
    <div className="flex min-h-full">
      <aside className="hidden w-60 shrink-0 flex-col border-r border-slate-200 bg-white md:flex">
        <div className="px-5 py-5">
          <Brand />
        </div>
        <nav className="flex-1 space-y-1 px-3" aria-label="Main">
          {nav.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                cls(
                  'flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium',
                  isActive ? 'bg-indigo-50 text-indigo-700' : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900',
                )
              }
            >
              <Icon className="h-4 w-4" aria-hidden="true" />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-slate-200 p-3">
          {canChat && (
            <button className="btn-secondary w-full" onClick={() => openChat(null)}>
              <MessageSquareText className="h-4 w-4" aria-hidden="true" /> Explain a topic
            </button>
          )}
          <div className="mt-3 flex items-center justify-between px-1 text-xs text-slate-500">
            <span className="min-w-0">
              <span className="block truncate font-medium text-slate-700" title={user?.email}>
                {user?.name || user?.email}
              </span>
              <span className="text-[11px] uppercase tracking-wide">{ROLE_LABELS[user?.role] || user?.role}</span>
            </span>
            <button className="btn-ghost px-2 py-1" onClick={logout} title="Log out" aria-label="Log out">
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3 md:hidden">
          <Brand compact />
          <div className="flex items-center gap-1">
            {canChat && (
              <button className="btn-ghost px-2 py-1" onClick={() => openChat(null)} aria-label="Explain a topic">
                <MessageSquareText className="h-5 w-5" />
              </button>
            )}
            <button className="btn-ghost px-2 py-1" onClick={logout} aria-label="Log out">
              <LogOut className="h-5 w-5" />
            </button>
          </div>
        </header>
        <nav className="flex gap-1 overflow-x-auto border-b border-slate-200 bg-white px-2 py-1 md:hidden" aria-label="Main mobile">
          {nav.map(({ to, label, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                cls('whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-medium', isActive ? 'bg-indigo-50 text-indigo-700' : 'text-slate-600')
              }
            >
              {label}
            </NavLink>
          ))}
        </nav>
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6">
          <Outlet context={{ openChat }} />
        </main>
      </div>

      {chatOpen && <TopicChat initialTopicId={chatTopic} onClose={() => setChatOpen(false)} />}
    </div>
  )
}
