import DriveDemo from '../../components/DriveDemo.jsx'
import { useEffect, useRef, useState } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  ExternalLink,
  FileText,
  Globe,
  LoaderCircle,
  RefreshCw,
  Trash2,
  TriangleAlert,
  Upload,
} from 'lucide-react'
import { Navigate, useNavigate } from 'react-router-dom'
import DemoVideoGuidelines, {
  MandatoryBadge,
} from '../../components/participant/DemoVideoGuidelines.jsx'
import FileUploadField from '../../components/participant/FileUploadField.jsx'
import FormField, { formControlClass } from '../../components/participant/FormField.jsx'
import RegistrationShell from '../../components/participant/RegistrationShell.jsx'
import ReviewSummary from '../../components/participant/ReviewSummary.jsx'
import useParticipantRegistration from '../../components/participant/useParticipantRegistration.js'
import { useEntryFlow } from '../../context/useEntryFlow.js'
import {
  deleteParticipantRegistrationDraft,
  getParticipantDomains,
  getParticipantRegistrationDraft,
  isDomainsEndpointConfigured,
  isRegistrationEndpointConfigured,
  saveParticipantRegistrationDraft,
  submitParticipantRegistration,
  uploadParticipantDraftDocumentation,
  verifyDemoVideo,
} from '../../services/participantService.js'
import { isValidGoogleDriveFileUrl } from '../../utils/driveUrl.js'

const githubUrlPattern = /^https:\/\/(www\.)?github\.com\/[^/\s]+\/[^/\s]+\/?$/i
const MAX_DOCX_UPLOAD_BYTES = 15 * 1024 * 1024
const architectureImageTypes = {
  extensions: ['.png', '.jpg', '.jpeg', '.webp'],
  mimeTypes: ['image/png', 'image/jpeg', 'image/webp'],
}
const documentationTypes = {
  extensions: ['.docx'],
  mimeTypes: ['application/vnd.openxmlformats-officedocument.wordprocessingml.document'],
}

function getValidWebsiteUrl(value) {
  const cleaned = String(value || '').trim()
  if (!cleaned) return ''
  try {
    const parsed = new URL(cleaned)
    if ((parsed.protocol === 'http:' || parsed.protocol === 'https:') && parsed.hostname) {
      return parsed.toString()
    }
  } catch {
    return ''
  }
  return ''
}

function formatFileSize(bytes) {
  const size = Number(bytes)
  if (!Number.isFinite(size) || size <= 0) return ''
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / (1024 * 1024)).toFixed(2)} MB`
}

function validateProject(project, domains, { docUploading = false } = {}) {
  const errors = {}
  if (!project.projectTitle.trim()) errors.projectTitle = 'Enter a project title.'
  if (domains.length > 0 && !domains.some((domain) => domain.value === project.domain)) {
    errors.domain = 'Choose a domain from the available options.'
  }
  if (!project.problemStatement.trim()) errors.problemStatement = 'Describe the problem you are addressing.'
  if (!project.objectives.trim()) errors.objectives = 'Enter the project objectives.'
  if (!project.technologies.trim()) errors.technologies = 'List the technologies and tools used.'

  if (!githubUrlPattern.test(project.githubUrl.trim())) {
    errors.githubUrl = 'Enter a repository URL in the format https://github.com/owner/repository.'
  }
  if (!project.websiteUrl?.trim()) {
    errors.websiteUrl = 'Application Website URL is required.'
  } else if (!getValidWebsiteUrl(project.websiteUrl)) {
    errors.websiteUrl = 'Enter a valid HTTP or HTTPS website URL (e.g. https://your-application.vercel.app).'
  }
  if (!project.demoVideoUrl?.trim()) {
    errors.demoVideoUrl =
      'A Google Drive demo video URL is required. Submit your own MP4 project demo video (less than 100 MB).'
  } else if (/drive\.google\.com\/(?:drive\/(?:u\/\d+\/)?folders\/|folderview)/i.test(project.demoVideoUrl.trim())) {
    errors.demoVideoUrl =
      'Google Drive folder links are not accepted. Please paste a direct Google Drive video file link.'
  } else if (!isValidGoogleDriveFileUrl(project.demoVideoUrl.trim())) {
    errors.demoVideoUrl =
      'Enter a valid Google Drive file URL (https://drive.google.com/file/d/<FILE_ID>/view or https://drive.google.com/open?id=<FILE_ID>).'
  }
  if (project.architectureImage) {
    const error = validateSelectedFile(project.architectureImage, architectureImageTypes, 'image')
    if (error) errors.architectureImage = error
  }
  if (docUploading) {
    errors.documentation = 'Please wait for your DOCX documentation upload to finish.'
  } else if (!project.documentation) {
    errors.documentation = 'Application documentation in DOCX format is required.'
  } else if (project.documentation instanceof File) {
    const error = validateSelectedFile(project.documentation, documentationTypes, 'DOCX')
    if (error) errors.documentation = error
    else if (project.documentation.size > MAX_DOCX_UPLOAD_BYTES) {
      errors.documentation = 'Documentation file must be 15 MB or smaller.'
    }
  }

  return errors
}

function validateSelectedFile(file, acceptedTypes, description) {
  if (!file) return ''

  const fileName = file.name.toLowerCase()
  const matchesExtension = acceptedTypes.extensions.some((extension) => fileName.endsWith(extension))
  const matchesType = acceptedTypes.mimeTypes.includes(file.type)

  if (!matchesExtension && !matchesType) {
    return `Choose a valid ${description} file.`
  }

  return ''
}

function ProjectDetailsPage() {
  const navigate = useNavigate()
  const { session } = useEntryFlow()
  const {
    teamDetails,
    projectDetails,
    setProjectDetails,
    teamDetailsComplete,
    teamId,
    setTeamId,
  } = useParticipantRegistration()
  const [domains, setDomains] = useState([])
  const [domainsLoading, setDomainsLoading] = useState(true)
  const [domainsError, setDomainsError] = useState('')
  const [errors, setErrors] = useState({})
  const [reviewing, setReviewing] = useState(false)
  const [checkingVideo, setCheckingVideo] = useState(false)
  const [videoBytes, setVideoBytes] = useState(null)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState('')
  const [draftSaving, setDraftSaving] = useState(false)
  const [draftFeedback, setDraftFeedback] = useState({ type: '', message: '' })
  const [docUploadStatus, setDocUploadStatus] = useState({ state: 'idle', message: '' })
  const docInputRef = useRef(null)

  useEffect(() => {
    if (!teamDetailsComplete || teamId || !session?.accessToken) return undefined
    let active = true
    getParticipantRegistrationDraft(session.accessToken)
      .then((res) => {
        if (!active || !res?.draft) return
        const d = res.draft
        setProjectDetails((current) => ({
          ...current,
          projectTitle: current.projectTitle || d.projectTitle || '',
          domain: current.domain || d.domain || '',
          problemStatement: current.problemStatement || d.problemStatement || '',
          objectives: current.objectives || d.objectives || '',
          technologies: current.technologies || d.technologies || '',
          githubUrl: current.githubUrl || d.githubUrl || '',
          websiteUrl: current.websiteUrl || d.websiteUrl || '',
          demoVideoUrl: current.demoVideoUrl || d.demoVideoUrl || '',
          driveFolderUrl: current.driveFolderUrl || d.driveFolderUrl || '',
          documentation: current.documentation || d.documentation || null,
        }))
        if (d.documentation?.name) {
          setDocUploadStatus({
            state: 'uploaded',
            message: 'Uploaded and saved with your draft.',
          })
        }
        setDraftFeedback({
          type: 'success',
          message: 'Saved draft restored. Review your details before submitting.',
        })
      })
      .catch(() => {
        // Ignore silently on mount (e.g., Migration 026 not yet applied).
      })
    return () => {
      active = false
    }
  }, [session?.accessToken, setProjectDetails, teamDetailsComplete, teamId])

  const handleSaveDraft = async () => {
    if (draftSaving || isSubmitting) return
    setDraftSaving(true)
    setDraftFeedback({ type: '', message: '' })
    try {
      const persistedDoc =
        projectDetails.documentation &&
        !(projectDetails.documentation instanceof File) &&
        (projectDetails.documentation.url || projectDetails.documentation.fileId)
          ? projectDetails.documentation
          : null

      await saveParticipantRegistrationDraft(
        {
          projectTitle: projectDetails.projectTitle,
          domain: projectDetails.domain,
          problemStatement: projectDetails.problemStatement,
          objectives: projectDetails.objectives,
          technologies: projectDetails.technologies,
          githubUrl: projectDetails.githubUrl,
          websiteUrl: projectDetails.websiteUrl || '',
          demoVideoUrl: projectDetails.demoVideoUrl || '',
          driveFolderUrl: projectDetails.driveFolderUrl || '',
          documentation: persistedDoc,
          teamDetails,
        },
        session?.accessToken || null,
      )
      setDraftFeedback({
        type: 'success',
        message: 'Draft saved securely to your account. You can resume later without losing progress.',
      })
    } catch (error) {
      setDraftFeedback({
        type: 'error',
        message: error instanceof Error ? error.message : 'Could not save draft.',
      })
    } finally {
      setDraftSaving(false)
    }
  }

  const hasUnsavedProjectInput = Boolean(
    !teamId &&
      !isSubmitting &&
      (projectDetails.projectTitle.trim() ||
        projectDetails.problemStatement.trim() ||
        projectDetails.objectives.trim() ||
        projectDetails.technologies.trim() ||
        projectDetails.githubUrl.trim() ||
        projectDetails.websiteUrl?.trim() ||
        projectDetails.demoVideoUrl?.trim() ||
        Boolean(projectDetails.documentation)),
  )

  useEffect(() => {
    if (!hasUnsavedProjectInput) return undefined
    const handleBeforeUnload = (event) => {
      event.preventDefault()
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', handleBeforeUnload)
    return () => window.removeEventListener('beforeunload', handleBeforeUnload)
  }, [hasUnsavedProjectInput])

  useEffect(() => {
    if (!teamDetailsComplete) return undefined

    let active = true
    getParticipantDomains()
      .then((availableDomains) => {
        if (active) setDomains(availableDomains)
      })
      .catch((error) => {
        if (active) {
          setDomainsError(
            error instanceof Error ? error.message : 'Project domain options could not be loaded.',
          )
        }
      })
      .finally(() => {
        if (active) setDomainsLoading(false)
      })

    return () => {
      active = false
    }
  }, [teamDetailsComplete])

  const updateProjectField = (field, value) => {
    setProjectDetails((current) => ({ ...current, [field]: value }))
    setErrors((current) => ({ ...current, [field]: undefined }))
  }

  const updateProjectFile = (field, value, acceptedTypes, description) => {
    const selectedFile = Array.isArray(value) ? value[0] : value
    const error = validateSelectedFile(selectedFile, acceptedTypes, description)
    setProjectDetails((current) => ({ ...current, [field]: value }))
    setErrors((current) => ({ ...current, [field]: error || undefined }))
  }

  const handleDocxSelected = async (event) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return

    const formatError = validateSelectedFile(file, documentationTypes, 'DOCX')
    if (formatError) {
      setErrors((current) => ({
        ...current,
        documentation: 'Unsupported file format. Please upload a .docx file.',
      }))
      setDocUploadStatus({ state: 'error', message: 'Only .docx files are accepted.' })
      return
    }
    if (file.size > MAX_DOCX_UPLOAD_BYTES) {
      setErrors((current) => ({
        ...current,
        documentation: 'File size exceeds the 15 MB maximum limit.',
      }))
      setDocUploadStatus({ state: 'error', message: 'File exceeds the 15 MB limit.' })
      return
    }

    setErrors((current) => ({ ...current, documentation: undefined }))
    setDocUploadStatus({ state: 'uploading', message: 'Uploading document…' })

    if (!session?.accessToken || !registrationConfigured) {
      setProjectDetails((current) => ({ ...current, documentation: file }))
      setDocUploadStatus({ state: 'ready', message: 'Selected and ready to submit.' })
      return
    }

    try {
      const uploaded = await uploadParticipantDraftDocumentation({
        file,
        accessToken: session.accessToken,
      })
      if (!uploaded) {
        throw new Error('Document upload did not return file details.')
      }
      setProjectDetails((current) => ({ ...current, documentation: uploaded }))
      setDocUploadStatus({ state: 'uploaded', message: 'Uploaded successfully.' })
    } catch (error) {
      setDocUploadStatus({
        state: 'error',
        message: error instanceof Error ? error.message : 'Document upload failed.',
      })
      setErrors((current) => ({
        ...current,
        documentation: error instanceof Error ? error.message : 'Could not upload document.',
      }))
    }
  }

  const handleRemoveDocx = () => {
    setProjectDetails((current) => ({ ...current, documentation: null }))
    setDocUploadStatus({ state: 'idle', message: '' })
    setErrors((current) => ({ ...current, documentation: undefined }))
  }

  const handleReview = async (event) => {
    event.preventDefault()
    const nextErrors = validateProject(projectDetails, domains, {
      docUploading: docUploadStatus.state === 'uploading',
    })
    setErrors(nextErrors)

    if (Object.keys(nextErrors).length > 0) return

    if (checkingVideo) return
    setCheckingVideo(true)
    try {
      const bytes = await verifyDemoVideo(projectDetails.demoVideoUrl.trim(), session?.accessToken)
      setVideoBytes(bytes)
      setReviewing(true)
      setSubmitError('')
    } catch (error) {
      setErrors({ demoVideoUrl: error.message || 'Video verification failed. Please retry.' })
      document.getElementById('demoVideoUrl')?.focus()
    } finally {
      setCheckingVideo(false)
    }
  }

  const handleSubmission = async () => {
    const numericSize = Number(teamDetails.teamSize)
    const memberCount = Array.isArray(teamDetails.members) ? teamDetails.members.length : 0
    if (
      !Number.isSafeInteger(numericSize) ||
      numericSize < 1 ||
      numericSize > 2 ||
      memberCount > 1 ||
      memberCount !== numericSize - 1
    ) {
      setSubmitError(
        'Maximum team size is 2 participants, including the team leader (1 leader, or 1 leader + 1 member).',
      )
      return
    }

    const validationErrors = validateProject(projectDetails, domains)
    if (Object.keys(validationErrors).length > 0) {
      setErrors(validationErrors)
      setReviewing(false)
      setSubmitError(
        validationErrors.demoVideoUrl ||
          'Complete all required project details before submitting your registration.',
      )
      return
    }

    setIsSubmitting(true)
    setSubmitError('')

    try {
      const createdTeamId = await submitParticipantRegistration({
        teamDetails,
        projectDetails,
        accessToken: session?.accessToken || null,
      })
      setTeamId(createdTeamId)
      deleteParticipantRegistrationDraft(session?.accessToken || null).catch(() => {})
      navigate('/participant/dashboard')
    } catch (error) {
      setSubmitError(
        error instanceof Error ? error.message : 'Registration could not be submitted.',
      )
    } finally {
      setIsSubmitting(false)
    }
  }

  if (!teamDetailsComplete) {
    return <Navigate to="/participant/register/team" replace />
  }

  const selectedDomain = domains.find((domain) => domain.value === projectDetails.domain)
  const registrationConfigured = isRegistrationEndpointConfigured()
  const domainsConfigured = isDomainsEndpointConfigured()
  const canSubmit = registrationConfigured && domains.length > 0 && Boolean(selectedDomain)

  return (
    <RegistrationShell
      step={2}
      title={reviewing ? 'Review your registration' : 'Project details'}
      description={
        reviewing
          ? 'Review your team and project information before submitting.'
          : 'Describe your project and attach any relevant materials.'
      }
    >
      {reviewing ? (
        <div className="space-y-5">
          {teamId && (
            <div className="flex items-start gap-3 rounded-2xl border border-[#D6C2FF] bg-gradient-to-r from-[#F5F2FF] to-white p-4 text-[#2B1768] shadow-sm" role="status">
              <CheckCircle2 size={20} className="mt-0.5 shrink-0" aria-hidden="true" />
              <div>
                <p className="font-semibold">Registration submitted successfully.</p>
                <p className="mt-1 text-sm">Your Team ID: {teamId}</p>
              </div>
            </div>
          )}

          {videoBytes && (
            <p role="status" className="text-sm font-semibold text-emerald-800">
              MP4 verified · {videoBytes.toLocaleString('en-US')} bytes · Under 100 MB
            </p>
          )}
          <ReviewSummary
            teamDetails={teamDetails}
            projectDetails={projectDetails}
            domainLabel={selectedDomain?.label}
            teamId={teamId}
          />

          {!teamId && (
            <div
              className={`flex items-start gap-3 rounded-xl border p-4 ${
                registrationConfigured && domains.length > 0
                  ? 'border-[#D6C2FF] bg-[#F5F2FF] text-[#2B1768]'
                  : 'border-amber-200 bg-amber-50 text-amber-950'
              }`}
              role="status"
            >
              <TriangleAlert size={19} className="mt-0.5 shrink-0" aria-hidden="true" />
              <div className="text-sm leading-6">
                {registrationConfigured && domains.length > 0 ? (
                  <p>Submission will send these details to the configured registration service.</p>
                ) : (
                  <>
                    <p className="font-semibold">Registration submission is currently unavailable.</p>
                    <p className="mt-1">
                      Please try again later or contact the event organizers if this persists.
                    </p>
                    {domains.length === 0 && (
                      <p className="mt-1">
                        {domainsConfigured
                          ? domainsError || 'No project domains are currently available.'
                          : 'Project domain options are currently unavailable.'}
                      </p>
                    )}
                  </>
                )}
              </div>
            </div>
          )}

          {submitError && (
            <p className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800" role="alert">
              {submitError}
            </p>
          )}

          <div className="flex flex-col-reverse gap-3 border-t border-[#E0F7FA] pt-6 sm:flex-row sm:items-center sm:justify-between">
            <button
              type="button"
              onClick={() => setReviewing(false)}
              className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-[#C7D2FE] bg-white px-4 py-2.5 text-sm font-semibold text-[#312E81] transition hover:border-[#A78BFA] hover:bg-[#F5F3FF]"
            >
              <ArrowLeft size={16} aria-hidden="true" />
              Back to project details
            </button>
            <div className="flex flex-col gap-3 sm:flex-row">
              <button
                type="button"
                onClick={() => navigate('/participant/register/team')}
                className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-[#C7D2FE] bg-white px-4 py-2.5 text-sm font-semibold text-[#312E81] transition hover:border-[#A78BFA] hover:bg-[#F5F3FF]"
              >
                Edit team details
              </button>
              {!teamId && (
                <button
                  type="button"
                  onClick={handleSubmission}
                  disabled={!canSubmit || isSubmitting}
                  className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#A577FF] px-5 py-2.5 text-sm font-semibold text-white shadow-[0_8px_20px_rgba(124,58,237,0.2)] transition duration-200 hover:-translate-y-0.5 hover:shadow-[0_12px_26px_rgba(6,182,212,0.25)] focus:outline-none focus:ring-4 focus:ring-[#E9D5FF] disabled:cursor-not-allowed disabled:translate-y-0 disabled:bg-slate-300 disabled:bg-none disabled:text-slate-600 disabled:shadow-none"
                >
                  {isSubmitting ? (
                    <>
                      <LoaderCircle size={16} className="animate-spin" aria-hidden="true" />
                      Submitting…
                    </>
                  ) : (
                    <>
                      Submit registration
                      <ArrowRight size={16} aria-hidden="true" />
                    </>
                  )}
                </button>
              )}
            </div>
          </div>
        </div>
      ) : (
        <form noValidate onSubmit={handleReview} aria-busy={checkingVideo}>
          <fieldset disabled={checkingVideo} className="min-w-0 space-y-5">
          <section
            aria-labelledby="project-overview-heading"
            className="rounded-2xl border border-[#E0F7FA] bg-gradient-to-br from-white to-[#F8FAFF] p-5 shadow-sm sm:p-6"
          >
            <div className="mb-5">
              <h2 id="project-overview-heading" className="text-base font-bold text-[#312E81]">
                Project overview
              </h2>
              <p className="mt-1 text-sm text-slate-500">
                Share what your team is building and the problem it addresses.
              </p>
            </div>
            <div className="grid gap-5 md:grid-cols-2">
              <FormField id="projectTitle" label="Project title" required error={errors.projectTitle}>
                <input
                  id="projectTitle"
                  value={projectDetails.projectTitle}
                  onChange={(event) => updateProjectField('projectTitle', event.target.value)}
                  aria-invalid={Boolean(errors.projectTitle)}
                  aria-describedby={errors.projectTitle ? 'projectTitle-error' : undefined}
                  className={formControlClass}
                  required
                />
              </FormField>
              <FormField
                id="domain"
                label="Project domain"
                required
                helpText={
                  domainsLoading
                    ? 'Loading options from the participant service…'
                    : 'Select your primary project domain.'
                }
                error={errors.domain}
              >
                <select
                  id="domain"
                  value={projectDetails.domain}
                  onChange={(event) => updateProjectField('domain', event.target.value)}
                  aria-invalid={Boolean(errors.domain)}
                  aria-describedby={errors.domain ? 'domain-error' : 'domain-help'}
                  className={formControlClass}
                  disabled={domainsLoading || domains.length === 0}
                  required={domains.length > 0}
                >
                  <option value="">
                    {domainsLoading
                      ? 'Loading domains…'
                      : domains.length
                        ? 'Select a domain'
                        : 'Domain options unavailable'}
                  </option>
                  {domains.map((domain) => (
                    <option key={domain.value} value={domain.value}>
                      {domain.label}
                    </option>
                  ))}
                </select>
              </FormField>
              {domainsError && domainsConfigured && (
                <p className="md:col-span-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900" role="status">
                  Domain options could not be loaded: {domainsError}
                </p>
              )}
              {!domainsConfigured && !domainsLoading && (
                <p className="md:col-span-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900" role="status">
                  Domain selection is currently unavailable. Please try again later.
                </p>
              )}
              <div className="md:col-span-2">
                <FormField
                  id="problemStatement"
                  label="Problem statement"
                  required
                  error={errors.problemStatement}
                >
                  <textarea
                    id="problemStatement"
                    rows="4"
                    value={projectDetails.problemStatement}
                    onChange={(event) => updateProjectField('problemStatement', event.target.value)}
                    aria-invalid={Boolean(errors.problemStatement)}
                    aria-describedby={errors.problemStatement ? 'problemStatement-error' : undefined}
                    className={`${formControlClass} resize-y`}
                    required
                  />
                </FormField>
              </div>
              <div className="md:col-span-2">
                <FormField
                  id="objectives"
                  label="Project objectives"
                  required
                  error={errors.objectives}
                >
                  <textarea
                    id="objectives"
                    rows="4"
                    value={projectDetails.objectives}
                    onChange={(event) => updateProjectField('objectives', event.target.value)}
                    aria-invalid={Boolean(errors.objectives)}
                    aria-describedby={errors.objectives ? 'objectives-error' : undefined}
                    className={`${formControlClass} resize-y`}
                    required
                  />
                </FormField>
              </div>
            </div>
          </section>

          <section
            aria-labelledby="project-assets-heading"
            className="rounded-2xl border border-[#DDD6FE] bg-gradient-to-br from-white to-[#F5F3FF]/70 p-5 shadow-sm sm:p-6"
          >
            <div className="mb-5">
              <h2 id="project-assets-heading" className="text-base font-bold text-[#312E81]">
                Project assets
              </h2>
              <p className="mt-1 text-sm text-slate-500">
                Uploaded files are attached to your registration when you submit.
              </p>
            </div>
            <div className="grid gap-5 md:grid-cols-2">
              <FileUploadField
                id="architectureImage"
                label="AI architecture image"
                description="Optional. Accepted formats: PNG, JPG, or WebP."
                accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp"
                files={projectDetails.architectureImage}
                onChange={(file) =>
                  updateProjectFile(
                    'architectureImage',
                    file,
                    architectureImageTypes,
                    'image',
                  )
                }
                error={errors.architectureImage}
              />
              <FileUploadField
                id="supportingFiles"
                label="Supporting files"
                description="Additional project materials."
                accept="*"
                multiple
                files={projectDetails.supportingFiles}
                onChange={(files) => updateProjectField('supportingFiles', files)}
              />
              <div className="md:col-span-2">
                <FormField
                  id="technologies"
                  label="Technologies and tools used"
                  required
                  helpText="List the languages, frameworks, models, and tools used by the project."
                  error={errors.technologies}
                >
                  <textarea
                    id="technologies"
                    rows="3"
                    value={projectDetails.technologies}
                    onChange={(event) => updateProjectField('technologies', event.target.value)}
                    aria-invalid={Boolean(errors.technologies)}
                    aria-describedby={errors.technologies ? 'technologies-error' : 'technologies-help'}
                    className={`${formControlClass} resize-y`}
                    required
                  />
                </FormField>
              </div>
              <div className="md:col-span-2">
                <FormField
                  id="githubUrl"
                  label="GitHub repository URL"
                  required
                  helpText="Use a public or accessible repository URL."
                  error={errors.githubUrl}
                >
                  <input
                    id="githubUrl"
                    type="url"
                    inputMode="url"
                    placeholder="https://github.com/owner/repository"
                    value={projectDetails.githubUrl}
                    onChange={(event) => updateProjectField('githubUrl', event.target.value)}
                    aria-invalid={Boolean(errors.githubUrl)}
                    aria-describedby={errors.githubUrl ? 'githubUrl-error' : 'githubUrl-help'}
                    className={formControlClass}
                    required
                  />
                </FormField>
              </div>
            </div>
          </section>

          {/* 01 - Application Website */}
          <section
            aria-labelledby="website-url-section-heading"
            className="space-y-4 rounded-2xl border border-[#DDD1FF] bg-gradient-to-br from-white to-[#F5F3FF]/70 p-5 shadow-sm sm:p-6"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <span className="inline-flex h-7 items-center rounded-lg bg-[#F5F2FF] px-2.5 text-xs font-bold text-[#6838E8] ring-1 ring-[#DDD1FF]">
                  01
                </span>
                <div>
                  <h2
                    id="website-url-section-heading"
                    className="text-base font-bold text-[#150A35]"
                  >
                    Application Website
                  </h2>
                </div>
              </div>
              <MandatoryBadge />
            </div>

            <div className="rounded-2xl border border-[#E5DCFF] bg-white p-4 sm:p-5">
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <label
                  htmlFor="websiteUrl"
                  className="flex items-center gap-1.5 text-sm font-semibold text-[#150A35]"
                >
                  <Globe size={15} className="text-[#7C4DFF]" aria-hidden="true" />
                  Application Website URL{' '}
                  <span className="text-rose-600" aria-hidden="true">
                    *
                  </span>
                </label>
                <MandatoryBadge />
              </div>

              <div className="flex flex-col gap-3 sm:flex-row">
                <input
                  id="websiteUrl"
                  type="url"
                  inputMode="url"
                  required
                  aria-required="true"
                  placeholder="https://your-application.vercel.app"
                  value={projectDetails.websiteUrl || ''}
                  onChange={(event) => updateProjectField('websiteUrl', event.target.value)}
                  aria-invalid={Boolean(errors.websiteUrl)}
                  aria-describedby={errors.websiteUrl ? 'websiteUrl-error' : 'websiteUrl-help'}
                  className={formControlClass}
                />
                {getValidWebsiteUrl(projectDetails.websiteUrl) ? (
                  <a
                    href={getValidWebsiteUrl(projectDetails.websiteUrl)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex min-h-11 shrink-0 items-center justify-center gap-2 rounded-xl border border-[#DDD1FF] bg-[#F5F2FF] px-4 text-sm font-semibold text-[#6838E8] transition hover:border-[#A577FF] hover:bg-[#EDE8FF]"
                  >
                    Open Website
                    <ExternalLink size={15} aria-hidden="true" />
                  </a>
                ) : (
                  <button
                    type="button"
                    disabled
                    className="inline-flex min-h-11 shrink-0 cursor-not-allowed items-center justify-center gap-2 rounded-xl border border-slate-200 bg-slate-100 px-4 text-sm font-semibold text-slate-400"
                  >
                    Open Website
                    <ExternalLink size={15} aria-hidden="true" />
                  </button>
                )}
              </div>

              <p id="websiteUrl-help" className="mt-2 text-xs leading-5 text-slate-600">
                Enter the live website URL of your application. Make sure the website is publicly
                accessible so the evaluation team can visit and test it.
              </p>
              {errors.websiteUrl && (
                <p
                  id="websiteUrl-error"
                  role="alert"
                  className="mt-2 text-xs font-semibold text-rose-700"
                >
                  {errors.websiteUrl}
                </p>
              )}
            </div>
          </section>

          {/* 02 - Demo Video */}
          <section
            aria-labelledby="demo-video-section-heading"
            className="space-y-4 rounded-2xl border border-[#DDD1FF] bg-gradient-to-br from-white to-[#F5F3FF]/70 p-5 shadow-sm sm:p-6"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <span className="inline-flex h-7 items-center rounded-lg bg-[#F5F2FF] px-2.5 text-xs font-bold text-[#6838E8] ring-1 ring-[#DDD1FF]">
                  02
                </span>
                <div>
                  <h2
                    id="demo-video-section-heading"
                    className="text-base font-bold text-[#150A35]"
                  >
                    Demo Video <span className="text-rose-600" aria-hidden="true">*</span> — MANDATORY
                  </h2>
                  <p className="mt-0.5 text-sm text-slate-600">
                    Every team must submit their own MP4 project demo video (less than 100 MB) via
                    Google Drive before completing registration.
                  </p>
                </div>
              </div>
              <MandatoryBadge />
            </div>

            <DemoVideoGuidelines />

            <div className="rounded-2xl border border-[#DDD1FF] bg-white p-4 sm:p-5">
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <label
                  htmlFor="demoVideoUrl"
                  className="block text-sm font-semibold text-[#150A35]"
                >
                  Google Drive Demo Video URL{' '}
                  <span className="text-rose-600" aria-hidden="true">
                    *
                  </span>
                </label>
                <MandatoryBadge />
                <span className="inline-flex items-center rounded-full border border-[#DDD1FF] bg-[#F5F2FF] px-2.5 py-0.5 text-[10px] font-semibold text-[#6838E8]">
                  Anyone with the link · Viewer
                </span>
              </div>

              <section className="mb-3 rounded-xl border border-[#E5DCFF] bg-[#F5F7FC]/70 p-3.5 text-xs leading-5 text-slate-700">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="font-bold text-[#6838E8]">Google Drive Upload &amp; Sharing</h3>
                  <span className="rounded-full border border-[#DDD1FF] bg-white px-2 py-0.5 text-[10px] font-semibold text-[#6838E8]">
                    Under 100 MB · MP4
                  </span>
                </div>
                <ol className="mt-2 list-decimal space-y-1 pl-5">
                  <li>Save your video in <strong>MP4 format</strong> and keep it <strong>under 100 MB</strong>.</li>
                  <li>Upload your MP4 video to Google Drive.</li>
                  <li>Right-click the uploaded video and select <strong>Share</strong>.</li>
                  <li>Under <strong>General access</strong>, change <strong>Restricted</strong> to <strong>Anyone with the link</strong>.</li>
                  <li>Set the permission to <strong>Viewer</strong> and allow downloads so we can verify the file size.</li>
                  <li>Click <strong>Copy link</strong> and paste the link below.</li>
                </ol>
                <p className="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-amber-950">
                  <strong>Important</strong> — Submit a direct link to the video file. Folder links
                  are not accepted. Keep <strong>Anyone with the link</strong> enabled so evaluators
                  can watch without requesting access.
                </p>
              </section>

              <input
                id="demoVideoUrl"
                type="url"
                inputMode="url"
                required
                aria-required="true"
                placeholder="https://drive.google.com/file/d/.../view?usp=sharing"
                value={projectDetails.demoVideoUrl || ''}
                onChange={(event) => updateProjectField('demoVideoUrl', event.target.value)}
                aria-invalid={Boolean(errors.demoVideoUrl)}
                aria-describedby={errors.demoVideoUrl ? 'demoVideoUrl-error' : undefined}
                className={formControlClass}
              />
              <DriveDemo url={projectDetails.demoVideoUrl} participant />
              {errors.demoVideoUrl && (
                <p
                  id="demoVideoUrl-error"
                  role="alert"
                  className="mt-2 text-xs font-semibold text-rose-700"
                >
                  {errors.demoVideoUrl}
                </p>
              )}
            </div>
          </section>

          {/* 03 - Application Documentation */}
          <section
            aria-labelledby="documentation-section-heading"
            className="space-y-4 rounded-2xl border border-[#DDD1FF] bg-gradient-to-br from-white to-[#F5F3FF]/70 p-5 shadow-sm sm:p-6"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <span className="inline-flex h-7 items-center rounded-lg bg-[#F5F2FF] px-2.5 text-xs font-bold text-[#6838E8] ring-1 ring-[#DDD1FF]">
                  03
                </span>
                <div>
                  <h2
                    id="documentation-section-heading"
                    className="text-base font-bold text-[#150A35]"
                  >
                    Application Documentation{' '}
                    <span className="text-rose-600" aria-hidden="true">
                      *
                    </span>
                  </h2>
                  <p className="mt-0.5 text-sm text-slate-600">
                    Upload your application&apos;s documentation in DOCX format. The document should
                    explain your application&apos;s concept, features, functionality, technical
                    implementation and overall workflow.
                  </p>
                </div>
              </div>
              <MandatoryBadge />
            </div>

            <div className="rounded-2xl border border-[#E5DCFF] bg-white p-4 sm:p-5">
              <input
                ref={docInputRef}
                id="documentation"
                type="file"
                accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                onChange={handleDocxSelected}
                className="sr-only"
              />

              {projectDetails.documentation ? (
                <div className="flex flex-col gap-3 rounded-xl border border-[#DDD1FF] bg-[#F5F2FF]/70 p-4 sm:flex-row sm:items-center sm:justify-between">
                  <div className="flex min-w-0 items-start gap-3">
                    <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-white text-[#7C4DFF] ring-1 ring-[#DDD1FF]">
                      <FileText size={18} aria-hidden="true" />
                    </span>
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold text-[#150A35]">
                        {projectDetails.documentation.name}
                      </p>
                      <div className="mt-1 flex flex-wrap items-center gap-2 text-xs">
                        {formatFileSize(projectDetails.documentation.size) && (
                          <span className="text-slate-600">
                            {formatFileSize(projectDetails.documentation.size)}
                          </span>
                        )}
                        <span
                          className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                            docUploadStatus.state === 'error'
                              ? 'bg-rose-100 text-rose-800'
                              : docUploadStatus.state === 'uploading'
                                ? 'bg-amber-100 text-amber-800'
                                : 'bg-emerald-100 text-emerald-800'
                          }`}
                        >
                          {docUploadStatus.state === 'uploading'
                            ? 'Uploading…'
                            : docUploadStatus.state === 'error'
                              ? 'Upload failed'
                              : docUploadStatus.state === 'uploaded'
                                ? 'Uploaded'
                                : 'Ready'}
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="flex shrink-0 flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={docUploadStatus.state === 'uploading'}
                      onClick={() => docInputRef.current?.click()}
                      className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[#DDD1FF] bg-white px-3 text-xs font-semibold text-[#6838E8] transition hover:bg-[#F5F7FC] disabled:opacity-50"
                    >
                      <RefreshCw size={13} aria-hidden="true" />
                      Replace
                    </button>
                    <button
                      type="button"
                      disabled={docUploadStatus.state === 'uploading'}
                      onClick={handleRemoveDocx}
                      className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-rose-200 bg-white px-3 text-xs font-semibold text-rose-700 transition hover:bg-rose-50 disabled:opacity-50"
                    >
                      <Trash2 size={13} aria-hidden="true" />
                      Remove
                    </button>
                  </div>
                </div>
              ) : (
                <button
                  type="button"
                  disabled={docUploadStatus.state === 'uploading'}
                  onClick={() => docInputRef.current?.click()}
                  className="flex w-full flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed border-[#DDD1FF] bg-[#F5F7FC]/60 px-4 py-6 text-center transition hover:border-[#A577FF] hover:bg-[#F5F2FF]/60 disabled:opacity-60"
                >
                  <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-white text-[#7C4DFF] shadow-sm ring-1 ring-[#DDD1FF]">
                    {docUploadStatus.state === 'uploading' ? (
                      <LoaderCircle size={20} className="animate-spin" aria-hidden="true" />
                    ) : (
                      <Upload size={20} aria-hidden="true" />
                    )}
                  </span>
                  <span className="text-sm font-semibold text-[#150A35]">
                    {docUploadStatus.state === 'uploading'
                      ? 'Uploading DOCX document…'
                      : 'Click to upload DOCX documentation'}
                  </span>
                  <span className="text-xs text-slate-500">
                    DOCX format only (max 15 MB)
                  </span>
                </button>
              )}

              {docUploadStatus.message && docUploadStatus.state !== 'idle' && !errors.documentation && (
                <p
                  role="status"
                  className="mt-2 text-xs font-medium text-emerald-700"
                >
                  {docUploadStatus.message}
                </p>
              )}
              {errors.documentation && (
                <p
                  role="alert"
                  className="mt-2 text-xs font-semibold text-rose-700"
                >
                  {errors.documentation}
                </p>
              )}
            </div>
          </section>

          <div className="flex flex-col-reverse gap-3 border-t border-[#E0F7FA] pt-6 sm:flex-row sm:items-center sm:justify-between">
            <button
              type="button"
              onClick={() => navigate('/participant/register/team')}
              className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-[#C7D2FE] bg-white px-4 py-2.5 text-sm font-semibold text-[#312E81] transition hover:border-[#A78BFA] hover:bg-[#F5F3FF]"
            >
              <ArrowLeft size={16} aria-hidden="true" />
              Back to team details
            </button>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={handleSaveDraft}
                disabled={draftSaving || isSubmitting}
                className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-[#DDD1FF] bg-white px-4 py-2.5 text-sm font-semibold text-[#1E3A8A] transition hover:bg-[#F5F7FC] disabled:cursor-not-allowed disabled:opacity-60"
              >
                {draftSaving ? 'Saving draft…' : 'Save draft'}
              </button>
              <button
                type="submit"
                className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#7C3AED] to-[#A577FF] px-5 py-2.5 text-sm font-semibold text-white shadow-[0_8px_20px_rgba(124,58,237,0.2)] transition duration-200 hover:-translate-y-0.5 hover:shadow-[0_12px_26px_rgba(6,182,212,0.25)] focus:outline-none focus:ring-4 focus:ring-[#E9D5FF]"
              >
                {checkingVideo ? 'Checking Drive video…' : 'Review registration'}
                <ArrowRight size={16} aria-hidden="true" />
              </button>
            </div>
          </div>
          {draftFeedback.message && (
            <p
              role={draftFeedback.type === 'error' ? 'alert' : 'status'}
              className={`rounded-xl border px-4 py-3 text-xs leading-5 font-medium ${
                draftFeedback.type === 'error'
                  ? 'border-rose-200 bg-rose-50 text-rose-900'
                  : 'border-emerald-200 bg-emerald-50 text-emerald-900'
              }`}
            >
              {draftFeedback.message}
            </p>
          )}
          <p className="rounded-xl border border-[#E0F7FA] bg-[#F5F2FF] px-4 py-3 text-xs leading-5 text-slate-600">
            Your progress is saved as a draft. You can return and complete your registration later.
          </p>
          </fieldset>
        </form>
      )}
    </RegistrationShell>
  )
}

export default ProjectDetailsPage
