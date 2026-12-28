import { Clock3, Trophy } from 'lucide-react'
import DashboardCard from './DashboardCard.jsx'
import DashboardStatusBadge from './DashboardStatusBadge.jsx'

function OfficialResultsCard({ resultsState, loading = false }) {
  const published = Boolean(resultsState?.published)
  const items = Array.isArray(resultsState?.results) ? resultsState.results : []
  const publishedAt = resultsState?.publishedAt
    ? new Date(resultsState.publishedAt).toLocaleString()
    : null

  return (
    <DashboardCard
      id="official-results"
      title="Official Results"
      description={
        published
          ? 'Official hackathon rankings announced by the organizers.'
          : 'Official results will appear here after Admin approval and publication.'
      }
      icon={Trophy}
      action={
        <DashboardStatusBadge status={published ? 'completed' : 'pending'}>
          {published ? 'Published' : 'Unpublished'}
        </DashboardStatusBadge>
      }
    >
      {loading ? (
        <div className="flex items-center gap-3 rounded-xl border border-[#A5F3FC] bg-[#F0FDFF] px-4 py-6 text-sm text-[#164E63]">
          <span className="h-4 w-4 animate-spin rounded-full border-2 border-[#A5F3FC] border-t-[#2563EB]" />
          Checking official results…
        </div>
      ) : !published || items.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-[#BFDBFE] bg-gradient-to-br from-[#EAF2FF] to-[#F0FDFF] px-5 py-8 text-center">
          <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl border border-[#DBEAFE] bg-white text-[#2563EB] shadow-sm">
            <Clock3 size={20} aria-hidden="true" />
          </span>
          <p className="mt-3 text-sm font-semibold text-[#101C36]">
            Results have not yet been officially announced. Please wait for the organizers.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {publishedAt && (
            <p className="text-xs font-medium text-slate-600">
              Published on <span className="font-semibold text-[#101C36]">{publishedAt}</span>
            </p>
          )}
          <div className="overflow-x-auto rounded-xl border border-[#DBEAFE] bg-white">
            <table className="min-w-full divide-y divide-[#DBEAFE] text-left text-sm">
              <thead className="bg-[#EAF2FF]/70 text-xs font-semibold uppercase tracking-wide text-[#334155]">
                <tr>
                  <th className="px-4 py-3">Rank</th>
                  <th className="px-4 py-3">Team</th>
                  <th className="px-4 py-3">College</th>
                  <th className="px-4 py-3">Project</th>
                  <th className="px-4 py-3">Domain</th>
                  <th className="px-4 py-3 text-right">Score</th>
                  <th className="px-4 py-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {items.map((row) => (
                  <tr
                    key={`${row.teamId || row.teamName}-${row.rank ?? 'unranked'}`}
                    className="transition-colors hover:bg-[#F0FDFF]"
                  >
                    <td className="px-4 py-3 font-bold text-[#101C36]">
                      {row.rank ? `#${row.rank}` : '—'}
                    </td>
                    <td className="px-4 py-3">
                      <p className="font-semibold text-[#101C36]">{row.teamName || '—'}</p>
                      {row.teamId && (
                        <p className="font-mono text-[11px] text-slate-500">{row.teamId}</p>
                      )}
                    </td>
                    <td className="px-4 py-3 text-slate-700">{row.college || '—'}</td>
                    <td className="px-4 py-3 text-slate-700">{row.projectTitle || '—'}</td>
                    <td className="px-4 py-3 text-slate-700">{row.domain || '—'}</td>
                    <td className="px-4 py-3 text-right font-semibold text-[#101C36]">
                      {typeof row.totalScore === 'number' ? row.totalScore.toFixed(1) : '—'}
                    </td>
                    <td className="px-4 py-3">
                      <DashboardStatusBadge status="completed">Published</DashboardStatusBadge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </DashboardCard>
  )
}

export default OfficialResultsCard
