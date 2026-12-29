import {
  checkParticipantUsernameAvailability,
  isSupabaseAuthProviderEnabled,
  isSupabaseAuthReady,
  requestSupabasePasswordReset,
  resendParticipantVerificationEmail,
  signInParticipantByUsernameWithSupabase,
  signInWithSupabase,
  signUpParticipantWithSupabase,
} from './supabaseAuthService.js'

export { checkParticipantUsernameAvailability, resendParticipantVerificationEmail }

const loginEndpoint = import.meta.env.VITE_ENTRY_LOGIN_ENDPOINT?.trim()
const participantSignupEndpoint = import.meta.env.VITE_PARTICIPANT_SIGNUP_ENDPOINT?.trim()
const passwordResetEndpoint = import.meta.env.VITE_PARTICIPANT_PASSWORD_RESET_ENDPOINT?.trim()
const acceptanceEndpoint = import.meta.env.VITE_ENTRY_ACCEPTANCE_ENDPOINT?.trim()
const participantAuthMode = import.meta.env.VITE_PARTICIPANT_AUTH_MODE?.trim().toLowerCase()

const roles = new Set(['participant', 'evaluator', 'admin'])
const demoRoles = new Set(['evaluator', 'admin'])

async function readResponse(response) {
  const text = await response.text()
  if (!text) return null

  try {
    return JSON.parse(text)
  } catch {
    throw new Error('The entry service returned an invalid response.')
  }
}

function responseError(payload, fallback) {
  return payload?.detail || payload?.message || fallback
}

const evaluatorDataMode = import.meta.env.VITE_EVALUATOR_DATA_MODE?.trim().toLowerCase()

export function isDemoLoginRole(role) {
  if (isSupabaseAuthProviderEnabled()) return false
  return (
    import.meta.env.DEV &&
    demoRoles.has(role) &&
    !(evaluatorDataMode === 'api' && loginEndpoint)
  )
}

export function isParticipantDemoAuthEnabled() {
  if (isSupabaseAuthProviderEnabled()) return false
  return import.meta.env.DEV && participantAuthMode !== 'api'
}

export function isEntryLoginAvailable(role) {
  return (
    isSupabaseAuthReady() ||
    isDemoLoginRole(role) ||
    (role === 'participant' && isParticipantDemoAuthEnabled()) ||
    Boolean(loginEndpoint)
  )
}

export async function getDemoCredentials(role) {
  if (!import.meta.env.DEV || !demoRoles.has(role)) return null
  const { DEMO_CREDENTIALS } = await import('../config/demoCredentials.js')
  return DEMO_CREDENTIALS[role] || null
}

export function isEntryAcceptanceConfigured() {
  return Boolean(acceptanceEndpoint)
}

export function isParticipantSignupConfigured() {
  return Boolean(participantSignupEndpoint) || isSupabaseAuthReady()
}

export async function registerParticipantAccount({ fullName, email, username, password }) {
  if (isSupabaseAuthProviderEnabled()) {
    return signUpParticipantWithSupabase({ fullName, username, email, password })
  }

  if (import.meta.env.DEV && participantAuthMode !== 'api') {
    const mockAuth = await import('./mock/participantAuthMockService.js')
    mockAuth.registerAccount({ fullName, email, username, password })
    return { mode: 'demo' }
  }

  if (!participantSignupEndpoint) {
    throw new Error(
      'Participant account creation is unavailable until the authentication service is configured. No account was created.',
    )
  }
  if (
    [fullName, email, username, password].some(
      (value) => typeof value !== 'string' || !value.trim(),
    )
  ) {
    throw new Error('Provide a full name, email address, username, and password.')
  }

  const response = await fetch(participantSignupEndpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      full_name: fullName.trim(),
      email: email.trim(),
      username: username.trim(),
      password,
    }),
  })
  const responseText = await response.text()
  let payload = null

  if (responseText) {
    try {
      payload = JSON.parse(responseText)
    } catch {
      if (!response.ok) throw new Error(responseText)
    }
  }

  if (!response.ok) {
    throw new Error(responseError(payload, 'Could not create the participant account.'))
  }
  return { mode: 'api' }
}

export async function loginToEntry({ username, password, role }) {
  if (!loginEndpoint) {
    throw new Error('Sign-in is unavailable until the authentication service is configured.')
  }
  if (!roles.has(role)) {
    throw new Error('Choose a valid account role.')
  }

  const response = await fetch(loginEndpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: username.trim(), password, role }),
  })
  const payload = await readResponse(response)

  if (!response.ok) {
    throw new Error(responseError(payload, 'Sign-in failed. Check your credentials and try again.'))
  }

  const user = payload?.user || payload?.identity
  const accessToken = payload?.access_token || payload?.accessToken
  const userId = user?.id ?? user?.user_id ?? user?.userId
  const authenticatedRole = String(user?.role || '').toLowerCase()

  if (
    typeof accessToken !== 'string' ||
    !accessToken ||
    (typeof userId !== 'string' && typeof userId !== 'number') ||
    !roles.has(authenticatedRole)
  ) {
    throw new Error('The authentication response is missing a valid token or user identity.')
  }
  if (authenticatedRole !== role) {
    throw new Error('The authenticated account role does not match the selected role.')
  }

  return {
    accessToken,
    user: {
      id: String(userId),
      username: String(user?.username || username.trim()),
      role: authenticatedRole,
      acceptedTerms: Boolean(user?.accepted_terms ?? user?.acceptedTerms),
    },
  }
}

export async function signInToEntry({ username, password, role }) {
  if (isSupabaseAuthProviderEnabled()) {
    if (role === 'participant') {
      return signInParticipantByUsernameWithSupabase({ username, password })
    }
    return signInWithSupabase({ email: username, password, role })
  }

  if (isDemoLoginRole(role)) {
    const account = await getDemoCredentials(role)
    if (
      username.trim().toLowerCase() !== account.username.toLowerCase() ||
      password !== account.password
    ) {
      throw new Error('Incorrect username or password.')
    }

    let accessToken = null
    if (role === 'evaluator') {
      const mockEvaluatorService = await import('./mock/evaluatorMockService.js')
      const response = await mockEvaluatorService.login(username, password)
      accessToken = response.access_token
    }

    return {
      mode: 'demo',
      accessToken,
      user: {
        id: `demo-${role}`,
        username: account.username,
        role,
      },
    }
  }

  if (role === 'participant' && import.meta.env.DEV && participantAuthMode !== 'api') {
    const mockAuth = await import('./mock/participantAuthMockService.js')
    return {
      ...(mockAuth.login(username, password)),
      accessToken: null,
      mode: 'demo',
    }
  }

  return {
    ...(await loginToEntry({ username, password, role })),
    mode: 'api',
  }
}

export async function requestParticipantPasswordReset(username) {
  if (isSupabaseAuthProviderEnabled()) {
    return requestSupabasePasswordReset(username)
  }

  if (!passwordResetEndpoint) {
    throw new Error('Participant password recovery is unavailable until the authentication service is configured.')
  }
  if (!username.trim()) {
    throw new Error('Enter your username first so the recovery request can be sent.')
  }

  const response = await fetch(passwordResetEndpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: username.trim() }),
  })
  const payload = await readResponse(response)

  if (!response.ok) {
    throw new Error(responseError(payload, 'Could not request a password reset.'))
  }
}

export async function saveEntryAcceptance({
  accessToken,
  user,
  mode,
  brochureVersion,
  rulesVersion,
  acceptedAt,
}) {
  if (mode === 'demo' || !acceptanceEndpoint) return false

  const response = await fetch(acceptanceEndpoint, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify({
      identity: user,
      brochure_version: brochureVersion,
      rules_version: rulesVersion,
      accepted_at: acceptedAt,
    }),
  })
  const payload = await readResponse(response)

  if (!response.ok) {
    // During Supabase Auth cutover before `accepted_terms` DB storage is confirmed,
    // backend fails closed with 503 — acknowledge locally without claiming server persistence.
    if (mode === 'supabase' && response.status === 503) {
      return false
    }
    throw new Error(responseError(payload, 'Could not record your acceptance. Please try again.'))
  }

  return true
}
