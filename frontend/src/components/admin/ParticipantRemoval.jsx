import { useState } from 'react'
import { participantRemoval } from '../../services/adminService.js'

export default function ParticipantRemoval({ teamId, accessToken }) {
  const [members, setMembers] = useState([])
  const [index, setIndex] = useState(0)
  const [email, setEmail] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [receipt, setReceipt] = useState(null)
  const member = members[index]

  async function request(deleting) {
    if (busy || (deleting && (!member || member.blocked || email !== member.email))) return
    setBusy(true)
    setError('')
    try {
      const data = await participantRemoval(teamId, accessToken, deleting ? {
        action: 'delete', participant_id: member.id, email, revision: member.revision,
      } : { action: 'preview' })
      if (deleting && data?.deleted) {
        setReceipt(data)
        if (!data.cleanupPending) window.location.reload()
      } else if (!deleting && data?.members?.length) {
        setIndex(0)
        setMembers(data.members)
      } else {
        setError('Refresh the dashboard to check the current team.')
      }
    } catch (err) {
      setError(err.message || 'Refresh the dashboard to check the current team.')
      setMembers([])
      setEmail('')
    } finally {
      setBusy(false)
    }
  }

  if (!teamId || !accessToken) return null
  if (receipt) return (
    <div role="status" className="mt-4 break-words text-sm">
      Participant deleted. {receipt.cleanupPending && `Document cleanup needs review. Receipt ${receipt.receipt}.`}
      <button type="button" className="ml-2 underline" onClick={() => window.location.reload()}>Refresh dashboard</button>
    </div>
  )
  return (
    <div className="mt-4 text-sm">
      {!member ? (
        <button type="button" disabled={busy} onClick={() => request(false)}
          className="rounded-lg border border-red-200 px-3 py-2 font-semibold text-red-700 hover:bg-red-50">
          {busy ? 'Checking records…' : 'Delete participant'}
        </button>
      ) : (
        <fieldset disabled={busy} className="min-w-0 space-y-3 rounded-xl border border-red-200 bg-red-50 p-4 text-left text-red-950">
          <h4 className="font-bold">Permanently delete participant?</h4>
          {members.length > 1 && (
            <select aria-label="Participant to delete" value={index} className="w-full rounded border bg-white p-2"
              onChange={event => { setIndex(Number(event.target.value)); setEmail('') }}>
              {members.map((item, i) => <option key={item.id} value={i}>{item.name} ({item.email})</option>)}
            </select>
          )}
          <p className="break-words">{member.name} · {member.team}<br /><strong className="break-all">{member.email}</strong></p>
          {member.blocked ? <p role="alert">{member.blocked}</p> : (
            <>
              <p>This removes the login, profile, registration, invitations and team membership. This cannot be undone.</p>
              <p>{member.solo
                ? `The last member’s team will also be deleted, including projects (${member.projects.join(', ') || 'none'}), submissions (${member.submissions}), documents (${member.documents}) and assignments (${member.assignments}).`
                : 'The other members, team and projects will remain.'} Google Drive files stay untouched.</p>
              <label className="block">Type the participant’s email to confirm
                <input autoComplete="off" spellCheck="false" value={email} onChange={event => setEmail(event.target.value)}
                  className="mt-1 w-full rounded-lg border border-red-300 bg-white p-2" />
              </label>
              <button type="button" disabled={!member.email || email !== member.email} onClick={() => request(true)}
                className="mr-3 rounded-lg bg-red-700 px-3 py-2 font-semibold text-white disabled:opacity-50">
                {busy ? 'Deleting…' : 'Permanently delete'}
              </button>
            </>
          )}
          <button type="button" className="underline" onClick={() => { setMembers([]); setEmail('') }}>Cancel</button>
        </fieldset>
      )}
      {error && <p role="alert" className="mt-2 text-red-700">{error}</p>}
    </div>
  )
}
