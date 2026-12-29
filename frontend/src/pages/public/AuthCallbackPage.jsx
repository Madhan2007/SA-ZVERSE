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
          throw new Error('Email verification is temporarily unavailable. Please try again later.')
        }

        const pkceCode = queryParams.get('code')?.trim()
        const implicitToken = hashParams.get('access_token')
        if (!pkceCode && !implicitToken) {
          throw new Error('Open the latest verification link from your email, or sign in to check your account.')
        }
        if (pkceCode) {
          const supabase = getSupabaseClient()
          const { error: exchangeError } = await supabase.auth.exchangeCodeForSession(pkceCode)
          if (exchangeError) throw exchangeError
        }

        const restored = await getCurrentSupabaseSession()
        if (implicitToken && implicitToken !== restored?.accessToken) {
          throw new Error('This verification link does not match your session. Request a fresh link.')
        }
        return restored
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

        setStatus('error')
        setMessage('Verification could not be confirmed. Sign in or request a new email link.')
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
    <main className="flex min-h-screen items-center justify-center bg-[#F5F7FC] px-4 py-12 text-[#150A35] [color-scheme:light]">
      <div className="w-full max-w-md rounded-[24px] border border-[#E5DCFF] bg-white p-7 text-center shadow-[0_24px_60px_-15px_rgba(21,10,53,0.12)]">
        {status === 'verifying' && (
          <LoaderCircle className="mx-auto h-10 w-10 animate-spin text-[#7C4DFF]" strokeWidth={1.8} aria-hidden="true" />
        )}
        {status === 'confirmed' && (
          <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-600" strokeWidth={1.8} aria-hidden="true" />
        )}
        {status === 'error' && (
          <TriangleAlert className="mx-auto h-10 w-10 text-rose-600" strokeWidth={1.8} aria-hidden="true" />
        )}

        <h1 className="mt-4 text-xl font-bold tracking-tight text-[#150A35]">
          {status === 'verifying'
            ? 'Verifying Email'
            : status === 'confirmed'
              ? 'Email Verified'
              : 'Verification Issue'}
        </h1>
        <p className="mt-2 text-sm leading-6 text-[#5B527A]">{message}</p>

        {status !== 'verifying' && (
          <Link
            to="/"
            className="mt-6 inline-flex min-h-11 items-center justify-center rounded-xl bg-gradient-to-r from-[#7C4DFF] to-[#A577FF] px-5 text-sm font-semibold text-white shadow-[0_10px_24px_-6px_rgba(124,77,255,0.45)] transition hover:brightness-105"
          >
            Go to Sign In
          </Link>
        )}
      </div>
    </main>
  )
}

export default AuthCallbackPage
