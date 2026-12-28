import { Mail, Phone, UsersRound } from 'lucide-react'
import DashboardCard from './DashboardCard.jsx'

function Detail({ label, value }) {
  return (
    <div className="min-w-0 rounded-xl border border-[#E5DCFF] bg-gradient-to-br from-white to-[#F5F2FF] p-3">
      <dt className="text-xs font-semibold text-slate-500">{label}</dt>
      <dd className="mt-1 break-words text-sm font-semibold text-[#150A35]">{value || 'Not provided'}</dd>
    </div>
  )
}

function TeamProfilePanel({ team, teamId }) {
  return (
    <DashboardCard
      id="team-profile"
      title="Team profile"
      description="Your team and primary contact details."
      icon={UsersRound}
    >
      {!team ? (
        <p className="rounded-2xl border border-dashed border-[#DDD1FF] bg-gradient-to-br from-[#F5F7FC] to-[#F5F2FF] px-4 py-7 text-center text-sm leading-6 text-slate-600">
          Team information will appear here once your team is registered.
        </p>
      ) : (
        <div className="space-y-6">
          <div className="relative isolate flex flex-col gap-3 overflow-hidden rounded-2xl bg-gradient-to-br from-[#150A35] via-[#2B1768] to-[#7C4DFF] p-5 text-white shadow-[0_12px_28px_rgba(16,28,54,0.16)] sm:flex-row sm:items-center sm:justify-between">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-[#D6C2FF]">Team name</p>
              <p className="mt-1 text-lg font-bold">{team.teamName || 'Not provided'}</p>
            </div>
            <div className="sm:text-right">
              <p className="text-xs font-semibold uppercase tracking-wide text-[#D6C2FF]">Team ID</p>
              <p className="mt-1 break-all font-mono text-sm font-semibold text-white">
                {teamId || 'Not issued'}
              </p>
            </div>
          </div>

          <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <Detail label="Team size" value={team.teamSize} />
            <Detail label="College" value={team.collegeName} />
            <Detail label="Department" value={team.department} />
            <Detail label="Team leader" value={team.leaderName} />
            <div className="min-w-0 rounded-xl border border-[#E5DCFF] bg-gradient-to-br from-white to-[#F5F7FC] p-3">
              <dt className="text-xs font-semibold text-slate-500">Leader email</dt>
              <dd className="mt-1 break-all text-sm font-semibold text-[#150A35]">
                {team.leaderEmail ? (
                  <a className="inline-flex items-center gap-1.5 text-[#7C4DFF] transition hover:text-[#A577FF]" href={`mailto:${team.leaderEmail}`}>
                    <Mail size={14} aria-hidden="true" />
                    {team.leaderEmail}
                  </a>
                ) : (
                  'Not provided'
                )}
              </dd>
            </div>
            <div className="min-w-0 rounded-xl border border-[#E5DCFF] bg-gradient-to-br from-white to-[#F5F7FC] p-3">
              <dt className="text-xs font-semibold text-slate-500">Leader phone</dt>
              <dd className="mt-1 text-sm font-semibold text-[#150A35]">
                {team.leaderPhone ? (
                  <a className="inline-flex items-center gap-1.5 text-[#7C4DFF] transition hover:text-[#A577FF]" href={`tel:${team.leaderPhone}`}>
                    <Phone size={14} aria-hidden="true" />
                    {team.leaderPhone}
                  </a>
                ) : (
                  'Not provided'
                )}
              </dd>
            </div>
          </dl>

          {team.members?.length > 0 && (
            <div className="border-t border-[#E5DCFF] pt-5">
              <h3 className="text-sm font-bold text-[#150A35]">Additional team members</h3>
              <ul className="mt-3 grid gap-2 sm:grid-cols-2">
                {team.members.map((member, index) => (
                  <li
                    key={`${member.email || member.name || 'member'}-${index}`}
                    className="rounded-xl border border-[#E5DCFF] bg-gradient-to-br from-white to-[#F5F2FF] px-4 py-3 transition hover:border-[#A577FF]"
                  >
                    <p className="text-sm font-semibold text-[#150A35]">
                      {member.name || `Member ${index + 1}`}
                    </p>
                    <p className="mt-1 break-all text-xs text-slate-500">
                      {[member.email, member.phone].filter(Boolean).join(' · ') || 'Contact details not provided'}
                    </p>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </DashboardCard>
  )
}

export default TeamProfilePanel
