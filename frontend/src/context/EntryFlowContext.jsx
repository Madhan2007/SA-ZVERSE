import { useCallback, useEffect, useState } from 'react'
import { saveEntryAcceptance, signInToEntry } from '../services/entryService'
import {
  getCurrentSupabaseSession,
  isSupabaseAuthReady,
  onSupabaseAuthStateChange,
  signOutFromSupabase,
} from '../services/supabaseAuthService'
import { BROCHURE_VERSION, RULES_VERSION } from '../config/entryFlowConfig'
import { EntryFlowContext } from './entryFlowContext'

const ENTRY_SESSION_KEY = 'sazverse.entry.session.v1'
const ENTRY_ACCEPTANCE_KEY = 'sazverse.entry.acceptance.v1'

function readStoredJson(key) {
  try {
    const raw = sessionStorage.getItem(key)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

function writeStoredJson(key, value) {
  try {
    if (value) {
      sessionStorage.setItem(key, JSON.stringify(value))
    } else {
      sessionStorage.removeItem(key)
    }
  } catch {
    // Ignore storage quota or blocked storage errors.
  }
}

function buildAcceptanceFromUser(user) {
  if (!user?.acceptedTerms) return null
  return {
    identity: user,
    brochureVersion: BROCHURE_VERSION,
    rulesVersion: RULES_VERSION,
    acceptedAt: new Date().toISOString(),
    saved: { persisted: true },
  }
}

export function EntryFlowProvider({ children }) {
  const [session, setSession] = useState(() => readStoredJson(ENTRY_SESSION_KEY))
  const [acceptance, setAcceptance] = useState(() => readStoredJson(ENTRY_ACCEPTANCE_KEY))

  const signOut = useCallback(() => {
    setSession(null)
    setAcceptance(null)
    writeStoredJson(ENTRY_SESSION_KEY, null)
    writeStoredJson(ENTRY_ACCEPTANCE_KEY, null)
    if (isSupabaseAuthReady()) {
      signOutFromSupabase().catch(() => {})
    }
  }, [])

  useEffect(() => {
    if (!isSupabaseAuthReady()) return undefined
    let active = true

    const clearIfSupabase = () => {
      const stored = readStoredJson(ENTRY_SESSION_KEY)
      if (stored?.mode !== 'supabase') return
      writeStoredJson(ENTRY_SESSION_KEY, null)
      writeStoredJson(ENTRY_ACCEPTANCE_KEY, null)
      setSession(null)
      setAcceptance(null)
    }

    getCurrentSupabaseSession()
      .then((restored) => {
        if (!active) return
        if (!restored) {
          clearIfSupabase()
          return
        }
        setSession(restored)
        writeStoredJson(ENTRY_SESSION_KEY, restored)
        if (restored?.user?.acceptedTerms) {
          const restoredAcceptance = buildAcceptanceFromUser(restored.user)
          setAcceptance((current) => current || restoredAcceptance)
          if (!readStoredJson(ENTRY_ACCEPTANCE_KEY)) {
            writeStoredJson(ENTRY_ACCEPTANCE_KEY, restoredAcceptance)
          }
        }
      })
      .catch(() => {
        if (!active) return
        clearIfSupabase()
      })

    const unsubscribe = onSupabaseAuthStateChange((event, nextSupabaseSession) => {
      if (!active) return
      if (event === 'SIGNED_OUT') {
        setSession(null)
        setAcceptance(null)
        writeStoredJson(ENTRY_SESSION_KEY, null)
        writeStoredJson(ENTRY_ACCEPTANCE_KEY, null)
        return
      }
      if (event === 'TOKEN_REFRESHED' && nextSupabaseSession?.access_token) {
        setSession((current) => {
          if (!current) return current
          const updated = { ...current, accessToken: nextSupabaseSession.access_token }
          writeStoredJson(ENTRY_SESSION_KEY, updated)
          return updated
        })
      }
    })

    return () => {
      active = false
      unsubscribe()
    }
  }, [])

  useEffect(() => {
    const handleUnauthorized = () => {
      signOut()
    }
    window.addEventListener('sazverse:unauthorized', handleUnauthorized)
    return () => {
      window.removeEventListener('sazverse:unauthorized', handleUnauthorized)
    }
  }, [signOut])

  const signIn = async (credentials) => {
    const newSession = await signInToEntry(credentials)
    setSession(newSession)
    const initialAcceptance = buildAcceptanceFromUser(newSession?.user)
    setAcceptance(initialAcceptance)
    writeStoredJson(ENTRY_SESSION_KEY, newSession)
    writeStoredJson(ENTRY_ACCEPTANCE_KEY, initialAcceptance)
    return newSession
  }

  const adoptRoleSession = useCallback((user, accessToken = null, mode = 'api') => {
    const adopted = { user, accessToken, mode }
    setSession(adopted)
    const initialAcceptance = buildAcceptanceFromUser(user)
    setAcceptance(initialAcceptance)
    writeStoredJson(ENTRY_SESSION_KEY, adopted)
    writeStoredJson(ENTRY_ACCEPTANCE_KEY, initialAcceptance)
  }, [])

  const acceptDocuments = async () => {
    if (!session) {
      throw new Error('Sign in before accepting the brochure and rules.')
    }

    const record = {
      identity: session.user,
      brochureVersion: BROCHURE_VERSION,
      rulesVersion: RULES_VERSION,
      acceptedAt: new Date().toISOString(),
    }
    const saved = await saveEntryAcceptance({
      accessToken: session.accessToken,
      user: record.identity,
      mode: session.mode,
      brochureVersion: record.brochureVersion,
      rulesVersion: record.rulesVersion,
      acceptedAt: record.acceptedAt,
    })

    const completedAcceptance = { ...record, saved }
    setAcceptance(completedAcceptance)
    writeStoredJson(ENTRY_ACCEPTANCE_KEY, completedAcceptance)
    return completedAcceptance
  }

  return (
    <EntryFlowContext.Provider
      value={{ session, acceptance, signIn, adoptRoleSession, acceptDocuments, signOut }}
    >
      {children}
    </EntryFlowContext.Provider>
  )
}
