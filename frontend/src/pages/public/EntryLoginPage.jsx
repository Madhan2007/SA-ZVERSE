import { useState } from 'react'
import { ArrowRight, ArrowUpRight, CheckCircle2, Eye, EyeOff, LockKeyhole, ShieldCheck } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import {
  getDemoCredentials,
  isDemoLoginRole,
  isEntryLoginAvailable,
  isParticipantDemoAuthEnabled,
  requestParticipantPasswordReset,
} from '../../services/entryService'
import {
  getParticipantDashboard,
  isDashboardEndpointConfigured,
} from '../../services/participantService.js'
import {
  classifyParticipantState,
  getDemoVideoDisplayLabel,
  PARTICIPANT_CASES,
} from '../../utils/participantState.js'
import { useEntryFlow } from '../../context/useEntryFlow'

const roleOptions = [
  { value: 'participant', label: 'Participant' },
  { value: 'evaluator', label: 'Evaluator' },
  { value: 'admin', label: 'Admin' },
]

function EntryLoginPage() {
  const navigate = useNavigate()
  const { signIn } = useEntryFlow()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState('participant')
  const [showPassword, setShowPassword] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [messageIsError, setMessageIsError] = useState(false)
  const [demoCredentials, setDemoCredentials] = useState(null)
  const [participantSummary, setParticipantSummary] = useState(null)
  const demoLogin = isDemoLoginRole(role)
  const participantDemoAuth = role === 'participant' && isParticipantDemoAuthEnabled()
  const loginAvailable = isEntryLoginAvailable(role)

  const handleRoleChange = async (event) => {
    const selectedRole = event.target.value
    setRole(selectedRole)
    setDemoCredentials(null)
    setMessage('')
    setMessageIsError(false)
    try {
      setDemoCredentials(await getDemoCredentials(selectedRole))
    } catch (error) {
      setMessage(error.message || 'Could not load local demo credentials.')
      setMessageIsError(true)
    }
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    setBusy(true)
    setMessage('')
    setMessageIsError(false)

    try {
      const session = await signIn({ username, password, role })
      if (session.user.role === 'evaluator') {
        navigate('/evaluator/dashboard', { replace: true })
        return
      }
      if (session.user.role === 'admin') {
        navigate('/admin', { replace: true })
        return
      }
      if (!session.user.acceptedTerms) {
        navigate('/brochure', { replace: true })
        return
      }
      if (!isDashboardEndpointConfigured()) {
        navigate('/participant/dashboard', { replace: true })
        return
      }
      try {
        const dashboard = await getParticipantDashboard(session.accessToken)
        const classified = classifyParticipantState({ dashboard })
        setParticipantSummary({ classified, dashboard })
      } catch (dashError) {
        const classified = classifyParticipantState({ error: dashError })
        setParticipantSummary({ classified, dashboard: null })
      }
    } catch (error) {
      setMessage(error.message || 'Could not sign in.')
      setMessageIsError(true)
    } finally {
      setBusy(false)
    }
  }

  const handleForgotPassword = async () => {
    setMessage('')
    setMessageIsError(false)
    const emailCandidate =
      typeof window !== 'undefined'
        ? (window.prompt('Enter your registered email address for password recovery:') || '').trim()
        : username.trim()
    if (!emailCandidate) return
    try {
      await requestParticipantPasswordReset(emailCandidate)
      setMessage('If the account is eligible, password recovery instructions will be sent by the authentication service.')
    } catch (error) {
      setMessage(error.message || 'Could not request a password reset.')
      setMessageIsError(true)
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-[#150A35] px-4 py-10 text-white sm:px-6">
      <div className="w-full max-w-md">
        <Link to="/" className="mb-8 inline-flex items-center gap-3" aria-label="SA-ZVERSE-AI sign in">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl border border-violet-300/30 bg-violet-300/[0.08]">
            <span className="h-2.5 w-2.5 rounded-full bg-violet-300" />
          </span>
          <span className="text-sm font-bold tracking-[0.17em]">
            SA-ZVERSE<span className="text-violet-300">-AI</span>
          </span>
        </Link>

        <section className="rounded-2xl border border-white/10 bg-[#1D1046] p-6 shadow-2xl sm:p-8">
          {participantSummary ? (
            <div className="space-y-5">
              <div className="flex h-12 w-12 items-center justify-center rounded-xl border border-violet-300/20 bg-violet-300/[0.08] text-violet-200">
                <CheckCircle2 size={22} aria-hidden="true" />
              </div>
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-violet-300">
                  {participantSummary.classified.statusLabel}
                </p>
                <h1 className="mt-2 text-2xl font-semibold tracking-tight text-white">
                  {participantSummary.classified.headline}
                </h1>
                <p className="mt-2 text-sm leading-6 text-slate-300">
                  {participantSummary.classified.description}
                </p>
              </div>
              {(participantSummary.dashboard?.team || participantSummary.dashboard?.project) && (
                <div className="space-y-2 rounded-xl border border-white/10 bg-[#150A35] p-4 text-sm">
                  {participantSummary.dashboard?.team?.teamName && (
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-slate-400">Team</span>
                      <span className="font-semibold text-white">
                        {participantSummary.dashboard.team.teamName}
                      </span>
                    </div>
                  )}
                  {participantSummary.dashboard?.project?.projectTitle && (
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-slate-400">Project</span>
                      <span className="font-semibold text-white">
                        {participantSummary.dashboard.project.projectTitle}
                      </span>
                    </div>
                  )}
                  {participantSummary.dashboard?.project && (
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-slate-400">Demo video</span>
                      <span className="font-semibold text-violet-200">
                        {getDemoVideoDisplayLabel(participantSummary.dashboard.project)}
                      </span>
                    </div>
                  )}
                </div>
              )}
              <div className="space-y-2.5">
                <button
                  type="button"
                  onClick={() =>
                    navigate(participantSummary.classified.primaryActionTo, { replace: true })
                  }
                  className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-violet-300 px-5 py-3 text-sm font-bold text-[#150A35] transition hover:bg-violet-200"
                >
                  {participantSummary.classified.primaryActionLabel}
                  <ArrowRight size={17} aria-hidden="true" />
                </button>
                {participantSummary.classified.kind !== PARTICIPANT_CASES.NOT_REGISTERED && (
                  <button
                    type="button"
                    onClick={() => navigate('/participant/dashboard', { replace: true })}
                    className="inline-flex min-h-10 w-full items-center justify-center rounded-xl border border-white/15 bg-transparent px-4 py-2 text-xs font-semibold text-slate-200 transition hover:border-violet-200/40 hover:text-white"
                  >
                    Go to Dashboard
                  </button>
                )}
              </div>
            </div>
          ) : (
            <>
          <div className="mb-6 flex h-12 w-12 items-center justify-center rounded-xl border border-violet-300/20 bg-violet-300/[0.08] text-violet-200">
            <LockKeyhole size={21} aria-hidden="true" />
          </div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-violet-300">
            Account access
          </p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight">Sign in to SA-ZVERSE-AI</h1>
          <p className="mt-2 text-sm leading-6 text-slate-400">
            {role === 'participant'
              ? 'Participant accounts continue through the official brochure and event rules.'
              : 'Sign in to open the selected role workspace.'}
          </p>

          {role === 'participant' && !loginAvailable && (
            <div className="mt-5 rounded-xl border border-amber-300/20 bg-amber-300/[0.07] p-3 text-sm leading-6 text-amber-100" role="status">
              Participant sign-in requires the authentication backend. New participants can create an account below.
            </div>
          )}
          {participantDemoAuth && (
            <div className="mt-5 rounded-xl border border-amber-300/20 bg-amber-300/[0.07] p-3 text-sm leading-6 text-amber-100" role="status">
              Development-only local participant accounts are stored in this browser&apos;s
              localStorage in plain text. Do not use a real password.
            </div>
          )}
          {role !== 'participant' && !demoLogin && !loginAvailable && (
            <div className="mt-5 rounded-xl border border-amber-300/20 bg-amber-300/[0.07] p-3 text-sm leading-6 text-amber-100" role="status">
              Authentication is unavailable until the official backend endpoint is supplied.
            </div>
          )}

          {demoLogin && demoCredentials && (
            <div className="mt-5 rounded-xl border border-violet-300/20 bg-violet-300/[0.06] p-3.5 text-sm text-violet-50" role="status">
              <p className="font-semibold">Local demo credentials · Development only</p>
              <p className="mt-2">Username: <code>{demoCredentials.username}</code></p>
              <p className="mt-1">Password: <code>{demoCredentials.password}</code></p>
              <p className="mt-2 text-xs leading-5 text-violet-100/70">
                These client-side demo credentials are not production authentication.
              </p>
            </div>
          )}

          <form className="mt-6 space-y-4" onSubmit={handleSubmit}>
            <div>
              <label htmlFor="entry-role" className="mb-1.5 block text-sm font-medium text-slate-200">
                Account type
              </label>
              <select
                id="entry-role"
                value={role}
                onChange={handleRoleChange}
                className="w-full rounded-xl border border-white/10 bg-[#150A35] px-3.5 py-3 text-sm text-white outline-none transition focus:border-violet-300/60 focus:ring-2 focus:ring-violet-300/15"
              >
                {roleOptions.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="entry-username" className="mb-1.5 block text-sm font-medium text-slate-200">
                {role === 'participant' ? 'Username' : 'Email address'}
              </label>
              <input
                id="entry-username"
                name="username"
                type={role === 'participant' ? 'text' : 'email'}
                autoComplete={role === 'participant' ? 'username' : 'email'}
                required
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                className="w-full rounded-xl border border-white/10 bg-[#150A35] px-3.5 py-3 text-sm text-white outline-none transition placeholder:text-slate-500 focus:border-violet-300/60 focus:ring-2 focus:ring-violet-300/15"
                placeholder={
                  role === 'participant'
                    ? 'Enter your username'
                    : 'Enter your email address'
                }
              />
            </div>

            <div>
              <label htmlFor="entry-password" className="mb-1.5 block text-sm font-medium text-slate-200">
                Password
              </label>
              <div className="relative">
                <input
                  id="entry-password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  className="w-full rounded-xl border border-white/10 bg-[#150A35] px-3.5 py-3 pr-12 text-sm text-white outline-none transition placeholder:text-slate-500 focus:border-violet-300/60 focus:ring-2 focus:ring-violet-300/15"
                  placeholder="Enter your password"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((visible) => !visible)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  className="absolute inset-y-0 right-0 inline-flex w-11 items-center justify-center text-slate-400 transition hover:text-violet-200"
                >
                  {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>
            </div>

            {role === 'participant' && (
              <div className="flex items-center justify-between gap-3">
                <Link
                  to="/participant/signup"
                  className="inline-flex items-center gap-1 text-sm font-medium text-violet-200 transition hover:text-white"
                >
                  Create Participant Account <ArrowUpRight size={14} aria-hidden="true" />
                </Link>
                <button
                  type="button"
                  onClick={handleForgotPassword}
                  className="text-sm font-medium text-violet-200 underline-offset-4 transition hover:text-white hover:underline"
                >
                  Forgot Password?
                </button>
              </div>
            )}

            {message && (
              <p
                className={`rounded-xl border px-3.5 py-3 text-sm leading-6 ${
                  messageIsError
                    ? 'border-rose-300/20 bg-rose-300/[0.06] text-rose-100'
                    : 'border-emerald-300/20 bg-emerald-300/[0.06] text-emerald-100'
                }`}
                role={messageIsError ? 'alert' : 'status'}
              >
                {message}
              </p>
            )}

            <button
              type="submit"
              disabled={busy || !loginAvailable}
              className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-violet-300 px-5 py-3 text-sm font-bold text-[#150A35] transition hover:bg-violet-200 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <ShieldCheck size={17} aria-hidden="true" />
              {busy ? 'Signing in…' : 'Sign In'}
            </button>
          </form>

          <p className="mt-5 text-xs leading-5 text-slate-500">
            {demoLogin
              ? 'Admin and Evaluator demo sign-in is local to development and is not production-secure.'
              : participantDemoAuth
                ? 'Local participant demo authentication is available only in development and is not securely stored.'
              : 'Participant authentication is verified by the configured service. This page does not store your password.'}
          </p>
            </>
          )}
        </section>
      </div>
    </main>
  )
}

export default EntryLoginPage
