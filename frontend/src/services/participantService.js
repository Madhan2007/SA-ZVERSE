const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL || '').trim().replace(/\/+$/, '')
const domainEndpoint =
  import.meta.env.VITE_PARTICIPANT_DOMAINS_ENDPOINT?.trim() ||
  (apiBaseUrl ? `${apiBaseUrl}/api/participant/domains` : '')
const registrationEndpoint =
  import.meta.env.VITE_PARTICIPANT_REGISTRATION_ENDPOINT?.trim() ||
  (apiBaseUrl ? `${apiBaseUrl}/api/participant/registration` : '')
const dashboardEndpoint =
  import.meta.env.VITE_PARTICIPANT_DASHBOARD_ENDPOINT?.trim() ||
  (apiBaseUrl ? `${apiBaseUrl}/api/participant/dashboard` : '')
const demoVideoEndpoint =
  import.meta.env.VITE_PARTICIPANT_DEMO_VIDEO_ENDPOINT?.trim() ||
  (apiBaseUrl
    ? `${apiBaseUrl}/api/participant/demo-video`
    : registrationEndpoint
      ? registrationEndpoint.replace(/\/registration\/?$/, '/demo-video')
      : '')
const submitProjectEndpoint =
  import.meta.env.VITE_PARTICIPANT_SUBMIT_ENDPOINT?.trim() ||
  (apiBaseUrl
    ? `${apiBaseUrl}/api/participant/submit`
    : dashboardEndpoint
      ? dashboardEndpoint.replace(/\/dashboard\/?$/, '/submit')
      : '')
const registrationDraftEndpoint = apiBaseUrl
  ? `${apiBaseUrl}/api/participant/registration-draft`
  : dashboardEndpoint
    ? dashboardEndpoint.replace(/\/dashboard\/?$/, '/registration-draft')
    : ''
const participantResultsEndpoint = apiBaseUrl
  ? `${apiBaseUrl}/api/participant/results`
  : dashboardEndpoint
    ? dashboardEndpoint.replace(/\/dashboard\/?$/, '/results')
    : ''
const driveFolderEndpoint =
  import.meta.env.VITE_PARTICIPANT_DRIVE_FOLDER_ENDPOINT?.trim() ||
  (apiBaseUrl
    ? `${apiBaseUrl}/api/participant/drive-folder`
    : registrationEndpoint
      ? registrationEndpoint.replace(/\/registration\/?$/, '/drive-folder')
      : '')
const participantFilesEndpoint = apiBaseUrl
  ? `${apiBaseUrl}/api/participant/files`
  : dashboardEndpoint
    ? dashboardEndpoint.replace(/\/dashboard\/?$/, '/files')
    : '/api/participant/files'

function notifyUnauthorized(response) {
  if (response?.status === 401 && typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent('sazverse:unauthorized'))
  }
}

function authHeaders(accessToken) {
  return accessToken ? { Authorization: `Bearer ${accessToken}` } : {}
}

function requireEndpoint(endpoint, variableName) {
  if (!endpoint) {
    throw new Error(`${variableName} is not configured.`)
  }

  return endpoint
}

async function readJsonResponse(response) {
  const responseText = await response.text()
  if (!responseText) return null

  try {
    return JSON.parse(responseText)
  } catch {
    if (!response.ok) {
      throw new Error(responseText)
    }

    throw new Error('The participant service returned an invalid response.')
  }
}

export function isRegistrationEndpointConfigured() {
  return Boolean(registrationEndpoint)
}

export function isDomainsEndpointConfigured() {
  return Boolean(domainEndpoint)
}

export function isDashboardEndpointConfigured() {
  return Boolean(dashboardEndpoint)
}

export function isDemoVideoEndpointConfigured() {
  return Boolean(demoVideoEndpoint)
}

export function isDriveFolderEndpointConfigured() {
  return Boolean(driveFolderEndpoint)
}

function firstValue(source, keys) {
  for (const key of keys) {
    if (source?.[key] !== undefined && source[key] !== null) return source[key]
  }
  return undefined
}

function toText(value) {
  if (typeof value === 'string') return value.trim()
  if (typeof value === 'number' && Number.isFinite(value)) return String(value)
  return ''
}

function normalizeMember(member) {
  return {
    name: toText(firstValue(member, ['name', 'fullName', 'full_name'])),
    email: toText(firstValue(member, ['email', 'emailAddress', 'email_address'])),
    phone: toText(firstValue(member, ['phone', 'phoneNumber', 'phone_number'])),
  }
}

function normalizeTeam(team, fallbackTeamId) {
  if (!team || typeof team !== 'object' || Array.isArray(team)) return null

  const leader = firstValue(team, ['leader', 'teamLeader', 'team_leader']) || {}
  const members = firstValue(team, ['members', 'teamMembers', 'team_members'])
  const teamId = toText(firstValue(team, ['teamId', 'team_id', 'id']) ?? fallbackTeamId)

  return {
    teamName: toText(firstValue(team, ['teamName', 'team_name', 'name'])),
    teamId,
    teamSize: toText(firstValue(team, ['teamSize', 'team_size'])),
    collegeName: toText(firstValue(team, ['collegeName', 'college_name', 'college'])),
    department: toText(firstValue(team, ['department', 'departmentName', 'department_name'])),
    leaderName: toText(
      firstValue(team, ['leaderName', 'leader_name']) ??
        firstValue(leader, ['name', 'fullName', 'full_name']),
    ),
    leaderEmail: toText(
      firstValue(team, ['leaderEmail', 'leader_email']) ??
        firstValue(leader, ['email', 'emailAddress', 'email_address']),
    ),
    leaderPhone: toText(
      firstValue(team, ['leaderPhone', 'leader_phone']) ??
        firstValue(leader, ['phone', 'phoneNumber', 'phone_number']),
    ),
    members: Array.isArray(members) ? members.map(normalizeMember) : [],
  }
}

function normalizeAttachment(attachment) {
  if (typeof attachment === 'string') {
    const url = attachment.trim()
    return {
      name: url.split('?')[0].split('/').pop() || 'Attachment',
      url,
      mimeType: '',
    }
  }

  if (!attachment || typeof attachment !== 'object' || Array.isArray(attachment)) return null

  const url = toText(firstValue(attachment, ['url', 'downloadUrl', 'download_url', 'href']))
  const name = toText(firstValue(attachment, ['name', 'filename', 'fileName', 'file_name']))
  return {
    fileId: toText(firstValue(attachment, ['fileId', 'file_id', 'driveFileId', 'drive_file_id'])),
    name: name || url.split('?')[0].split('/').pop() || 'Attachment',
    url,
    previewUrl: toText(firstValue(attachment, ['previewUrl', 'preview_url'])),
    authorizedEndpoint: toText(firstValue(attachment, ['authorizedEndpoint', 'authorized_endpoint'])),
    mimeType: toText(firstValue(attachment, ['mimeType', 'mime_type', 'contentType', 'content_type'])),
  }
}

function normalizeAttachments(value) {
  if (!value) return []
  const attachments = Array.isArray(value) ? value : [value]
  return attachments.map(normalizeAttachment).filter(Boolean)
}

function normalizeProject(project) {
  if (!project || typeof project !== 'object' || Array.isArray(project)) return null

  const demoVideo = firstValue(project, ['demoVideo', 'demo_video'])
  const demoVideoUrl = firstValue(project, ['demoVideoUrl', 'demo_video_url'])
  const documentation = firstValue(project, [
    'documentation',
    'documentationFiles',
    'documentation_files',
  ])
  const supportingFiles = firstValue(project, ['supportingFiles', 'supporting_files'])
  const architectureImage = firstValue(project, ['architectureImage', 'architecture_image'])

  return {
    projectTitle: toText(firstValue(project, ['projectTitle', 'project_title', 'title'])),
    domain: toText(firstValue(project, ['domain', 'selectedDomain', 'selected_domain'])),
    problemStatement: toText(
      firstValue(project, ['problemStatement', 'problem_statement']),
    ),
    objectives: toText(firstValue(project, ['objectives', 'projectObjectives', 'project_objectives'])),
    technologies: toText(
      firstValue(project, ['technologies', 'tools', 'technologiesAndTools', 'technologies_and_tools']),
    ),
    githubUrl: toText(firstValue(project, ['githubUrl', 'github_url', 'repositoryUrl', 'repository_url'])),
    websiteUrl: toText(
      firstValue(project, [
        'websiteUrl',
        'website_url',
        'applicationWebsiteUrl',
        'application_website_url',
      ]),
    ),
    demoVideoUrl: toText(demoVideoUrl),
    sourceVideoUrl: toText(firstValue(project, ['sourceVideoUrl', 'source_video_url'])),
    copiedFileUrl: toText(firstValue(project, ['copiedFileUrl', 'copied_file_url'])),
    organizerVideoCopy: firstValue(project, ['organizerVideoCopy', 'organizer_video_copy']) || null,
    copyStatus: toText(firstValue(project, ['copyStatus', 'copy_status'])),
    copiedToOrganizer: Boolean(firstValue(project, ['copiedToOrganizer', 'copied_to_organizer'])),
    driveFileId: toText(firstValue(project, ['driveFileId', 'drive_file_id'])),
    driveFolderUrl: toText(firstValue(project, ['driveFolderUrl', 'drive_folder_url'])),
    driveFolderId: toText(firstValue(project, ['driveFolderId', 'drive_folder_id'])),
    driveFolder: firstValue(project, ['driveFolder', 'drive_folder']) || null,
    architectureImage: normalizeAttachments(architectureImage),
    demoVideo: normalizeAttachment(demoVideo || demoVideoUrl),
    documentation: normalizeAttachments(documentation),
    supportingFiles: normalizeAttachments(supportingFiles),
  }
}

function normalizeStageStatus(value) {
  const rawStatus =
    typeof value === 'object' && value !== null
      ? firstValue(value, ['status', 'state'])
      : value
  const status = toText(rawStatus).toLowerCase().replace(/[\s-]+/g, '_')

  if (['completed', 'complete', 'done'].includes(status)) return 'completed'
  if (['in_progress', 'inprogress', 'under_review', 'in_review'].includes(status)) {
    return 'in_progress'
  }
  return 'pending'
}

function normalizeNotifications(notifications) {
  if (notifications === undefined || notifications === null) return []
  if (!Array.isArray(notifications)) {
    throw new Error('The dashboard notifications response must be a list.')
  }

  return notifications.map((notification, index) => {
    if (!notification || typeof notification !== 'object' || Array.isArray(notification)) {
      throw new Error('Each dashboard notification must be an object.')
    }

    const title = toText(firstValue(notification, ['title', 'subject']))
    const message = toText(firstValue(notification, ['message', 'body', 'content']))
    if (!title && !message) {
      throw new Error('Each dashboard notification must include a title or message.')
    }

    return {
      id: toText(firstValue(notification, ['id', 'notificationId', 'notification_id'])) || String(index),
      category: toText(firstValue(notification, ['category', 'type'])) || 'Update',
      title,
      message,
      createdAt: toText(firstValue(notification, ['createdAt', 'created_at', 'timestamp'])),
    }
  })
}

function normalizeDashboard(payload) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    throw new Error('The dashboard service returned an invalid response.')
  }

  const teamId = toText(firstValue(payload, ['teamId', 'team_id']))
  const team = firstValue(payload, ['team', 'teamDetails', 'team_details'])
  const project = firstValue(payload, ['project', 'projectDetails', 'project_details'])
  const statuses = firstValue(payload, ['statuses', 'submissionStatus', 'submission_status']) || {}

  return {
    team: normalizeTeam(team, teamId),
    teamId,
    driveShareEmail: toText(firstValue(payload, ['driveShareEmail', 'drive_share_email'])),
    organizerCopyConfigured: Boolean(
      firstValue(payload, ['organizerCopyConfigured', 'organizer_copy_configured']),
    ),
    demoVideoLocked: Boolean(firstValue(payload, ['demoVideoLocked', 'demo_video_locked'])),
    demoVideoLockReason: toText(
      firstValue(payload, ['demoVideoLockReason', 'demo_video_lock_reason']),
    ),
    demoVideoSubmissionStatus: toText(
      firstValue(payload, ['demoVideoSubmissionStatus', 'demo_video_submission_status']),
    ),
    demoVideoCopiedToOrganizer: Boolean(
      firstValue(payload, ['demoVideoCopiedToOrganizer', 'demo_video_copied_to_organizer']),
    ),
    demoVideoAccessVerified:
      payload.demoVideoAccessVerified !== undefined
        ? payload.demoVideoAccessVerified
        : payload.demo_video_access_verified !== undefined
          ? payload.demo_video_access_verified
          : null,
    project: normalizeProject(project),
    statuses: {
      teamRegistration: normalizeStageStatus(
        firstValue(statuses, ['teamRegistration', 'team_registration', 'registration']),
      ),
      projectSubmission: normalizeStageStatus(
        firstValue(statuses, ['projectSubmission', 'project_submission']),
      ),
      level1Evaluation: normalizeStageStatus(
        firstValue(statuses, ['level1Evaluation', 'level1_evaluation', 'level1']),
      ),
      level2Ranking: normalizeStageStatus(
        firstValue(statuses, ['level2Ranking', 'level2_ranking', 'level2']),
      ),
      finalResults: normalizeStageStatus(
        firstValue(statuses, ['finalResults', 'final_results', 'final']),
      ),
    },
    notifications: normalizeNotifications(
      firstValue(payload, ['notifications', 'announcements']),
    ),
  }
}

export async function getParticipantDashboard(accessToken = null) {
  const endpoint = requireEndpoint(dashboardEndpoint, 'VITE_PARTICIPANT_DASHBOARD_ENDPOINT')
  const response = await fetch(endpoint, {
    headers: {
      ...authHeaders(accessToken),
    },
  })
  const payload = await readJsonResponse(response)

  if (!response.ok) {
    notifyUnauthorized(response)
    throw new Error(payload?.detail || payload?.message || 'Could not load the participant dashboard.')
  }

  return normalizeDashboard(payload)
}

export async function submitParticipantDemoVideo({
  demoVideoUrl,
  teamId = '',
  accessToken = null,
}) {
  const endpoint = requireEndpoint(
    demoVideoEndpoint,
    'VITE_PARTICIPANT_DEMO_VIDEO_ENDPOINT',
  )
  const body = {
    demo_video_url: demoVideoUrl,
    ...(teamId ? { team_id: teamId } : {}),
  }

  const response = await fetch(endpoint, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...authHeaders(accessToken),
    },
    body: JSON.stringify(body),
  })
  const payload = await readJsonResponse(response)

  if (!response.ok) {
    notifyUnauthorized(response)
    throw new Error(
      payload?.detail || payload?.message || 'Could not save the demo video URL.',
    )
  }

  return payload
}


export async function submitParticipantFinalProject({ teamId = '', accessToken = null } = {}) {
  const endpoint = requireEndpoint(submitProjectEndpoint, 'VITE_PARTICIPANT_SUBMIT_ENDPOINT')
  const response = await fetch(endpoint, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...authHeaders(accessToken),
    },
    body: JSON.stringify(teamId ? { team_id: teamId } : {}),
  })
  const payload = await readJsonResponse(response)

  if (!response.ok) {
    notifyUnauthorized(response)
    const detail = payload?.detail
    const message =
      (typeof detail === 'object' && detail?.message) ||
      (typeof detail === 'string' && detail) ||
      payload?.message ||
      'Could not submit the project.'
    const error = new Error(message)
    error.missingFields =
      typeof detail === 'object' && Array.isArray(detail?.missingFields)
        ? detail.missingFields
        : []
    throw error
  }

  return payload
}


export async function submitParticipantDriveFolder({ folderUrl, teamId = '', accessToken = null }) {
  const endpoint = requireEndpoint(driveFolderEndpoint, 'VITE_PARTICIPANT_DRIVE_FOLDER_ENDPOINT')
  const response = await fetch(endpoint, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...authHeaders(accessToken),
    },
    body: JSON.stringify({
      folder_url: folderUrl.trim(),
      ...(teamId ? { team_id: teamId } : {}),
    }),
  })
  const payload = await readJsonResponse(response)

  if (!response.ok) {
    notifyUnauthorized(response)
    const error = new Error(
      payload?.detail || payload?.message || 'Google Drive folder verification failed.',
    )
    error.missingFiles = Array.isArray(payload?.missing_files) ? payload.missing_files : []
    error.checklist = payload?.checklist || null
    throw error
  }

  return payload
}


export async function getParticipantDomains() {
  const endpoint = requireEndpoint(domainEndpoint, 'VITE_PARTICIPANT_DOMAINS_ENDPOINT')
  const response = await fetch(endpoint)
  const payload = await readJsonResponse(response)

  if (!response.ok) {
    throw new Error(payload?.detail || payload?.message || 'Could not load project domains.')
  }

  const entries = Array.isArray(payload) ? payload : payload?.domains
  if (!Array.isArray(entries)) {
    throw new Error('The domains response must contain a domains list.')
  }

  return entries.map((entry) => {
    if (typeof entry === 'string' && entry.trim()) {
      return { value: entry.trim(), label: entry.trim() }
    }

    if (entry && typeof entry === 'object') {
      const label = entry.label || entry.name
      const value = entry.value || entry.id || entry.code || label

      if (typeof label === 'string' && label.trim() && typeof value === 'string' && value.trim()) {
        return { value: value.trim(), label: label.trim() }
      }
    }

    throw new Error('Each project domain must be a non-empty string or a labeled domain object.')
  })
}

export const MAX_TEAM_SIZE = 2
export const MAX_ADDITIONAL_TEAM_MEMBERS = MAX_TEAM_SIZE - 1

function validateRegistrationTeamSize(teamDetails) {
  const numericSize = Number(teamDetails?.teamSize)
  const members = Array.isArray(teamDetails?.members) ? teamDetails.members : []
  if (
    !Number.isSafeInteger(numericSize) ||
    numericSize < 1 ||
    numericSize > MAX_TEAM_SIZE ||
    members.length > MAX_ADDITIONAL_TEAM_MEMBERS ||
    members.length !== numericSize - 1
  ) {
    throw new Error(
      'Maximum team size is 2 participants, including the team leader (1 leader, or 1 leader + 1 member).',
    )
  }

  const leaderEmail = toText(teamDetails?.leaderEmail).toLowerCase()
  for (const member of members) {
    const memberEmail = toText(member?.email).toLowerCase()
    if (leaderEmail && memberEmail && memberEmail === leaderEmail) {
      throw new Error(
        'The team leader is already counted in the team and cannot be added again as a member.',
      )
    }
  }
}

export async function submitParticipantRegistration({ teamDetails, projectDetails, accessToken = null }) {
  validateRegistrationTeamSize(teamDetails)
  const endpoint = requireEndpoint(registrationEndpoint, 'VITE_PARTICIPANT_REGISTRATION_ENDPOINT')
  const formData = new FormData()
  const { architectureImage, demoVideo, documentation, supportingFiles, ...projectFields } =
    projectDetails
  const isUploadedDocMeta =
    Boolean(documentation) &&
    typeof documentation === 'object' &&
    !(documentation instanceof File) &&
    Boolean(documentation.url || documentation.fileId)

  formData.append(
    'registration',
    JSON.stringify({
      team: teamDetails,
      project: {
        ...projectFields,
        ...(isUploadedDocMeta ? { documentation: [documentation] } : {}),
      },
    }),
  )

  if (architectureImage) formData.append('architecture_image', architectureImage)
  if (demoVideo) formData.append('demo_video', demoVideo)
  if (documentation instanceof File) formData.append('documentation', documentation)
  for (const file of supportingFiles || []) {
    formData.append('supporting_files', file)
  }

  const response = await fetch(endpoint, {
    method: 'POST',
    headers: {
      ...authHeaders(accessToken),
    },
    body: formData,
  })
  const payload = await readJsonResponse(response)

  if (!response.ok) {
    notifyUnauthorized(response)
    throw new Error(payload?.detail || payload?.message || 'Registration submission failed.')
  }

  const teamId = payload?.teamId ?? payload?.team_id
  if (
    (typeof teamId !== 'string' || !teamId.trim()) &&
    (typeof teamId !== 'number' || !Number.isSafeInteger(teamId))
  ) {
    throw new Error('The registration response did not include a Team ID.')
  }

  return String(teamId).trim()
}

export async function checkTeamName(name, accessToken, signal) {
  const url = registrationEndpoint.replace(/\/registration\/?$/, '/team-name-availability')
  const response = await fetch(`${url}?${new URLSearchParams({ name })}`, {
    headers: authHeaders(accessToken),
    signal,
    cache: 'no-store',
  })
  const result = await readJsonResponse(response)
  if (!response.ok || typeof result?.available !== 'boolean') {
    notifyUnauthorized(response)
    throw new Error('Could not check the team name. Please try again.')
  }
  return result
}

export async function verifyDemoVideo(url, accessToken) {
  const response = await fetch(`${demoVideoEndpoint}/verify`, {
    method: 'POST',
    headers: { ...authHeaders(accessToken), 'Content-Type': 'application/json' },
    body: JSON.stringify({ demo_video_url: url }),
  })
  const payload = await readJsonResponse(response)
  if (!response.ok || !Number.isSafeInteger(payload?.sizeBytes)) {
    notifyUnauthorized(response)
    throw new Error(typeof payload?.detail === 'string' ? payload.detail : 'Could not verify the video. Check your Drive link and retry.')
  }
  return payload.sizeBytes
}

export async function fetchParticipantAuthorizedFile(
  fileId,
  accessToken = null,
  options = {},
) {
  if (!fileId) {
    throw new Error('File ID is required.')
  }
  const params = new URLSearchParams()
  if (options?.mode) params.set('mode', options.mode)
  const query = params.toString()
  const url = `${participantFilesEndpoint}/${encodeURIComponent(fileId)}${query ? `?${query}` : ''}`

  const response = await fetch(url, {
    headers: {
      ...authHeaders(accessToken),
    },
  })

  if (!response.ok) {
    notifyUnauthorized(response)
    const payload = await readJsonResponse(response).catch(() => null)
    throw new Error(payload?.detail || payload?.message || 'Unable to access the requested file.')
  }

  const contentType = response.headers.get('content-type') || ''
  if (contentType.includes('application/json')) {
    const parsed = await response.json()
    return {
      kind: 'preview',
      url: parsed?.preview_url || parsed?.embed_url || '',
    }
  }

  const blob = await response.blob()
  return {
    kind: 'blob',
    url: URL.createObjectURL(blob),
  }
}

export async function uploadParticipantDraftDocumentation({ file, accessToken = null }) {
  if (!(file instanceof File)) {
    throw new Error('Select a valid documentation file.')
  }
  const base = requireEndpoint(
    apiBaseUrl || registrationEndpoint.replace(/\/registration\/?$/, ''),
    'VITE_API_BASE_URL',
  )
  const participantPrefix = `${base.replace(/\/+$/, '')}${base.includes('/api/participant') ? '' : '/api/participant'}`
  const formData = new FormData()
  formData.append('documentation', file)

  const response = await fetch(`${participantPrefix}/registration-draft/documentation`, {
    method: 'POST',
    headers: {
      ...authHeaders(accessToken),
    },
    body: formData,
  })
  const payload = await readJsonResponse(response)
  if (!response.ok) {
    notifyUnauthorized(response)
    throw new Error(payload?.detail || payload?.message || 'Could not upload documentation.')
  }
  return payload?.file || null
}

export async function addParticipantTeamMember({ teamId, member, accessToken = null }) {
  if (!teamId) {
    throw new Error('Team ID is required.')
  }
  const base = requireEndpoint(
    apiBaseUrl || registrationEndpoint.replace(/\/registration\/?$/, ''),
    'VITE_API_BASE_URL',
  )
  const url = `${base.replace(/\/+$/, '')}${base.includes('/api/participant') ? '' : '/api/participant'}/teams/${encodeURIComponent(teamId)}/members`
  const response = await fetch(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...authHeaders(accessToken),
    },
    body: JSON.stringify(member),
  })
  const payload = await readJsonResponse(response)

  if (!response.ok) {
    notifyUnauthorized(response)
    throw new Error(payload?.detail || payload?.message || 'Could not add team member.')
  }

  return payload
}


export async function acceptParticipantInvitation({ invitationId, teamId = '', accessToken = null }) {
  if (!invitationId) {
    throw new Error('Invitation ID is required.')
  }
  const base = requireEndpoint(
    apiBaseUrl || registrationEndpoint.replace(/\/registration\/?$/, ''),
    'VITE_API_BASE_URL',
  )
  const participantPrefix = `${base.replace(/\/+$/, '')}${base.includes('/api/participant') ? '' : '/api/participant'}`
  const url = teamId
    ? `${participantPrefix}/teams/${encodeURIComponent(teamId)}/join`
    : `${participantPrefix}/invitations/${encodeURIComponent(invitationId)}/accept`
  const response = await fetch(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...authHeaders(accessToken),
    },
    body: teamId ? JSON.stringify({ invitation_id: invitationId }) : undefined,
  })
  const payload = await readJsonResponse(response)

  if (!response.ok) {
    notifyUnauthorized(response)
    throw new Error(payload?.detail || payload?.message || 'Could not accept team invitation.')
  }

  return payload
}
export async function getParticipantRegistrationDraft(accessToken = null) {
  if (!registrationDraftEndpoint) return { draft: null, updatedAt: null }
  const response = await fetch(registrationDraftEndpoint, {
    headers: { ...authHeaders(accessToken) },
  })
  const payload = await readJsonResponse(response)
  if (!response.ok) {
    notifyUnauthorized(response)
    const err = new Error(payload?.detail || payload?.message || 'Could not load saved draft.')
    err.status = response.status
    throw err
  }
  return payload
}

export async function saveParticipantRegistrationDraft(draft, accessToken = null) {
  if (!registrationDraftEndpoint) {
    throw new Error('Registration draft endpoint is not configured.')
  }
  const response = await fetch(registrationDraftEndpoint, {
    method: 'PUT',
    headers: {
      'Content-Type': 'application/json',
      ...authHeaders(accessToken),
    },
    body: JSON.stringify({ draft }),
  })
  const payload = await readJsonResponse(response)
  if (!response.ok) {
    notifyUnauthorized(response)
    throw new Error(payload?.detail || payload?.message || 'Could not save registration draft.')
  }
  return payload
}

export async function deleteParticipantRegistrationDraft(accessToken = null) {
  if (!registrationDraftEndpoint) return { deleted: false }
  const response = await fetch(registrationDraftEndpoint, {
    method: 'DELETE',
    headers: { ...authHeaders(accessToken) },
  })
  if (!response.ok) return { deleted: false }
  return readJsonResponse(response).catch(() => ({ deleted: false }))
}

export async function getParticipantResults(accessToken = null) {
  if (!participantResultsEndpoint) {
    return {
      published: false,
      publishedAt: null,
      message: 'Results have not yet been officially announced. Please wait for the organizers.',
      results: [],
    }
  }
  const response = await fetch(participantResultsEndpoint, {
    headers: { ...authHeaders(accessToken) },
  })
  const payload = await readJsonResponse(response)
  if (!response.ok) {
    notifyUnauthorized(response)
    return {
      published: false,
      publishedAt: null,
      message: 'Results have not yet been officially announced. Please wait for the organizers.',
      results: [],
    }
  }
  return payload
}
