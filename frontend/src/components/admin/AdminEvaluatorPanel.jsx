import { Check, UserRoundCog, X } from 'lucide-react'
import { useState } from 'react'
import {
  approveEvaluationCorrection,
  updateEvaluatorAccess,
} from '../../services/adminService.js'
import AdminCard from './AdminCard.jsx'
import AdminStatusBadge from './AdminStatusBadge.jsx'

function progressText(progress) {
  if (!progress) return 'Not reported'
  if (progress.completed !== null && progress.total !== null) {
    return `${progress.completed} of ${progress.total} completed`
  }
  if (progress.completed !== null) return `${progress.completed} completed`
  if (progress.pending !== null) return `${progress.pending} pending`
  return progress.status || 'Not reported'
}

function permissionText(value) {
  if (value === true) return 'Authorized by backend'
  if (value === false) return 'Not authorized'
  return 'Not reported'
}

function AdminEvaluatorPanel({
  evaluator,
  permissions,
  correctionRequests = [],
  accessToken = null,
  onCorrectionResolved = null,
  onEvaluatorAccessUpdated = null,
}) {
  const account = evaluator?.account
  const [notesByTeam, setNotesByTeam] = useState({})
  const [busyTeamId, setBusyTeamId] = useState('')
  const [actionError, setActionError] = useState('')
  const [actionFeedback, setActionFeedback] = useState('')
  const [showAccessConfirm, setShowAccessConfirm] = useState(false)
  const [accessBusy, setAccessBusy] = useState(false)
  const [accessError, setAccessError] = useState('')
  const [accessFeedback, setAccessFeedback] = useState('')

  const canManageAccess = Boolean(permissions?.canManageEvaluatorAccess && account?.id)
  const isAccountActive = String(account?.accountStatus || account?.status || 'active').toLowerCase() === 'active'
  const nextAccessStatus = isAccountActive ? 'disabled' : 'active'

  const handleToggleEvaluatorAccess = async () => {
    if (!account?.id) return
    setAccessBusy(true)
    setAccessError('')
    setAccessFeedback('')
    try {
      const result = await updateEvaluatorAccess(account.id, {
        status: nextAccessStatus,
        accessToken,
      })
      setAccessFeedback(
        result?.message ||
          (nextAccessStatus === 'active'
            ? 'Evaluator access enabled.'
            : 'Evaluator access disabled.'),
      )
      setShowAccessConfirm(false)
      if (onEvaluatorAccessUpdated) {
        onEvaluatorAccessUpdated()
      }
    } catch (error) {
      setAccessError(
        error instanceof Error ? error.message : 'Could not update evaluator access.',
      )
    } finally {
      setAccessBusy(false)
    }
  }

  const handleDecision = async (teamId, approved) => {
    setBusyTeamId(teamId)
    setActionError('')
    setActionFeedback('')
    try {
      const result = await approveEvaluationCorrection(teamId, {
        approved,
        note: notesByTeam[teamId] || '',
        accessToken,
      })
      setActionFeedback(
        approved
          ? `Reopened evaluation for team ${teamId} as draft (${result?.status || 'DRAFT'}).`
          : `Restored finalized evaluation lock for team ${teamId}.`,
      )
      if (onCorrectionResolved) {
        onCorrectionResolved()
      }
    } catch (error) {
      setActionError(
        error instanceof Error ? error.message : 'Could not update correction request.',
      )
    } finally {
      setBusyTeamId('')
    }
  }

  return (
    <AdminCard
      id="admin-evaluator"
      title="Evaluator management"
      description="One evaluator account handles both Level 1 and Level 2."
      icon={UserRoundCog}
    >
      <div className="grid gap-6 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
        <div className="rounded-xl border border-[#DBEAFE] bg-gradient-to-br from-[#EAF2FF] to-white p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-[#475569]">
            Evaluator account
          </p>
          {account ? (
            <div className="mt-4 space-y-3">
              <div>
                <p className="text-lg font-bold text-[#101C36]">{account.name || 'Name not provided'}</p>
                <p className="mt-1 break-all text-sm text-slate-600">{account.email || 'Email not provided'}</p>
              </div>
              <AdminStatusBadge status={account.status} />
            </div>
          ) : (
            <p className="mt-4 text-sm leading-6 text-slate-500">
              Evaluator account details have not been supplied by the admin service.
            </p>
          )}
          <div className="mt-5 border-t border-[#DBEAFE] pt-4">
            <p className="text-xs font-medium text-slate-500">Access management permission</p>
            <p className="mt-1 text-sm font-semibold text-slate-800">
              {permissionText(permissions?.canManageEvaluatorAccess)}
            </p>
            <button
              type="button"
              disabled={!canManageAccess || accessBusy}
              onClick={() => {
                setAccessError('')
                setAccessFeedback('')
                setShowAccessConfirm((open) => !open)
              }}
              title={
                canManageAccess
                  ? 'Enable or disable this evaluator account.'
                  : 'Evaluator access changes require an authorized evaluator record.'
              }
              className="mt-3 min-h-10 rounded-xl border border-[#BFDBFE] bg-white px-3.5 text-sm font-semibold text-[#101C36] transition hover:border-[#2563EB] hover:bg-[#EFF6FF] disabled:cursor-not-allowed disabled:text-[#64748B] disabled:opacity-70"
            >
              Manage evaluator access
            </button>
            {showAccessConfirm && canManageAccess && (
              <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-slate-800">
                <p className="font-semibold text-[#101C36]">
                  {isAccountActive
                    ? 'Disable evaluator access?'
                    : 'Re-enable evaluator access?'}
                </p>
                <p className="mt-1 text-slate-600">
                  {isAccountActive
                    ? 'Existing assignments and evaluations will be preserved.'
                    : 'The evaluator will be able to access assigned L1 and L2 projects.'}
                </p>
                <div className="mt-2.5 flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={accessBusy}
                    onClick={handleToggleEvaluatorAccess}
                    className={`min-h-8 rounded-lg px-3 font-semibold text-white transition disabled:opacity-60 ${
                      isAccountActive
                        ? 'bg-rose-600 hover:bg-rose-700'
                        : 'bg-[#2563EB] hover:bg-[#1D4ED8]'
                    }`}
                  >
                    {accessBusy
                      ? 'Updating...'
                      : isAccountActive
                        ? 'Confirm Disable'
                        : 'Confirm Enable'}
                  </button>
                  <button
                    type="button"
                    disabled={accessBusy}
                    onClick={() => setShowAccessConfirm(false)}
                    className="min-h-8 rounded-lg border border-[#BFDBFE] bg-white px-3 font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )}
            {accessError && (
              <p className="mt-2 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-xs font-medium text-rose-800">
                {accessError}
              </p>
            )}
            {accessFeedback && (
              <p className="mt-2 rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-1.5 text-xs font-medium text-emerald-800">
                {accessFeedback}
              </p>
            )}
          </div>
        </div>

        <div>
          <h3 className="text-sm font-bold text-[#101C36]">Evaluation progress</h3>
          <p className="mt-1 text-xs leading-5 text-slate-500">
            Progress values are displayed only when returned by the admin service.
          </p>
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <ProgressCard label="Level 1" progress={evaluator?.level1Progress} />
            <ProgressCard label="Level 2" progress={evaluator?.level2Progress} />
          </div>
          <p className="mt-4 rounded-lg border border-[#A5F3FC] bg-[#F0FDFF] px-3 py-2.5 text-xs leading-5 text-[#164E63]">
            The same evaluator is responsible for both Level 1 and Level 2. Access changes update
            account status only and preserve all assignments and evaluations.
          </p>
        </div>
      </div>

      <div className="mt-6 border-t border-[#DBEAFE] pt-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-bold text-[#101C36]">
              Evaluation correction requests ({correctionRequests.length})
            </h3>
            <p className="mt-0.5 text-xs text-slate-500">
              Finalized evaluations remain locked until Admin approves reopening as draft or rejects the request.
            </p>
          </div>
        </div>

        {actionError && (
          <p className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-800">
            {actionError}
          </p>
        )}
        {actionFeedback && (
          <p className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-medium text-emerald-800">
            {actionFeedback}
          </p>
        )}

        {correctionRequests.length === 0 ? (
          <p className="mt-3 rounded-xl border border-[#DBEAFE] bg-[#F8FAFC] px-3.5 py-3 text-xs text-slate-500">
            No pending evaluation correction requests.
          </p>
        ) : (
          <div className="mt-3 space-y-3">
            {correctionRequests.map((req) => (
              <div
                key={req.id}
                className="rounded-xl border border-amber-200 bg-amber-50/60 p-4"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <p className="text-sm font-bold text-[#101C36]">
                      {req.teamName}
                      {req.domain ? ` · ${req.domain}` : ''}
                    </p>
                    <p className="mt-0.5 font-mono text-xs text-slate-500">Team ID: {req.teamId}</p>
                    <p className="mt-2 text-xs text-slate-700">
                      <span className="font-semibold">Reason:</span>{' '}
                      {req.reason || 'No reason provided'}
                    </p>
                  </div>
                  <AdminStatusBadge status="Correction Requested" />
                </div>

                <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-center">
                  <input
                    type="text"
                    value={notesByTeam[req.teamId] || ''}
                    onChange={(event) =>
                      setNotesByTeam((prev) => ({
                        ...prev,
                        [req.teamId]: event.target.value,
                      }))
                    }
                    placeholder="Optional admin decision note..."
                    className="min-h-9 flex-1 rounded-lg border border-[#BFDBFE] bg-white px-3 text-xs text-slate-800"
                    disabled={busyTeamId === req.teamId}
                  />
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={busyTeamId === req.teamId}
                      onClick={() => handleDecision(req.teamId, true)}
                      className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-[#2563EB] px-3 text-xs font-semibold text-white transition hover:bg-[#1D4ED8] disabled:opacity-60"
                    >
                      <Check size={14} aria-hidden="true" />
                      {busyTeamId === req.teamId ? 'Updating...' : 'Approve & Reopen'}
                    </button>
                    <button
                      type="button"
                      disabled={busyTeamId === req.teamId}
                      onClick={() => handleDecision(req.teamId, false)}
                      className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[#BFDBFE] bg-white px-3 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-60"
                    >
                      <X size={14} aria-hidden="true" />
                      Reject Request
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </AdminCard>
  )
}

function ProgressCard({ label, progress }) {
  return (
    <div className="rounded-xl border border-[#DBEAFE] bg-gradient-to-br from-white to-[#F0FDFF] p-4 shadow-sm">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm font-semibold text-[#101C36]">{label}</p>
        {progress?.status && <AdminStatusBadge status={progress.status} />}
      </div>
      <p className="mt-3 text-xl font-bold text-[#101C36]">{progressText(progress)}</p>
      {progress?.pending !== null && progress?.pending !== undefined && (
        <p className="mt-1 text-xs text-[#92400E]">{progress.pending} pending</p>
      )}
    </div>
  )
}

export default AdminEvaluatorPanel
