const DRIVE_ID_PATTERN = /^[a-zA-Z0-9_-]{10,}$/
const DRIVE_FILE_PATH_PATTERN = /^\/file\/d\/([a-zA-Z0-9_-]{10,})(?:\/.*)?$/

export function safeWebUrl(value) {
  if (typeof value !== 'string' || !value.trim()) return ''

  try {
    const parsed = new URL(value.trim())
    if (parsed.username || parsed.password) return ''
    return parsed.protocol === 'https:' || parsed.protocol === 'http:' ? parsed.href : ''
  } catch {
    return ''
  }
}

export function extractGoogleDriveFileId(value) {
  if (typeof value !== 'string') return ''
  const cleaned = value.trim()
  if (!cleaned) return ''
  for (let i = 0; i < cleaned.length; i += 1) {
    const code = cleaned.charCodeAt(i)
    if (code < 32 || code === 127) return ''
  }

  let parsed
  try {
    parsed = new URL(cleaned)
  } catch {
    return ''
  }

  const host = parsed.hostname.toLowerCase()
  if (
    parsed.protocol !== 'https:' || parsed.port ||
    parsed.username ||
    parsed.password ||
    (host !== 'drive.google.com' && host !== 'www.drive.google.com')
  ) {
    return ''
  }

  let fileId = ''
  const pathMatch = DRIVE_FILE_PATH_PATTERN.exec(parsed.pathname || '')
  if (pathMatch) {
    fileId = pathMatch[1]
  } else if (
    parsed.pathname === '/open' ||
    parsed.pathname === '/open/' ||
    parsed.pathname === '/uc' ||
    parsed.pathname === '/uc/'
  ) {
    fileId = (parsed.searchParams.get('id') || '').trim()
  }

  if (!DRIVE_ID_PATTERN.test(fileId)) return ''
  return fileId
}

export function isValidGoogleDriveFileUrl(value) {
  return Boolean(extractGoogleDriveFileId(value))
}

export function buildDrivePreviewUrl(fileId) {
  const cleaned = typeof fileId === 'string' ? fileId.trim() : ''
  if (!cleaned || cleaned.startsWith('local-') || !DRIVE_ID_PATTERN.test(cleaned)) {
    return ''
  }
  return `https://drive.google.com/file/d/${cleaned}/preview`
}

export function getDemoVideoExternalUrl(project) {
  if (!project || typeof project !== 'object') return ''
  const candidates = [
    directDemoLink(project),
    project.demoVideoUrl,
    project.demo_video_url,
    typeof project.demoVideo === 'string' ? project.demoVideo : project.demoVideo?.url,
    project.demoVideo?.previewUrl,
    buildDrivePreviewUrl(project.driveFileId || project.drive_file_id || project.demoVideo?.fileId),
  ]

  for (const candidate of candidates) {
    const safe = safeWebUrl(candidate)
    if (safe) return safe
  }
  return ''
}

export function getDemoVideoStatusLabel(project) {
  if (!project || typeof project !== 'object') return 'Not submitted'
  if (typeof project.demoVideoStatus === 'string' && project.demoVideoStatus.trim()) {
    return project.demoVideoStatus.trim()
  }
  const hasUrl = Boolean(getDemoVideoExternalUrl(project))
  const hasFileId = Boolean(project.driveFileId || project.drive_file_id || project.demoVideo?.fileId)
  return hasUrl || hasFileId ? 'Submitted' : 'Not submitted'
}

// Only construct embeds from validated Drive IDs. Preserve link-sharing resource keys.
export function directDemoLink(project) {
  const candidates = [project?.sourceVideoUrl, project?.source_video_url,
    project?.organizerVideoCopy?.sourceVideoUrl, project?.demoVideo?.sourceVideoUrl,
    project?.demo_video_url, project?.demoVideoUrl,
    typeof project?.demoVideo === 'string' ? project.demoVideo : project?.demoVideo?.url]
  for (const value of candidates) {
    const id = extractGoogleDriveFileId(value)
    const archiveId = project?.organizerVideoCopy?.copiedFileId || project?.demoVideo?.copiedFileId
    if (!id || id === archiveId || value === project?.copiedVideoUrl || value === project?.copiedFileUrl) continue
    const key = new URL(value).searchParams.get('resourcekey')
    return 'https://drive.google.com/file/d/' + id + '/view' +
      (key ? '?resourcekey=' + encodeURIComponent(key) : '')
  }
  return ''
}
