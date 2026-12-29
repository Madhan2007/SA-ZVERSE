import { ExternalLink, FileText, FolderOpen, Loader2 } from 'lucide-react'
import { useState } from 'react'
import { fetchParticipantAuthorizedFile } from '../../services/participantService.js'
import { getDemoVideoDisplayLabel } from '../../utils/participantState.js'
import DashboardCard from './DashboardCard.jsx'

function isFile(value) {
  return typeof File !== 'undefined' && value instanceof File
}

function getFiles(value) {
  if (!value) return []
  const entries = Array.isArray(value) ? value : [value]

  return entries
    .map((entry) => {
      if (isFile(entry)) return { name: entry.name, url: '', file: entry }
      if (typeof entry === 'string') return { name: entry.split('?')[0].split('/').pop(), url: entry }
      if (entry && typeof entry === 'object') {
        return {
          fileId: entry.fileId || entry.file_id || '',
          name: entry.name || entry.filename || entry.fileName || 'Attachment',
          url: entry.url || entry.href || '',
          previewUrl: entry.previewUrl || entry.preview_url || '',
          authorizedEndpoint: entry.authorizedEndpoint || entry.authorized_endpoint || '',
          mimeType: entry.mimeType || entry.mime_type || '',
          file: null,
        }
      }
      return null
    })
    .filter(Boolean)
}

function safeWebUrl(value) {
  if (typeof value !== 'string' || !value.trim()) return ''

  try {
    const url = new URL(value)
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : ''
  } catch {
    return ''
  }
}

function FileList({ title, files, icon: Icon, accessToken }) {
  const [openingKey, setOpeningKey] = useState('')
  const [openError, setOpenError] = useState('')

  if (files.length === 0) return null

  const handleOpenAuthorized = async (file, key) => {
    setOpeningKey(key)
    setOpenError('')
    try {
      const asset = await fetchParticipantAuthorizedFile(file.fileId, accessToken)
      if (!asset?.url) {
        throw new Error('No authorized file URL returned.')
      }
      window.open(asset.url, '_blank', 'noopener,noreferrer')
    } catch (err) {
      setOpenError(err instanceof Error ? err.message : 'Could not open file.')
    } finally {
      setOpeningKey('')
    }
  }

  return (
    <div>
      <h3 className="flex items-center gap-2 text-sm font-bold text-[#150A35]">
        <Icon size={16} className="text-[#A577FF]" aria-hidden="true" />
        {title}
      </h3>
      {openError && (
        <p className="mt-1.5 text-xs font-medium text-rose-600">{openError}</p>
      )}
      <ul className="mt-2 space-y-2">
        {files.map((file, index) => {
          const itemKey = `${file.fileId || file.name}-${index}`
          const externalHref = safeWebUrl(file.previewUrl || (!isApiRelative(file.url) ? file.url : ''))
          const canUseAuthorizedFetch = Boolean(file.fileId && accessToken)
          return (
            <li
              key={itemKey}
              className="flex min-w-0 items-center justify-between gap-3 rounded-xl border border-[#E5DCFF] bg-[#F5F2FF] px-3 py-2.5 transition hover:border-[#A577FF]"
            >
              <span className="min-w-0 truncate text-sm text-slate-700">{file.name}</span>
              {canUseAuthorizedFetch ? (
                <button
                  type="button"
                  onClick={() => handleOpenAuthorized(file, itemKey)}
                  disabled={openingKey === itemKey}
                  className="inline-flex shrink-0 items-center gap-1 text-xs font-semibold text-[#7C4DFF] transition hover:text-[#A577FF] disabled:opacity-60"
                  aria-label={`Open ${file.name}`}
                >
                  {openingKey === itemKey ? (
                    <Loader2 size={13} className="animate-spin" aria-hidden="true" />
                  ) : (
                    <>
                      Open <ExternalLink size={13} aria-hidden="true" />
                    </>
                  )}
                </button>
              ) : externalHref ? (
                <a
                  href={externalHref}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex shrink-0 items-center gap-1 text-xs font-semibold text-[#7C4DFF] transition hover:text-[#A577FF]"
                  aria-label={`Open ${file.name}`}
                >
                  Open <ExternalLink size={13} aria-hidden="true" />
                </a>
              ) : null}
            </li>
          )
        })}
      </ul>
    </div>
  )
}

function isApiRelative(value) {
  return typeof value === 'string' && value.trim().startsWith('/api/')
}

const PLACEHOLDER_GITHUB_PATHS = new Set([
  '/owner/repository',
  '/username/repo',
  '/user/repo',
  '/your-username/your-repo',
  '/org/repo',
  '/example/repo',
])

function validGithubUrl(value) {
  const safe = safeWebUrl(value)
  if (!safe) return ''
  try {
    const parsed = new URL(safe)
    const host = parsed.hostname.toLowerCase()
    const path = parsed.pathname.toLowerCase().replace(/\/+$/, '')
    if ((host === 'github.com' || host === 'www.github.com') && PLACEHOLDER_GITHUB_PATHS.has(path)) {
      return ''
    }
    return safe
  } catch {
    return ''
  }
}

function ProjectDetailsPanel({ project, accessToken = null }) {
  const architectureFiles = getFiles(project?.architectureImage)
  const documentationFiles = getFiles(project?.documentation)
  const supportingFiles = getFiles(project?.supportingFiles)
  const demoVideoLabel = getDemoVideoDisplayLabel(project)
  const githubHref = validGithubUrl(project?.githubUrl)

  return (
    <DashboardCard
      id="project-details"
      title="Project details"
      description="Your submitted project details and attached files."
      icon={FileText}
    >
      {!project ? (
        <p className="rounded-2xl border border-dashed border-[#DDD1FF] bg-gradient-to-br from-[#F5F7FC] to-[#F5F2FF] px-4 py-7 text-center text-sm leading-6 text-slate-600">
          Project details will appear here once your project is submitted.
        </p>
      ) : (
        <div className="space-y-6">
          <div>
            <h3 className="text-xl font-bold tracking-tight text-[#150A35]">
              {project.projectTitle || 'Project title not provided'}
            </h3>
            {project.domain && (
              <span className="mt-3 inline-flex rounded-full border border-[#D6C2FF] bg-[#F5F2FF] px-3 py-1 text-xs font-semibold text-[#155E75]">
                {project.domain}
              </span>
            )}
          </div>

          <div className="grid gap-5 lg:grid-cols-2">
            <div>
              <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Problem statement
              </h4>
              <p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-700">
                {project.problemStatement || 'Not provided'}
              </p>
            </div>
            <div>
              <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Objectives
              </h4>
              <p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-700">
                {project.objectives || 'Not provided'}
              </p>
            </div>
          </div>

          <div className="grid gap-5 border-t border-[#E5DCFF] pt-5 sm:grid-cols-2">
            <div>
              <h4 className="text-xs font-bold uppercase tracking-wide text-slate-500">
                Technologies and tools
              </h4>
              <p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-700">
                {project.technologies || 'Not provided'}
              </p>
            </div>
            <div>
              <h4 className="text-xs font-bold uppercase tracking-wide text-slate-500">
                GitHub repository
              </h4>
              {githubHref ? (
                <a
                  href={githubHref}
                  target="_blank"
                  rel="noreferrer"
                  className="mt-2 inline-flex max-w-full items-center gap-1.5 break-all text-sm font-semibold text-[#7C4DFF] transition hover:text-[#A577FF]"
                >
                  <span className="truncate">{githubHref}</span>
                  <ExternalLink size={14} className="shrink-0" aria-hidden="true" />
                </a>
              ) : (
                <p className="mt-2 break-all text-sm text-slate-500">Not provided</p>
              )}
              <div className="mt-4">
                <h4 className="text-xs font-bold uppercase tracking-wide text-slate-500">
                  Application website
                </h4>
                {safeWebUrl(project.websiteUrl) ? (
                  <a
                    href={safeWebUrl(project.websiteUrl)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="mt-1.5 inline-flex max-w-full items-center gap-1.5 break-all text-sm font-semibold text-[#7C4DFF] transition hover:text-[#A577FF]"
                  >
                    <span className="truncate">{safeWebUrl(project.websiteUrl)}</span>
                    <ExternalLink size={14} className="shrink-0" aria-hidden="true" />
                  </a>
                ) : (
                  <p className="mt-1.5 break-all text-sm text-slate-500">Not provided</p>
                )}
              </div>
              <div className="mt-4">
                <h4 className="text-xs font-bold uppercase tracking-wide text-slate-500">
                  Demo video status
                </h4>
                <p className="mt-1.5 text-sm font-semibold text-[#150A35]">{demoVideoLabel}</p>
              </div>
              {safeWebUrl(project.driveFolderUrl) && (
                <div className="mt-4">
                  <h4 className="text-xs font-bold uppercase tracking-wide text-slate-500">
                    Google Drive folder
                  </h4>
                  <a
                    href={safeWebUrl(project.driveFolderUrl)}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-1.5 inline-flex max-w-full items-center gap-1.5 break-all text-sm font-semibold text-[#0891B2] transition hover:text-[#7C4DFF]"
                  >
                    <span className="truncate">{project.driveFolderUrl}</span>
                    <ExternalLink size={14} className="shrink-0" aria-hidden="true" />
                  </a>
                </div>
              )}
            </div>
          </div>

          {(architectureFiles.length > 0 ||
            documentationFiles.length > 0 ||
            supportingFiles.length > 0) && (
            <div className="grid gap-5 border-t border-[#E5DCFF] pt-5 sm:grid-cols-2 lg:grid-cols-3">
              <FileList
                title="AI architecture"
                files={architectureFiles}
                icon={FolderOpen}
                accessToken={accessToken}
              />
              <FileList
                title="Documentation"
                files={documentationFiles}
                icon={FileText}
                accessToken={accessToken}
              />
              <FileList
                title="Supporting files"
                files={supportingFiles}
                icon={FolderOpen}
                accessToken={accessToken}
              />
            </div>
          )}
        </div>
      )}
    </DashboardCard>
  )
}

export default ProjectDetailsPanel
