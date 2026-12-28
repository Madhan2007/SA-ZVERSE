import { useEffect, useState } from 'react'
import { ArrowLeft, Eye, EyeOff, UserPlus } from 'lucide-react'
import { Link } from 'react-router-dom'
import {
  checkParticipantUsernameAvailability,
  isParticipantDemoAuthEnabled,
  isParticipantSignupConfigured,
  registerParticipantAccount,
} from '../../services/entryService'

const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/
const usernamePattern = /^[A-Za-z0-9._-]{3,30}$/
const strongPasswordPattern = /^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).{8,}$/

function validateAccount({ fullName, email, username, password, confirmPassword }) {
  const errors = {}
  if (!fullName.trim()) errors.fullName = 'Enter your full name.'
  if (!email.trim()) errors.email = 'Enter your email address.'
  else if (!emailPattern.test(email.trim())) errors.email = 'Enter a valid email address.'
  if (!username.trim()) errors.username = 'Choose a username.'
  else if (!usernamePattern.test(username.trim())) {
    errors.username =
      'Use 3–30 characters: letters, numbers, dots, underscores, or hyphens.'
  }
  if (!password) errors.password = 'Create a password.'
  else if (!strongPasswordPattern.test(password)) {
    errors.password = 'Use at least 8 characters with an uppercase letter, lowercase letter, and number.'
  }
  if (!confirmPassword) errors.confirmPassword = 'Confirm your password.'
  else if (password !== confirmPassword) errors.confirmPassword = 'Passwords do not match.'
  return errors
}

function ParticipantSignUpPage() {
  const [form, setForm] = useState({
    fullName: '',
    email: '',
    username: '',
    password: '',
    confirmPassword: '',
  })
  const [errors, setErrors] = useState({})
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirmPassword, setShowConfirmPassword] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState('')
  const [created, setCreated] = useState(false)
  const [createdMode, setCreatedMode] = useState('')
  const [usernameStatus, setUsernameStatus] = useState({ state: 'idle', message: '' })
  const participantDemoAuth = isParticipantDemoAuthEnabled()
  const signupConfigured = isParticipantSignupConfigured()

  useEffect(() => {
    const cleaned = form.username.trim()
    if (!cleaned || !usernamePattern.test(cleaned) || participantDemoAuth) {
      setUsernameStatus({ state: 'idle', message: '' })
      return undefined
    }
    const controller = new AbortController()
    const timer = setTimeout(() => {
      setUsernameStatus({ state: 'checking', message: 'Checking username availability…' })
      checkParticipantUsernameAvailability(cleaned, { signal: controller.signal })
        .then((res) => {
          if (controller.signal.aborted) return
          setUsernameStatus({
            state: res.available ? 'available' : 'taken',
            message: res.available ? 'Username is available' : 'Username is not available',
          })
        })
        .catch(() => {
          if (controller.signal.aborted) return
          setUsernameStatus({ state: 'idle', message: '' })
        })
    }, 350)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [form.username, participantDemoAuth])

  const updateField = (field, value) => {
    const updatedForm = { ...form, [field]: value }
    setForm(updatedForm)
    setErrors((current) => ({
      ...current,
      [field]: undefined,
      ...(field === 'password' || field === 'confirmPassword'
        ? {
            confirmPassword:
              updatedForm.confirmPassword &&
              updatedForm.password !== updatedForm.confirmPassword
                ? 'Passwords do not match.'
                : undefined,
          }
        : {}),
    }))
    setSubmitError('')
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    const nextErrors = validateAccount(form)
    setErrors(nextErrors)
    setSubmitError('')

    if (Object.keys(nextErrors).length > 0) return
    if (usernameStatus.state === 'taken') {
      setErrors((current) => ({ ...current, username: 'Username is not available.' }))
      return
    }

    setIsSubmitting(true)
    try {
      const result = await registerParticipantAccount(form)
      setCreatedMode(result.mode)
      setCreated(true)
      setForm({
        fullName: '',
        email: '',
        username: '',
        password: '',
        confirmPassword: '',
      })
    } catch (error) {
      setSubmitError(error instanceof Error ? error.message : 'Could not create the account.')
    } finally {
      setIsSubmitting(false)
    }
  }

  const inputClass =
    'w-full rounded-xl border border-white/10 bg-[#150A35] px-3.5 py-3 text-sm text-white outline-none transition placeholder:text-slate-500 focus:border-violet-300/60 focus:ring-2 focus:ring-violet-300/15'
  const fieldErrorClass = 'mt-1.5 text-sm text-rose-200'

  return (
    <main className="flex min-h-screen items-center justify-center bg-[#150A35] px-4 py-10 text-white sm:px-6">
      <div className="w-full max-w-lg">
        <Link to="/" className="mb-8 inline-flex items-center gap-3" aria-label="Back to sign in">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl border border-violet-300/30 bg-violet-300/[0.08]">
            <span className="h-2.5 w-2.5 rounded-full bg-violet-300" />
          </span>
          <span className="text-sm font-bold tracking-[0.17em]">
            SA-ZVERSE<span className="text-violet-300">-AI</span>
          </span>
        </Link>

        <section className="rounded-2xl border border-white/10 bg-[#1D1046] p-6 shadow-2xl sm:p-8">
          <div className="mb-6 flex h-12 w-12 items-center justify-center rounded-xl border border-violet-300/20 bg-violet-300/[0.08] text-violet-200">
            <UserPlus size={21} aria-hidden="true" />
          </div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-violet-300">
            Participant access
          </p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight">Create Participant Account</h1>
          <p className="mt-2 text-sm leading-6 text-slate-400">
            Create an account to sign in and continue through the official event documents.
          </p>

          {participantDemoAuth && (
            <p
              className="mt-5 rounded-xl border border-amber-300/20 bg-amber-300/[0.07] p-3 text-sm leading-6 text-amber-100"
              role="status"
            >
              Development-only local accounts are stored in this browser&apos;s localStorage in
              plain text and are not secure. Do not use a real password.
            </p>
          )}

          {!participantDemoAuth && !signupConfigured && (
            <p
              className="mt-5 rounded-xl border border-amber-300/20 bg-amber-300/[0.07] p-3 text-sm leading-6 text-amber-100"
              role="status"
            >
              Account creation is not connected yet. Submitting will not save an account until the
              participant authentication service is configured.
            </p>
          )}

          {created ? (
            <div className="mt-6 space-y-5">
              <p
                className="rounded-xl border border-emerald-300/20 bg-emerald-300/[0.06] p-4 text-sm leading-6 text-emerald-100"
                role="status"
              >
                {createdMode === 'demo'
                  ? 'Your local development participant account was created and stored in this browser. It is not securely stored. Sign in to continue.'
                  : 'Your account was created by the participant authentication service. Sign in to continue.'}
              </p>
              <Link
                to="/"
                className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-violet-300 px-5 py-3 text-sm font-bold text-[#150A35] transition hover:bg-violet-200"
              >
                <ArrowLeft size={17} aria-hidden="true" />
                Return to Login
              </Link>
            </div>
          ) : (
            <form noValidate onSubmit={handleSubmit} className="mt-6 space-y-4">
              <div>
                <label htmlFor="signup-full-name" className="mb-1.5 block text-sm font-medium text-slate-200">
                  Full Name
                </label>
                <input
                  id="signup-full-name"
                  name="fullName"
                  autoComplete="name"
                  required
                  value={form.fullName}
                  onChange={(event) => updateField('fullName', event.target.value)}
                  aria-invalid={Boolean(errors.fullName)}
                  aria-describedby={errors.fullName ? 'signup-full-name-error' : undefined}
                  className={inputClass}
                  placeholder="Enter your full name"
                />
                {errors.fullName && <p id="signup-full-name-error" className={fieldErrorClass}>{errors.fullName}</p>}
              </div>

              <div>
                <label htmlFor="signup-email" className="mb-1.5 block text-sm font-medium text-slate-200">
                  Email Address
                </label>
                <input
                  id="signup-email"
                  name="email"
                  type="email"
                  autoComplete="email"
                  required
                  value={form.email}
                  onChange={(event) => updateField('email', event.target.value)}
                  aria-invalid={Boolean(errors.email)}
                  aria-describedby={errors.email ? 'signup-email-error' : undefined}
                  className={inputClass}
                  placeholder="name@example.com"
                />
                {errors.email && <p id="signup-email-error" className={fieldErrorClass}>{errors.email}</p>}
              </div>

              <div>
                <label htmlFor="signup-username" className="mb-1.5 block text-sm font-medium text-slate-200">
                  Username
                </label>
                <input
                  id="signup-username"
                  name="username"
                  autoComplete="username"
                  required
                  value={form.username}
                  onChange={(event) => updateField('username', event.target.value)}
                  aria-invalid={Boolean(errors.username)}
                  aria-describedby={errors.username ? 'signup-username-error' : undefined}
                  className={inputClass}
                  placeholder="Choose a username"
                />
                {errors.username && <p id="signup-username-error" className={fieldErrorClass}>{errors.username}</p>}
                {!errors.username && usernameStatus.state !== 'idle' && (
                  <p
                    role="status"
                    className={`mt-1.5 text-sm ${
                      usernameStatus.state === 'available'
                        ? 'text-emerald-300'
                        : usernameStatus.state === 'taken'
                          ? 'text-rose-200'
                          : 'text-slate-400'
                    }`}
                  >
                    {usernameStatus.message}
                  </p>
                )}
              </div>

              <div>
                <label htmlFor="signup-password" className="mb-1.5 block text-sm font-medium text-slate-200">
                  Password
                </label>
                <div className="relative">
                  <input
                    id="signup-password"
                    name="password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete="new-password"
                    required
                    value={form.password}
                    onChange={(event) => updateField('password', event.target.value)}
                    aria-invalid={Boolean(errors.password)}
                    aria-describedby={errors.password ? 'signup-password-error' : 'signup-password-help'}
                    className={`${inputClass} pr-12`}
                    placeholder="Create a password"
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
                {errors.password ? (
                  <p id="signup-password-error" className={fieldErrorClass}>{errors.password}</p>
                ) : (
                  <p id="signup-password-help" className="mt-1.5 text-xs leading-5 text-slate-500">
                    At least 8 characters, including uppercase, lowercase, and a number.
                  </p>
                )}
              </div>

              <div>
                <label htmlFor="signup-confirm-password" className="mb-1.5 block text-sm font-medium text-slate-200">
                  Confirm Password
                </label>
                <div className="relative">
                  <input
                    id="signup-confirm-password"
                    name="confirmPassword"
                    type={showConfirmPassword ? 'text' : 'password'}
                    autoComplete="new-password"
                    required
                    value={form.confirmPassword}
                    onChange={(event) => updateField('confirmPassword', event.target.value)}
                    aria-invalid={Boolean(errors.confirmPassword)}
                    aria-describedby={errors.confirmPassword ? 'signup-confirm-password-error' : undefined}
                    className={`${inputClass} pr-12`}
                    placeholder="Re-enter your password"
                  />
                  <button
                    type="button"
                    onClick={() => setShowConfirmPassword((visible) => !visible)}
                    aria-label={showConfirmPassword ? 'Hide confirm password' : 'Show confirm password'}
                    className="absolute inset-y-0 right-0 inline-flex w-11 items-center justify-center text-slate-400 transition hover:text-violet-200"
                  >
                    {showConfirmPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                  </button>
                </div>
                {errors.confirmPassword && (
                  <p id="signup-confirm-password-error" className={fieldErrorClass}>{errors.confirmPassword}</p>
                )}
              </div>

              {submitError && (
                <p
                  className="rounded-xl border border-rose-300/20 bg-rose-300/[0.06] px-3.5 py-3 text-sm leading-6 text-rose-100"
                  role="alert"
                >
                  {submitError}
                </p>
              )}

              <button
                type="submit"
                disabled={isSubmitting}
                className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-violet-300 px-5 py-3 text-sm font-bold text-[#150A35] transition hover:bg-violet-200 disabled:cursor-wait disabled:opacity-60"
              >
                <UserPlus size={17} aria-hidden="true" />
                {isSubmitting ? 'Creating account…' : 'Create Participant Account'}
              </button>
            </form>
          )}

          {!created && (
            <p className="mt-5 text-center text-sm text-slate-400">
              Already have an account?{' '}
              <Link to="/" className="font-semibold text-violet-200 transition hover:text-white">
                Return to Login
              </Link>
            </p>
          )}
        </section>
      </div>
    </main>
  )
}

export default ParticipantSignUpPage
