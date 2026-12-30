const adminDashboardEndpoint = import.meta.env.VITE_ADMIN_DASHBOARD_ENDPOINT?.trim()
const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL || '').trim().replace(/\/+$/, '')
const adminEvaluationsEndpoint = apiBaseUrl
  ? `${apiBaseUrl}/api/admin/evaluations`
  : adminDashboardEndpoint
    ? adminDashboardEndpoint.replace(/\/dashboard\/?$/, '/evaluations')
    : ''
const adminSupabaseRankingsGenerateEndpoint = apiBaseUrl
  ? `${apiBaseUrl}/api/admin/supabase/rankings/generate`
  : adminDashboardEndpoint
    ? adminDashboardEndpoint.replace(/\/dashboard\/?$/, '/supabase/rankings/generate')
    : ''
const adminRankingsEndpoint = apiBaseUrl
  ? `${apiBaseUrl}/api/admin/rankings`
  : adminDashboardEndpoint
    ? adminDashboardEndpoint.replace(/\/dashboard\/?$/, '/rankings')
    : ''
const adminDomainsEndpoint = apiBaseUrl
  ? `${apiBaseUrl}/api/admin/domains`
  : adminDashboardEndpoint
    ? adminDashboardEndpoint.replace(/\/dashboard\/?$/, '/domains')
    : ''
const adminAnnouncementsEndpoint = apiBaseUrl
  ? `${apiBaseUrl}/api/admin/announcements`
  : adminDashboardEndpoint
    ? adminDashboardEndpoint.replace(/\/dashboard\/?$/, '/announcements')
    : ''
const adminHackathonsEndpoint = apiBaseUrl
  ? `${apiBaseUrl}/api/admin/hackathons`
  : adminDashboardEndpoint
    ? adminDashboardEndpoint.replace(/\/dashboard\/?$/, '/hackathons')
    : ''
const adminEvaluatorsEndpoint = apiBaseUrl
  ? `${apiBaseUrl}/api/admin/evaluators`
  : adminDashboardEndpoint
    ? adminDashboardEndpoint.replace(/\/dashboard\/?$/, '/evaluators')
    : ''
const evaluatorFilesEndpoint = apiBaseUrl
  ? `${apiBaseUrl}/api/evaluator/files`
  : adminDashboardEndpoint
    ? adminDashboardEndpoint.replace(/\/admin\/dashboard\/?$/, '/evaluator/files')
    : ''

function notifyUnauthorized(response) {
  if (response?.status === 401 && typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent('sazverse:unauthorized'))
  }
}

export function isAdminDashboardEndpointConfigured() {
  return Boolean(adminDashboardEndpoint)
}

export function isAdminRegistrationControlConfigured() {
  return Boolean(adminHackathonsEndpoint)
}

function firstValue(source, keys) {
  for (const key of keys) {
    if (source?.[key] !== undefined) return source[key]
  }
  return undefined
}

function toText(value) {
  if (typeof value === 'string') return value.trim()
  if (typeof value === 'number' && Number.isFinite(value)) return String(value)
  if (typeof value === 'boolean') return String(value)
  return ''
}

function normalizeCount(value, label) {
  if (value === undefined || value === null || value === '') return null

  const count = typeof value === 'number' ? value : Number(value)
  if (!Number.isSafeInteger(count) || count < 0) {
    throw new Error(`The admin dashboard returned an invalid ${label} count.`)
  }
  return count
}

function normalizeProgress(value, label) {
  if (value === undefined || value === null) return null
  if (typeof value === 'number') {
    return { completed: normalizeCount(value, `${label} completed`), pending: null, total: null, status: '' }
  }
  if (typeof value === 'string') {
    return { completed: null, pending: null, total: null, status: value.trim() }
  }
  if (typeof value !== 'object' || Array.isArray(value)) {
    throw new Error(`The admin dashboard returned invalid ${label} progress data.`)
  }

  return {
    completed: normalizeCount(
      firstValue(value, ['completed', 'completedCount', 'completed_count']),
      `${label} completed`,
    ),
    pending: normalizeCount(
      firstValue(value, ['pending', 'pendingCount', 'pending_count']),
      `${label} pending`,
    ),
    total: normalizeCount(firstValue(value, ['total', 'totalCount', 'total_count']), `${label} total`),
    status: toText(firstValue(value, ['status', 'state'])),
  }
}

function normalizeOverview(payload) {
  const value = firstValue(payload, ['overview', 'metrics', 'summary'])
  const overview = value === undefined ? payload : value

  if (!overview || typeof overview !== 'object' || Array.isArray(overview)) {
    throw new Error('The admin dashboard overview must be an object.')
  }

  return {
    totalRegisteredTeams: normalizeCount(
      firstValue(overview, [
        'totalRegisteredTeams',
        'total_registered_teams',
        'registeredTeams',
        'registered_teams',
      ]),
      'registered teams',
    ),
    projectSubmissions: normalizeCount(
      firstValue(overview, [
        'projectSubmissions',
        'project_submissions',
        'totalProjectSubmissions',
        'total_project_submissions',
      ]),
      'project submissions',
    ),
    evaluationsCompleted: normalizeCount(
      firstValue(overview, [
        'evaluationsCompleted',
        'evaluations_completed',
        'completedEvaluations',
        'completed_evaluations',
      ]),
      'completed evaluations',
    ),
    pendingEvaluations: normalizeCount(
      firstValue(overview, ['pendingEvaluations', 'pending_evaluations']),
      'pending evaluations',
    ),
    resultsPublicationStatus: toText(
      firstValue(overview, [
        'resultsPublicationStatus',
        'results_publication_status',
        'publicationStatus',
        'publication_status',
      ]),
    ),
  }
}

function normalizeAttachment(attachment) {
  if (typeof attachment === 'string') {
    const url = attachment.trim()
    return { name: url.split('?')[0].split('/').pop() || 'Attachment', url }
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
    accessVerified:
      attachment.accessVerified !== undefined
        ? attachment.accessVerified
        : attachment.access_verified !== undefined
          ? attachment.access_verified
          : undefined,
  }
}

function normalizeAttachments(value, label) {
  if (value === undefined || value === null) return null
  const entries = Array.isArray(value) ? value : [value]
  return entries.map((entry) => {
    const normalized = normalizeAttachment(entry)
    if (!normalized) throw new Error(`The admin dashboard returned an invalid ${label} attachment.`)
    return normalized
  })
}

const projectFields = [
  'projectTitle',
  'project_title',
  'title',
  'domain',
  'selectedDomain',
  'selected_domain',
  'problemStatement',
  'problem_statement',
  'objectives',
  'projectObjectives',
  'project_objectives',
  'technologies',
  'tools',
  'technologiesAndTools',
  'technologies_and_tools',
  'githubUrl',
  'github_url',
  'repositoryUrl',
  'repository_url',
  'demoVideoUrl',
  'demo_video_url',
  'drive_file_id',
]

function normalizeProject(project) {
  if (!project || typeof project !== 'object' || Array.isArray(project)) return null

  return {
    projectTitle: toText(firstValue(project, ['projectTitle', 'project_title', 'title'])),
    domain: toText(firstValue(project, ['domain', 'selectedDomain', 'selected_domain'])),
    problemStatement: toText(firstValue(project, ['problemStatement', 'problem_statement'])),
    objectives: toText(
      firstValue(project, ['objectives', 'projectObjectives', 'project_objectives']),
    ),
    technologies: toText(
      firstValue(project, ['technologies', 'tools', 'technologiesAndTools', 'technologies_and_tools']),
    ),
    githubUrl: toText(
      firstValue(project, ['githubUrl', 'github_url', 'repositoryUrl', 'repository_url']),
    ),
    websiteUrl: toText(
      firstValue(project, [
        'websiteUrl',
        'website_url',
        'applicationWebsiteUrl',
        'application_website_url',
      ]),
    ),
    architectureImage: normalizeAttachments(
      firstValue(project, ['architectureImage', 'architecture_image']),
      'architecture image',
    ),
    demoVideo: normalizeAttachment(
      firstValue(project, ['demoVideo', 'demo_video', 'demoVideoUrl', 'demo_video_url']),
    ),
    demoVideoUrl: toText(firstValue(project, ['demoVideoUrl', 'demo_video_url'])),
    sourceVideoUrl: toText(firstValue(project, ['sourceVideoUrl', 'source_video_url'])),
    copiedVideoUrl: toText(firstValue(project, ['copiedVideoUrl', 'copied_video_url'])),
    organizerVideoCopy: firstValue(project, ['organizerVideoCopy', 'organizer_video_copy']) || null,
    driveFileId: toText(firstValue(project, ['driveFileId', 'drive_file_id'])),
    demoVideoStatus: toText(firstValue(project, ['demoVideoStatus', 'demo_video_status'])),
    demoVideoAccessVerified:
      project.demoVideoAccessVerified !== undefined
        ? project.demoVideoAccessVerified
        : project.demo_video_access_verified !== undefined
          ? project.demo_video_access_verified
          : undefined,
    documentation: normalizeAttachments(
      firstValue(project, ['documentation', 'documentationFiles', 'documentation_files']),
      'documentation',
    ),
    supportingFiles: normalizeAttachments(
      firstValue(project, ['supportingFiles', 'supporting_files']),
      'supporting file',
    ),
  }
}

function statusText(value) {
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    return toText(firstValue(value, ['status', 'state']))
  }
  return toText(value)
}

function normalizeTeam(team) {
  if (!team || typeof team !== 'object' || Array.isArray(team)) {
    throw new Error('Each admin participant record must be an object.')
  }

  const nestedProject = firstValue(team, ['project', 'projectDetails', 'project_details'])
  const hasFlatProject = projectFields.some((field) => team[field] !== undefined)
  const project = nestedProject || (hasFlatProject ? team : null)
  const leader = firstValue(team, ['leader', 'teamLeader', 'team_leader']) || {}
  const membersValue = firstValue(team, ['members', 'teamMembers', 'team_members'])
  const members =
    membersValue === undefined || membersValue === null
      ? null
      : Array.isArray(membersValue)
        ? membersValue.map((member) => {
            if (!member || typeof member !== 'object' || Array.isArray(member)) {
              throw new Error('The admin dashboard returned an invalid team member.')
            }
            return {
              name: toText(firstValue(member, ['name', 'fullName', 'full_name'])),
              email: toText(firstValue(member, ['email', 'emailAddress', 'email_address'])),
              phone: toText(firstValue(member, ['phone', 'phoneNumber', 'phone_number'])),
            }
          })
        : (() => {
            throw new Error('Team members must be returned as a list.')
          })()

  return {
    teamId: toText(firstValue(team, ['teamId', 'team_id', 'id'])),
    teamName: toText(firstValue(team, ['teamName', 'team_name', 'name'])),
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
    registrationStatus: statusText(
      firstValue(team, ['registrationStatus', 'registration_status', 'registration']),
    ),
    submissionStatus: statusText(
      firstValue(team, ['submissionStatus', 'submission_status', 'projectSubmissionStatus']),
    ),
    level1Status: statusText(firstValue(team, ['level1Status', 'level1_status', 'level1'])),
    level2Status: statusText(firstValue(team, ['level2Status', 'level2_status', 'level2'])),
    members,
    project: normalizeProject(project),
  }
}

function normalizeOptionalList(source, keys, label, normalizeItem) {
  const value = firstValue(source, keys)
  if (value === undefined || value === null) return null
  if (!Array.isArray(value)) throw new Error(`The admin dashboard ${label} must be a list.`)
  return value.map(normalizeItem)
}

function normalizeEvaluator(payload) {
  const evaluatorValue = firstValue(payload, ['evaluator', 'evaluatorAccount', 'evaluator_account'])
  const progressValue = firstValue(payload, ['evaluationProgress', 'evaluation_progress'])
  const evaluatorList = Array.isArray(evaluatorValue) ? evaluatorValue : null
  if (evaluatorList && evaluatorList.length > 1) {
    throw new Error('The admin dashboard must return one evaluator account.')
  }
  const accountValue =
    evaluatorList
      ? evaluatorList[0]
      : evaluatorValue?.account && typeof evaluatorValue.account === 'object'
        ? evaluatorValue.account
        : evaluatorValue
  if (
    accountValue !== undefined &&
    accountValue !== null &&
    (typeof accountValue !== 'object' || Array.isArray(accountValue))
  ) {
    throw new Error('The admin dashboard evaluator account must be an object.')
  }

  const progressSource = progressValue || evaluatorValue || accountValue
  if (!accountValue && !progressSource) return null

  return {
    account: accountValue
      ? {
          id: toText(firstValue(accountValue, ['id', 'evaluatorId', 'evaluator_id'])),
          profileId: toText(firstValue(accountValue, ['profileId', 'profile_id'])),
          name: toText(firstValue(accountValue, ['name', 'fullName', 'full_name'])),
          email: toText(firstValue(accountValue, ['email', 'emailAddress', 'email_address'])),
          status: statusText(firstValue(accountValue, ['status', 'accountStatus', 'account_status'])),
          accountStatus: toText(firstValue(accountValue, ['accountStatus', 'account_status'])),
        }
      : null,
    level1Progress: normalizeProgress(
      firstValue(progressSource, ['level1', 'level1Progress', 'level1_progress']),
      'Level 1',
    ),
    level2Progress: normalizeProgress(
      firstValue(progressSource, ['level2', 'level2Progress', 'level2_progress']),
      'Level 2',
    ),
  }
}

function normalizeRecommendation(item) {
  if (!item || typeof item !== 'object' || Array.isArray(item)) {
    throw new Error('Each Level 2 recommendation must be an object.')
  }
  return {
    teamId: toText(firstValue(item, ['teamId', 'team_id'])),
    teamName: toText(firstValue(item, ['teamName', 'team_name'])),
    recommendedRank: toText(
      firstValue(item, ['recommendedRank', 'recommended_rank', 'rank', 'position']),
    ),
    rationale: toText(firstValue(item, ['rationale', 'reason', 'recommendation'])),
    status: statusText(firstValue(item, ['status', 'decisionStatus', 'decision_status'])),
  }
}

function normalizeHistoryEntry(item, index) {
  if (!item || typeof item !== 'object' || Array.isArray(item)) {
    throw new Error('Each ranking history record must be an object.')
  }
  return {
    id: toText(firstValue(item, ['id', 'auditId', 'audit_id'])) || String(index),
    action: toText(firstValue(item, ['action', 'event', 'decision'])),
    actor: toText(firstValue(item, ['actor', 'performedBy', 'performed_by', 'user'])),
    details: toText(firstValue(item, ['details', 'message', 'notes'])),
    createdAt: toText(firstValue(item, ['createdAt', 'created_at', 'timestamp'])),
  }
}

function normalizeRanking(payload) {
  const value = firstValue(payload, ['ranking', 'rankingResults', 'ranking_results'])
  if (value === null) return null
  const ranking = value === undefined ? payload : value
  if (!ranking || typeof ranking !== 'object' || Array.isArray(ranking)) {
    throw new Error('The admin dashboard ranking data must be an object.')
  }
  const keys = [
    'level1Completion',
    'level1_completion',
    'level1Progress',
    'level1_progress',
    'level2Recommendations',
    'level2_recommendations',
    'recommendations',
    'publicationStatus',
    'publication_status',
    'history',
    'auditHistory',
    'audit_history',
  ]
  if (value === undefined && !keys.some((key) => payload[key] !== undefined)) return null

  return {
    level1Completion: normalizeProgress(
      firstValue(ranking, ['level1Completion', 'level1_completion', 'level1Progress', 'level1_progress']),
      'Level 1',
    ),
    recommendations: normalizeOptionalList(
      ranking,
      ['level2Recommendations', 'level2_recommendations', 'recommendations'],
      'Level 2 recommendations',
      normalizeRecommendation,
    ),
    publicationStatus: toText(
      firstValue(ranking, ['publicationStatus', 'publication_status', 'resultsStatus']),
    ),
    history: normalizeOptionalList(
      ranking,
      ['history', 'auditHistory', 'audit_history'],
      'ranking history',
      normalizeHistoryEntry,
    ),
  }
}

function normalizeDomain(domain) {
  if (typeof domain === 'string' && domain.trim()) {
    return { name: domain.trim(), status: '' }
  }
  if (!domain || typeof domain !== 'object' || Array.isArray(domain)) {
    throw new Error('Each admin project domain must be a name or an object.')
  }
  return {
    name: toText(firstValue(domain, ['name', 'label', 'value'])),
    status: statusText(firstValue(domain, ['status', 'state'])),
  }
}

function normalizeAnnouncement(item) {
  if (!item || typeof item !== 'object' || Array.isArray(item)) {
    throw new Error('Each admin announcement must be an object.')
  }
  return {
    title: toText(firstValue(item, ['title', 'subject'])),
    message: toText(firstValue(item, ['message', 'body', 'content'])),
    status: statusText(firstValue(item, ['status', 'state'])),
    createdAt: toText(firstValue(item, ['createdAt', 'created_at', 'timestamp'])),
  }
}

function normalizeSettings(payload) {
  const value = firstValue(payload, ['settings', 'eventSettings', 'event_settings'])
  if (value === undefined || value === null) return null
  if (typeof value !== 'object' || Array.isArray(value)) {
    throw new Error('The admin dashboard settings must be an object.')
  }

  const eventConfiguration = firstValue(value, [
    'eventConfiguration',
    'event_configuration',
    'event',
  ])
  const rubric = firstValue(value, ['rubric', 'evaluationRubric', 'evaluation_rubric'])
  if (
    eventConfiguration !== undefined &&
    eventConfiguration !== null &&
    (typeof eventConfiguration !== 'object' || Array.isArray(eventConfiguration))
  ) {
    throw new Error('The admin dashboard event configuration must be an object.')
  }
  if (
    rubric !== undefined &&
    rubric !== null &&
    (typeof rubric !== 'object' || Array.isArray(rubric))
  ) {
    throw new Error('The admin dashboard rubric must be an object.')
  }

  return {
    eventConfiguration: eventConfiguration || null,
    domains: normalizeOptionalList(value, ['domains', 'projectDomains', 'project_domains'], 'domains', normalizeDomain),
    rubric: rubric || null,
    announcements: normalizeOptionalList(
      value,
      ['announcements', 'eventAnnouncements', 'event_announcements'],
      'announcements',
      normalizeAnnouncement,
    ),
  }
}

function normalizePermissions(payload) {
  const permissions = firstValue(payload, ['permissions', 'adminPermissions', 'admin_permissions'])
  if (permissions === undefined || permissions === null) return null
  if (typeof permissions !== 'object' || Array.isArray(permissions)) {
    throw new Error('The admin dashboard permissions must be an object.')
  }

  return {
    canManageEvaluatorAccess: firstValue(permissions, [
      'canManageEvaluatorAccess',
      'can_manage_evaluator_access',
    ]),
    canApprovePublication: firstValue(permissions, ['canApprovePublication', 'can_approve_publication']),
    canRejectPublication: firstValue(permissions, ['canRejectPublication', 'can_reject_publication']),
    canPublishResults: firstValue(permissions, ['canPublishResults', 'can_publish_results']),
    canManageSettings: firstValue(permissions, ['canManageSettings', 'can_manage_settings']),
  }
}

async function readJsonResponse(response) {
  const responseText = await response.text()
  if (!responseText) return null

  try {
    return JSON.parse(responseText)
  } catch {
    if (!response.ok) throw new Error(responseText)
    throw new Error('The admin service returned an invalid response.')
  }
}

export async function getAdminDashboard(accessToken = null) {
  if (!adminDashboardEndpoint) {
    throw new Error('VITE_ADMIN_DASHBOARD_ENDPOINT is not configured.')
  }

  const response = await fetch(adminDashboardEndpoint, {
    headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
  })
  const payload = await readJsonResponse(response)
  if (!response.ok) {
    notifyUnauthorized(response)
    throw new Error(payload?.detail || payload?.message || 'Could not load admin dashboard data.')
  }
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    throw new Error('The admin service returned an invalid dashboard response.')
  }

  const teams = normalizeOptionalList(
    payload,
    ['teams', 'participants', 'registeredTeams', 'registered_teams'],
    'participant records',
    normalizeTeam,
  )

  const teamById = new Map((teams || []).map((t) => [String(t.teamId || ''), t]))
  const rawCorrectionRequests = Array.isArray(payload.correctionRequests)
    ? payload.correctionRequests
    : Array.isArray(payload.correction_requests)
      ? payload.correction_requests
      : null
  const correctionRequests = rawCorrectionRequests
    ? rawCorrectionRequests
        .filter((item) => {
          const st = String(item?.status || 'pending').toLowerCase()
          return st === 'pending'
        })
        .map((item) => {
          const teamId = toText(firstValue(item, ['teamId', 'team_id']))
          const matchedTeam = teamById.get(teamId)
          return {
            id: toText(firstValue(item, ['id', 'correctionRequestId', 'correction_request_id'])) || teamId,
            evaluationId: toText(firstValue(item, ['evaluationId', 'evaluation_id'])),
            teamId,
            teamName: toText(firstValue(item, ['teamName', 'team_name'])) || matchedTeam?.teamName || teamId,
            domain: toText(firstValue(item, ['domain'])) || matchedTeam?.project?.domain || '',
            reason: toText(firstValue(item, ['reason', 'correction_reason', 'correctionReason'])),
            status: toText(firstValue(item, ['status'])) || 'pending',
            totalScore: item?.totalScore ?? item?.total_score ?? null,
            evaluatorId: toText(firstValue(item, ['evaluatorId', 'evaluator_id'])),
            requestedBy: toText(firstValue(item, ['requestedBy', 'requested_by'])),
            createdAt: toText(firstValue(item, ['createdAt', 'created_at'])),
            updatedAt: toText(firstValue(item, ['updatedAt', 'updated_at', 'createdAt', 'created_at'])),
          }
        })
    : (Array.isArray(payload.evaluations) ? payload.evaluations : [])
        .filter((item) => String(item?.status || '').toLowerCase() === 'correction_requested')
        .map((item) => {
          const teamId = toText(firstValue(item, ['team_id', 'teamId']))
          const matchedTeam = teamById.get(teamId)
          return {
            id: toText(firstValue(item, ['id'])) || teamId,
            teamId,
            teamName: matchedTeam?.teamName || teamId,
            domain: matchedTeam?.project?.domain || matchedTeam?.domain || '',
            reason: toText(firstValue(item, ['correction_reason', 'correctionReason'])),
            status: 'pending',
            totalScore: item?.total_score ?? item?.totalScore ?? null,
            evaluatorId: toText(firstValue(item, ['evaluator_id', 'evaluatorId'])),
            updatedAt: toText(firstValue(item, ['updated_at', 'updatedAt'])),
          }
        })

  return {
    overview: normalizeOverview(payload),
    teams,
    correctionRequests,
    evaluator: normalizeEvaluator(payload),
    ranking: normalizeRanking(payload),
    settings: normalizeSettings(payload),
    permissions: normalizePermissions(payload),
  }
}

export async function approveEvaluationCorrection(
  teamId,
  { approved, note = '', accessToken = null } = {},
) {
  if (!adminEvaluationsEndpoint) {
    throw new Error('Admin evaluation approval endpoint is not configured.')
  }
  if (!teamId) {
    throw new Error('Team ID is required for correction approval.')
  }

  const response = await fetch(
    `${adminEvaluationsEndpoint}/${encodeURIComponent(teamId)}/correction-approval`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      },
      body: JSON.stringify({
        approved: Boolean(approved),
        note: typeof note === 'string' ? note.trim() : '',
      }),
    },
  )
  const payload = await readJsonResponse(response)
  if (!response.ok) {
    notifyUnauthorized(response)
    throw new Error(payload?.detail || payload?.message || 'Could not process correction approval.')
  }

  return payload
}

export async function generateAdminRankings(hackathonId, { accessToken = null } = {}) {
  if (!adminSupabaseRankingsGenerateEndpoint) {
    throw new Error('Admin ranking generation endpoint is not configured.')
  }
  if (!hackathonId) {
    throw new Error('Hackathon ID is required to generate rankings.')
  }
  const url = `${adminSupabaseRankingsGenerateEndpoint}?hackathonId=${encodeURIComponent(hackathonId)}`
  const response = await fetch(url, {
    method: 'POST',
    headers: {
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
    },
  })
  const payload = await readJsonResponse(response)
  if (!response.ok) {
    notifyUnauthorized(response)
    throw new Error(payload?.detail || payload?.message || 'Could not generate rankings.')
  }
  return payload
}

export async function updateHackathonRegistrationStatus(
  hackathonId,
  { status, accessToken = null } = {},
) {
  if (!adminHackathonsEndpoint) {
    throw new Error('Admin registration control endpoint is not configured.')
  }
  if (!hackathonId) {
    throw new Error('Hackathon ID is required to update registration status.')
  }
  const allowedStatuses = new Set(['draft', 'registration_open', 'registration_closed'])
  if (!allowedStatuses.has(status)) {
    throw new Error('Select a valid registration status.')
  }

  const response = await fetch(
    `${adminHackathonsEndpoint}/${encodeURIComponent(hackathonId)}/registration-status`,
    {
      method: 'PATCH',
      headers: {
        'Content-Type': 'application/json',
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      },
      body: JSON.stringify({ status }),
    },
  )
  const payload = await readJsonResponse(response)
  if (!response.ok) {
    notifyUnauthorized(response)
    throw new Error(
      payload?.detail || payload?.message || 'Could not update hackathon registration status.',
    )
  }
  return payload
}

export async function updateEvaluatorAccess(
  evaluatorId,
  { status, accessToken = null } = {},
) {
  if (!adminEvaluatorsEndpoint) {
    throw new Error('Admin evaluator access endpoint is not configured.')
  }
  if (!evaluatorId) {
    throw new Error('Evaluator ID is required to update access.')
  }
  if (status !== 'active' && status !== 'disabled') {
    throw new Error('Select a valid evaluator access status.')
  }

  const response = await fetch(
    `${adminEvaluatorsEndpoint}/${encodeURIComponent(evaluatorId)}/access`,
    {
      method: 'PATCH',
      headers: {
        'Content-Type': 'application/json',
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      },
      body: JSON.stringify({ status }),
    },
  )
  const payload = await readJsonResponse(response)
  if (!response.ok) {
    notifyUnauthorized(response)
    throw new Error(
      payload?.detail || payload?.message || 'Could not update evaluator access.',
    )
  }
  return payload
}

export async function fetchAdminAuthorizedVideoBlob(
  fileId,
  { teamId = null, accessToken = null, signal = undefined, onProgress = null, timeoutMs = 120000 } = {},
) {
  if (!evaluatorFilesEndpoint) {
    throw new Error('Authorized video streaming endpoint is not configured.')
  }
  if (!fileId) {
    throw new Error('File ID is required for video streaming.')
  }
  const params = new URLSearchParams({ mode: 'stream' })
  if (teamId) params.set('team_id', String(teamId))

  const controller = new AbortController()
  let timedOut = false
  const timeoutId = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, timeoutMs)

  const handleExternalAbort = () => controller.abort()
  if (signal) {
    if (signal.aborted) {
      clearTimeout(timeoutId)
      controller.abort()
    } else {
      signal.addEventListener('abort', handleExternalAbort, { once: true })
    }
  }

  try {
    const response = await fetch(
      `${evaluatorFilesEndpoint}/${encodeURIComponent(fileId)}?${params.toString()}`,
      {
        headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
        signal: controller.signal,
      },
    )
    if (!response.ok) {
      notifyUnauthorized(response)
      const errPayload = await readJsonResponse(response).catch(() => null)
      throw new Error(
        errPayload?.detail ||
          errPayload?.message ||
          `Could not stream the authorized demo video (HTTP ${response.status}).`,
      )
    }

    const contentType = response.headers.get('Content-Type') || 'video/mp4'
    if (contentType.toLowerCase().includes('application/json')) {
      const jsonPayload = await response.json().catch(() => null)
      throw new Error(
        jsonPayload?.detail ||
          jsonPayload?.note ||
          'The backend returned metadata instead of a video stream.',
      )
    }

    const contentLengthHeader = response.headers.get('Content-Length')
    const totalBytes =
      contentLengthHeader && /^\d+$/.test(contentLengthHeader.trim())
        ? Number(contentLengthHeader.trim())
        : null

    if (!response.body || typeof response.body.getReader !== 'function') {
      const blob = await response.blob()
      if (typeof onProgress === 'function') {
        onProgress({ loadedBytes: blob.size, totalBytes: totalBytes || blob.size })
      }
      return blob
    }

    const reader = response.body.getReader()
    const chunks = []
    let loadedBytes = 0
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      if (value) {
        chunks.push(value)
        loadedBytes += value.byteLength
        if (typeof onProgress === 'function') {
          onProgress({ loadedBytes, totalBytes })
        }
      }
    }

    return new Blob(chunks, { type: contentType })
  } catch (error) {
    if (timedOut) {
      throw new Error(
        'Timed out while streaming the demo video from the backend. Please retry.',
      )
    }
    throw error
  } finally {
    clearTimeout(timeoutId)
    if (signal) {
      signal.removeEventListener('abort', handleExternalAbort)
    }
  }
}

async function postAdminRankingAction(path, body, fallbackError, accessToken = null) {
  if (!adminRankingsEndpoint) {
    throw new Error('Admin ranking workflow endpoints are not configured.')
  }
  const response = await fetch(`${adminRankingsEndpoint}/${path}`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
    },
    body: JSON.stringify(body),
  })
  const payload = await readJsonResponse(response)
  if (!response.ok) {
    notifyUnauthorized(response)
    throw new Error(payload?.detail || payload?.message || fallbackError)
  }
  return payload
}

export async function approveAdminRankings(
  hackathonId,
  { note = '', accessToken = null } = {},
) {
  if (!hackathonId) throw new Error('Hackathon ID is required to approve rankings.')
  return postAdminRankingAction(
    'approve',
    { hackathonId, note: typeof note === 'string' ? note.trim() : '' },
    'Could not approve rankings.',
    accessToken,
  )
}

export async function rejectAdminRankings(
  hackathonId,
  { reason = '', accessToken = null } = {},
) {
  if (!hackathonId) throw new Error('Hackathon ID is required to reject rankings.')
  const cleanedReason = typeof reason === 'string' ? reason.trim() : ''
  if (!cleanedReason) {
    throw new Error('A rejection reason is required.')
  }
  return postAdminRankingAction(
    'reject',
    { hackathonId, reason: cleanedReason },
    'Could not reject rankings.',
    accessToken,
  )
}

export async function publishAdminRankings(
  hackathonId,
  { note = '', accessToken = null } = {},
) {
  if (!hackathonId) throw new Error('Hackathon ID is required to publish rankings.')
  return postAdminRankingAction(
    'publish',
    { hackathonId, note: typeof note === 'string' ? note.trim() : '' },
    'Could not publish rankings.',
    accessToken,
  )
}

export async function createAdminDomain(
  { name, description = '', accessToken = null } = {},
) {
  if (!adminDomainsEndpoint) {
    throw new Error('Admin domains endpoint is not configured.')
  }
  const response = await fetch(adminDomainsEndpoint, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
    },
    body: JSON.stringify({
      name: String(name || '').trim(),
      description: String(description || '').trim(),
    }),
  })
  const payload = await readJsonResponse(response)
  if (!response.ok) {
    notifyUnauthorized(response)
    throw new Error(payload?.detail || payload?.message || 'Could not create domain.')
  }
  return payload
}

export async function createAdminAnnouncement(
  {
    title,
    message,
    targetAudience = 'all',
    status = 'published',
    accessToken = null,
  } = {},
) {
  if (!adminAnnouncementsEndpoint) {
    throw new Error('Admin announcements endpoint is not configured.')
  }
  const response = await fetch(adminAnnouncementsEndpoint, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
    },
    body: JSON.stringify({
      title: String(title || '').trim(),
      message: String(message || '').trim(),
      targetAudience,
      status,
    }),
  })
  const payload = await readJsonResponse(response)
  if (!response.ok) {
    notifyUnauthorized(response)
    throw new Error(payload?.detail || payload?.message || 'Could not create announcement.')
  }
  return payload
}

export async function participantRemoval(teamId, accessToken, body) {
  const url = adminDashboardEndpoint?.replace(/\/dashboard\/?$/, '/teams/' + encodeURIComponent(teamId) + '/participant-removal')
  if (!accessToken || !url || url === adminDashboardEndpoint) throw new Error('Sign in again to manage participants.')
  const response = await fetch(url, {
    method: 'POST',
    headers: { Authorization: `Bearer ${accessToken}`, 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  const data = await readJsonResponse(response)
  if (!response.ok) {
    notifyUnauthorized(response)
    throw new Error(typeof data?.detail === 'string' ? data.detail : 'Refresh the dashboard and try again.')
  }
  return data
}
