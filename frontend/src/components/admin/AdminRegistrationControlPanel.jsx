import { CalendarClock, DoorClosed, DoorOpen, ShieldCheck, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import {
  isAdminRegistrationControlConfigured,
  updateHackathonRegistrationStatus,
} from '../../services/adminService.js'
import AdminCard from './AdminCard.jsx'
import AdminStatusBadge from './AdminStatusBadge.jsx'

const STATUS_DESCRIPTIONS = {
  draft: 'Registrations are not yet accepting submissions. Open registration when ready.',
  registration_open:
    'Participants can submit new team registrations and add members within configured dates.',
  registration_closed:
    'New registrations and team-member additions are blocked. Existing records remain preserved.',
}

function formatRegistrationDate(value) {
  if (!value) return 'Not configured'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  return date.toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  })
}

function AdminRegistrationControlPanel({
  eventConfiguration,
  loadState,
  accessToken = null,
  onStatusUpdated = null,
}) {
  const endpointConfigured = isAdminRegistrationControlConfigured()
  const [localConfig, setLocalConfig] = useState(eventConfiguration || null)
  const [confirmTarget, setConfirmTarget] = useState(null)
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [errorMessage, setErrorMessage] = useState('')

  useEffect(() => {
    if (eventConfiguration) {
      setLocalConfig(eventConfiguration)
    }
  }, [eventConfiguration])

  const activeConfig = eventConfiguration || localConfig
  const hackathonId = String(activeConfig?.hackathonId || activeConfig?.id || '').trim()
  const currentStatus = String(activeConfig?.status || '').trim().toLowerCase()
  const registrationStart = activeConfig?.registrationStart || null
  const registrationEnd = activeConfig?.registrationEnd || null
  const canControl = Boolean(endpointConfigured && hackathonId && loadState !== 'error')

  const isAlreadyOpen = currentStatus === 'registration_open'
  const isAlreadyClosed = currentStatus === 'registration_closed'

  const handleConfirmChange = async () => {
    if (!confirmTarget || !hackathonId) return
    setBusy(true)
    setErrorMessage('')
    setFeedback('')
    try {
      const updated = await updateHackathonRegistrationStatus(hackathonId, {
        status: confirmTarget,
        accessToken,
      })
      setLocalConfig((prev) => ({
        ...(prev || {}),
        id: updated?.id || hackathonId,
        hackathonId: updated?.hackathonId || hackathonId,
        eventName: updated?.hackathonName || prev?.eventName || '',
        status: updated?.status || confirmTarget,
        registrationStart: updated?.registrationStart ?? prev?.registrationStart ?? null,
        registrationEnd: updated?.registrationEnd ?? prev?.registrationEnd ?? null,
        updatedAt: updated?.updatedAt || new Date().toISOString(),
      }))
      setFeedback(
        updated?.message ||
          (confirmTarget === 'registration_open'
            ? 'Hackathon registration opened successfully.'
            : 'Hackathon registration closed successfully.'),
      )
      setConfirmTarget(null)
      if (onStatusUpdated) {
        onStatusUpdated()
      }
    } catch (error) {
      setErrorMessage(
        error instanceof Error
          ? error.message
          : 'Could not update hackathon registration status.',
      )
      setConfirmTarget(null)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <AdminCard
        id="admin-registration"
        title="Registration control"
        description="Open or close SA-ZVERSE-AI registrations. Existing teams, projects, submissions and evaluations are never deleted when closing."
        icon={ShieldCheck}
      >
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,0.8fr)]">
          <div className="rounded-xl border border-[#E5DCFF] bg-gradient-to-br from-[#F5F7FC] to-white p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-semibold uppercase tracking-wide text-[#475569]">
                Current registration status
              </p>
              <AdminStatusBadge status={currentStatus || ''} />
            </div>
            <p className="mt-3 text-sm leading-6 text-slate-700">
              {STATUS_DESCRIPTIONS[currentStatus] ||
                (loadState === 'loading'
                  ? 'Loading hackathon registration status…'
                  : 'Hackathon registration status has not been supplied by the admin service.')}
            </p>

            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              <div className="rounded-lg border border-[#E5DCFF] bg-white p-3">
                <p className="flex items-center gap-1.5 text-xs font-semibold text-slate-500">
                  <CalendarClock size={14} className="text-[#7C4DFF]" aria-hidden="true" />
                  Registration start
                </p>
                <p className="mt-1 text-sm font-medium text-[#150A35]">
                  {formatRegistrationDate(registrationStart)}
                </p>
              </div>
              <div className="rounded-lg border border-[#E5DCFF] bg-white p-3">
                <p className="flex items-center gap-1.5 text-xs font-semibold text-slate-500">
                  <CalendarClock size={14} className="text-[#A577FF]" aria-hidden="true" />
                  Registration end
                </p>
                <p className="mt-1 text-sm font-medium text-[#150A35]">
                  {formatRegistrationDate(registrationEnd)}
                </p>
              </div>
            </div>
          </div>

          <div className="flex flex-col justify-between rounded-xl border border-[#D6C2FF] bg-gradient-to-br from-[#F5F2FF] to-white p-4">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-[#2B1768]">
                Admin controls
              </p>
              <p className="mt-2 text-xs leading-5 text-slate-600">
                Changes take effect immediately on registration and team-member endpoints.
                A confirmation prompt appears before any update is sent.
              </p>
            </div>

            <div className="mt-4 flex flex-wrap gap-2">
              <button
                type="button"
                disabled={!canControl || busy || isAlreadyOpen}
                onClick={() => {
                  setErrorMessage('')
                  setFeedback('')
                  setConfirmTarget('registration_open')
                }}
                className="inline-flex min-h-10 items-center justify-center gap-2 rounded-xl bg-[#7C4DFF] px-4 text-sm font-semibold text-white shadow-[0_6px_16px_rgba(37,99,235,0.2)] transition hover:bg-[#6838E8] disabled:cursor-not-allowed disabled:opacity-50"
              >
                <DoorOpen size={16} aria-hidden="true" />
                Open Registration
              </button>
              <button
                type="button"
                disabled={!canControl || busy || isAlreadyClosed}
                onClick={() => {
                  setErrorMessage('')
                  setFeedback('')
                  setConfirmTarget('registration_closed')
                }}
                className="inline-flex min-h-10 items-center justify-center gap-2 rounded-xl border border-rose-300 bg-white px-4 text-sm font-semibold text-rose-700 transition hover:bg-rose-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <DoorClosed size={16} aria-hidden="true" />
                Close Registration
              </button>
            </div>
            {!endpointConfigured && (
              <p className="mt-3 text-xs text-amber-800">
                Configure <code>VITE_API_BASE_URL</code> or <code>VITE_ADMIN_DASHBOARD_ENDPOINT</code>{' '}
                to enable registration controls.
              </p>
            )}
            {endpointConfigured && !hackathonId && loadState === 'loaded' && (
              <p className="mt-3 text-xs text-amber-800">
                No hackathon ID was returned by the admin service.
              </p>
            )}
          </div>
        </div>

        {errorMessage && (
          <p
            role="alert"
            className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm font-medium text-rose-900"
          >
            {errorMessage}
          </p>
        )}
        {feedback && (
          <p
            role="status"
            className="mt-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm font-medium text-emerald-900"
          >
            {feedback}
          </p>
        )}
      </AdminCard>

      {confirmTarget && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="registration-confirm-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#150A35]/60 p-4 backdrop-blur-sm"
        >
          <div className="w-full max-w-md rounded-2xl border border-[#E5DCFF] bg-white p-6 shadow-2xl">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 id="registration-confirm-title" className="text-lg font-bold text-[#150A35]">
                  {confirmTarget === 'registration_open'
                    ? 'Open hackathon registration?'
                    : 'Close hackathon registration?'}
                </h3>
                <p className="mt-2 text-sm leading-6 text-slate-600">
                  {confirmTarget === 'registration_open'
                    ? 'Participants will be allowed to submit new registrations and add team members while within any configured registration start and end dates.'
                    : 'New team registrations and team-member additions will be blocked immediately (HTTP 409). Existing participants, teams, projects, submissions and evaluations will not be modified or deleted.'}
                </p>
              </div>
              <button
                type="button"
                aria-label="Close confirmation dialog"
                disabled={busy}
                onClick={() => setConfirmTarget(null)}
                className="rounded-lg p-1 text-slate-400 transition hover:bg-slate-100 hover:text-slate-600 disabled:opacity-50"
              >
                <X size={18} aria-hidden="true" />
              </button>
            </div>

            <div className="mt-5 flex flex-wrap justify-end gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={() => setConfirmTarget(null)}
                className="min-h-10 rounded-xl border border-[#E5DCFF] bg-white px-4 text-sm font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={handleConfirmChange}
                className={`min-h-10 rounded-xl px-4 text-sm font-semibold text-white transition disabled:cursor-wait disabled:opacity-60 ${
                  confirmTarget === 'registration_open'
                    ? 'bg-[#7C4DFF] hover:bg-[#6838E8]'
                    : 'bg-rose-600 hover:bg-rose-700'
                }`}
              >
                {busy
                  ? 'Updating…'
                  : confirmTarget === 'registration_open'
                    ? 'Confirm Open Registration'
                    : 'Confirm Close Registration'}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}

export default AdminRegistrationControlPanel
