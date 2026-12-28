/**
 * Account-state-aware helpers for the SA-ZVERSE-AI participant login,
 * navigation, and dashboard workflows.
 *
 * Strictly derives status from backend-reported dashboard data.
 * Never assumes a failed/partial lookup means the user is new.
 */

export const PARTICIPANT_CASES = {
  SUBMITTED: 'submitted',
  DRAFT: 'draft',
  NOT_REGISTERED: 'not_registered',
  INCOMPLETE: 'incomplete',
}

/**
 * Classify a participant account state from a normalized `getParticipantDashboard()`
 * payload (or a fetch error).
 */
export function classifyParticipantState({ dashboard = null, error = null } = {}) {
  if (error) {
    return {
      kind: PARTICIPANT_CASES.INCOMPLETE,
      statusLabel: 'Unable to Verify Registration',
      headline: 'Could not verify your existing registration',
      description:
        error instanceof Error
          ? error.message
          : 'We could not reach the participant service. We have not treated your account as new.',
      primaryActionLabel: 'Go to Participant Dashboard',
      primaryActionTo: '/participant/dashboard',
    }
  }

  const team = dashboard?.team || null
  const project = dashboard?.project || null
  const teamId = String(dashboard?.teamId || team?.teamId || '').trim()
  const hasTeam = Boolean(team || teamId)
  const hasProject = Boolean(project?.projectTitle || project)
  const statuses = dashboard?.statuses || {}

  // Case C: Confirmed empty response — no team and no project.
  if (!hasTeam && !hasProject) {
    return {
      kind: PARTICIPANT_CASES.NOT_REGISTERED,
      statusLabel: 'Not Registered',
      headline: 'Registration Not Completed',
      description:
        'No team registration was found for this account yet. Register your team when you are ready.',
      primaryActionLabel: 'Register Your Team',
      primaryActionTo: '/participant/register',
    }
  }

  // Case D: Partial/incomplete records (e.g., team without project, or project without team).
  if (!hasTeam || !hasProject) {
    return {
      kind: PARTICIPANT_CASES.INCOMPLETE,
      statusLabel: hasTeam ? 'Registration Completed' : 'Incomplete Registration',
      headline: 'Registration Record Incomplete',
      description:
        'We detected an existing record, but some team or project details are missing. Open your dashboard to review and complete it without creating a duplicate team.',
      primaryActionLabel: 'Go to Participant Dashboard',
      primaryActionTo: '/participant/dashboard',
    }
  }

  // Case A: Confirmed submitted state from backend.
  if (
    statuses.projectSubmission === 'completed' ||
    statuses.level1Evaluation === 'in_progress' ||
    statuses.level1Evaluation === 'completed' ||
    statuses.finalResults === 'completed'
  ) {
    return {
      kind: PARTICIPANT_CASES.SUBMITTED,
      statusLabel: getParticipantDisplayStatusLabel(dashboard),
      headline: 'Submission Submitted Successfully',
      description:
        'Your team registration and project submission are recorded in the system. Open your dashboard to track evaluation progress.',
      primaryActionLabel: 'Go to Participant Dashboard',
      primaryActionTo: '/participant/dashboard',
    }
  }

  // Case B: Existing team + project, still in draft / not yet submitted.
  return {
    kind: PARTICIPANT_CASES.DRAFT,
    statusLabel: 'Draft / Submission In Progress',
    headline: 'Registration Found — Draft In Progress',
    description:
      'Your existing team and project are saved as a draft. Continue on your dashboard to review details and complete submission.',
    primaryActionLabel: 'Continue Submission',
    primaryActionTo: '/participant/dashboard',
  }
}

/**
 * Return the exact required display label for a participant's overall status.
 * Never returns "Submitted" unless the backend confirms a submitted state.
 */
export function getParticipantDisplayStatusLabel(dashboard) {
  const team = dashboard?.team || null
  const project = dashboard?.project || null
  const teamId = String(dashboard?.teamId || team?.teamId || '').trim()
  const statuses = dashboard?.statuses || {}

  if (!team && !teamId && !project) return 'Not Registered'
  if (
    statuses.finalResults === 'completed' ||
    statuses.level2Ranking === 'completed' ||
    statuses.level1Evaluation === 'completed'
  ) {
    return 'Evaluation Completed'
  }
  if (
    statuses.level1Evaluation === 'in_progress' ||
    statuses.level2Ranking === 'in_progress'
  ) {
    return 'Under Evaluation'
  }
  if (statuses.projectSubmission === 'completed') {
    return 'Submitted'
  }
  if (project) {
    return 'Draft / Submission In Progress'
  }
  if (statuses.teamRegistration === 'completed' || team || teamId) {
    return 'Registration Completed'
  }
  return 'Not Registered'
}

export function getDemoVideoDisplayLabel(project) {
  if (!project) return 'Not Submitted'
  const copyStatus = String(project.copyStatus || '').trim().toLowerCase()
  if (project.copiedToOrganizer || copyStatus === 'copied') return 'Organizer Copy Verified'
  if (copyStatus === 'failed') return 'Organizer Copy Failed'
  if (project.sourceVideoUrl || project.demoVideoUrl || project.driveFileId) {
    return 'Organizer Copy Pending'
  }
  return 'Not Submitted'
}
