import { DEPARTMENTS, departmentCode } from '../../utils/departments.js'
import { useEffect, useState } from 'react'
import { ArrowLeft, ArrowRight, Users } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import FormField, { formControlClass } from '../../components/participant/FormField.jsx'
import RegistrationShell from '../../components/participant/RegistrationShell.jsx'
import useParticipantRegistration from '../../components/participant/useParticipantRegistration.js'
import { useEntryFlow } from '../../context/useEntryFlow.js'
import {
  checkTeamName,
  getParticipantDashboard,
  isDashboardEndpointConfigured,
} from '../../services/participantService.js'

const MAX_TEAM_SIZE = 2
const MAX_ADDITIONAL_MEMBERS = MAX_TEAM_SIZE - 1
const emptyMember = () => ({ name: '', email: '', phone: '' })
const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/

function isValidPhone(value) {
  const digits = value.replace(/\D/g, '')
  return /^\+?[0-9\s().-]+$/.test(value) && digits.length >= 7 && digits.length <= 15
}

function validateTeam(team) {
  const errors = {}
  const teamSize = Number(team.teamSize)
  const leaderEmail = team.leaderEmail.trim().toLowerCase()

  if (!team.teamName.trim()) errors.teamName = 'Enter a team name.'
  if (!Number.isSafeInteger(teamSize) || teamSize < 1 || teamSize > MAX_TEAM_SIZE) {
    errors.teamSize = 'Team size must be 1 or 2 (maximum 2 participants, including the leader).'
  }
  if ((team.members || []).length > MAX_ADDITIONAL_MEMBERS) {
    errors.teamSize = 'Maximum team size is 2 participants (1 leader + 1 member).'
  }
  if (!team.collegeName.trim()) errors.collegeName = 'Enter your college name.'
  if (!departmentCode(team.department)) errors.department = 'Select your department.'
  if (!team.leaderName.trim()) errors.leaderName = 'Enter the team leader name.'
  if (!emailPattern.test(team.leaderEmail.trim())) {
    errors.leaderEmail = 'Enter a valid email address.'
  }
  if (!isValidPhone(team.leaderPhone.trim())) {
    errors.leaderPhone = 'Enter a valid phone number, including country code if needed.'
  }

  if (Number.isSafeInteger(teamSize) && teamSize >= 1 && teamSize <= MAX_TEAM_SIZE) {
    for (let index = 0; index < teamSize - 1; index += 1) {
      const member = team.members[index] || emptyMember()
      const memberEmail = member.email.trim().toLowerCase()
      if (!member.name.trim()) errors[`members.${index}.name`] = 'Enter this member’s name.'
      if (!emailPattern.test(member.email.trim())) {
        errors[`members.${index}.email`] = 'Enter a valid email address.'
      } else if (leaderEmail && memberEmail === leaderEmail) {
        errors[`members.${index}.email`] =
          'The team leader is already included and cannot be added again as a member.'
      }
      if (!isValidPhone(member.phone.trim())) {
        errors[`members.${index}.phone`] = 'Enter a valid phone number.'
      }
    }
  }

  return errors
}

function TeamDetailsPage() {
  const navigate = useNavigate()
  const { session } = useEntryFlow()
  const { teamDetails, setTeamDetails, setTeamDetailsComplete } = useParticipantRegistration()
  const [errors, setErrors] = useState({})
  const [checkingExisting, setCheckingExisting] = useState(
    () => Boolean(session?.accessToken && isDashboardEndpointConfigured()),
  )
  const [existingTeamName, setExistingTeamName] = useState('')

  const [nameCheck, setNameCheck] = useState(null)
  const name = teamDetails.teamName.trim().replace(/\s+/g, ' ')
  const checked = nameCheck?.name === name ? nameCheck : null
  const nameError = errors.teamName || checked?.error

  useEffect(() => {
    if (!name || !session?.accessToken || checkingExisting) return undefined
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      try {
        const result = await checkTeamName(name, session.accessToken, controller.signal)
        if (!controller.signal.aborted) {
          setNameCheck({ name, error: result.available ? '' : result.message })
        }
      } catch {
        if (!controller.signal.aborted) setNameCheck({ name, retry: true })
      }
    }, 450)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [name, session?.accessToken, checkingExisting])
  useEffect(() => {
    if (!session?.accessToken || !isDashboardEndpointConfigured()) {
      return undefined
    }
    let active = true
    getParticipantDashboard(session.accessToken)
      .then((dashboard) => {
        if (!active) return
        if (dashboard?.team || dashboard?.teamId) {
          setExistingTeamName(dashboard?.team?.teamName || 'your existing team')
          navigate('/participant/dashboard', { replace: true })
          return
        }
        setCheckingExisting(false)
      })
      .catch(() => {
        if (!active) return
        setCheckingExisting(false)
      })
    return () => {
      active = false
    }
  }, [navigate, session?.accessToken])

  const updateTeamField = (field, value) => {
    setTeamDetails((current) => ({ ...current, [field]: value }))
    setTeamDetailsComplete(false)
    setErrors((current) => ({ ...current, [field]: undefined }))
  }

  const updateTeamSize = (value) => {
    const parsedSize = Number(value)
    const sizeError =
      value !== '' && (!Number.isSafeInteger(parsedSize) || parsedSize < 1 || parsedSize > MAX_TEAM_SIZE)
        ? 'Team size must be 1 or 2 (maximum 2 participants, including the leader).'
        : undefined

    setTeamDetails((current) => {
      const size = Number(value)
      const next = { ...current, teamSize: value }

      if (value === '' || !Number.isSafeInteger(size) || size < 1) return next

      const memberCount = Math.min(size - 1, MAX_ADDITIONAL_MEMBERS)
      const members = current.members.slice(0, memberCount)
      while (members.length < memberCount) members.push(emptyMember())
      return { ...next, members }
    })
    setTeamDetailsComplete(false)
    setErrors((current) => ({ ...current, teamSize: sizeError }))
  }

  const updateMember = (index, field, value) => {
    setTeamDetails((current) => ({
      ...current,
      members: current.members.map((member, memberIndex) =>
        memberIndex === index ? { ...member, [field]: value } : member,
      ),
    }))
    setTeamDetailsComplete(false)
    setErrors((current) => ({ ...current, [`members.${index}.${field}`]: undefined }))
  }

  const handleSubmit = (event) => {
    event.preventDefault()
    const nextErrors = validateTeam(teamDetails)
    if (checked?.error) nextErrors.teamName = checked.error
    if (name && !checked && session?.accessToken) return
    setErrors(nextErrors)

    if (Object.keys(nextErrors).length > 0) return

    const size = Number(teamDetails.teamSize)
    const expectedMembers = Math.min(Math.max(size - 1, 0), MAX_ADDITIONAL_MEMBERS)
    setTeamDetails((current) => ({
      ...current,
      teamName: name,
      department: departmentCode(teamDetails.department),
      teamSize: String(size),
      members: current.members.slice(0, expectedMembers),
    }))
    setTeamDetailsComplete(true)
    navigate('/participant/register/project')
  }

  return (
    <RegistrationShell
      step={1}
      title="Team details"
      description="Tell us who is participating. Required information is marked with an asterisk."
    >
      {checkingExisting ? (
        <div
          role="status"
          className="rounded-xl border border-[#D6C2FF] bg-[#F5F2FF] px-4 py-4 text-sm text-[#2B1768]"
        >
          Checking for an existing team registration…
        </div>
      ) : existingTeamName ? (
        <div
          role="status"
          className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-4 text-sm text-amber-950"
        >
          You are already registered with <strong>{existingTeamName}</strong>. Redirecting to your
          Participant Dashboard…
        </div>
      ) : (
      <form noValidate onSubmit={handleSubmit} className="space-y-5">
        <section
          aria-labelledby="team-information-heading"
          className="rounded-2xl border border-[#E0F7FA] bg-gradient-to-br from-white to-[#F8FAFF] p-5 shadow-sm sm:p-6"
        >
          <div className="mb-5">
            <h2 id="team-information-heading" className="text-base font-bold text-[#312E81]">
              Team information
            </h2>
            <p className="mt-1 text-sm text-slate-500">
              Maximum 2 participants per team, including the team leader. Additional member fields update automatically.
            </p>
          </div>
          <div className="grid gap-5 md:grid-cols-2">
            <FormField id="teamName" label="Team name" required error={nameError}
              helpText="Choose a unique name. Capitalization and extra spaces don’t count.">
              <input
                id="teamName"
                name="teamName"
                autoComplete="organization-title"
                value={teamDetails.teamName}
                onChange={(event) => updateTeamField('teamName', event.target.value)}
                aria-invalid={Boolean(nameError)}
                aria-describedby={nameError ? 'teamName-help teamName-error' : 'teamName-help'}
                className={formControlClass}
                required
              />
              {name && !nameError && session?.accessToken && (
                <p role="status" className="mt-1 text-xs font-medium text-slate-700">
                  {!checked ? 'Checking team name…' : checked.retry
                    ? 'Name availability will be checked at final submission.'
                    : 'Team name available.'}
                </p>
              )}
            </FormField>
            <FormField
              id="teamSize"
              label="Team size"
              required
              helpText="Enter 1 (solo) or 2 (leader + 1 member). Maximum 2 participants, including the leader."
              error={errors.teamSize}
            >
              <input
                id="teamSize"
                name="teamSize"
                type="number"
                min="1"
                max={MAX_TEAM_SIZE}
                step="1"
                value={teamDetails.teamSize}
                onChange={(event) => updateTeamSize(event.target.value)}
                aria-invalid={Boolean(errors.teamSize)}
                aria-describedby={errors.teamSize ? 'teamSize-error' : 'teamSize-help'}
                className={formControlClass}
                required
              />
            </FormField>
            <FormField id="collegeName" label="College name" required error={errors.collegeName}>
              <input
                id="collegeName"
                name="collegeName"
                autoComplete="organization"
                value={teamDetails.collegeName}
                onChange={(event) => updateTeamField('collegeName', event.target.value)}
                aria-invalid={Boolean(errors.collegeName)}
                aria-describedby={errors.collegeName ? 'collegeName-error' : undefined}
                className={formControlClass}
                required
              />
            </FormField>
            <FormField id="department" label="Department" required error={errors.department}>
              <select
                id="department"
                name="department"
                value={departmentCode(teamDetails.department)}
                onChange={(event) => updateTeamField('department', event.target.value)}
                aria-invalid={Boolean(errors.department)}
                aria-describedby={errors.department ? 'department-error' : undefined}
                className={formControlClass}
                required
              >
                <option value="" disabled>Select department</option>
                {DEPARTMENTS.map((code) => <option key={code} value={code}>{code}</option>)}
              </select>
            </FormField>
          </div>
        </section>

        <section
          aria-labelledby="team-leader-heading"
          className="rounded-2xl border border-[#E0F7FA] bg-gradient-to-br from-white to-[#F5F2FF]/70 p-5 shadow-sm sm:p-6"
        >
          <div className="mb-5">
            <h2 id="team-leader-heading" className="text-base font-bold text-[#312E81]">
              Team leader
            </h2>
            <p className="mt-1 text-sm text-slate-500">
              The leader will be the primary contact for this registration.
            </p>
          </div>
          <div className="grid gap-5 md:grid-cols-2">
            <FormField id="leaderName" label="Full name" required error={errors.leaderName}>
              <input
                id="leaderName"
                name="leaderName"
                autoComplete="name"
                value={teamDetails.leaderName}
                onChange={(event) => updateTeamField('leaderName', event.target.value)}
                aria-invalid={Boolean(errors.leaderName)}
                aria-describedby={errors.leaderName ? 'leaderName-error' : undefined}
                className={formControlClass}
                required
              />
            </FormField>
            <FormField id="leaderEmail" label="Email address" required error={errors.leaderEmail}>
              <input
                id="leaderEmail"
                name="leaderEmail"
                type="email"
                autoComplete="email"
                value={teamDetails.leaderEmail}
                onChange={(event) => updateTeamField('leaderEmail', event.target.value)}
                aria-invalid={Boolean(errors.leaderEmail)}
                aria-describedby={errors.leaderEmail ? 'leaderEmail-error' : undefined}
                className={formControlClass}
                required
              />
            </FormField>
            <FormField
              id="leaderPhone"
              label="Phone number"
              required
              helpText="Include your country code if applicable."
              error={errors.leaderPhone}
            >
              <input
                id="leaderPhone"
                name="leaderPhone"
                type="tel"
                autoComplete="tel"
                value={teamDetails.leaderPhone}
                onChange={(event) => updateTeamField('leaderPhone', event.target.value)}
                aria-invalid={Boolean(errors.leaderPhone)}
                aria-describedby={errors.leaderPhone ? 'leaderPhone-error' : 'leaderPhone-help'}
                className={formControlClass}
                required
              />
            </FormField>
          </div>
        </section>

        {teamDetails.members.length > 0 && (
          <section
            aria-labelledby="team-members-heading"
            className="rounded-2xl border border-[#DDD6FE] bg-gradient-to-br from-white to-[#F5F3FF]/80 p-5 shadow-sm sm:p-6"
          >
            <div className="mb-5 flex items-center gap-3">
              <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-[#F5F3FF] to-[#E0F7FA] text-[#7C3AED] ring-1 ring-[#DDD6FE]">
                <Users size={19} aria-hidden="true" />
              </span>
              <div>
                <h2 id="team-members-heading" className="text-base font-bold text-[#312E81]">
                  Additional team members
                </h2>
                <p className="mt-1 text-sm text-slate-500">
                  {teamDetails.members.length} member{teamDetails.members.length === 1 ? '' : 's'} to add
                </p>
              </div>
            </div>

            <div className="space-y-5">
              {teamDetails.members.map((member, index) => (
                <fieldset
                  key={`member-${index}`}
                  className="grid gap-4 rounded-xl border border-[#DDD6FE] bg-white/80 p-4 shadow-sm md:grid-cols-3"
                >
                  <legend className="px-1 text-xs font-bold uppercase tracking-wide text-[#6B21A8]">
                    Member {index + 1}
                  </legend>
                  <FormField
                    id={`member-${index}-name`}
                    label="Full name"
                    required
                    error={errors[`members.${index}.name`]}
                  >
                    <input
                      id={`member-${index}-name`}
                      value={member.name}
                      onChange={(event) => updateMember(index, 'name', event.target.value)}
                      aria-invalid={Boolean(errors[`members.${index}.name`])}
                      aria-describedby={errors[`members.${index}.name`] ? `member-${index}-name-error` : undefined}
                      className={formControlClass}
                      required
                    />
                  </FormField>
                  <FormField
                    id={`member-${index}-email`}
                    label="Email address"
                    required
                    error={errors[`members.${index}.email`]}
                  >
                    <input
                      id={`member-${index}-email`}
                      type="email"
                      value={member.email}
                      onChange={(event) => updateMember(index, 'email', event.target.value)}
                      aria-invalid={Boolean(errors[`members.${index}.email`])}
                      aria-describedby={errors[`members.${index}.email`] ? `member-${index}-email-error` : undefined}
                      className={formControlClass}
                      required
                    />
                  </FormField>
                  <FormField
                    id={`member-${index}-phone`}
                    label="Phone number"
                    required
                    error={errors[`members.${index}.phone`]}
                  >
                    <input
                      id={`member-${index}-phone`}
                      type="tel"
                      value={member.phone}
                      onChange={(event) => updateMember(index, 'phone', event.target.value)}
                      aria-invalid={Boolean(errors[`members.${index}.phone`])}
                      aria-describedby={errors[`members.${index}.phone`] ? `member-${index}-phone-error` : undefined}
                      className={formControlClass}
                      required
                    />
                  </FormField>
                </fieldset>
              ))}
            </div>
          </section>
        )}

        <div className="flex flex-col-reverse gap-3 border-t border-[#E0F7FA] pt-6 sm:flex-row sm:items-center sm:justify-between">
          <Link
            to="/home"
            className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-[#C7D2FE] bg-white px-4 py-2.5 text-sm font-semibold text-[#312E81] transition hover:border-[#A78BFA] hover:bg-[#F5F3FF]"
          >
            <ArrowLeft size={16} aria-hidden="true" />
            Home
          </Link>
          <button
            type="submit"
            disabled={Boolean(name && session?.accessToken && (!checked || checked.error))}
            className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#A577FF] px-5 py-2.5 text-sm font-semibold text-white shadow-[0_8px_20px_rgba(124,58,237,0.2)] transition duration-200 hover:-translate-y-0.5 hover:shadow-[0_12px_26px_rgba(6,182,212,0.25)] focus:outline-none focus:ring-4 focus:ring-[#E9D5FF]"
          >
            Continue to project details
            <ArrowRight size={16} aria-hidden="true" />
          </button>
        </div>
        <p className="rounded-xl border border-[#E0F7FA] bg-[#F5F2FF] px-4 py-3 text-xs leading-5 text-[#475569]">
          Your details are saved in this browser while you complete both registration steps, then
          submitted together on the next page.
        </p>
      </form>
      )}
    </RegistrationShell>
  )
}

export default TeamDetailsPage
