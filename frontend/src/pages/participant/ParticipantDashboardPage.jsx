import {
  Activity,
  ArrowLeft,
  Bell,
  ClipboardCheck,
  RefreshCw,
  UsersRound,
  Video,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useEntryFlow } from '../../context/useEntryFlow'
import DashboardCard, { DashboardMetricCard } from '../../components/participant/DashboardCard.jsx'
import DashboardStatusBadge from '../../components/participant/DashboardStatusBadge.jsx'
import DemoVideoSubmissionCard from '../../components/participant/DemoVideoSubmissionCard.jsx'
import FinalSubmissionReviewCard from '../../components/participant/FinalSubmissionReviewCard.jsx'
import NotificationsPanel from '../../components/participant/NotificationsPanel.jsx'
import OfficialResultsCard from '../../components/participant/OfficialResultsCard.jsx'
import ParticipantSidebar from '../../components/participant/ParticipantSidebar.jsx'
import ParticipantSupportContact from '../../components/participant/ParticipantSupportContact.jsx'
import ProjectDetailsPanel from '../../components/participant/ProjectDetailsPanel.jsx'
import SubmissionTimeline from '../../components/participant/SubmissionTimeline.jsx'
import TeamProfilePanel from '../../components/participant/TeamProfilePanel.jsx'
import useParticipantRegistration from '../../components/participant/useParticipantRegistration.js'
import {
  getParticipantDashboard,
  getParticipantResults,
  isDashboardEndpointConfigured,
} from '../../services/participantService.js'
import {
  classifyParticipantState,
  getDemoVideoDisplayLabel,
  getParticipantDisplayStatusLabel,
  PARTICIPANT_CASES,
} from '../../utils/participantState.js'

const pendingStatuses = {
  teamRegistration: 'pending',
  projectSubmission: 'pending',
  level1Evaluation: 'pending',
  level2Ranking: 'pending',
  finalResults: 'pending',
}

function hasValue(value) {
  if (typeof value === 'string') return Boolean(value.trim())
  if (Array.isArray(value)) return value.length > 0
  return Boolean(value)
}

function hasProjectDetails(project) {
  return Object.values(project).some(hasValue)
}

function ParticipantDashboardPage() {
  const navigate = useNavigate()
  const { session, signOut } = useEntryFlow()
  const {
    teamDetails,
    projectDetails,
    teamDetailsComplete,
    teamId: sessionTeamId,
    resetRegistration,
  } = useParticipantRegistration()
  const endpointConfigured = isDashboardEndpointConfigured()
  const [dashboard, setDashboard] = useState(null)
  const [resultsState, setResultsState] = useState(null)
  const [resultsLoading, setResultsLoading] = useState(endpointConfigured)
  const [loadState, setLoadState] = useState(endpointConfigured ? 'loading' : 'unconfigured')
  const [loadError, setLoadError] = useState('')
  const [refreshCount, setRefreshCount] = useState(0)
  const [activeSection, setActiveSection] = useState('dashboard-overview')

  useEffect(() => {
    if (!endpointConfigured) return undefined

    let active = true

    getParticipantDashboard(session?.accessToken)
      .then((data) => {
        if (!active) return
        setDashboard(data)
        setLoadState('loaded')
      })
      .catch((error) => {
        if (!active) return
        setLoadError(error instanceof Error ? error.message : 'Could not load participant data.')
        setLoadState('error')
      })

    getParticipantResults(session?.accessToken)
      .then((res) => {
        if (!active) return
        setResultsState(res)
      })
      .finally(() => {
        if (active) setResultsLoading(false)
      })

    return () => {
      active = false
    }
  }, [endpointConfigured, refreshCount, session?.accessToken])

  const hasLocalTeam =
    teamDetailsComplete ||
    Boolean(sessionTeamId) ||
    Object.entries(teamDetails).some(
      ([key, value]) => key !== 'teamSize' && hasValue(value),
    )
  const hasLocalProject = hasProjectDetails(projectDetails)
  const localTeam = hasLocalTeam ? teamDetails : null
  const localProject = hasLocalProject ? projectDetails : null
  const team = dashboard?.team || localTeam
  const project = dashboard?.project || localProject
  const displayedTeamId = dashboard?.teamId || dashboard?.team?.teamId || sessionTeamId
  const statuses = dashboard?.statuses || pendingStatuses
  const notifications = dashboard?.notifications || []
  const dashboardLoaded = loadState === 'loaded'
  const registrationStatus = statuses.teamRegistration
  const projectStatus = statuses.projectSubmission
  const evaluationStages = [
    statuses.level1Evaluation,
    statuses.level2Ranking,
    statuses.finalResults,
  ]
  const evaluationsCompleted = evaluationStages.filter((status) => status === 'completed').length
  const evaluationStatus =
    evaluationStages.some((status) => status === 'in_progress') || evaluationsCompleted > 0
      ? 'in_progress'
      : 'pending'
  const accountState = dashboardLoaded
    ? classifyParticipantState({ dashboard })
    : loadState === 'error'
      ? classifyParticipantState({ error: loadError })
      : null
  const submissionDisplayLabel = dashboardLoaded
    ? getParticipantDisplayStatusLabel(dashboard)
    : 'Pending'
  const demoVideoLabel = getDemoVideoDisplayLabel(project)
  const demoVideoSubmitted = Boolean(
    project?.sourceVideoUrl || project?.demoVideoUrl || project?.driveFileId,
  )
  const demoVideoStatus = demoVideoSubmitted ? 'completed' : 'pending'
  const projectFinalized = projectStatus === 'completed'
  const effectiveDemoVideoLocked = Boolean(dashboard?.demoVideoLocked)
  const rawUsername = String(session?.user?.username || '').trim()
  const displayUsername =
    rawUsername && !rawUsername.includes('@') && rawUsername !== session?.user?.id
      ? rawUsername
      : ''
  const showFullTeamProfile = activeSection === 'team-profile'
  const showFullProjectDetails = activeSection === 'project-details'
  const showDashboardOverview = !showFullTeamProfile && !showFullProjectDetails

  const handleLogout = () => {
    resetRegistration()
    signOut()
    navigate('/', { replace: true })
  }

  const handleRefresh = () => {
    setLoadError('')
    setLoadState(endpointConfigured ? 'loading' : 'unconfigured')
    setRefreshCount((count) => count + 1)
  }

  return (
    <div className="min-h-screen bg-[#F5F7FC] text-[#150A35] [color-scheme:light] lg:flex">
      <ParticipantSidebar
        activeSection={activeSection}
        onSelect={setActiveSection}
        onLogout={handleLogout}
      />

      <main className="min-w-0 flex-1">
        <header className="border-b border-[#E5DCFF] bg-white px-5 py-5 sm:px-8 lg:px-10">
          <div className="mx-auto flex max-w-7xl flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#7C4DFF]">
                Participant portal
              </p>
              <h1 className="mt-1 text-xl font-bold tracking-tight text-[#150A35] sm:text-2xl">
                Dashboard
              </h1>
            </div>
            {endpointConfigured && (
              <button
                type="button"
                onClick={handleRefresh}
                disabled={loadState === 'loading'}
                className="inline-flex min-h-10 items-center justify-center gap-2 self-start rounded-xl bg-[#7C4DFF] px-4 text-sm font-semibold text-white shadow-[0_6px_16px_rgba(37,99,235,0.2)] transition hover:bg-[#6838E8] hover:shadow-[0_8px_20px_rgba(37,99,235,0.26)] disabled:cursor-wait disabled:opacity-60 sm:self-auto"
              >
                <RefreshCw
                  size={15}
                  className={loadState === 'loading' ? 'animate-spin' : ''}
                  aria-hidden="true"
                />
                Refresh
              </button>
            )}
          </div>
        </header>

        <div className="mx-auto max-w-7xl space-y-6 px-5 py-6 sm:px-8 sm:py-8 lg:px-10">
          {loadState === 'loading' && (
            <div
              role="status"
              className="flex items-center gap-3 rounded-xl border border-[#D6C2FF] bg-[#F5F2FF] px-4 py-3 text-sm text-[#2B1768]"
            >
              <span className="h-4 w-4 animate-spin rounded-full border-2 border-[#D6C2FF] border-t-[#7C4DFF]" />
              Loading participant dashboard…
            </div>
          )}
          {loadState === 'unconfigured' && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm leading-6 text-amber-950">
              Live dashboard updates are currently unavailable. Any details shown below are from this
              browser session.
            </div>
          )}
          {loadState === 'error' && (
            <div
              role="alert"
              className="flex flex-col gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-900 sm:flex-row sm:items-center sm:justify-between"
            >
              <span>Dashboard data could not be loaded: {loadError}</span>
              <button
                type="button"
                onClick={handleRefresh}
                className="self-start font-semibold underline underline-offset-2 hover:no-underline sm:self-auto"
              >
                Try again
              </button>
            </div>
          )}

          {showFullTeamProfile && (
            <div className="space-y-4">
              <button
                type="button"
                onClick={() => setActiveSection('dashboard-overview')}
                className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[#DDD1FF] bg-white px-3 text-xs font-semibold text-[#6838E8] transition hover:bg-[#F5F7FC]"
              >
                <ArrowLeft size={14} strokeWidth={1.8} aria-hidden="true" />
                Back to Dashboard
              </button>
              <TeamProfilePanel team={team} teamId={displayedTeamId} />
            </div>
          )}

          {showFullProjectDetails && (
            <div className="space-y-4">
              <button
                type="button"
                onClick={() => setActiveSection('dashboard-overview')}
                className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[#DDD1FF] bg-white px-3 text-xs font-semibold text-[#6838E8] transition hover:bg-[#F5F7FC]"
              >
                <ArrowLeft size={14} strokeWidth={1.8} aria-hidden="true" />
                Back to Dashboard
              </button>
              <ProjectDetailsPanel project={project} accessToken={session?.accessToken || null} />
            </div>
          )}

          {showDashboardOverview && (
            <>
              <section
                id="dashboard-overview"
                className="relative isolate scroll-mt-24 overflow-hidden rounded-2xl bg-gradient-to-br from-[#150A35] via-[#2B1768] to-[#7C4DFF] px-5 py-7 text-white shadow-[0_20px_44px_rgba(16,28,54,0.2)] sm:px-8 sm:py-9"
              >
                <div className="pointer-events-none absolute -right-16 -top-24 hidden h-80 w-80 rounded-full border border-[#A577FF]/20 lg:block" />
                <div className="pointer-events-none absolute -right-5 -top-14 hidden h-56 w-56 rounded-full border border-white/10 lg:block" />
                <div className="relative z-10 max-w-3xl">
                  <p className="text-sm font-semibold tracking-wide text-[#C4A3FF]">
                    SA-ZVERSE-AI Participant Portal
                  </p>
                  <h2 className="mt-2 text-2xl font-bold tracking-tight text-white sm:text-3xl">
                    Welcome{team?.teamName ? `, ${team.teamName}` : session?.user?.fullName ? `, ${session.user.fullName}` : ''}
                  </h2>
                  <div className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
                    {displayUsername && (
                      <span className="text-[#E5DCFF]">
                        Username:{' '}
                        <strong className="font-semibold text-white">{displayUsername}</strong>
                      </span>
                    )}
                    {team?.teamName && (
                      <span className="text-[#E5DCFF]">
                        Team:{' '}
                        <strong className="font-semibold text-white">{team.teamName}</strong>
                      </span>
                    )}
                    <span className="text-[#E5DCFF]">
                      Team ID:{' '}
                      <strong className="font-mono font-semibold text-white">
                        {displayedTeamId || 'Not issued'}
                      </strong>
                    </span>
                  </div>
                  {accountState?.kind === PARTICIPANT_CASES.NOT_REGISTERED && (
                    <div className="mt-5 flex flex-wrap items-center gap-3 rounded-xl border border-white/15 bg-white/10 px-4 py-3 text-sm text-white backdrop-blur">
                      <div className="min-w-0 flex-1">
                        <p className="font-semibold">{accountState.headline}</p>
                        <p className="mt-0.5 text-xs text-[#E5DCFF]">{accountState.description}</p>
                      </div>
                      <button
                        type="button"
                        onClick={() => navigate('/participant/register')}
                        className="inline-flex min-h-9 items-center rounded-lg bg-violet-300 px-3.5 text-xs font-bold text-[#150A35] transition hover:bg-violet-200"
                      >
                        Register Your Team
                      </button>
                    </div>
                  )}
                </div>
              </section>

              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
                <DashboardMetricCard
                  label="Team Registration"
                  value={displayedTeamId || (team ? team.teamName || 'Registered' : 'Not registered')}
                  icon={UsersRound}
                  statusBadge={<DashboardStatusBadge status={registrationStatus} />}
                  variant="blue"
                />
                <DashboardMetricCard
                  label="Project Submission"
                  value={project?.projectTitle || 'Not submitted'}
                  icon={ClipboardCheck}
                  statusBadge={
                    <DashboardStatusBadge status={projectStatus}>
                      {submissionDisplayLabel}
                    </DashboardStatusBadge>
                  }
                  variant="cyan"
                />
                <DashboardMetricCard
                  label="Demo Video"
                  value={demoVideoSubmitted ? 'Submitted' : 'Not submitted'}
                  detail={demoVideoSubmitted ? undefined : 'MP4 via Google Drive'}
                  icon={Video}
                  statusBadge={
                    demoVideoSubmitted ? (
                      <DashboardStatusBadge status={demoVideoStatus}>
                        {demoVideoLabel}
                      </DashboardStatusBadge>
                    ) : (
                      <DashboardStatusBadge status="pending">Not Submitted</DashboardStatusBadge>
                    )
                  }
                  variant="ice"
                />
                <DashboardMetricCard
                  label="Evaluation Progress"
                  value={`${evaluationsCompleted} of 3 complete`}
                  detail="Level 1, Level 2 & Final Results"
                  icon={Activity}
                  statusBadge={<DashboardStatusBadge status={evaluationStatus} />}
                  variant="blue"
                />
              </div>

              <DashboardCard
                title="Evaluation Progress"
                description="Track your team through Level 1 evaluation, Level 2 ranking, and final results."
                icon={ClipboardCheck}
                id="submission-status"
              >
                <SubmissionTimeline statuses={statuses} />
                <FinalSubmissionReviewCard
                  team={team}
                  teamId={displayedTeamId}
                  project={project}
                  statuses={statuses}
                  dashboardLoaded={dashboardLoaded}
                  accessToken={session?.accessToken || null}
                  onSubmitted={() => handleRefresh()}
                />
              </DashboardCard>

              <DemoVideoSubmissionCard
                team={team}
                teamId={displayedTeamId}
                project={project}
                driveShareEmail={dashboard?.driveShareEmail || ''}
                demoVideoLocked={!dashboardLoaded || effectiveDemoVideoLocked}
                demoVideoLockReason={dashboard?.demoVideoLockReason || ''}
                isFinalized={projectFinalized}
                accessToken={session?.accessToken || null}
                onSubmitted={() => handleRefresh()}
              />

              <OfficialResultsCard resultsState={resultsState} loading={resultsLoading} />

              <DashboardCard
                id="notifications"
                title="Notifications"
                description="Announcements and updates for your team."
                icon={Bell}
              >
                <NotificationsPanel
                  notifications={notifications}
                  isAvailable={dashboardLoaded}
                  isLoading={loadState === 'loading'}
                />
              </DashboardCard>
            </>
          )}

          <ParticipantSupportContact />
        </div>
      </main>
    </div>
  )
}

export default ParticipantDashboardPage
