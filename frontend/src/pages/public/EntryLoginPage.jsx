import PolicyLinks from '../../components/PolicyLinks'
import { useState } from 'react'
import { ArrowRight, CheckCircle2, Eye, EyeOff, ShieldCheck } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import AuthSplitIllustration from '../../components/AuthSplitIllustration.jsx'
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
    <main className="flex min-h-screen items-center justify-center bg-[#F5F7FC] px-4 py-8 text-[#150A35] [color-scheme:light] sm:px-6 lg:px-10">
      <div className="grid w-full max-w-5xl overflow-hidden rounded-[28px] border border-[#E5DCFF] bg-white p-3 shadow-[0_24px_60px_-15px_rgba(21,10,53,0.12)] sm:p-4 lg:grid-cols-12 lg:gap-4">
        <section className="flex flex-col justify-between p-5 sm:p-8 lg:col-span-6 lg:p-10">
          <div>
            <Link to="/" className="mb-10 inline-flex items-center gap-2.5" aria-label="SA-ZVERSE-AI sign in">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-[#7C4DFF] to-[#A577FF] text-white shadow-[0_6px_14px_rgba(124,77,255,0.3)]">
                <span className="h-2 w-2 rounded-full bg-white" />
              </span>
              <span className="text-sm font-bold tracking-[0.14em] text-[#150A35]">
                SA-ZVERSE<span className="text-[#7C4DFF]">-AI</span>
              </span>
            </Link>

            {participantSummary ? (
              <div className="space-y-5">
                <div className="flex h-12 w-12 items-center justify-center rounded-xl border border-[#DDD1FF] bg-[#F5F2FF] text-[#7C4DFF]">
                  <CheckCircle2 size={22} aria-hidden="true" />
                </div>
                <div>
                  <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[#7C4DFF]">
                    {participantSummary.classified.statusLabel}
                  </p>
                  <h1 className="mt-2 text-2xl font-bold tracking-tight text-[#150A35]">
                    {participantSummary.classified.headline}
                  </h1>
                  <p className="mt-2 text-sm leading-6 text-[#5B527A]">
                    {participantSummary.classified.description}
                  </p>
                </div>

                {(participantSummary.dashboard?.team || participantSummary.dashboard?.project) && (
                  <div className="space-y-2 rounded-xl border border-[#E5DCFF] bg-[#F5F7FC] p-4 text-sm">
                    {participantSummary.dashboard?.team?.teamName && (
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[#6B628A]">Team</span>
                        <span className="font-semibold text-[#150A35]">
                          {participantSummary.dashboard.team.teamName}
                        </span>
                      </div>
                    )}
                    {participantSummary.dashboard?.project?.projectTitle && (
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[#6B628A]">Project</span>
                        <span className="font-semibold text-[#150A35]">
                          {participantSummary.dashboard.project.projectTitle}
                        </span>
                      </div>
                    )}
                    {participantSummary.dashboard?.project && (
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[#6B628A]">Demo video</span>
                        <span className="font-semibold text-[#7C4DFF]">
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
                    className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#7C4DFF] to-[#A577FF] px-5 py-3 text-sm font-semibold text-white shadow-[0_10px_24px_-6px_rgba(124,77,255,0.5)] transition hover:brightness-105"
                  >
                    {participantSummary.classified.primaryActionLabel}
                    <ArrowRight size={17} aria-hidden="true" />
                  </button>
                  {participantSummary.classified.kind !== PARTICIPANT_CASES.NOT_REGISTERED && (
                    <button
                      type="button"
                      onClick={() => navigate('/participant/dashboard', { replace: true })}
                      className="inline-flex min-h-10 w-full items-center justify-center rounded-xl border border-[#DDD1FF] bg-white px-4 py-2 text-xs font-semibold text-[#150A35] transition hover:bg-[#F5F2FF]"
                    >
                      Go to Dashboard
                    </button>
                  )}
                </div>
              </div>
            ) : (
              <>
                <h1 className="text-3xl font-bold leading-tight tracking-tight text-[#150A35] sm:text-4xl">
                  Welcome Back
                </h1>
                <p className="mt-2 text-sm leading-6 text-[#6B628A]">
                  {role === 'participant'
                    ? 'Sign in to SA-ZVERSE-AI and continue through the official event portal.'
                    : 'Sign in to open the selected role workspace.'}
                </p>

                {role === 'participant' && !loginAvailable && (
                  <div className="mt-4 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs leading-5 text-amber-900" role="status">
                    Participant sign-in requires the authentication backend. New participants can create an account below.
                  </div>
                )}
                {participantDemoAuth && (
                  <div className="mt-4 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs leading-5 text-amber-900" role="status">
                    Development-only local participant accounts are stored in this browser&apos;s
                    localStorage in plain text. Do not use a real password.
                  </div>
                )}
                {role !== 'participant' && !demoLogin && !loginAvailable && (
                  <div className="mt-4 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs leading-5 text-amber-900" role="status">
                    Authentication is unavailable until the official backend endpoint is supplied.
                  </div>
                )}

                {demoLogin && demoCredentials && (
                  <div className="mt-4 rounded-xl border border-[#DDD1FF] bg-[#F5F2FF] p-3.5 text-xs text-[#150A35]" role="status">
                    <p className="font-semibold text-[#7C4DFF]">Local demo credentials · Development only</p>
                    <p className="mt-1.5">Username: <code className="font-semibold">{demoCredentials.username}</code></p>
                    <p className="mt-0.5">Password: <code className="font-semibold">{demoCredentials.password}</code></p>
                  </div>
                )}

                <form className="mt-7 space-y-4" onSubmit={handleSubmit}>
                  <div>
                    <label htmlFor="entry-role" className="mb-1.5 block text-xs font-semibold uppercase tracking-[0.08em] text-[#5B527A]">
                      Account type
                    </label>
                    <select
                      id="entry-role"
                      value={role}
                      onChange={handleRoleChange}
                      className="w-full rounded-xl border border-[#E2DCF2] bg-[#F5F7FC] px-3.5 py-3 text-sm font-medium text-[#150A35] outline-none transition focus:border-[#7C4DFF] focus:bg-white focus:ring-2 focus:ring-[#A577FF]/25"
                    >
                      {roleOptions.map((option) => (
                        <option key={option.value} value={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label htmlFor="entry-username" className="mb-1.5 block text-xs font-semibold uppercase tracking-[0.08em] text-[#5B527A]">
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
                      className="w-full rounded-xl border border-[#E2DCF2] bg-[#F5F7FC] px-3.5 py-3 text-sm text-[#150A35] outline-none transition placeholder:text-[#968DB3] focus:border-[#7C4DFF] focus:bg-white focus:ring-2 focus:ring-[#A577FF]/25"
                      placeholder={
                        role === 'participant'
                          ? 'Enter your username'
                          : 'Enter your email address'
                      }
                    />
                  </div>

                  <div>
                    <label htmlFor="entry-password" className="mb-1.5 block text-xs font-semibold uppercase tracking-[0.08em] text-[#5B527A]">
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
                        className="w-full rounded-xl border border-[#E2DCF2] bg-[#F5F7FC] px-3.5 py-3 pr-11 text-sm text-[#150A35] outline-none transition placeholder:text-[#968DB3] focus:border-[#7C4DFF] focus:bg-white focus:ring-2 focus:ring-[#A577FF]/25"
                        placeholder="Enter your password"
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword((visible) => !visible)}
                        aria-label={showPassword ? 'Hide password' : 'Show password'}
                        className="absolute inset-y-0 right-0 inline-flex w-11 items-center justify-center text-[#7A7099] transition hover:text-[#7C4DFF]"
                      >
                        {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                      </button>
                    </div>
                  </div>

                  {role === 'participant' && (
                    <div className="flex items-center justify-end">
                      <button
                        type="button"
                        onClick={handleForgotPassword}
                        className="text-xs font-semibold text-[#6B628A] underline-offset-4 transition hover:text-[#7C4DFF] hover:underline"
                      >
                        Forgot Password?
                      </button>
                    </div>
                  )}

                  {message && (
                    <p
                      className={`rounded-xl border px-3.5 py-3 text-sm leading-6 ${
                        messageIsError
                          ? 'border-rose-200 bg-rose-50 text-rose-800'
                          : 'border-emerald-200 bg-emerald-50 text-emerald-800'
                      }`}
                      role={messageIsError ? 'alert' : 'status'}
                    >
                      {message}
                    </p>
                  )}

                  <button
                    type="submit"
                    disabled={busy || !loginAvailable}
                    className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#7C4DFF] to-[#A577FF] px-6 py-3 text-sm font-semibold text-white shadow-[0_10px_24px_-6px_rgba(124,77,255,0.55)] transition hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    <ShieldCheck size={17} aria-hidden="true" />
                    {busy ? 'Signing in…' : 'Sign In'}
                  </button>
                </form>
              </>
            )}
          </div>

          <div className="mt-8 space-y-2 pt-4">
            {!participantSummary && role === 'participant' && (
              <p className="text-sm text-[#6B628A]">
                Don&apos;t have an account?{' '}
                <Link
                  to="/participant/signup"
                  className="font-semibold text-[#7C4DFF] underline-offset-4 transition hover:text-[#5B2EDB] hover:underline"
                >
                  Sign Up
                </Link>
              </p>
            )}
            <p className="text-xs leading-5 text-[#8A81A6]">
              {demoLogin
                ? 'Admin and Evaluator demo sign-in is local to development.'
                : participantDemoAuth
                  ? 'Local participant demo authentication is available only in development.'
                  : 'Sign in to SA-ZVERSE-AI. Authentication is verified by the configured service.'}
            </p>
          </div>
          <footer className="mt-5 space-y-3 text-sm leading-6 text-[#514377]">
            <p>SA-ZVERSE-AI is a student AI agent hackathon. Teams submit demo links. The SA-ZVERSE-AI Drive Integration copies videos to the organizer’s Google Drive for judging.</p>
            <PolicyLinks />
          </footer>
        </section>

        <aside className="hidden lg:col-span-6 lg:block">
          <AuthSplitIllustration subtitle="Verified Portal Access" />
        </aside>
      </div>
    </main>
  )
}

export default EntryLoginPage
