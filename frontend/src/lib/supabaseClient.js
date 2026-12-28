import { createClient } from '@supabase/supabase-js'

const PLACEHOLDER_TOKENS = [
  'your-project-ref',
  'your-supabase',
  'your-publishable',
  'example.supabase.co',
  '<your',
  'placeholder',
]

const supabaseUrl = (import.meta.env.VITE_SUPABASE_URL || '').trim()
const supabasePublishableKey = (import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY || '').trim()

// Guard against accidentally placing a privileged key in a VITE_* variable.
function looksPrivilegedKey(value) {
  return typeof value === 'string' && value.trim().startsWith('sb_secret_')
}

function isPlaceholderOrInvalidUrl(value) {
  if (!value) return true
  const lower = value.toLowerCase()
  if (PLACEHOLDER_TOKENS.some((token) => lower.includes(token))) return true
  try {
    const parsed = new URL(value)
    return parsed.protocol !== 'https:' && parsed.protocol !== 'http:'
  } catch {
    return true
  }
}

function isPlaceholderOrInvalidKey(value) {
  if (!value) return true
  if (looksPrivilegedKey(value)) return true
  const lower = value.toLowerCase()
  return PLACEHOLDER_TOKENS.some((token) => lower.includes(token))
}

let cachedClient = null

export function isSupabaseClientConfigured() {
  return (
    !isPlaceholderOrInvalidUrl(supabaseUrl) &&
    !isPlaceholderOrInvalidKey(supabasePublishableKey)
  )
}

export function getSupabaseClient() {
  if (!isSupabaseClientConfigured()) {
    throw new Error(
      'Supabase Auth is not configured. Set valid VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY values.',
    )
  }

  if (!cachedClient) {
    cachedClient = createClient(supabaseUrl, supabasePublishableKey, {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
        detectSessionInUrl: true,
        storage: typeof window !== 'undefined' ? window.sessionStorage : undefined,
      },
    })
  }

  return cachedClient
}
