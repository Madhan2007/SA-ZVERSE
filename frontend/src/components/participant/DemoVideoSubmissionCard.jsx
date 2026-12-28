import {
  AlertCircle,
  CheckCircle2,
  ExternalLink,
  LoaderCircle,
  LockKeyhole,
  ShieldCheck,
  Video,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import DashboardCard from './DashboardCard.jsx'
import DashboardStatusBadge from './DashboardStatusBadge.jsx'
import DemoVideoGuidelines, { MandatoryBadge } from './DemoVideoGuidelines.jsx'
import {
  isDemoVideoEndpointConfigured,
  submitParticipantDemoVideo,
} from '../../services/participantService.js'
import {
  extractGoogleDriveFileId,
  safeWebUrl,
} from '../../utils/driveUrl.js'

function DemoVideoSubmissionCard({
  team,
  teamId,
  project,
  driveShareEmail = '',
  demoVideoLocked = false,
  demoVideoLockReason = '',
  isFinalized = false,
  accessToken,
  onSubmitted,
}) {
  const existingUrl =
    project?.sourceVideoUrl ||
    project?.demoVideoUrl ||
    (typeof project?.demoVideo === 'string' ? project.demoVideo : project?.demoVideo?.url) ||
    ''
  const existingCopiedUrl =
    project?.copiedFileUrl || project?.organizerVideoCopy?.copiedFileUrl || ''
  const existingCopiedFlag =
    Boolean(project?.copiedToOrganizer) ||
    project?.organizerVideoCopy?.copyStatus === 'copied'
  const existingFileId =
    project?.driveFileId || project?.demoVideo?.fileId || extractGoogleDriveFileId(existingUrl)
  const [videoUrl, setVideoUrl] = useState(existingUrl)
  const [submitting, setSubmitting] = useState(false)
  const [errorMessage, setErrorMessage] = useState('')
  const [confirmation, setConfirmation] = useState(null)

  useEffect(() => {
    setVideoUrl(existingUrl)
  }, [existingUrl])

  const endpointReady = isDemoVideoEndpointConfigured()
  const savedUrl = confirmation?.demoVideoUrl || existingUrl
  const copiedFileUrl = confirmation?.copiedFileUrl || existingCopiedUrl
  const isCopied =
    confirmation !== null
      ? Boolean(confirmation.copiedToOrganizer)
      : existingCopiedFlag
  const savedFileId = confirmation?.driveFileId || existingFileId
  const safeSourceUrl = safeWebUrl(savedUrl)
  const safeSavedUrl = safeSourceUrl || safeWebUrl(copiedFileUrl)
  const isSubmitted = Boolean(safeSavedUrl || savedFileId)
  const isLocked = Boolean(demoVideoLocked || isFinalized)
  const canRetryPendingCopy = Boolean(
    isFinalized && !demoVideoLocked && isSubmitted && !isCopied && safeSourceUrl && endpointReady,
  )
  const copyStatusRaw = String(
    confirmation?.copyStatus || project?.copyStatus || project?.organizerVideoCopy?.copyStatus || '',
  )
    .trim()
    .toLowerCase()
  const copyFailed = !isCopied && copyStatusRaw === 'failed'
  const copyStatusLabel = isCopied
    ? 'Organizer Copy Verified'
    : copyFailed
      ? 'Organizer Copy Failed'
      : isSubmitted
        ? 'Organizer Copy Pending'
        : 'Not Submitted'
  const copyStatusTone = isCopied
    ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
    : copyFailed
      ? 'border-rose-200 bg-rose-50 text-rose-800'
      : isSubmitted
        ? 'border-amber-200 bg-amber-50 text-amber-800'
        : 'border-slate-200 bg-slate-100 text-slate-600'
  const canSubmit = Boolean(team) && !isLocked && !submitting

  const handleSubmit = async (event) => {
    event.preventDefault()
    setErrorMessage('')
    setConfirmation(null)

    if (isLocked) {
      setErrorMessage(
        demoVideoLockReason ||
          'Your project submission is finalized and locked. The submitted video link can no longer be modified.',
      )
      return
    }

    const cleaned = videoUrl.trim()
    if (!cleaned) {
      setErrorMessage(
        'A Google Drive demo video URL is required. Submit your own MP4 project demo video (max 100 MB).',
      )
      return
    }
    const extractedId = extractGoogleDriveFileId(cleaned)
    if (!extractedId) {
      setErrorMessage(
        'Enter a valid Google Drive file link (for example https://drive.google.com/file/d/<FILE_ID>/view or https://drive.google.com/open?id=<FILE_ID>). Folder links are not accepted here.',
      )
      return
    }
    if (!endpointReady) {
      setErrorMessage('Demo video submission endpoint is not configured.')
      return
    }

    setSubmitting(true)
    try {
      const result = await submitParticipantDemoVideo({
        demoVideoUrl: cleaned,
        teamId,
        accessToken,
      })
      setConfirmation(result)
      setVideoUrl(result.demoVideoUrl || cleaned)
      if (typeof onSubmitted === 'function') {
        onSubmitted(result)
      }
    } catch (error) {
      setErrorMessage(
        error instanceof Error
          ? error.message
          : 'Could not save the Google Drive demo video URL.',
      )
    } finally {
      setSubmitting(false)
    }
  }

  const handleRetryCopy = async () => {
    if (!canRetryPendingCopy || submitting) return
    setErrorMessage('')
    setConfirmation(null)
    setSubmitting(true)
    try {
      const result = await submitParticipantDemoVideo({
        demoVideoUrl: safeSourceUrl,
        teamId,
        accessToken,
      })
      setConfirmation(result)
      if (typeof onSubmitted === 'function') {
        onSubmitted(result)
      }
    } catch (error) {
      setErrorMessage(
        error instanceof Error
          ? error.message
          : 'Could not copy the submitted Google Drive demo video.',
      )
    } finally {
      setSubmitting(false)
    }
  }

  if (isLocked) {
    return (
      <DashboardCard
        id="demo-video-submission"
        title="Demo Video"
        description={
          isSubmitted
            ? 'Your submitted Google Drive video link is locked for evaluation.'
            : 'Demo video updates are currently locked.'
        }
        icon={Video}
        action={
          <div className="flex flex-wrap items-center gap-2">
            {isSubmitted ? (
              <>
                <DashboardStatusBadge status="completed">Submitted</DashboardStatusBadge>
                <span
                  className={`inline-flex items-center rounded-full border px-2.5 py-1 text-[11px] font-semibold ${copyStatusTone}`}
                >
                  {copyStatusLabel}
                </span>
              </>
            ) : (
              <DashboardStatusBadge status="pending">Not Submitted</DashboardStatusBadge>
            )}
          </div>
        }
      >
        <div className="space-y-4">
          <div
            role="status"
            className="flex items-start gap-2.5 rounded-xl border border-[#BFDBFE] bg-[#F8FAFF] px-4 py-3 text-xs leading-5 text-slate-700"
          >
            <LockKeyhole size={16} className="mt-0.5 shrink-0 text-[#2563EB]" aria-hidden="true" />
            <p>
              {demoVideoLockReason ||
                'Your project submission is finalized and locked. The submitted video link can no longer be modified.'}
            </p>
          </div>

          {safeSavedUrl ? (
            <div className="flex flex-col gap-3 rounded-xl border border-[#DBEAFE] bg-[#F0FDFF] px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                  Submitted Google Drive Video URL
                </p>
                <p className="mt-1 select-all break-all font-mono text-xs text-[#101C36]">
                  {safeSavedUrl}
                </p>
              </div>
              <div className="flex shrink-0 flex-wrap items-center gap-2">
                {canRetryPendingCopy && (
                  <button
                    type="button"
                    onClick={handleRetryCopy}
                    disabled={submitting}
                    className="inline-flex min-h-10 shrink-0 items-center justify-center gap-1.5 rounded-xl border border-[#2563EB] bg-white px-4 text-xs font-semibold text-[#1D4ED8] transition hover:bg-[#EAF2FF] disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {submitting ? (
                      <>
                        <LoaderCircle size={13} className="animate-spin" aria-hidden="true" />
                        Copying…
                      </>
                    ) : (
                      'Retry Organizer Copy'
                    )}
                  </button>
                )}
                <a
                  href={safeSavedUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex min-h-10 shrink-0 items-center justify-center gap-1.5 rounded-xl bg-[#2563EB] px-4 text-xs font-semibold text-white transition hover:bg-[#1D4ED8]"
                >
                  Open Video <ExternalLink size={13} aria-hidden="true" />
                </a>
              </div>
            </div>
          ) : (
            <p className="text-sm text-slate-600">No demo video URL was submitted.</p>
          )}
          {errorMessage && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-900"
            >
              <AlertCircle size={15} className="mt-0.5 shrink-0 text-rose-600" aria-hidden="true" />
              <p className="font-medium">{errorMessage}</p>
            </div>
          )}
          {confirmation && (
            <div
              role="status"
              className="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-900"
            >
              <CheckCircle2 size={15} className="mt-0.5 shrink-0 text-emerald-600" aria-hidden="true" />
              <p className="font-semibold">
                {confirmation.message || 'Demo video copied to the organizer Google Drive folder.'}
              </p>
            </div>
          )}
        </div>
      </DashboardCard>
    )
  }

  return (
    <DashboardCard
      id="demo-video-submission"
      title="Demo Video * — MANDATORY"
      description="Submit your own MP4 project demo video (max 100 MB) via Google Drive. The video URL is compulsory for evaluation."
      icon={Video}
      action={
        <div className="flex flex-wrap items-center gap-2">
          <MandatoryBadge />
          <DashboardStatusBadge status={isSubmitted ? 'completed' : 'pending'} />
        </div>
      }
    >
      <div className="space-y-5">
        <DemoVideoGuidelines driveShareEmail={driveShareEmail} />

        <div className="rounded-xl border border-[#A5F3FC] bg-gradient-to-br from-[#F0FDFF] to-white px-4 py-3">
          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-[#0E7490]">
            <ShieldCheck size={15} aria-hidden="true" />
            Access &amp; Permissions Notice
          </div>
          <p className="mt-1.5 text-xs leading-5 text-slate-700">
            Your submitted video is copied into the organizer&apos;s Google Drive folder when
            automatic copying is enabled. Make sure Viewer access and download/copy permissions are
            enabled so evaluators can access your MP4 file (100 MB or less).
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3" noValidate>
          <div className="flex flex-wrap items-center gap-2">
            <label htmlFor="demo-video-url" className="block text-sm font-semibold text-[#101C36]">
              Google Drive Demo Video URL{' '}
              <span className="text-rose-600" aria-hidden="true">
                *
              </span>
            </label>
            <MandatoryBadge />
          </div>
          <p className="text-xs text-slate-600">
            Required. Paste a shareable Google Drive file link to your MP4 demo video (max 100 MB)
            with Viewer access enabled for the evaluation team.
          </p>
          <div className="flex flex-col gap-3 sm:flex-row">
            <input
              id="demo-video-url"
              type="url"
              inputMode="url"
              required
              aria-required="true"
              value={videoUrl}
              disabled={!team}
              onChange={(event) => {
                setVideoUrl(event.target.value)
                setErrorMessage('')
                setConfirmation(null)
              }}
              placeholder="https://drive.google.com/file/d/.../view?usp=sharing"
              className="min-h-11 flex-1 rounded-xl border border-[#BFDBFE] bg-white px-3.5 py-2.5 text-sm text-[#101C36] placeholder:text-slate-400 transition focus:border-[#2563EB] focus:outline-none focus:ring-4 focus:ring-[#DBEAFE] disabled:cursor-not-allowed disabled:bg-slate-100 disabled:text-slate-500"
            />
            <button
              type="submit"
              disabled={!canSubmit}
              className="inline-flex min-h-11 shrink-0 items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#2563EB] to-[#06B6D4] px-5 py-2.5 text-sm font-semibold text-white shadow-[0_8px_20px_rgba(37,99,235,0.2)] transition hover:opacity-95 disabled:cursor-not-allowed disabled:opacity-55"
            >
              {submitting ? (
                <>
                  <LoaderCircle size={16} className="animate-spin" aria-hidden="true" />
                  Saving…
                </>
              ) : (
                <>
                  <Video size={16} aria-hidden="true" />
                  {isSubmitted ? 'Update Link' : 'Submit'}
                </>
              )}
            </button>
          </div>
          {!team && (
            <p className="text-xs text-amber-800">
              Complete team and project registration first before submitting a demo video URL.
            </p>
          )}
        </form>

        {errorMessage && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-900"
          >
            <AlertCircle size={17} className="mt-0.5 shrink-0 text-rose-600" aria-hidden="true" />
            <p className="font-medium">{errorMessage}</p>
          </div>
        )}

        {confirmation && (
          <div
            role="status"
            className="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900"
          >
            <CheckCircle2 size={17} className="mt-0.5 shrink-0 text-emerald-600" aria-hidden="true" />
            <div className="space-y-1">
              <p className="font-semibold">
                {confirmation.message || 'Google Drive demo video URL saved.'}
              </p>
              <p className="text-xs text-emerald-800">
                {confirmation.accessibilityNote ||
                  'Access has not been automatically verified — make sure reviewers have Viewer permission in Google Drive.'}
              </p>
            </div>
          </div>
        )}

        {safeSavedUrl && (
          <div className="space-y-3 rounded-xl border border-[#DBEAFE] bg-[#F0FDFF] px-4 py-3.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="min-w-0">
                <p className="font-semibold text-[#101C36]">
                  Status: {copyStatusLabel}
                </p>
                <p className="mt-0.5 break-all text-slate-600">{safeSavedUrl}</p>
              </div>
              <a
                href={safeSavedUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-[#2563EB] px-3 py-2 text-xs font-semibold text-white transition hover:bg-[#1D4ED8]"
              >
                Open Video <ExternalLink size={13} aria-hidden="true" />
              </a>
            </div>
          </div>
        )}
      </div>
    </DashboardCard>
  )
}

export default DemoVideoSubmissionCard
