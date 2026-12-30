import ParticipantRemoval from './ParticipantRemoval.jsx'
import DriveDemo from '../DriveDemo.jsx'
import { ChevronDown, ChevronUp, ExternalLink, LoaderCircle, PlayCircle, Search, Video, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { fetchAdminAuthorizedVideoBlob } from '../../services/adminService.js'
import {
  directDemoLink,
  getDemoVideoExternalUrl,
  getDemoVideoStatusLabel,
  safeWebUrl,
} from '../../utils/driveUrl.js'
import AdminStatusBadge from './AdminStatusBadge.jsx'

const emptyTeams = []

function statusOptions(teams, key) {
  return [...new Set(teams.map((team) => team[key]).filter(Boolean))].sort((a, b) =>
    a.localeCompare(b),
  )
}

function matchesStatus(value, filter) {
  return !filter || value.toLowerCase() === filter.toLowerCase()
}

function DataItem({ label, value }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs font-medium text-slate-500">{label}</dt>
      <dd className="mt-1 break-words text-sm text-[#334155]">{value || 'Not provided'}</dd>
    </div>
  )
}

function normalizeWebUrl(value) {
  if (typeof value !== 'string' || !value.trim()) return ''

  try {
    const url = new URL(value)
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : ''
  } catch {
    return ''
  }
}

function getAuthorizedCopyFileId(project) {
  if (directDemoLink(project)) return ''
  if (!project || typeof project !== 'object') return ''
  const isCopied =
    project.demoVideoAccessVerified === true ||
    project.demoVideo?.accessVerified === true ||
    String(project.demoVideoStatus || '').toLowerCase() === 'copied'
  if (!isCopied) return ''
  return String(
    project.organizerVideoCopy?.copiedFileId ||
      project.demoVideo?.copiedFileId ||
      project.driveFileId ||
      project.demoVideo?.driveFileId ||
      '',
  ).trim()
}

function ProjectDetails({ project, teamId, onPlayAuthorizedVideo }) {
  if (!project) {
    return <p className="text-sm text-slate-500">Project details were not included in this record.</p>
  }

  const repositoryUrl = normalizeWebUrl(project.githubUrl)
  const directLink = directDemoLink(project)
  const copiedFileId = getAuthorizedCopyFileId(project)
  const demoVideoUrl = getDemoVideoExternalUrl(project)
  const demoVideoStatus = getDemoVideoStatusLabel(project)
  const files = [
    ...(project.architectureImage || []),
    ...(project.documentation || []),
    ...(project.supportingFiles || []),
  ]

  return (
    <div className="space-y-4">
      <div>
        <h4 className="text-sm font-bold text-[#150A35]">
          {project.projectTitle || 'Project title not provided'}
        </h4>
        <p className="mt-1 text-xs font-semibold text-[#0891B2]">
          {project.domain || 'Domain not provided'}
        </p>
      </div>
      <dl className="grid gap-4 sm:grid-cols-2">
        <DataItem label="Problem statement" value={project.problemStatement} />
        <DataItem label="Objectives" value={project.objectives} />
        <DataItem label="Technologies and tools" value={project.technologies} />
        <div className="min-w-0">
          <dt className="text-xs font-medium text-slate-500">GitHub repository</dt>
          <dd className="mt-1 break-all text-sm text-slate-800">
            {repositoryUrl ? (
              <a href={repositoryUrl} target="_blank" rel="noreferrer" className="font-semibold text-[#7C4DFF] hover:underline">
                {project.githubUrl}
              </a>
            ) : (
              project.githubUrl || 'Not provided'
            )}
          </dd>
        </div>
        <div className="min-w-0">
          <dt className="text-xs font-medium text-slate-500">Application website</dt>
          <dd className="mt-1 break-all text-sm text-slate-800">
            {normalizeWebUrl(project.websiteUrl) ? (
              <a
                href={normalizeWebUrl(project.websiteUrl)}
                target="_blank"
                rel="noopener noreferrer"
                className="font-semibold text-[#7C4DFF] hover:underline"
              >
                {project.websiteUrl}
              </a>
            ) : (
              project.websiteUrl || 'Not provided'
            )}
          </dd>
        </div>
        <div className="min-w-0 sm:col-span-2">
          <dt className="flex flex-wrap items-center gap-2 text-xs font-medium text-slate-500">
            <Video size={14} className="text-[#A577FF]" aria-hidden="true" />
            <span>Demo video (Google Drive)</span>
            <AdminStatusBadge status={demoVideoStatus} />
          </dt>
          <dd className="mt-2 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#E5DCFF] bg-white px-3.5 py-2.5 text-xs">
            {directLink ? <DriveDemo url={directLink} /> : <>
              <div className="min-w-0 flex-1">
                {copiedFileId ? (
                  <>
                    <p className="text-xs font-semibold text-[#150A35]">
                      Private organizer copy available
                    </p>
                    <p className="mt-0.5 text-[11px] text-slate-500">
                      Stored securely in the organizer Google Drive for authorized review.
                    </p>
                  </>
                ) : demoVideoUrl ? (
                  <>
                    <a
                      href={demoVideoUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="block break-all font-medium text-[#7C4DFF] hover:underline"
                    >
                      {safeWebUrl(project.sourceVideoUrl || project.demoVideoUrl) || demoVideoUrl}
                    </a>
                    <p className="mt-0.5 text-[11px] text-slate-500">
                      Access not automatically verified — reviewer must have Viewer permission in Google Drive.
                    </p>
                  </>
                ) : (
                  <span className="text-slate-500">No demo video link submitted yet.</span>
                )}
              </div>
              {copiedFileId ? (
                <button
                  type="button"
                  onClick={() => onPlayAuthorizedVideo?.({ fileId: copiedFileId, teamId, title: project.projectTitle || 'Demo Video' })}
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-[#7C4DFF] px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-[#6838E8]"
                >
                  <PlayCircle size={13} aria-hidden="true" />
                  Play Video
                </button>
              ) : demoVideoUrl ? (
                <a
                  href={demoVideoUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-[#7C4DFF] px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-[#6838E8]"
                >
                  Open Video <ExternalLink size={13} aria-hidden="true" />
                </a>
              ) : null}
            </>}
          </dd>
        </div>
      </dl>
      {files.length > 0 && (
        <div>
          <h5 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
            Uploaded files
          </h5>
          <ul className="mt-2 flex flex-wrap gap-2">
            {files.map((file, index) => (
              <li
                key={`${file.name}-${index}`}
                className="max-w-full truncate rounded-lg bg-[#F5F2FF] px-3 py-2 text-xs text-slate-700 ring-1 ring-[#D6C2FF]"
              >
                {file.name}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

function TeamDetails({ accessToken, team, onPlayAuthorizedVideo }) {
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)]">
      <div>
        <h3 className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-500">
          Team information
        </h3>
        <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-1">
          <DataItem label="Team ID" value={team.teamId} />
          <DataItem label="Team leader" value={team.leaderName} />
          <DataItem label="Leader email" value={team.leaderEmail} />
          <DataItem label="Leader phone" value={team.leaderPhone} />
          <DataItem label="Team size" value={team.teamSize} />
          <DataItem label="Department" value={team.department} />
        </dl>
        <ParticipantRemoval teamId={team.teamId} accessToken={accessToken} />
        {team.members?.length > 0 && (
          <div className="mt-5">
            <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
              Team members
            </h4>
            <ul className="space-y-2">
              {team.members.map((member, index) => (
                <li
                  key={`${member.email || member.name || 'member'}-${index}`}
                  className="rounded-lg border border-[#E5DCFF] bg-white px-3 py-2"
                >
                  <p className="text-sm font-semibold text-[#150A35]">
                    {member.name || `Member ${index + 1}`}
                  </p>
                  <p className="mt-0.5 break-all text-xs text-slate-500">
                    {[member.email, member.phone].filter(Boolean).join(' · ') || 'Contact not provided'}
                  </p>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
      <div className="border-t border-[#E5DCFF] pt-5 lg:border-l lg:border-t-0 lg:pl-6 lg:pt-0">
        <h3 className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-500">
          Project information
        </h3>
        <ProjectDetails
          project={team.project}
          teamId={team.teamId}
          onPlayAuthorizedVideo={onPlayAuthorizedVideo}
        />
      </div>
    </div>
  )
}

function formatBytesMb(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return '0.0 MB'
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function AdminParticipantsTable({ teams, loadState, accessToken = null }) {
  const [query, setQuery] = useState('')
  const [registrationFilter, setRegistrationFilter] = useState('')
  const [submissionFilter, setSubmissionFilter] = useState('')
  const [expandedTeam, setExpandedTeam] = useState('')
  const [videoModal, setVideoModal] = useState(null)
  const [videoLoading, setVideoLoading] = useState(false)
  const [videoProgress, setVideoProgress] = useState({ loadedBytes: 0, totalBytes: null })
  const [videoError, setVideoError] = useState('')
  const [videoBlobUrl, setVideoBlobUrl] = useState('')
  const streamAbortRef = useRef(null)
  const registeredTeams = teams || emptyTeams

  useEffect(() => {
    return () => {
      if (streamAbortRef.current) {
        streamAbortRef.current.abort()
        streamAbortRef.current = null
      }
      if (videoBlobUrl) {
        URL.revokeObjectURL(videoBlobUrl)
      }
    }
  }, [videoBlobUrl])

  const closeVideoModal = () => {
    if (streamAbortRef.current) {
      streamAbortRef.current.abort()
      streamAbortRef.current = null
    }
    setVideoModal(null)
    setVideoError('')
    setVideoLoading(false)
    setVideoProgress({ loadedBytes: 0, totalBytes: null })
    setVideoBlobUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev)
      return ''
    })
  }

  const handlePlayAuthorizedVideo = async ({ fileId, teamId, title }) => {
    if (streamAbortRef.current) {
      streamAbortRef.current.abort()
    }
    const controller = new AbortController()
    streamAbortRef.current = controller

    setVideoModal({ fileId, teamId, title })
    setVideoError('')
    setVideoLoading(true)
    setVideoProgress({ loadedBytes: 0, totalBytes: null })
    setVideoBlobUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev)
      return ''
    })
    try {
      const blob = await fetchAdminAuthorizedVideoBlob(fileId, {
        teamId,
        accessToken,
        signal: controller.signal,
        onProgress: (progress) => {
          if (streamAbortRef.current === controller) {
            setVideoProgress(progress)
          }
        },
      })
      if (streamAbortRef.current !== controller) return
      setVideoBlobUrl(URL.createObjectURL(blob))
    } catch (err) {
      if (controller.signal.aborted && err?.name === 'AbortError') return
      if (streamAbortRef.current !== controller) return
      setVideoError(
        err instanceof Error ? err.message : 'Could not stream the authorized demo video.',
      )
    } finally {
      if (streamAbortRef.current === controller) {
        streamAbortRef.current = null
        setVideoLoading(false)
      }
    }
  }

  const filteredTeams = useMemo(() => {
    const search = query.trim().toLowerCase()

    return registeredTeams.filter((team) => {
      const searchableFields = [
        team.teamId,
        team.teamName,
        team.collegeName,
        team.department,
        team.leaderName,
        team.leaderEmail,
        team.project?.projectTitle,
        team.project?.domain,
      ]
      const matchesQuery =
        !search || searchableFields.some((field) => field?.toLowerCase().includes(search))

      return (
        matchesQuery &&
        matchesStatus(team.registrationStatus, registrationFilter) &&
        matchesStatus(team.submissionStatus, submissionFilter)
      )
    })
  }, [registeredTeams, query, registrationFilter, submissionFilter])

  const registrationStatuses = statusOptions(registeredTeams, 'registrationStatus')
  const submissionStatuses = statusOptions(registeredTeams, 'submissionStatus')

  if (teams === null) {
    return (
      <div className="rounded-2xl border border-dashed border-[#DDD1FF] bg-gradient-to-br from-[#F5F7FC] to-[#F5F2FF] px-5 py-8 text-center">
        <p className="text-sm font-semibold text-[#150A35]">
          {loadState === 'loading' ? 'Loading participant records…' : 'Participant records unavailable'}
        </p>
        <p className="mt-1 text-xs leading-5 text-slate-500">
          {loadState === 'loaded'
            ? 'No team records are available yet.'
            : 'Records will appear here once loaded.'}
        </p>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <div className="grid gap-3 md:grid-cols-[minmax(0,1fr)_auto_auto]">
        <label className="relative block">
          <span className="sr-only">Search participants</span>
          <Search
            size={17}
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
            aria-hidden="true"
          />
          <input
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search teams, leaders, projects…"
            className="min-h-11 w-full rounded-xl border border-[#DDD1FF] bg-white pl-9 pr-3 text-sm text-[#150A35] placeholder:text-slate-400 transition focus:border-[#7C4DFF] focus:outline-none focus:ring-4 focus:ring-[#E5DCFF]"
          />
        </label>
        <label className="flex items-center gap-2">
          <span className="sr-only">Filter registration status</span>
          <select
            value={registrationFilter}
            onChange={(event) => setRegistrationFilter(event.target.value)}
            className="min-h-11 w-full rounded-xl border border-[#DDD1FF] bg-white pl-3 pr-8 text-sm text-[#334155] transition focus:border-[#7C4DFF] focus:outline-none focus:ring-4 focus:ring-[#E5DCFF] md:w-auto md:min-w-56"
          >
            <option value="">All registration statuses</option>
            {registrationStatuses.map((status) => (
              <option key={status} value={status}>{status}</option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-2">
          <span className="sr-only">Filter project submission status</span>
          <select
            value={submissionFilter}
            onChange={(event) => setSubmissionFilter(event.target.value)}
            className="min-h-11 w-full rounded-xl border border-[#DDD1FF] bg-white pl-3 pr-8 text-sm text-[#334155] transition focus:border-[#7C4DFF] focus:outline-none focus:ring-4 focus:ring-[#E5DCFF] md:w-auto md:min-w-52"
          >
            <option value="">All project statuses</option>
            {submissionStatuses.map((status) => (
              <option key={status} value={status}>{status}</option>
            ))}
          </select>
        </label>
      </div>

      <div className="overflow-hidden rounded-2xl border border-[#E5DCFF] bg-white shadow-sm">
        <div className="overflow-x-auto">
          <table className="min-w-[900px] w-full border-collapse text-left text-sm">
            <thead className="bg-[#150A35] text-xs font-semibold uppercase tracking-wide text-[#F5F7FC]">
              <tr>
                <th scope="col" className="px-4 py-3">Team</th>
                <th scope="col" className="px-4 py-3">Team leader</th>
                <th scope="col" className="px-4 py-3">Project</th>
                <th scope="col" className="px-4 py-3">Registration</th>
                <th scope="col" className="px-4 py-3">Submission</th>
                <th scope="col" className="px-4 py-3">Demo video</th>
                <th scope="col" className="px-4 py-3"><span className="sr-only">Details</span></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#F5F7FC] bg-white">
              {filteredTeams.map((team, index) => {
                const rowId = team.teamId || `record-${index}`
                const expanded = expandedTeam === rowId
                return (
                  <FragmentRow
                    accessToken={accessToken}
                    key={rowId}
                    team={team}
                    expanded={expanded}
                    onToggle={() => setExpandedTeam(expanded ? '' : rowId)}
                    onPlayAuthorizedVideo={handlePlayAuthorizedVideo}
                  />
                )
              })}
            </tbody>
          </table>
        </div>
        {filteredTeams.length === 0 && (
          <p className="bg-gradient-to-br from-white to-[#F5F7FC] px-4 py-8 text-center text-sm text-slate-600">
            {registeredTeams.length === 0
              ? 'No registered teams yet.'
              : 'No teams match these search and filter values.'}
          </p>
        )}
      </div>
      <p className="text-xs text-slate-500">
        Showing {filteredTeams.length} of {registeredTeams.length} team records.
      </p>

      {videoModal && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Authorized video player: ${videoModal.title}`}
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#150A35]/75 p-4 backdrop-blur-sm"
        >
          <div className="w-full max-w-3xl rounded-2xl border border-[#E5DCFF] bg-white p-5 shadow-2xl">
            <div className="mb-3 flex items-center justify-between gap-3">
              <div className="min-w-0">
                <h3 className="truncate text-base font-bold text-[#150A35]">
                  {videoModal.title}
                </h3>
                <p className="truncate text-xs text-slate-500">
                  Private organizer copy
                </p>
              </div>
              <button
                type="button"
                aria-label="Close video player"
                onClick={closeVideoModal}
                className="rounded-lg p-1.5 text-slate-500 transition hover:bg-slate-100 hover:text-slate-800"
              >
                <X size={18} aria-hidden="true" />
              </button>
            </div>
            {videoLoading && (
              <div
                role="status"
                className="flex flex-col items-center justify-center gap-3 rounded-xl bg-[#F5F7FC] px-6 py-14 text-sm text-[#6838E8]"
              >
                <div className="flex items-center gap-2 font-medium">
                  <LoaderCircle size={18} className="animate-spin" aria-hidden="true" />
                  <span>
                    Streaming authorized demo video…{' '}
                    {videoProgress.loadedBytes > 0
                      ? videoProgress.totalBytes
                        ? `${formatBytesMb(videoProgress.loadedBytes)} / ${formatBytesMb(videoProgress.totalBytes)} (${Math.min(100, Math.round((videoProgress.loadedBytes / videoProgress.totalBytes) * 100))}%)`
                        : formatBytesMb(videoProgress.loadedBytes)
                      : 'Connecting…'}
                  </span>
                </div>
                {videoProgress.totalBytes > 0 && (
                  <div className="h-2 w-full max-w-sm overflow-hidden rounded-full bg-[#DDD1FF]">
                    <div
                      className="h-full rounded-full bg-[#7C4DFF] transition-all duration-150"
                      style={{
                        width: `${Math.min(100, Math.round((videoProgress.loadedBytes / videoProgress.totalBytes) * 100))}%`,
                      }}
                    />
                  </div>
                )}
              </div>
            )}
            {videoError && (
              <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-900">
                <span>{videoError}</span>
                <button
                  type="button"
                  onClick={() => handlePlayAuthorizedVideo(videoModal)}
                  className="rounded-lg bg-rose-700 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-rose-800"
                >
                  Retry
                </button>
              </div>
            )}
            {videoBlobUrl && !videoLoading && (
              <video
                controls
                autoPlay
                src={videoBlobUrl}
                onError={() =>
                  setVideoError(
                    'The browser could not decode this video stream. Verify the file is a supported MP4 video.',
                  )
                }
                className="max-h-[70vh] w-full rounded-xl bg-black"
              />
            )}
          </div>
        </div>
      )}
    </div>
  )
}

function FragmentRow({ accessToken, team, expanded, onToggle, onPlayAuthorizedVideo }) {
  const copiedFileId = getAuthorizedCopyFileId(team.project)
  const demoVideoUrl = getDemoVideoExternalUrl(team.project)
  const demoVideoStatus = getDemoVideoStatusLabel(team.project)

  return (
    <>
      <tr className="align-top transition-colors hover:bg-[#F5F2FF]">
        <td className="px-4 py-4">
          <p className="font-semibold text-[#150A35]">{team.teamName || 'Team name not provided'}</p>
          <p className="mt-1 text-xs text-slate-500">{team.teamId || 'Team ID not provided'}</p>
          {team.collegeName && <p className="mt-1 text-xs text-slate-500">{team.collegeName}</p>}
        </td>
        <td className="px-4 py-4">
          <p className="font-medium text-[#150A35]">{team.leaderName || 'Not provided'}</p>
          {team.leaderEmail && <p className="mt-1 text-xs text-slate-500">{team.leaderEmail}</p>}
        </td>
        <td className="px-4 py-4">
          <p className="font-medium text-[#150A35]">{team.project?.projectTitle || 'Not provided'}</p>
          <p className="mt-1 text-xs text-slate-500">{team.project?.domain || 'Domain not provided'}</p>
        </td>
        <td className="px-4 py-4"><AdminStatusBadge status={team.registrationStatus} /></td>
        <td className="px-4 py-4"><AdminStatusBadge status={team.submissionStatus} /></td>
        <td className="px-4 py-4">
          <div className="flex flex-col items-start gap-2">
            <AdminStatusBadge status={demoVideoStatus} />
            {copiedFileId ? (
              <button
                type="button"
                onClick={() =>
                  onPlayAuthorizedVideo?.({
                    fileId: copiedFileId,
                    teamId: team.teamId,
                    title: team.project?.projectTitle || team.teamName || 'Demo Video',
                  })
                }
                className="inline-flex items-center gap-1 rounded-lg bg-[#7C4DFF] px-2.5 py-1.5 text-xs font-semibold text-white transition hover:bg-[#6838E8]"
              >
                <PlayCircle size={12} aria-hidden="true" />
                Play Video
              </button>
            ) : demoVideoUrl ? (
              <a
                href={demoVideoUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 rounded-lg bg-[#7C4DFF] px-2.5 py-1.5 text-xs font-semibold text-white transition hover:bg-[#6838E8]"
              >
                Open Video <ExternalLink size={12} aria-hidden="true" />
              </a>
            ) : null}
          </div>
        </td>
        <td className="px-4 py-4">
          <button
            type="button"
            onClick={onToggle}
            aria-expanded={expanded}
            className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg px-2.5 py-2 text-xs font-semibold text-[#7C4DFF] transition hover:bg-[#E5DCFF]"
          >
            {expanded ? 'Hide details' : 'View details'}
            {expanded ? <ChevronUp size={14} aria-hidden="true" /> : <ChevronDown size={14} aria-hidden="true" />}
          </button>
        </td>
      </tr>
      {expanded && (
        <tr>
          <td colSpan={7} className="bg-[#F5F7FC] px-4 py-5">
            <TeamDetails accessToken={accessToken} team={team} onPlayAuthorizedVideo={onPlayAuthorizedVideo} />
          </td>
        </tr>
      )}
    </>
  )
}

export default AdminParticipantsTable
