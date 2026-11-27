import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { AuthProvider, useAuth } from './lib/auth'
import Layout from './components/Layout'
import Login from './pages/Login'
import Register from './pages/Register'
import Upload from './pages/Upload'
import Quiz from './pages/Quiz'
import GapReport from './pages/GapReport'
import RevisionPlan from './pages/RevisionPlan'
import Dashboard from './pages/Dashboard'
import SettingsPage from './pages/Settings'
import Classes from './pages/Classes'
import ClassDetail from './pages/ClassDetail'
import Family from './pages/Family'
import ChildOverview from './pages/ChildOverview'
import { Spinner } from './components/ui'

function RequireAuth({ children }) {
  const { user, loading } = useAuth()
  const location = useLocation()
  if (loading)
    return (
      <div className="flex h-full items-center justify-center gap-2 text-sm text-slate-500">
        <Spinner /> Loading...
      </div>
    )
  if (!user) return <Navigate to="/login" state={{ from: location }} replace />
  return children
}

function PublicOnly({ children }) {
  const { user, loading } = useAuth()
  if (loading) return null
  if (user) return <Navigate to="/" replace />
  return children
}

/** Landing page depends on the role: students start with their materials. */
function Home() {
  const { user } = useAuth()
  if (user?.role === 'teacher') return <Navigate to="/classes" replace />
  if (user?.role === 'parent') return <Navigate to="/family" replace />
  return <Upload />
}

function RequireRole({ roles, children }) {
  const { user } = useAuth()
  if (!roles.includes(user?.role)) return <Navigate to="/" replace />
  return children
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route
            path="/login"
            element={
              <PublicOnly>
                <Login />
              </PublicOnly>
            }
          />
          <Route
            path="/register"
            element={
              <PublicOnly>
                <Register />
              </PublicOnly>
            }
          />
          <Route
            element={
              <RequireAuth>
                <Layout />
              </RequireAuth>
            }
          >
            <Route index element={<Home />} />
            <Route path="materials" element={<Upload />} />
            <Route path="gap-report" element={<GapReport />} />
            <Route path="quiz" element={<Quiz />} />
            <Route path="quiz/:attemptId" element={<Quiz />} />
            <Route path="plan" element={<RevisionPlan />} />
            <Route path="dashboard" element={<Dashboard />} />
            <Route path="settings" element={<SettingsPage />} />
            <Route
              path="classes"
              element={
                <RequireRole roles={['teacher']}>
                  <Classes />
                </RequireRole>
              }
            />
            <Route
              path="classes/:classId"
              element={
                <RequireRole roles={['teacher']}>
                  <ClassDetail />
                </RequireRole>
              }
            />
            <Route
              path="family"
              element={
                <RequireRole roles={['parent']}>
                  <Family />
                </RequireRole>
              }
            />
            <Route
              path="family/:studentId"
              element={
                <RequireRole roles={['parent']}>
                  <ChildOverview />
                </RequireRole>
              }
            />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}
