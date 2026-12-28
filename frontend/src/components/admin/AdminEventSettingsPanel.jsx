import { useState } from 'react'
import { Megaphone, Plus, Settings2 } from 'lucide-react'
import AdminCard from './AdminCard.jsx'
import AdminStatusBadge from './AdminStatusBadge.jsx'
import {
  createAdminAnnouncement,
  createAdminDomain,
} from '../../services/adminService.js'

function displayValue(value) {
  if (typeof value === 'string') return value || 'Not provided'
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  if (value === null || value === undefined) return 'Not provided'
  return JSON.stringify(value, null, 2)
}

function AdminEventSettingsPanel({
  settings,
  permissions,
  loadState,
  accessToken = null,
  onSettingsUpdated = null,
}) {
  const eventEntries = settings?.eventConfiguration
    ? Object.entries(settings.eventConfiguration)
    : []

  const [showDomainForm, setShowDomainForm] = useState(false)
  const [domainName, setDomainName] = useState('')
  const [domainDesc, setDomainDesc] = useState('')
  const [domainBusy, setDomainBusy] = useState(false)
  const [domainFeedback, setDomainFeedback] = useState({ type: '', message: '' })

  const [showAnnouncementForm, setShowAnnouncementForm] = useState(false)
  const [annTitle, setAnnTitle] = useState('')
  const [annMessage, setAnnMessage] = useState('')
  const [annAudience, setAnnAudience] = useState('all')
  const [annStatus, setAnnStatus] = useState('published')
  const [annBusy, setAnnBusy] = useState(false)
  const [annFeedback, setAnnFeedback] = useState({ type: '', message: '' })

  const handleAddDomain = async (event) => {
    event.preventDefault()
    if (!domainName.trim() || domainBusy) return
    setDomainBusy(true)
    setDomainFeedback({ type: '', message: '' })
    try {
      await createAdminDomain({
        name: domainName,
        description: domainDesc,
        accessToken,
      })
      setDomainFeedback({ type: 'success', message: `Added domain "${domainName.trim()}".` })
      setDomainName('')
      setDomainDesc('')
      setShowDomainForm(false)
      if (typeof onSettingsUpdated === 'function') onSettingsUpdated()
    } catch (error) {
      setDomainFeedback({
        type: 'error',
        message: error instanceof Error ? error.message : 'Could not add domain.',
      })
    } finally {
      setDomainBusy(false)
    }
  }

  const handleCreateAnnouncement = async (event) => {
    event.preventDefault()
    if (!annTitle.trim() || !annMessage.trim() || annBusy) return
    setAnnBusy(true)
    setAnnFeedback({ type: '', message: '' })
    try {
      await createAdminAnnouncement({
        title: annTitle,
        message: annMessage,
        targetAudience: annAudience,
        status: annStatus,
        accessToken,
      })
      setAnnFeedback({
        type: 'success',
        message: `Announcement "${annTitle.trim()}" saved (${annStatus}).`,
      })
      setAnnTitle('')
      setAnnMessage('')
      setShowAnnouncementForm(false)
      if (typeof onSettingsUpdated === 'function') onSettingsUpdated()
    } catch (error) {
      setAnnFeedback({
        type: 'error',
        message: error instanceof Error ? error.message : 'Could not create announcement.',
      })
    } finally {
      setAnnBusy(false)
    }
  }

  return (
    <AdminCard
      id="admin-settings"
      title="Event settings"
      description="View event configuration, manage project domains and announcements, and inspect the official rubric."
      icon={Settings2}
    >
      {!settings ? (
        <EmptySettings loadState={loadState} />
      ) : (
        <div className="space-y-6">
          <section aria-labelledby="admin-event-config-heading">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 id="admin-event-config-heading" className="text-sm font-bold text-[#150A35]">
                  Event configuration
                </h3>
                <p className="mt-1 text-xs text-slate-500">
                  Registration status is controlled in the Registration Control panel above. Other core parameters are read-only.
                </p>
              </div>
            </div>
            {eventEntries.length > 0 ? (
              <dl className="grid gap-3 sm:grid-cols-2">
                {eventEntries.map(([key, value]) => (
                  <div key={key} className="rounded-xl border border-[#E5DCFF] bg-gradient-to-br from-white to-[#F5F7FC] p-3">
                    <dt className="text-xs font-semibold capitalize text-slate-500">
                      {key.replace(/[_-]+/g, ' ')}
                    </dt>
                    <dd className="mt-1 whitespace-pre-wrap break-words text-sm text-slate-800">
                      {displayValue(value)}
                    </dd>
                  </div>
                ))}
              </dl>
            ) : (
              <div className="rounded-xl border border-dashed border-[#DDD1FF] bg-[#F5F7FC] px-4 py-5 text-sm text-slate-600">
                Event configuration was not included by the admin service.
              </div>
            )}
          </section>

          <section className="border-t border-[#E5DCFF] pt-5" aria-labelledby="admin-domains-heading">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 id="admin-domains-heading" className="text-sm font-bold text-[#150A35]">
                  Project domains
                </h3>
                <p className="mt-1 text-xs text-slate-500">Active domains available for participant project registration.</p>
              </div>
              <button
                type="button"
                disabled={loadState !== 'loaded' || permissions?.canManageSettings === false}
                onClick={() => {
                  setDomainFeedback({ type: '', message: '' })
                  setShowDomainForm((open) => !open)
                }}
                className="inline-flex min-h-9 items-center gap-1.5 rounded-xl border border-[#DDD1FF] bg-white px-3 text-xs font-semibold text-[#150A35] transition hover:bg-[#F5F7FC] disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Plus size={14} aria-hidden="true" />
                Add domain
              </button>
            </div>
            {showDomainForm && (
              <form onSubmit={handleAddDomain} className="mb-4 space-y-3 rounded-xl border border-[#DDD1FF] bg-[#F8FBFF] p-4">
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="block text-xs font-semibold text-[#334155]">
                    Domain name (required)
                    <input
                      type="text"
                      required
                      maxLength={120}
                      value={domainName}
                      onChange={(e) => setDomainName(e.target.value)}
                      disabled={domainBusy}
                      className="mt-1 w-full rounded-lg border border-[#CBD5E1] bg-white px-3 py-2 text-sm text-[#150A35]"
                    />
                  </label>
                  <label className="block text-xs font-semibold text-[#334155]">
                    Description (optional)
                    <input
                      type="text"
                      maxLength={500}
                      value={domainDesc}
                      onChange={(e) => setDomainDesc(e.target.value)}
                      disabled={domainBusy}
                      className="mt-1 w-full rounded-lg border border-[#CBD5E1] bg-white px-3 py-2 text-sm text-[#150A35]"
                    />
                  </label>
                </div>
                <div className="flex gap-2">
                  <button
                    type="submit"
                    disabled={domainBusy || !domainName.trim()}
                    className="min-h-9 rounded-xl bg-[#7C4DFF] px-4 text-xs font-semibold text-white hover:bg-[#6838E8] disabled:opacity-60"
                  >
                    {domainBusy ? 'Saving…' : 'Save domain'}
                  </button>
                  <button
                    type="button"
                    disabled={domainBusy}
                    onClick={() => setShowDomainForm(false)}
                    className="min-h-9 rounded-xl border border-[#E5DCFF] bg-white px-4 text-xs font-semibold text-[#334155]"
                  >
                    Cancel
                  </button>
                </div>
              </form>
            )}
            {domainFeedback.message && (
              <p
                role={domainFeedback.type === 'error' ? 'alert' : 'status'}
                className={`mb-3 rounded-lg px-3 py-2 text-xs font-medium ${
                  domainFeedback.type === 'error'
                    ? 'border border-rose-200 bg-rose-50 text-rose-900'
                    : 'border border-emerald-200 bg-emerald-50 text-emerald-900'
                }`}
              >
                {domainFeedback.message}
              </p>
            )}
            {settings.domains === null ? (
              <p className="text-sm text-slate-500">Domain settings were not included by the admin service.</p>
            ) : settings.domains.length === 0 ? (
              <p className="text-sm text-slate-500">The service returned no project domains.</p>
            ) : (
              <ul className="flex flex-wrap gap-2">
                {settings.domains.map((domain, index) => (
                  <li
                    key={`${domain.name || 'domain'}-${index}`}
                    className="inline-flex items-center gap-2 rounded-full border border-[#D6C2FF] bg-[#F5F2FF] px-3 py-1.5 text-sm font-medium text-[#2B1768]"
                  >
                    {domain.name || 'Domain name not provided'}
                    {domain.status && <AdminStatusBadge status={domain.status} />}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="border-t border-[#E5DCFF] pt-5" aria-labelledby="admin-rubric-heading">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 id="admin-rubric-heading" className="text-sm font-bold text-[#150A35]">
                  Official evaluation rubric
                </h3>
                <p className="mt-1 text-xs text-slate-500">
                  Rubric v1 is locked read-only pending formal organizer approval (`approval_status = proposed`).
                </p>
              </div>
            </div>
            {settings.rubric ? (
              <pre className="max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-xl border border-[#E5DCFF] bg-[#F5F7FC] p-4 text-xs leading-5 text-[#334155]">
                {JSON.stringify(settings.rubric, null, 2)}
              </pre>
            ) : (
              <p className="text-sm text-slate-500">Rubric settings were not included by the admin service.</p>
            )}
          </section>

          <section className="border-t border-[#E5DCFF] pt-5" aria-labelledby="admin-announcements-heading">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Megaphone size={17} className="text-[#A577FF]" aria-hidden="true" />
                <h3 id="admin-announcements-heading" className="text-sm font-bold text-[#150A35]">
                  Announcements
                </h3>
              </div>
              <button
                type="button"
                disabled={loadState !== 'loaded' || permissions?.canManageSettings === false}
                onClick={() => {
                  setAnnFeedback({ type: '', message: '' })
                  setShowAnnouncementForm((open) => !open)
                }}
                className="inline-flex min-h-9 items-center gap-1.5 rounded-xl border border-[#DDD1FF] bg-white px-3 text-xs font-semibold text-[#150A35] transition hover:bg-[#F5F7FC] disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Plus size={14} aria-hidden="true" />
                Create announcement
              </button>
            </div>
            {showAnnouncementForm && (
              <form onSubmit={handleCreateAnnouncement} className="mb-4 space-y-3 rounded-xl border border-[#DDD1FF] bg-[#F8FBFF] p-4">
                <label className="block text-xs font-semibold text-[#334155]">
                  Title (required)
                  <input
                    type="text"
                    required
                    maxLength={180}
                    value={annTitle}
                    onChange={(e) => setAnnTitle(e.target.value)}
                    disabled={annBusy}
                    className="mt-1 w-full rounded-lg border border-[#CBD5E1] bg-white px-3 py-2 text-sm text-[#150A35]"
                  />
                </label>
                <label className="block text-xs font-semibold text-[#334155]">
                  Message (required)
                  <textarea
                    rows={3}
                    required
                    maxLength={4000}
                    value={annMessage}
                    onChange={(e) => setAnnMessage(e.target.value)}
                    disabled={annBusy}
                    className="mt-1 w-full rounded-lg border border-[#CBD5E1] bg-white px-3 py-2 text-sm text-[#150A35]"
                  />
                </label>
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="block text-xs font-semibold text-[#334155]">
                    Audience
                    <select
                      value={annAudience}
                      onChange={(e) => setAnnAudience(e.target.value)}
                      disabled={annBusy}
                      className="mt-1 w-full rounded-lg border border-[#CBD5E1] bg-white px-3 py-2 text-sm text-[#150A35]"
                    >
                      <option value="all">All</option>
                      <option value="participants">Participants</option>
                      <option value="evaluators">Evaluators</option>
                      <option value="admins">Admins</option>
                    </select>
                  </label>
                  <label className="block text-xs font-semibold text-[#334155]">
                    Status
                    <select
                      value={annStatus}
                      onChange={(e) => setAnnStatus(e.target.value)}
                      disabled={annBusy}
                      className="mt-1 w-full rounded-lg border border-[#CBD5E1] bg-white px-3 py-2 text-sm text-[#150A35]"
                    >
                      <option value="published">Published</option>
                      <option value="draft">Draft</option>
                    </select>
                  </label>
                </div>
                <div className="flex gap-2">
                  <button
                    type="submit"
                    disabled={annBusy || !annTitle.trim() || !annMessage.trim()}
                    className="min-h-9 rounded-xl bg-[#7C4DFF] px-4 text-xs font-semibold text-white hover:bg-[#6838E8] disabled:opacity-60"
                  >
                    {annBusy ? 'Saving…' : 'Save announcement'}
                  </button>
                  <button
                    type="button"
                    disabled={annBusy}
                    onClick={() => setShowAnnouncementForm(false)}
                    className="min-h-9 rounded-xl border border-[#E5DCFF] bg-white px-4 text-xs font-semibold text-[#334155]"
                  >
                    Cancel
                  </button>
                </div>
              </form>
            )}
            {annFeedback.message && (
              <p
                role={annFeedback.type === 'error' ? 'alert' : 'status'}
                className={`mb-3 rounded-lg px-3 py-2 text-xs font-medium ${
                  annFeedback.type === 'error'
                    ? 'border border-rose-200 bg-rose-50 text-rose-900'
                    : 'border border-emerald-200 bg-emerald-50 text-emerald-900'
                }`}
              >
                {annFeedback.message}
              </p>
            )}
            {settings.announcements === null ? (
              <p className="text-sm text-slate-500">Announcements were not included by the admin service.</p>
            ) : settings.announcements.length === 0 ? (
              <p className="text-sm text-slate-500">The service returned no announcements.</p>
            ) : (
              <ul className="space-y-3">
                {settings.announcements.map((announcement, index) => (
                  <li
                    key={`${announcement.title || 'announcement'}-${announcement.createdAt || index}`}
                    className="rounded-xl border border-[#E5DCFF] bg-gradient-to-r from-white to-[#F5F2FF] p-4 shadow-sm"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <p className="text-sm font-semibold text-[#150A35]">
                        {announcement.title || 'Title not provided'}
                      </p>
                      <AdminStatusBadge status={announcement.status} />
                    </div>
                    {announcement.createdAt && (
                      <time className="mt-1 block text-xs text-slate-500" dateTime={announcement.createdAt}>
                        {announcement.createdAt}
                      </time>
                    )}
                    <p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-600">
                      {announcement.message || 'Message not provided'}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      )}
    </AdminCard>
  )
}

function EmptySettings({ loadState }) {
  return (
    <div className="rounded-xl border border-dashed border-[#DDD1FF] bg-gradient-to-br from-[#F5F7FC] to-[#F5F2FF] px-5 py-8 text-center">
      <p className="text-sm font-semibold text-[#150A35]">
        {loadState === 'loading' ? 'Loading event settings…' : 'Event settings unavailable'}
      </p>
      <p className="mt-1 text-xs leading-5 text-slate-500">
        Settings will appear here when the configured admin service returns them.
      </p>
    </div>
  )
}

export default AdminEventSettingsPanel
