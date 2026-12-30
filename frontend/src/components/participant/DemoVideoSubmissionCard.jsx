import DriveDemo from '../DriveDemo.jsx'
import { Video } from 'lucide-react'
import { useState } from 'react'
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
  const existingFileId =
    project?.driveFileId || project?.demoVideo?.fileId || extractGoogleDriveFileId(existingUrl)
  const [edit, setEdit] = useState(null)
  const videoUrl = edit?.original === existingUrl ? edit.value : existingUrl
  const setVideoUrl = value => setEdit({ original: existingUrl, value })
  const [submitting, setSubmitting] = useState(false)
  const [errorMessage, setErrorMessage] = useState('')
  const [confirmation, setConfirmation] = useState(null)


  const endpointReady = isDemoVideoEndpointConfigured()
  const savedUrl = confirmation?.demoVideoUrl || existingUrl
  const copiedFileUrl = confirmation?.copiedFileUrl || existingCopiedUrl
  const savedFileId = confirmation?.driveFileId || existingFileId
  const safeSourceUrl = safeWebUrl(savedUrl)
  const safeSavedUrl = safeSourceUrl || safeWebUrl(copiedFileUrl)
  const isSubmitted = Boolean(safeSavedUrl || savedFileId)
  const isLocked = Boolean(demoVideoLocked || isFinalized)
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
        'A Google Drive demo video URL is required. Submit your own MP4 project demo video (under 100 MB).',
      )
      return
    }
    const extractedId = extractGoogleDriveFileId(cleaned)
    if (!extractedId) {
      setErrorMessage(
        'Please enter a direct Google Drive video file link (not a folder link).',
      )
      return
    }
    if (!endpointReady) {
      setErrorMessage('Demo video submission is currently unavailable. Please try again later.')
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

  return (
    <DashboardCard
      id="demo-video-submission"
      title="Demo Video * — MANDATORY"
      description="Submit your own MP4 project demo video (under 100 MB) via Google Drive. The video URL is compulsory for evaluation."
      icon={Video}
      action={
        <div className="flex flex-wrap items-center gap-2">
          <MandatoryBadge />
          <DashboardStatusBadge status={isSubmitted ? 'completed' : 'pending'} />
        </div>
      }
    >
      <div className="space-y-5">
        {isLocked ? (
          <p className="text-sm text-slate-700">{demoVideoLockReason || 'This submission is locked.'}</p>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-3">
            <DemoVideoGuidelines driveShareEmail={driveShareEmail} />
            <label htmlFor="demo-video-url" className="block text-sm font-semibold text-slate-800">Google Drive video file link</label>
            <input id="demo-video-url" type="url" required value={videoUrl} disabled={submitting}
              onChange={event => { setVideoUrl(event.target.value); setErrorMessage(''); setConfirmation(null) }}
              placeholder="https://drive.google.com/file/d/.../view"
              className="w-full rounded-lg border border-violet-300 bg-white p-3 text-sm text-slate-900" />
            <DriveDemo url={videoUrl} participant />
            <button type="submit" disabled={!canSubmit || !endpointReady}
              className="rounded-lg bg-violet-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">
              {submitting ? 'Saving…' : isSubmitted ? 'Update link' : 'Submit link'}
            </button>
            {(!endpointReady || errorMessage) && <p role="alert" className="text-sm text-rose-700">{errorMessage || 'Submission is unavailable.'}</p>}
            {confirmation && <p role="status" className="text-sm text-emerald-800">Link saved. Viewer access has not been verified.</p>}
          </form>
        )}
        {isLocked && <DriveDemo url={safeSavedUrl} participant />}
      </div>
    </DashboardCard>
  )
}

export default DemoVideoSubmissionCard
