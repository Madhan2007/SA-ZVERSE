import { getSupabaseClient, isSupabaseClientConfigured } from '../lib/supabaseClient.js'

const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL || '').trim().replace(/\/+$/, '')
const supabaseMeEndpoint =
  import.meta.env.VITE_SUPABASE_ME_ENDPOINT?.trim() ||
  (apiBaseUrl ? `${apiBaseUrl}/api/auth/supabase/me` : '')
const supabaseUsernameCheckEndpoint = apiBaseUrl
  ? `${apiBaseUrl}/api/auth/supabase/username-availability`
  : ''
const supabaseParticipantSignupEndpoint = apiBaseUrl
  ? `${apiBaseUrl}/api/auth/supabase/participant-signup`
  : ''
const supabaseParticipantLoginEndpoint = apiBaseUrl
  ? `${apiBaseUrl}/api/auth/supabase/participant-login`
  : ''

const ALLOWED_ROLES = new Set(['participant', 'evaluator', 'admin'])
const BLOCKED_ACCOUNT_STATUSES = new Set(['suspended', 'disabled', 'inactive', 'banned'])

export function isSupabaseAuthProviderEnabled() {
  return (import.meta.env.VITE_AUTH_PROVIDER || '').trim().toLowerCase() === 'supabase'
}

export function isSupabaseAuthReady() {
  return isSupabaseAuthProviderEnabled() && isSupabaseClientConfigured()
}

/**
 * Resolve the authenticated user's authoritative role from FastAPI (`/api/auth/supabase/me`),
 * or fall back to a read-only `user_roles` SELECT under the user's own RLS session.
 * Never trusts client-supplied roles or JWT `user_metadata.role`.
 */
async function resolveAuthoritativeProfile(accessToken, userId) {
  if (supabaseMeEndpoint) {
    const response = await fetch(supabaseMeEndpoint, {
      headers: { Authorization: `Bearer ${accessToken}` },
    })
    if (response.ok) {
      const payload = await response.json()
      const role = String(payload?.role || '').trim().toLowerCase()
      if (!ALLOWED_ROLES.has(role)) {
        throw new Error('No authorized application role is assigned to this account.')
      }
      return {
        id: String(payload?.id || userId),
        email: String(payload?.email || ''),
        fullName: String(payload?.full_name || payload?.fullName || ''),
        role,
        roles: Array.isArray(payload?.roles) ? payload.roles : [role],
        accountStatus: payload?.account_status || null,
        acceptedTerms: Boolean(payload?.accepted_terms ?? payload?.acceptedTerms ?? false),
      }
    }
    const errBody = await response.json().catch(() => null)
    if (response.status === 401 || response.status === 403) {
      throw new Error(
        errBody?.detail || 'No authorized application role is assigned to this account.',
      )
    }
  }

  const supabase = getSupabaseClient()
  const { data: roleRows, error: roleError } = await supabase
    .from('user_roles')
    .select('role')
    .eq('user_id', userId)

  if (roleError) {
    throw new Error('Could not verify your assigned application role.')
  }

  const roles = (roleRows || [])
    .map((row) => String(row?.role || '').trim().toLowerCase())
    .filter((role) => ALLOWED_ROLES.has(role))

  const primaryRole = ['admin', 'evaluator', 'participant'].find((r) => roles.includes(r))
  if (!primaryRole) {
    throw new Error('No authorized application role is assigned to this account.')
  }

  const { data: profile } = await supabase
    .from('profiles')
    .select('full_name, account_status, accepted_terms, accepted_at')
    .eq('id', userId)
    .limit(1)
    .maybeSingle()

  const accountStatus = String(profile?.account_status || '').trim().toLowerCase()
  if (BLOCKED_ACCOUNT_STATUSES.has(accountStatus)) {
    throw new Error('This account is currently disabled or suspended.')
  }

  return {
    id: String(userId),
    email: '',
    fullName: String(profile?.full_name || ''),
    role: primaryRole,
    roles,
    accountStatus: profile?.account_status || null,
    acceptedTerms: Boolean(profile?.accepted_terms),
    acceptedAt: profile?.accepted_at || null,
  }
}

export async function checkParticipantUsernameAvailability(username, { signal } = {}) {
  const cleaned = String(username || '').trim()
  if (!cleaned) return { username: '', available: false, message: 'Enter a username.' }
  if (!supabaseUsernameCheckEndpoint) {
    throw new Error('Username availability check is temporarily unavailable.')
  }
  const url = `${supabaseUsernameCheckEndpoint}?username=${encodeURIComponent(cleaned)}`
  const response = await fetch(url, { signal })
  const payload = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(payload?.detail || 'Could not check username availability.')
  }
  return {
    username: String(payload?.username || cleaned),
    available: Boolean(payload?.available),
    message:
      payload?.message ||
      (payload?.available ? 'Username is available' : 'Username is not available'),
  }
}

export async function signUpParticipantWithSupabase({ fullName, username, email, password }) {
  if (!fullName?.trim() || !username?.trim() || !email?.trim() || !password) {
    throw new Error('Provide a full name, username, email address, and password.')
  }
  if (!supabaseParticipantSignupEndpoint) {
    throw new Error('Participant registration is temporarily unavailable.')
  }
  const response = await fetch(supabaseParticipantSignupEndpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      full_name: fullName.trim(),
      username: username.trim(),
      email: email.trim().toLowerCase(),
      password,
    }),
  })
  const payload = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(payload?.detail || 'Could not create the participant account.')
  }
  return {
    mode: 'supabase',
    username: String(payload?.username || username.trim()),
    needsEmailConfirmation: Boolean(payload?.needsEmailConfirmation),
    message: payload?.message || '',
  }
}

export async function signInParticipantByUsernameWithSupabase({ username, password }) {
  const cleanedUsername = String(username || '').trim()
  if (!cleanedUsername || !password) {
    throw new Error('Enter your username and password.')
  }
  if (!supabaseParticipantLoginEndpoint) {
    throw new Error('Participant sign-in is temporarily unavailable.')
  }
  const response = await fetch(supabaseParticipantLoginEndpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: cleanedUsername, password }),
  })
  const payload = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(payload?.detail || 'Invalid username or password.')
  }
  const accessToken = String(payload?.access_token || '').trim()
  const refreshToken = String(payload?.refresh_token || '').trim()
  if (!accessToken) {
    throw new Error('Invalid authentication response.')
  }
  if (refreshToken && isSupabaseClientConfigured()) {
    await getSupabaseClient().auth.setSession({
      access_token: accessToken,
      refresh_token: refreshToken,
    })
  }
  const u = payload?.user || {}
  return {
    accessToken,
    mode: 'supabase',
    user: {
      id: String(u.id || ''),
      username: String(u.username || cleanedUsername),
      fullName: String(u.full_name || ''),
      role: 'participant',
      roles: Array.isArray(u.roles) ? u.roles : ['participant'],
      acceptedTerms: Boolean(u.accepted_terms),
    },
  }
}

export async function signInWithSupabase({ email, password, role }) {
  if (!ALLOWED_ROLES.has(role)) {
    throw new Error('Choose a valid account role.')
  }
  const supabase = getSupabaseClient()
  const { data, error } = await supabase.auth.signInWithPassword({
    email: email.trim().toLowerCase(),
    password,
  })

  if (error || !data?.session?.access_token || !data?.user?.id) {
    throw new Error(error?.message || 'Sign-in failed. Check your credentials and try again.')
  }

  const accessToken = data.session.access_token
  let profile
  try {
    profile = await resolveAuthoritativeProfile(accessToken, data.user.id)
  } catch (err) {
    await supabase.auth.signOut().catch(() => {})
    throw err
  }

  if (profile.role !== role && !(profile.roles || []).includes(role)) {
    await supabase.auth.signOut().catch(() => {})
    throw new Error('The authenticated account role does not match the selected role.')
  }

  // Backfill profiles.full_name on first confirmed login if trigger left it NULL.
  const metaFullName = String(data.user.user_metadata?.full_name || '').trim()
  if (!profile.fullName && metaFullName) {
    await supabase.from('profiles').update({ full_name: metaFullName }).eq('id', data.user.id)
    profile.fullName = metaFullName
  }

  return {
    accessToken,
    mode: 'supabase',
    user: {
      id: profile.id,
      username: profile.email || data.user.email || email.trim(),
      fullName: profile.fullName,
      role: role,
      roles: profile.roles,
      acceptedTerms: Boolean(profile.acceptedTerms),
    },
  }
}

export async function signOutFromSupabase() {
  if (!isSupabaseClientConfigured()) return
  const supabase = getSupabaseClient()
  await supabase.auth.signOut()
}

export async function getCurrentSupabaseSession() {
  if (!isSupabaseAuthReady()) return null
  const supabase = getSupabaseClient()
  const { data, error } = await supabase.auth.getSession()
  if (error || !data?.session?.access_token || !data?.session?.user?.id) {
    return null
  }
  const profile = await resolveAuthoritativeProfile(
    data.session.access_token,
    data.session.user.id,
  )
  return {
    accessToken: data.session.access_token,
    mode: 'supabase',
    user: {
      id: profile.id,
      username: profile.email || data.session.user.email || profile.id,
      fullName: profile.fullName,
      role: profile.role,
      roles: profile.roles,
      acceptedTerms: Boolean(profile.acceptedTerms),
    },
  }
}

export async function getSupabaseAccessToken() {
  if (!isSupabaseAuthReady()) return null
  const supabase = getSupabaseClient()
  const { data } = await supabase.auth.getSession()
  return data?.session?.access_token || null
}

export async function refreshSupabaseSession() {
  if (!isSupabaseAuthReady()) return null
  const supabase = getSupabaseClient()
  const { data, error } = await supabase.auth.refreshSession()
  if (error || !data?.session?.access_token) {
    return null
  }
  return data.session
}

export function onSupabaseAuthStateChange(callback) {
  if (!isSupabaseAuthReady()) return () => {}
  const supabase = getSupabaseClient()
  const { data } = supabase.auth.onAuthStateChange((event, session) => {
    callback(event, session)
  })
  return () => {
    data?.subscription?.unsubscribe()
  }
}

export async function requestSupabasePasswordReset(email, redirectTo = undefined) {
  if (!email?.trim()) {
    throw new Error('Enter your email address.')
  }
  const supabase = getSupabaseClient()
  const { error } = await supabase.auth.resetPasswordForEmail(
    email.trim().toLowerCase(),
    redirectTo ? { redirectTo } : undefined,
  )
  if (error) {
    throw new Error(error.message || 'Could not request password reset.')
  }
  return {
    message:
      'If an account matches that email address, password recovery instructions have been sent.',
  }
}

export async function resendParticipantVerificationEmail(email) {
  const cleaned = String(email || '').trim().toLowerCase()
  if (!cleaned) {
    throw new Error('Enter your registered email address.')
  }
  const supabase = getSupabaseClient()
  const redirectTo =
    typeof window !== 'undefined' && window.location?.origin
      ? `${window.location.origin}/auth/callback`
      : undefined
  const { error } = await supabase.auth.resend({
    type: 'signup',
    email: cleaned,
    options: redirectTo ? { emailRedirectTo: redirectTo } : undefined,
  })
  if (error) {
    const raw = String(error.message || '').toLowerCase()
    if (raw.includes('rate limit') || raw.includes('too many') || error.status === 429) {
      throw new Error('Please wait a moment before requesting another verification email.')
    }
    throw new Error('Could not resend the verification email right now. Please try again later.')
  }
  return {
    message: 'A new verification email has been sent. Please check your inbox and spam folder.',
  }
}
