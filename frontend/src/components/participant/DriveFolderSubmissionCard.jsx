import {
  AlertCircle,
  CheckCircle2,
  ExternalLink,
  FolderCheck,
  FolderUp,
  Info,
  LoaderCircle,
  ShieldCheck,
} from 'lucide-react'
import { useState } from 'react'
import DashboardCard from './DashboardCard.jsx'
import DashboardStatusBadge from './DashboardStatusBadge.jsx'
import {
  isDriveFolderEndpointConfigured,
  submitParticipantDriveFolder,
} from '../../services/participantService.js'

const DRIVE_FOLDER_URL_PATTERN =
  /^https:\/\/(www\.)?drive\.google\.com\/(drive\/(u\/\d+\/)?folders\/[a-zA-Z0-9_-]{10,}|folderview\?id=[a-zA-Z0-9_-]{10,})/i

const REQUIRED_ITEMS = [
  {
    key: 'demoVideo',
    en: 'Project Demo Video',
    te: 'ప్రాజెక్ట్ డెమో వీడియో',
  },
  {
    key: 'documentation',
    en: 'Project Documentation',
    te: 'ప్రాజెక్ట్ డాక్యుమెంటేషన్',
  },
  {
    key: 'presentation',
    en: 'PPT / Presentation',
    te: 'పీపీటీ / ప్రజెంటేషన్',
  },
  {
    key: 'architectureDiagram',
    en: 'Architecture Diagram',
    te: 'ఆర్కిటెక్చర్ డయాగ్రామ్',
  },
]

function DriveFolderSubmissionCard({
  team,
  teamId,
  project,
  driveShareEmail,
  accessToken,
  onSubmitted,
}) {
  const existingFolderUrl = project?.driveFolderUrl || project?.driveFolder?.folderUrl || ''
  const existingFolder = project?.driveFolder || null
  const [edit, setEdit] = useState(null)
  const folderUrl = edit?.original === existingFolderUrl ? edit.value : existingFolderUrl
  const setFolderUrl = value => setEdit({ original: existingFolderUrl, value })
  const [submitting, setSubmitting] = useState(false)
  const [errorMessage, setErrorMessage] = useState('')
  const [missingFiles, setMissingFiles] = useState([])
  const [successMessage, setSuccessMessage] = useState('')
  const [localResult, setLocalResult] = useState(null)


  const activeFolder = localResult || existingFolder
  const savedUrl = activeFolder?.folderUrl || existingFolderUrl
  const checklist = activeFolder?.checklist || null
  const isVerified = activeFolder?.status === 'verified' && Boolean(savedUrl)
  const endpointReady = isDriveFolderEndpointConfigured()

  const suggestedFolderName = [
    team?.teamName?.trim().replace(/\s+/g, '') || 'TeamName',
    team?.leaderName?.trim().replace(/\s+/g, '') || 'LeaderName',
    team?.department?.trim().replace(/\s+/g, '-') || 'Department',
  ].join('_')

  const handleSubmit = async (event) => {
    event.preventDefault()
    setErrorMessage('')
    setMissingFiles([])
    setSuccessMessage('')

    const cleaned = folderUrl.trim()
    if (!cleaned) {
      setErrorMessage(
        'Enter your Google Drive folder URL. / దయచేసి మీ Google Drive ఫోల్డర్ URL ను నమోదు చేయండి.',
      )
      return
    }
    if (!DRIVE_FOLDER_URL_PATTERN.test(cleaned)) {
      setErrorMessage(
        'Enter a valid Google Drive folder URL (https://drive.google.com/drive/folders/<FOLDER_ID>). / సరైన Google Drive ఫోల్డర్ URL నమోదు చేయండి.',
      )
      return
    }
    if (!endpointReady) {
      setErrorMessage('Google Drive folder submission is temporarily unavailable.')
      return
    }

    setSubmitting(true)
    try {
      const result = await submitParticipantDriveFolder({
        folderUrl: cleaned,
        teamId,
        accessToken,
      })
      setLocalResult(result)
      setFolderUrl(result.folderUrl || cleaned)
      setSuccessMessage(
        'Google Drive folder verified and saved! / Google Drive ఫోల్డర్ విజయవంతంగా ధృవీకరించబడింది మరియు సేవ్ చేయబడింది!',
      )
      if (typeof onSubmitted === 'function') {
        onSubmitted(result)
      }
    } catch (error) {
      setErrorMessage(
        error instanceof Error
          ? error.message
          : 'Could not verify the Google Drive folder.',
      )
      if (Array.isArray(error?.missingFiles)) {
        setMissingFiles(error.missingFiles)
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <DashboardCard
      id="drive-folder-submission"
      title="Google Drive Folder Submission · గూగుల్ డ్రైవ్ ఫోల్డర్ సమర్పణ"
      description="Submit your shared Google Drive folder containing all required project deliverables."
      icon={FolderUp}
      action={
        <DashboardStatusBadge
          status={isVerified ? 'completed' : savedUrl ? 'in_progress' : 'pending'}
        />
      }
    >
      <div className="space-y-5">
        {/* Bilingual English + Telugu Instructions */}
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="rounded-2xl border border-[#E5DCFF] bg-gradient-to-br from-[#F5F7FC] to-white p-4">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-[#6838E8]">
              <Info size={15} aria-hidden="true" />
              Folder Naming Format · ఫోల్డర్ పేరు నియమం
            </div>
            <p className="mt-2 text-sm text-slate-700">
              Name your Google Drive folder strictly using:
            </p>
            <p className="mt-1.5 rounded-lg border border-[#DDD1FF] bg-white px-3 py-2 font-mono text-xs font-bold text-[#150A35]">
              TeamName_LeaderName_Department
            </p>
            <p className="mt-2 text-xs text-slate-600">
              Example: <code className="font-semibold text-[#6838E8]">TeamAlpha_Sruthi_CSE-AIML</code>
              {team?.teamName ? (
                <>
                  {' '}
                  · Your team suggestion:{' '}
                  <code className="font-semibold text-[#0891B2]">{suggestedFolderName}</code>
                </>
              ) : null}
            </p>
            <p className="mt-2.5 border-t border-[#E5DCFF] pt-2.5 text-xs leading-5 text-slate-600">
              <strong className="text-[#150A35]">తెలుగు సూచన:</strong> మీ Google Drive ఫోల్డర్ పేరును{' '}
              <code>TeamName_LeaderName_Department</code> ఫార్మాట్‌లో ఉంచండి (ఉదా:{' '}
              <code>TeamAlpha_Sruthi_CSE-AIML</code>).
            </p>
          </div>

          <div className="rounded-2xl border border-[#D6C2FF] bg-gradient-to-br from-[#F5F2FF] to-white p-4">
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-[#0E7490]">
              <ShieldCheck size={15} aria-hidden="true" />
              Sharing Permissions · షేరింగ్ అనుమతులు
            </div>
            <p className="mt-2 text-xs leading-5 text-slate-700">
              Keep folder access <strong>Restricted</strong> and grant <strong>Viewer</strong>{' '}
              access to the authorized evaluation Google account
              {driveShareEmail ? (
                <>
                  :{' '}
                  <code className="rounded bg-white px-1.5 py-0.5 font-mono font-semibold text-[#0E7490] ring-1 ring-[#D6C2FF]">
                    {driveShareEmail}
                  </code>
                </>
              ) : (
                ' provided by the organizers'
              )}
              . Do not expose private credentials.
            </p>
            <p className="mt-2.5 border-t border-[#CFFAFE] pt-2.5 text-xs leading-5 text-slate-600">
              <strong className="text-[#150A35]">తెలుగు సూచన:</strong> ఫోల్డర్‌ను{' '}
              <strong>Restricted access</strong> లో ఉంచి, అధికారిక మూల్యాంకన Google ఖాతాకు{' '}
              <strong>Viewer</strong> అనుమతి ఇవ్వండి. అవసరమైతే తప్ప పబ్లిక్ చేయవద్దు.
            </p>
          </div>
        </div>

        {/* Required Folder Contents Checklist */}
        <div className="rounded-2xl border border-[#E5DCFF] bg-white p-4">
          <p className="text-xs font-bold uppercase tracking-wide text-[#150A35]">
            Required Folder Contents · ఫోల్డర్‌లో ఉండాల్సిన ఫైల్స్
          </p>
          <div className="mt-3 grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
            {REQUIRED_ITEMS.map((item) => {
              const present = checklist ? Boolean(checklist[item.key]) : null
              return (
                <div
                  key={item.key}
                  className={`flex items-start gap-2.5 rounded-xl border px-3 py-2.5 text-xs ${
                    present === true
                      ? 'border-emerald-200 bg-emerald-50/70 text-emerald-950'
                      : 'border-[#E5DCFF] bg-[#F8FAFF] text-slate-700'
                  }`}
                >
                  <CheckCircle2
                    size={15}
                    className={`mt-0.5 shrink-0 ${
                      present === true ? 'text-emerald-600' : 'text-slate-400'
                    }`}
                    aria-hidden="true"
                  />
                  <div>
                    <p className="font-semibold text-[#150A35]">{item.en}</p>
                    <p className="mt-0.5 text-[11px] text-slate-500">{item.te}</p>
                  </div>
                </div>
              )
            })}
            <div className="flex items-start gap-2.5 rounded-xl border border-dashed border-[#DDD1FF] bg-[#F8FAFF] px-3 py-2.5 text-xs text-slate-600">
              <FolderCheck size={15} className="mt-0.5 shrink-0 text-[#A577FF]" aria-hidden="true" />
              <div>
                <p className="font-semibold text-[#150A35]">
                  Supporting Files <span className="font-normal text-slate-500">(optional)</span>
                </p>
                <p className="mt-0.5 text-[11px] text-slate-500">
                  సపోర్టింగ్ ఫైల్స్ (ఐచ్ఛికం)
                  {checklist?.supportingFilesCount
                    ? ` · ${checklist.supportingFilesCount} detected`
                    : ''}
                </p>
              </div>
            </div>
          </div>
        </div>

        {/* Submission Form */}
        <form onSubmit={handleSubmit} className="space-y-3" noValidate>
          <label htmlFor="drive-folder-url" className="block text-sm font-semibold text-[#150A35]">
            Google Drive Folder URL · గూగుల్ డ్రైవ్ ఫోల్డర్ లింక్
          </label>
          <div className="flex flex-col gap-3 sm:flex-row">
            <input
              id="drive-folder-url"
              type="url"
              inputMode="url"
              value={folderUrl}
              onChange={(event) => {
                setFolderUrl(event.target.value)
                setErrorMessage('')
                setSuccessMessage('')
              }}
              placeholder="https://drive.google.com/drive/folders/..."
              className="min-h-11 flex-1 rounded-xl border border-[#DDD1FF] bg-white px-3.5 py-2.5 text-sm text-[#150A35] placeholder:text-slate-400 transition focus:border-[#7C4DFF] focus:outline-none focus:ring-4 focus:ring-[#E5DCFF]"
            />
            <button
              type="submit"
              disabled={submitting || !team}
              className="inline-flex min-h-11 shrink-0 items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#7C4DFF] to-[#A577FF] px-5 py-2.5 text-sm font-semibold text-white shadow-[0_8px_20px_rgba(37,99,235,0.2)] transition hover:opacity-95 disabled:cursor-not-allowed disabled:opacity-55"
            >
              {submitting ? (
                <>
                  <LoaderCircle size={16} className="animate-spin" aria-hidden="true" />
                  Verifying Folder…
                </>
              ) : (
                <>
                  <FolderUp size={16} aria-hidden="true" />
                  {savedUrl ? 'Verify & Update Folder' : 'Verify & Submit Folder'}
                </>
              )}
            </button>
          </div>
          {!team && (
            <p className="text-xs text-amber-800">
              Complete team and project registration first before linking a Google Drive folder. /
              ముందుగా టీమ్ మరియు ప్రాజెక్ట్ రిజిస్ట్రేషన్ పూర్తి చేయండి.
            </p>
          )}
        </form>

        {errorMessage && (
          <div
            role="alert"
            className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-900"
          >
            <div className="flex items-start gap-2">
              <AlertCircle size={17} className="mt-0.5 shrink-0 text-rose-600" aria-hidden="true" />
              <div>
                <p className="font-semibold">{errorMessage}</p>
                {missingFiles.length > 0 && (
                  <p className="mt-1 text-xs text-rose-800">
                    Missing / లోపించిన ఫైల్స్: {missingFiles.join(', ')}
                  </p>
                )}
              </div>
            </div>
          </div>
        )}

        {successMessage && (
          <div
            role="status"
            className="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900"
          >
            <CheckCircle2 size={17} className="mt-0.5 shrink-0 text-emerald-600" aria-hidden="true" />
            <span>{successMessage}</span>
          </div>
        )}

        {savedUrl && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#E5DCFF] bg-[#F5F2FF] px-4 py-3 text-xs">
            <div className="min-w-0">
              <p className="font-semibold text-[#150A35]">
                Submitted Folder: {activeFolder?.folderName || activeFolder?.folderId || 'Linked'}
              </p>
              <p className="mt-0.5 truncate text-slate-600">{savedUrl}</p>
            </div>
            <a
              href={savedUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex shrink-0 items-center gap-1 font-semibold text-[#7C4DFF] hover:text-[#A577FF]"
            >
              Open Folder <ExternalLink size={13} aria-hidden="true" />
            </a>
          </div>
        )}
      </div>
    </DashboardCard>
  )
}

export default DriveFolderSubmissionCard
