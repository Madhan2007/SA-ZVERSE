import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { CheckCircle2, LoaderCircle, TriangleAlert } from 'lucide-react'
import { getSupabaseClient, isSupabaseClientConfigured } from '../../lib/supabaseClient.js'
import { getCurrentSupabaseSession } from '../../services/supabaseAuthService.js'
import { useEntryFlow } from '../../context/useEntryFlow.js'

function roleLandingPath(role) {
  if (role === 'admin') return '/admin'
  if (role === 'evaluator') return '/evaluator/dashboard'
  if (role === 'participant') return '/participant/dashboard'
  return '/'
}

function AuthCallbackPage() {
  const navigate = useNavigate()
  const { adoptRoleSession } = useEntryFlow()
  const callbackPromiseRef = useRef(null)
  const sessionAdoptedRef = useRef(false)
  const navigatedRef = useRef(false)
  const [status, setStatus] = useState('verifying') // 'verifying' | 'confirmed' | 'error'
  const [message, setMessage] = useState('Confirming your email verification…')

  useEffect(() => {
    let active = true
    let timeoutId = null

    if (!callbackPromiseRef.current) {
      callbackPromiseRef.current = (async () => {
        const hashParams = new URLSearchParams(window.location.hash.replace(/^#/, ''))
        const queryParams = new URLSearchParams(window.location.search)
        const urlError =
          hashParams.get('error_description') ||
          queryParams.get('error_description') ||
          hashParams.get('error') ||
          queryParams.get('error')

        if (urlError) {
          throw new Error(decodeURIComponent(urlError.replace(/\+/g, ' ')))
        }

        if (!isSupabaseClientConfigured()) {
          throw new Error('Supabase Auth is not configured in this environment.')
        }

        const pkceCode = queryParams.get('code')
        if (pkceCode) {
          const supabase = getSupabaseClient()
          const { error: exchangeError } = await supabase.auth.exchangeCodeForSession(pkceCode)
          if (exchangeError) throw exchangeError
        }

        return getCurrentSupabaseSession()
      })()
    }

    async function awaitCallback() {
      try {
        const restored = await callbackPromiseRef.current
        if (!active) return

        if (restored?.accessToken && restored?.user?.role) {
          if (!sessionAdoptedRef.current && typeof adoptRoleSession === 'function') {
            sessionAdoptedRef.current = true
            adoptRoleSession(restored.user, restored.accessToken, restored.mode)
          }
          setStatus('confirmed')
          setMessage('Email verified successfully. Redirecting to your workspace…')
          const dest = roleLandingPath(restored.user.role)
          if (!navigatedRef.current) {
            timeoutId = setTimeout(() => {
              if (!active || navigatedRef.current) return
              navigatedRef.current = true
              navigate(dest, { replace: true })
            }, 900)
          }
          return
        }

        setStatus('confirmed')
        setMessage('Your email has been verified. Please sign in to continue.')
      } catch (err) {
        if (!active) return
        setStatus('error')
        setMessage(
          err instanceof Error
            ? err.message
            : 'Could not complete email verification. Please sign in manually.',
        )
      }
    }

    awaitCallback()
    return () => {
      active = false
      if (timeoutId) clearTimeout(timeoutId)
    }
  }, [adoptRoleSession, navigate])

  return (
    <main className="flex min-h-screen items-center justify-center bg-[#0B1220] px-4 py-12 text-slate-100">
      <div className="w-full max-w-md rounded-2xl border border-slate-700/70 bg-slate-900/90 p-7 text-center shadow-2xl">
        {status === 'verifying' && (
          <LoaderCircle className="mx-auto h-10 w-10 animate-spin text-purple-400" aria-hidden="true" />
        )}
        {status === 'confirmed' && (
          <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-400" aria-hidden="true" />
        )}
        {status === 'error' && (
          <TriangleAlert className="mx-auto h-10 w-10 text-rose-400" aria-hidden="true" />
        )}

        <h1 className="mt-4 text-xl font-bold tracking-tight text-white">
          {status === 'verifying'
            ? 'Verifying Email'
            : status === 'confirmed'
              ? 'Email Verified'
              : 'Verification Issue'}
        </h1>
        <p className="mt-2 text-sm leading-6 text-slate-300">{message}</p>

        {status !== 'verifying' && (
          <Link
            to="/"
            className="mt-6 inline-flex min-h-11 items-center justify-center rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#A577FF] px-5 text-sm font-semibold text-white transition hover:opacity-95"
          >
            Go to Sign In
          </Link>
        )}
      </div>
    </main>
  )
}

export default AuthCallbackPage
