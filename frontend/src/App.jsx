import PolicyPage from './pages/public/PolicyPage'
import { lazy, Suspense } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import ParticipantRegistrationProvider from './components/participant/ParticipantRegistrationProvider.jsx'
import { EntryFlowProvider } from './context/EntryFlowContext.jsx'
import { useEntryFlow } from './context/useEntryFlow.js'
import BrochureRulesPage from './pages/public/BrochureRulesPage.jsx'
import AuthCallbackPage from './pages/public/AuthCallbackPage.jsx'
import EntryLoginPage from './pages/public/EntryLoginPage.jsx'
import Home from './pages/public/Home.jsx'
import ParticipantSignUpPage from './pages/public/ParticipantSignUpPage.jsx'
import ParticipantDashboardPage from './pages/participant/ParticipantDashboardPage.jsx'
import ProjectDetailsPage from './pages/participant/ProjectDetailsPage.jsx'
import RegistrationSuccessPage from './pages/participant/RegistrationSuccessPage.jsx'
import TeamDetailsPage from './pages/participant/TeamDetailsPage.jsx'

const AdminDashboardPage = lazy(() => import('./pages/admin/AdminDashboardPage.jsx'))
const EvaluatorRoutes = lazy(() => import('./routes/evaluatorRoutes.jsx'))

function roleLandingPath(role) {
  if (role === 'admin') return '/admin'
  if (role === 'evaluator') return '/evaluator/dashboard'
  if (role === 'participant') return '/participant/dashboard'
  return '/'
}

function RequireEntryAcceptance({ children }) {
  const { session, acceptance } = useEntryFlow()
  if (!session) return <Navigate to="/" replace />
  if (session.user.role !== 'participant') {
    return <Navigate to={roleLandingPath(session.user.role)} replace />
  }
  return acceptance ? children : <Navigate to="/brochure" replace />
}

function RequireRole({ role, allowPath, children }) {
  const { session } = useEntryFlow()
  const { pathname } = useLocation()
  if (allowPath === pathname) return children
  if (session?.user?.role === role) return children
  return <Navigate to={session ? roleLandingPath(session.user.role) : allowPath || '/'} replace />
}

function GuestOnly({ children }) {
  const { session } = useEntryFlow()
  return session ? <Navigate to={roleLandingPath(session.user.role)} replace /> : children
}

function App() {
  return (
    <BrowserRouter>
      <ParticipantRegistrationProvider>
        <EntryFlowProvider>
          <Suspense fallback={<div className="min-h-screen bg-slate-50 p-8 text-sm text-slate-600">Loading SA-ZVERSE-AI workspace…</div>}>
            <Routes>
              <Route path="/privacy" element={<PolicyPage isPrivacy />} />
              <Route path="/terms" element={<PolicyPage />} />
              <Route path="/" element={<EntryLoginPage />} />
              <Route path="/auth/callback" element={<AuthCallbackPage />} />
              <Route
                path="/participant/signup"
                element={
                  <GuestOnly>
                    <ParticipantSignUpPage />
                  </GuestOnly>
                }
              />
              <Route
                path="/brochure"
                element={
                  <RequireRole role="participant">
                    <BrochureRulesPage />
                  </RequireRole>
                }
              />
              <Route
                path="/home"
                element={
                  <RequireRole role="participant">
                    <RequireEntryAcceptance>
                      <Home />
                    </RequireEntryAcceptance>
                  </RequireRole>
                }
              />
              <Route
                path="/admin"
                element={
                  <RequireRole role="admin">
                    <AdminDashboardPage />
                  </RequireRole>
                }
              />
              <Route
                path="/evaluator/*"
                element={
                  <RequireRole role="evaluator" allowPath="/evaluator/login">
                    <EvaluatorRoutes />
                  </RequireRole>
                }
              />
              <Route
                path="/participant/register"
                element={
                  <RequireRole role="participant">
                    <RequireEntryAcceptance>
                      <Navigate to="/participant/register/team" replace />
                    </RequireEntryAcceptance>
                  </RequireRole>
                }
              />
              <Route
                path="/participant/register/team"
                element={
                  <RequireRole role="participant">
                    <RequireEntryAcceptance>
                      <TeamDetailsPage />
                    </RequireEntryAcceptance>
                  </RequireRole>
                }
              />
              <Route
                path="/participant/register/project"
                element={
                  <RequireRole role="participant">
                    <RequireEntryAcceptance>
                      <ProjectDetailsPage />
                    </RequireEntryAcceptance>
                  </RequireRole>
                }
              />
              <Route
                path="/participant/register/success"
                element={
                  <RequireRole role="participant">
                    <RequireEntryAcceptance>
                      <RegistrationSuccessPage />
                    </RequireEntryAcceptance>
                  </RequireRole>
                }
              />
              <Route
                path="/participant/dashboard"
                element={
                  <RequireRole role="participant">
                    <RequireEntryAcceptance>
                      <ParticipantDashboardPage />
                    </RequireEntryAcceptance>
                  </RequireRole>
                }
              />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
        </EntryFlowProvider>
      </ParticipantRegistrationProvider>
    </BrowserRouter>
  )
}

export default App
