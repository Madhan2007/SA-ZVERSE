import { Check, Circle, Clock3 } from 'lucide-react'
import DashboardStatusBadge from './DashboardStatusBadge.jsx'

const stages = [
  { key: 'teamRegistration', label: 'Team registration' },
  { key: 'projectSubmission', label: 'Project submission' },
  { key: 'level1Evaluation', label: 'Level 1 evaluation' },
  { key: 'level2Ranking', label: 'Level 2 ranking' },
  { key: 'finalResults', label: 'Final results' },
]

function SubmissionTimeline({ statuses }) {
  const completedCount = stages.filter((stage) => statuses[stage.key] === 'completed').length
  const completedPrefix = stages.reduce((count, stage, index) => {
    if (index !== count || statuses[stage.key] !== 'completed') return count
    return count + 1
  }, 0)
  const connectedSegments = Math.max(0, completedPrefix - 1)
  const connectedWidth = `${(connectedSegments / (stages.length - 1)) * 80}%`

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-semibold text-[#101C36]">
            {completedCount} of {stages.length} stages completed
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Track your progress from registration through final results.
          </p>
        </div>
        <span className="inline-flex w-fit items-center rounded-full border border-[#DBEAFE] bg-[#EAF2FF] px-3 py-1 text-xs font-semibold text-[#1D4ED8]">
          {completedCount}/{stages.length} complete
        </span>
      </div>
      <div
        className="h-1.5 overflow-hidden rounded-full bg-[#DBEAFE]"
        role="progressbar"
        aria-label="Confirmed completed submission stages"
        aria-valuemin={0}
        aria-valuemax={stages.length}
        aria-valuenow={completedCount}
      >
        <div
          className="h-full rounded-full bg-gradient-to-r from-[#2563EB] to-[#06B6D4] transition-[width] duration-500"
          style={{ width: `${(completedCount / stages.length) * 100}%` }}
        />
      </div>
      <div className="relative">
        <div className="absolute bottom-5 left-8 top-5 w-0.5 bg-[#DBEAFE] lg:bottom-auto lg:left-[10%] lg:right-[10%] lg:top-5 lg:h-0.5 lg:w-auto" />
        <div
          className="absolute left-[10%] top-5 hidden h-0.5 bg-[#06B6D4] transition-[width] duration-500 lg:block"
          style={{ width: connectedWidth }}
        />
        <ol className="relative grid gap-2 lg:grid-cols-5 lg:gap-0">
          {stages.map((stage) => {
            const status = statuses[stage.key] || 'pending'
            const StageIcon =
              status === 'completed' ? Check : status === 'in_progress' ? Clock3 : Circle

            return (
              <li
                key={stage.key}
                className="relative flex min-h-20 items-start gap-3 rounded-xl border border-[#DBEAFE] bg-white/95 p-3 shadow-sm transition-colors hover:border-[#A5F3FC] hover:bg-[#F0FDFF] lg:min-h-0 lg:flex-col lg:items-center lg:justify-start lg:rounded-none lg:border-0 lg:bg-transparent lg:p-0 lg:shadow-none lg:hover:bg-transparent lg:text-center"
              >
                <span
                  className={`relative z-10 mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-full border-2 shadow-sm transition-colors duration-200 lg:mt-0 ${
                    status === 'completed'
                      ? 'border-[#0F766E] bg-[#0F766E] text-white'
                      : status === 'in_progress'
                        ? 'border-[#2563EB] bg-[#DBEAFE] text-[#2563EB]'
                        : 'border-[#BFDBFE] bg-white text-[#94A3B8]'
                  }`}
                >
                  <StageIcon size={18} strokeWidth={2} aria-hidden="true" />
                </span>
                <div className="min-w-0 pt-1 lg:mt-3 lg:pt-0">
                  <p className="text-sm font-semibold text-[#101C36]">{stage.label}</p>
                  <div className="mt-1.5">
                    <DashboardStatusBadge status={status} />
                  </div>
                </div>
              </li>
            )
          })}
        </ol>
      </div>
    </div>
  )
}

export default SubmissionTimeline
