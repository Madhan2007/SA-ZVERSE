import { AlertTriangle, CheckCircle2, Send, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { submitParticipantFinalProject } from '../../services/participantService.js'
import { getDemoVideoDisplayLabel } from '../../utils/participantState.js'

function isPresent(value) {
  if (Array.isArray(value)) return value.some((item) => Boolean(String(item || '').trim()))
  return Boolean(String(value || '').trim())
}

function FinalSubmissionReviewCard({
  team,
  teamId,
  project,
  statuses,
  dashboardLoaded,
  accessToken = null,
  onSubmitted = null,
}) {
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [missingFromServer, setMissingFromServer] = useState([])
  const [successMessage, setSuccessMessage] = useState('')

  if (!dashboardLoaded || !team || !project) {
    return null
  }

  const alreadySubmitted = statuses?.projectSubmission === 'completed'
  if (alreadySubmitted) {
    return null
  }

  const demoVideoLabel = getDemoVideoDisplayLabel(project)
  const isVideoCopied =
    Boolean(project.copiedToOrganizer) ||
    String(project.copyStatus || '').trim().toLowerCase() === 'copied'

  const checklist = [
    { label: 'Team name', value: team.teamName, required: true, ok: isPresent(team.teamName) },
    { label: 'Project title', value: project.projectTitle, required: true, ok: isPresent(project.projectTitle) },
    { label: 'Project domain', value: project.domain, required: true, ok: isPresent(project.domain) },
    {
      label: 'Problem statement',
      value: project.problemStatement,
      required: true,
      ok: isPresent(project.problemStatement),
    },
    { label: 'Objectives', value: project.objectives, required: true, ok: isPresent(project.objectives) },
    {
      label: 'Technologies & tools',
      value: Array.isArray(project.technologies)
        ? project.technologies.join(', ')
        : project.technologies,
      required: true,
      ok: isPresent(project.technologies),
    },
    {
      label: 'GitHub repository',
      value: project.githubUrl || 'Not provided (optional)',
      required: false,
      ok: true,
    },
    {
      label: 'Demo video (organizer copy)',
      value: demoVideoLabel,
      required: true,
      ok: isVideoCopied && isPresent(project.sourceVideoUrl || project.demoVideoUrl),
    },
  ]

  const missingRequired = checklist.filter((item) => item.required && !item.ok)
  const canSubmit = !alreadySubmitted && missingRequired.length === 0

  const handleConfirmSubmit = async () => {
    setBusy(true)
    setError('')
    setMissingFromServer([])
    setSuccessMessage('')
    try {
      const result = await submitParticipantFinalProject({ teamId, accessToken })
      setSuccessMessage(
        result?.message || 'Submission Submitted Successfully. Evaluators can now review your project.',
      )
      setConfirmOpen(false)
      if (onSubmitted) onSubmitted(result)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not submit the project.')
      setMissingFromServer(Array.isArray(err?.missingFields) ? err.missingFields : [])
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mt-6 rounded-2xl border border-[#E5DCFF] bg-[#F8FAFF] p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[#7C4DFF]">
            Final Submission Review
          </p>
          <h3 className="mt-1 text-base font-bold text-[#150A35]">
            {alreadySubmitted
              ? 'Submission Submitted Successfully'
              : 'Review & Submit Your Project'}
          </h3>
          <p className="mt-1 text-xs leading-5 text-slate-600">
            {alreadySubmitted
              ? 'Your persisted project submission has been finalized and is locked for evaluation.'
              : 'All required fields below are verified against your saved Supabase record before final submission.'}
          </p>
        </div>
        {alreadySubmitted ? (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[#99F6E4] bg-[#CCFBF1] px-3 py-1 text-xs font-semibold text-[#0F766E]">
            <ShieldCheck size={14} aria-hidden="true" />
            Submitted
          </span>
        ) : null}
      </div>

      <ul className="mt-4 grid gap-2.5 sm:grid-cols-2">
        {checklist.map((item) => (
          <li
            key={item.label}
            className={`flex items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-xs ${
              item.ok
                ? 'border-emerald-200 bg-white text-slate-800'
                : 'border-amber-200 bg-amber-50 text-amber-950'
            }`}
          >
            {item.ok ? (
              <CheckCircle2 size={15} className="mt-0.5 shrink-0 text-emerald-600" aria-hidden="true" />
            ) : (
              <AlertTriangle size={15} className="mt-0.5 shrink-0 text-amber-600" aria-hidden="true" />
            )}
            <div className="min-w-0">
              <p className="font-semibold">
                {item.label}
                {!item.required && <span className="ml-1 font-normal text-slate-500">(optional)</span>}
              </p>
              <p className="mt-0.5 truncate text-slate-600">
                {item.ok ? item.value : 'Missing required information'}
              </p>
            </div>
          </li>
        ))}
      </ul>

      {(missingRequired.length > 0 || missingFromServer.length > 0) && !alreadySubmitted && (
        <div
          role="alert"
          className="mt-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs leading-5 text-amber-950"
        >
          <p className="font-semibold">Complete the missing required items before submitting:</p>
          <p className="mt-1">
            {[...new Set([...missingRequired.map((i) => i.label), ...missingFromServer])].join(', ')}
          </p>
        </div>
      )}

      {error && (
        <p
          role="alert"
          className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-800"
        >
          {error}
        </p>
      )}
      {successMessage && (
        <p
          role="status"
          className="mt-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-800"
        >
          {successMessage}
        </p>
      )}

      {!alreadySubmitted && (
        <div className="mt-5 flex flex-wrap items-center gap-3">
          {!confirmOpen ? (
            <button
              type="button"
              disabled={!canSubmit || busy}
              onClick={() => {
                setError('')
                setConfirmOpen(true)
              }}
              className="inline-flex min-h-10 items-center justify-center gap-2 rounded-xl bg-[#7C4DFF] px-4 text-sm font-semibold text-white shadow-[0_6px_16px_rgba(37,99,235,0.2)] transition hover:bg-[#6838E8] disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-600 disabled:shadow-none"
            >
              <Send size={15} aria-hidden="true" />
              Submit Project
            </button>
          ) : (
            <div className="flex w-full flex-wrap items-center justify-between gap-3 rounded-xl border border-[#DDD1FF] bg-white px-4 py-3">
              <p className="text-xs font-medium text-slate-700">
                Confirm final submission? Once submitted, your project is marked ready for Level 1 evaluation.
              </p>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleConfirmSubmit}
                  className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-[#0F766E] px-3.5 text-xs font-semibold text-white transition hover:bg-[#115E59] disabled:opacity-60"
                >
                  <Send size={13} aria-hidden="true" />
                  {busy ? 'Submitting…' : 'Confirm & Submit Project'}
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => setConfirmOpen(false)}
                  className="min-h-9 rounded-lg border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                >
                  Cancel
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export default FinalSubmissionReviewCard
