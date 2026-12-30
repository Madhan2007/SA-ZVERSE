import { useState } from 'react'
import { Megaphone, Plus, Settings2 } from 'lucide-react'
import AdminCard from './AdminCard.jsx'
import AdminStatusBadge from './AdminStatusBadge.jsx'
import {
  createAdminAnnouncement,
  createAdminDomain,
} from '../../services/adminService.js'

const hiddenConfigKeys = new Set(['id', 'hackathonId', 'hackathon_id'])

function formatConfigLabel(key) {
  return key
    .replace(/([a-z])([A-Z])/g, '$1 $2')
    .replace(/[_-]+/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
}

function displayValue(key, value) {
  if (typeof value === 'string') {
    if (!value) return 'Not provided'
    if (key.toLowerCase() === 'status') {
      return value.replace(/[_-]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
    }
    return value
  }
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  if (value === null || value === undefined) return 'Not provided'
  return 'Configured'
}

function RubricDisplay({ rubric }) {
  const criteria = Array.isArray(rubric?.criteria) ? rubric.criteria : []
  if (criteria.length === 0) {
    return (
      <p className="rounded-xl border border-dashed border-[#DDD1FF] bg-[#F5F7FC] px-4 py-4 text-sm text-slate-600">
        No evaluation criteria details are available yet.
      </p>
    )
  }
  const totalMarks =
    rubric?.approvedMaxMarks ??
    criteria.reduce((sum, item) => sum + Number(item?.maxMarks || 0), 0)

  return (
    <div className="space-y-3">
      {rubric?.notice && (
        <p className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs leading-5 text-amber-950">
          {rubric.notice}
        </p>
      )}
      <div className="overflow-x-auto rounded-2xl border border-[#E5DCFF] shadow-sm">
        <table className="min-w-[520px] w-full border-collapse text-left text-sm">
          <thead className="bg-[#150A35] text-xs font-semibold uppercase tracking-wide text-[#F5F7FC]">
            <tr>
              <th scope="col" className="px-4 py-3">Criterion</th>
              <th scope="col" className="px-4 py-3">Description</th>
              <th scope="col" className="px-4 py-3 text-right">Max Marks</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#F5F7FC] bg-white">
            {criteria.map((criterion, index) => (
              <tr key={criterion.id || criterion.name || criterion.label || index}>
                <td className="px-4 py-3 font-semibold text-[#150A35]">
                  {criterion.name || criterion.label || `Criterion ${index + 1}`}
                </td>
                <td className="px-4 py-3 text-xs leading-5 text-slate-600">
                  {criterion.description || '—'}
                </td>
                <td className="px-4 py-3 text-right font-semibold tabular-nums text-[#150A35]">
                  {criterion.maxMarks ?? '—'}
                </td>
              </tr>
            ))}
            <tr className="bg-[#F5F2FF] font-bold text-[#150A35]">
              <td colSpan={2} className="px-4 py-3">Total</td>
              <td className="px-4 py-3 text-right tabular-nums">{totalMarks}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  )
}

function AdminEventSettingsPanel({
  settings,
  permissions,
  loadState,
  accessToken = null,
  onSettingsUpdated = null,
}) {
  const eventEntries = settings?.eventConfiguration
    ? Object.entries(settings.eventConfiguration).filter(([key]) => !hiddenConfigKeys.has(key))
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
                    <dt className="text-xs font-semibold text-slate-500">
                      {formatConfigLabel(key)}
                    </dt>
                    <dd className="mt-1 whitespace-pre-wrap break-words text-sm text-slate-800">
                      {displayValue(key, value)}
                    </dd>
                  </div>
                ))}
              </dl>
            ) : (
              <div className="rounded-xl border border-dashed border-[#DDD1FF] bg-[#F5F7FC] px-4 py-5 text-sm text-slate-600">
                Event configuration is not available yet.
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
              <p className="text-sm text-slate-500">Domain settings are not available yet.</p>
            ) : settings.domains.length === 0 ? (
              <p className="text-sm text-slate-500">No project domains have been added yet.</p>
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
                  Rubric v1 is locked read-only pending formal organizer approval.
                </p>
              </div>
            </div>
            {settings.rubric ? (
              <RubricDisplay rubric={settings.rubric} />
            ) : (
              <p className="text-sm text-slate-500">Rubric details are not available yet.</p>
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
              <p className="text-sm text-slate-500">Announcements are not available yet.</p>
            ) : settings.announcements.length === 0 ? (
              <p className="text-sm text-slate-500">No announcements have been published yet.</p>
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
        Settings will appear here once event configuration is loaded.
      </p>
    </div>
  )
}

export default AdminEventSettingsPanel
