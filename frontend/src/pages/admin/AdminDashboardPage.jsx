import {
  Activity,
  ClipboardCheck,
  LogOut,
  RefreshCw,
  UsersRound,
  Video,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useEntryFlow } from '../../context/useEntryFlow'
import AdminEventSettingsPanel from '../../components/admin/AdminEventSettingsPanel.jsx'
import AdminEvaluatorPanel from '../../components/admin/AdminEvaluatorPanel.jsx'
import AdminOverviewChart from '../../components/admin/AdminOverviewChart.jsx'
import AdminParticipantsTable from '../../components/admin/AdminParticipantsTable.jsx'
import AdminRankingPanel from '../../components/admin/AdminRankingPanel.jsx'
import AdminRegistrationControlPanel from '../../components/admin/AdminRegistrationControlPanel.jsx'
import AdminSidebar from '../../components/admin/AdminSidebar.jsx'
import AdminStatusBadge from '../../components/admin/AdminStatusBadge.jsx'
import AdminCard, { AdminMetricCard } from '../../components/admin/AdminCard.jsx'
import {
  getAdminDashboard,
  isAdminDashboardEndpointConfigured,
} from '../../services/adminService.js'

const emptyOverview = {
  totalRegisteredTeams: null,
  projectSubmissions: null,
  evaluationsCompleted: null,
  pendingEvaluations: null,
  resultsPublicationStatus: '',
}

function metricText(value) {
  return value === null || value === undefined ? '—' : String(value)
}

function metricDetail(value, loadState) {
  if (value !== null && value !== undefined) return 'Reported by the admin service.'
  if (loadState === 'loading') return 'Loading backend data…'
  if (loadState === 'error') return 'Could not load this value.'
  return 'Not reported by the admin service.'
}

function AdminDashboardPage() {
  const navigate = useNavigate()
  const { session, signOut } = useEntryFlow()
  const endpointConfigured = isAdminDashboardEndpointConfigured()
  const [dashboard, setDashboard] = useState(null)
  const [loadState, setLoadState] = useState(endpointConfigured ? 'loading' : 'unconfigured')
  const [loadError, setLoadError] = useState('')
  const [refreshCount, setRefreshCount] = useState(0)
  const [activeSection, setActiveSection] = useState('admin-overview')

  useEffect(() => {
    if (!endpointConfigured) return undefined

    let active = true
    getAdminDashboard(session?.accessToken)
      .then((data) => {
        if (!active) return
        setDashboard(data)
        setLoadState('loaded')
      })
      .catch((error) => {
        if (!active) return
        setLoadError(
          error instanceof Error ? error.message : 'Could not load admin dashboard data.',
        )
        setLoadState('error')
      })

    return () => {
      active = false
    }
  }, [endpointConfigured, refreshCount, session?.accessToken])

  const overview = dashboard?.overview || emptyOverview
  const resultsPublicationStatus = overview.resultsPublicationStatus
  const handleRefresh = () => {
    setDashboard(null)
    setLoadError('')
    setLoadState(endpointConfigured ? 'loading' : 'unconfigured')
    setRefreshCount((count) => count + 1)
  }
  const handleLogout = () => {
    signOut()
    navigate('/', { replace: true })
  }

  return (
    <div className="min-h-screen bg-[#EAF2FF] text-[#101C36] [color-scheme:light] lg:flex">
      <AdminSidebar activeSection={activeSection} onSelect={setActiveSection} />

      <main className="min-w-0 flex-1">
        <header className="border-b border-[#DBEAFE] bg-white px-5 py-5 sm:px-8 lg:px-10">
          <div className="mx-auto flex max-w-7xl flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#2563EB]">
                Administrator console
              </p>
              <h1 className="mt-1 text-xl font-bold tracking-tight text-[#101C36] sm:text-2xl">
                Dashboard overview
              </h1>
              <p className="mt-1 text-sm text-slate-600">
                {loadState === 'loaded'
                  ? 'Showing data returned by the admin service.'
                  : 'Operational data requires a configured admin service.'}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {endpointConfigured && (
                <button
                  type="button"
                  onClick={handleRefresh}
                  disabled={loadState === 'loading'}
                  className="inline-flex min-h-10 items-center justify-center gap-2 self-start rounded-xl bg-[#2563EB] px-4 text-sm font-semibold text-white shadow-[0_6px_16px_rgba(37,99,235,0.2)] transition hover:bg-[#1D4ED8] hover:shadow-[0_8px_20px_rgba(37,99,235,0.26)] disabled:cursor-wait disabled:opacity-60 sm:self-auto"
                >
                  <RefreshCw
                    size={15}
                    className={loadState === 'loading' ? 'animate-spin' : ''}
                    aria-hidden="true"
                  />
                  Refresh data
                </button>
              )}
              <button
                type="button"
                onClick={handleLogout}
                className="inline-flex min-h-10 items-center justify-center gap-2 rounded-xl border border-[#DBEAFE] bg-white px-4 text-sm font-semibold text-[#101C36] transition hover:border-[#06B6D4] hover:bg-[#F0FDFF]"
              >
                <LogOut size={15} aria-hidden="true" />
                Log out
              </button>
            </div>
          </div>
        </header>

        <div className="mx-auto max-w-7xl space-y-6 px-5 py-6 sm:px-8 sm:py-8 lg:px-10">
          {loadState === 'loading' && (
            <div
              role="status"
              className="flex items-center gap-3 rounded-xl border border-[#A5F3FC] bg-[#F0FDFF] px-4 py-3 text-sm text-[#164E63]"
            >
              <span className="h-4 w-4 animate-spin rounded-full border-2 border-[#A5F3FC] border-t-[#2563EB]" />
              Loading admin dashboard data…
            </div>
          )}
          {loadState === 'unconfigured' && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm leading-6 text-amber-950">
              Admin data is unavailable because <code>VITE_ADMIN_DASHBOARD_ENDPOINT</code> is not
              configured. Statistics and records are not being substituted with sample data.
            </div>
          )}
          {loadState === 'error' && (
            <div
              role="alert"
              className="flex flex-col gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-900 sm:flex-row sm:items-center sm:justify-between"
            >
              <span>Admin dashboard data could not be loaded: {loadError}</span>
              <button
                type="button"
                onClick={handleRefresh}
                className="self-start font-semibold underline underline-offset-2 hover:no-underline sm:self-auto"
              >
                Try again
              </button>
            </div>
          )}

          <section
            id="admin-overview"
            className="relative isolate scroll-mt-24 overflow-hidden rounded-2xl bg-gradient-to-br from-[#101C36] via-[#172B50] to-[#2563EB] px-5 py-7 text-white shadow-[0_20px_44px_rgba(16,28,54,0.2)] sm:px-7 sm:py-8"
          >
            <div className="pointer-events-none absolute -right-16 -top-24 hidden h-80 w-80 rounded-full border border-[#06B6D4]/20 lg:block" />
            <div className="pointer-events-none absolute -right-5 -top-14 hidden h-56 w-56 rounded-full border border-white/10 lg:block" />
            <div className="relative z-10 flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="text-sm font-semibold tracking-wide text-[#67E8F9]">Event operations</p>
                <h2 className="mt-1 text-2xl font-bold tracking-tight text-white sm:text-3xl">
                  Admin dashboard
                </h2>
                <p className="mt-2 max-w-2xl text-sm leading-6 text-[#DBEAFE]">
                  Monitor registrations, submissions and event progress from backend-reported
                  information.
                </p>
              </div>
              <div className="inline-flex items-center gap-2 self-start rounded-xl border border-white/15 bg-white/10 px-3 py-2 text-xs font-semibold text-white backdrop-blur sm:self-auto">
                <span
                  className={`h-2 w-2 rounded-full ${
                    loadState === 'loaded'
                      ? 'bg-emerald-500'
                      : loadState === 'error'
                        ? 'bg-rose-500'
                        : 'bg-amber-500'
                  }`}
                />
                {loadState === 'loaded'
                  ? 'Service data loaded'
                  : loadState === 'error'
                    ? 'Service unavailable'
                    : 'Awaiting service data'}
              </div>
            </div>
          </section>

          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
            <AdminMetricCard
              label="Registered teams"
              value={metricText(overview.totalRegisteredTeams)}
              detail={metricDetail(overview.totalRegisteredTeams, loadState)}
              icon={UsersRound}
              variant="ice"
            />
            <AdminMetricCard
              label="Project submissions"
              value={metricText(overview.projectSubmissions)}
              detail={metricDetail(overview.projectSubmissions, loadState)}
              icon={Video}
              variant="cyan"
            />
            <AdminMetricCard
              label="Evaluations completed"
              value={metricText(overview.evaluationsCompleted)}
              detail={metricDetail(overview.evaluationsCompleted, loadState)}
              icon={ClipboardCheck}
              variant="blue"
            />
            <AdminMetricCard
              label="Pending evaluations"
              value={metricText(overview.pendingEvaluations)}
              detail={metricDetail(overview.pendingEvaluations, loadState)}
              icon={Activity}
              variant="ice"
            />
            <AdminMetricCard
              label="Results publication"
              value={resultsPublicationStatus || 'Not reported'}
              detail={
                resultsPublicationStatus
                  ? 'Status reported by the admin service.'
                  : 'Publication status is not available.'
              }
              icon={Activity}
              statusBadge={<AdminStatusBadge status={resultsPublicationStatus} />}
              variant="cyan"
            />
          </div>

          <AdminCard
            title="Evaluation overview"
            description="A snapshot of completed and pending evaluation counts reported by the backend."
            icon={Activity}
          >
            <AdminOverviewChart overview={overview} />
          </AdminCard>

          <AdminRegistrationControlPanel
            eventConfiguration={dashboard?.settings?.eventConfiguration}
            loadState={loadState}
            accessToken={session?.accessToken || null}
            onStatusUpdated={handleRefresh}
          />

          <AdminCard
            id="admin-participants"
            title="Participant management"
            description="Search team records, filter submission status and view available team and project details."
            icon={UsersRound}
          >
            <AdminParticipantsTable
              teams={dashboard?.teams ?? null}
              loadState={loadState}
              accessToken={session?.accessToken || null}
            />
          </AdminCard>

          <AdminEvaluatorPanel
            evaluator={dashboard?.evaluator}
            permissions={dashboard?.permissions}
            correctionRequests={dashboard?.correctionRequests || []}
            accessToken={session?.accessToken || null}
            onCorrectionResolved={handleRefresh}
            onEvaluatorAccessUpdated={handleRefresh}
          />

          <AdminRankingPanel
            ranking={dashboard?.ranking}
            overview={overview}
            permissions={dashboard?.permissions}
            loadState={loadState}
            hackathonId={
              dashboard?.settings?.eventConfiguration?.hackathonId ||
              dashboard?.settings?.eventConfiguration?.id ||
              ''
            }
            accessToken={session?.accessToken || null}
            onRankingUpdated={handleRefresh}
          />

          <AdminEventSettingsPanel
            settings={dashboard?.settings}
            permissions={dashboard?.permissions}
            loadState={loadState}
            accessToken={session?.accessToken || null}
            onSettingsUpdated={handleRefresh}
          />

          <p className="pb-2 text-center text-xs leading-5 text-slate-600">
            Registration status, evaluator access, and correction approvals are persisted through
            authorized backend APIs. Ranking approval/publication and event settings remain
            read-only until their backend actions and forward migrations are enabled.
          </p>
        </div>
      </main>
    </div>
  )
}

export default AdminDashboardPage
