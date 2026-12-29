import PolicyLinks from '../../components/PolicyLinks'
import { useEffect, useState } from 'react'
import { ArrowLeft, Eye, EyeOff, UserPlus } from 'lucide-react'
import { Link } from 'react-router-dom'
import AuthSplitIllustration from '../../components/AuthSplitIllustration.jsx'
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
    'w-full rounded-xl border border-[#E2DCF2] bg-[#F5F7FC] px-3.5 py-2.5 text-sm text-[#150A35] outline-none transition placeholder:text-[#968DB3] focus:border-[#7C4DFF] focus:bg-white focus:ring-2 focus:ring-[#A577FF]/25'
  const fieldErrorClass = 'mt-1 text-xs font-medium text-rose-600'

  return (
    <main className="flex min-h-screen items-center justify-center bg-[#F5F7FC] px-4 py-8 text-[#150A35] [color-scheme:light] sm:px-6 lg:px-10">
      <div className="grid w-full max-w-5xl overflow-hidden rounded-[28px] border border-[#E5DCFF] bg-white p-3 shadow-[0_24px_60px_-15px_rgba(21,10,53,0.12)] sm:p-4 lg:grid-cols-12 lg:gap-4">
        <section className="flex flex-col justify-between p-5 sm:p-8 lg:col-span-6 lg:p-10">
          <div>
            <Link to="/" className="mb-8 inline-flex items-center gap-2.5" aria-label="Back to sign in">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-[#7C4DFF] to-[#A577FF] text-white shadow-[0_6px_14px_rgba(124,77,255,0.3)]">
                <span className="h-2 w-2 rounded-full bg-white" />
              </span>
              <span className="text-sm font-bold tracking-[0.14em] text-[#150A35]">
                SA-ZVERSE<span className="text-[#7C4DFF]">-AI</span>
              </span>
            </Link>

            <h1 className="text-3xl font-bold leading-tight tracking-tight text-[#150A35]">
              Create Account
            </h1>
            <p className="mt-1.5 text-sm leading-6 text-[#6B628A]">
              Create a participant account to continue through the official event portal.
            </p>

            {participantDemoAuth && (
              <p
                className="mt-4 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs leading-5 text-amber-900"
                role="status"
              >
                Development-only local accounts are stored in this browser&apos;s localStorage in
                plain text and are not secure. Do not use a real password.
              </p>
            )}

            {!participantDemoAuth && !signupConfigured && (
              <p
                className="mt-4 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs leading-5 text-amber-900"
                role="status"
              >
                Account creation is not connected yet. Submitting will not save an account until the
                participant authentication service is configured.
              </p>
            )}

            {created ? (
              <div className="mt-6 space-y-5">
                <p
                  className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm leading-6 text-emerald-800"
                  role="status"
                >
                  {createdMode === 'demo'
                    ? 'Your local development participant account was created and stored in this browser. It is not securely stored. Sign in to continue.'
                    : 'Your account was created by the participant authentication service. Sign in to continue.'}
                </p>
                <Link
                  to="/"
                  className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#7C4DFF] to-[#A577FF] px-5 py-3 text-sm font-semibold text-white shadow-[0_10px_24px_-6px_rgba(124,77,255,0.55)] transition hover:brightness-105"
                >
                  <ArrowLeft size={17} aria-hidden="true" />
                  Return to Login
                </Link>
              </div>
            ) : (
              <form noValidate onSubmit={handleSubmit} className="mt-6 space-y-3.5">
                <div>
                  <label htmlFor="signup-full-name" className="mb-1 block text-xs font-semibold uppercase tracking-[0.08em] text-[#5B527A]">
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
                  <label htmlFor="signup-email" className="mb-1 block text-xs font-semibold uppercase tracking-[0.08em] text-[#5B527A]">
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
                  <label htmlFor="signup-username" className="mb-1 block text-xs font-semibold uppercase tracking-[0.08em] text-[#5B527A]">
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
                      className={`mt-1 text-xs font-medium ${
                        usernameStatus.state === 'available'
                          ? 'text-emerald-600'
                          : usernameStatus.state === 'taken'
                            ? 'text-rose-600'
                            : 'text-[#6B628A]'
                      }`}
                    >
                      {usernameStatus.message}
                    </p>
                  )}
                </div>

                <div>
                  <label htmlFor="signup-password" className="mb-1 block text-xs font-semibold uppercase tracking-[0.08em] text-[#5B527A]">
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
                      className={`${inputClass} pr-11`}
                      placeholder="Create a password"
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
                  {errors.password ? (
                    <p id="signup-password-error" className={fieldErrorClass}>{errors.password}</p>
                  ) : (
                    <p id="signup-password-help" className="mt-1 text-xs leading-5 text-[#8A81A6]">
                      At least 8 characters, including uppercase, lowercase, and a number.
                    </p>
                  )}
                </div>

                <div>
                  <label htmlFor="signup-confirm-password" className="mb-1 block text-xs font-semibold uppercase tracking-[0.08em] text-[#5B527A]">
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
                      className={`${inputClass} pr-11`}
                      placeholder="Re-enter your password"
                    />
                    <button
                      type="button"
                      onClick={() => setShowConfirmPassword((visible) => !visible)}
                      aria-label={showConfirmPassword ? 'Hide confirm password' : 'Show confirm password'}
                      className="absolute inset-y-0 right-0 inline-flex w-11 items-center justify-center text-[#7A7099] transition hover:text-[#7C4DFF]"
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
                    className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-3 text-sm leading-6 text-rose-800"
                    role="alert"
                  >
                    {submitError}
                  </p>
                )}

                <button
                  type="submit"
                  disabled={isSubmitting}
                  className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#7C4DFF] to-[#A577FF] px-5 py-3 text-sm font-semibold text-white shadow-[0_10px_24px_-6px_rgba(124,77,255,0.55)] transition hover:brightness-105 disabled:cursor-wait disabled:opacity-60"
                >
                  <UserPlus size={17} aria-hidden="true" />
                  {isSubmitting ? 'Creating account…' : 'Create Participant Account'}
                </button>
              </form>
            )}
          </div>

          {!created && (
            <p className="mt-6 pt-3 text-sm text-[#6B628A]">
              Already have an account?{' '}
              <Link to="/" className="font-semibold text-[#7C4DFF] underline-offset-4 transition hover:text-[#5B2EDB] hover:underline">
                Sign In
              </Link>
            </p>
          )}
          <footer className="mt-5 space-y-3 text-sm leading-6 text-[#514377]">
            <p>SA-ZVERSE-AI is a student AI agent hackathon. Teams submit demo links. The SA-ZVERSE-AI Drive Integration copies videos to the organizer’s Google Drive for judging.</p>
            <PolicyLinks />
          </footer>
        </section>

        <aside className="hidden lg:col-span-6 lg:block">
          <AuthSplitIllustration subtitle="Participant Registration" />
        </aside>
      </div>
    </main>
  )
}

export default ParticipantSignUpPage
