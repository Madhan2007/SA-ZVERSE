import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

function AdminOverviewChart({ overview }) {
  const hasEvaluationCounts =
    Number.isSafeInteger(overview.evaluationsCompleted) &&
    Number.isSafeInteger(overview.pendingEvaluations)

  if (!hasEvaluationCounts) {
    return (
      <div className="flex min-h-64 items-center justify-center rounded-2xl border border-dashed border-[#BFDBFE] bg-gradient-to-br from-[#EAF2FF] to-[#F0FDFF] px-5 text-center">
        <p className="max-w-sm text-sm leading-6 text-[#475569]">
          Evaluation chart will appear when completed and pending evaluation counts are supplied by
          the admin service.
        </p>
      </div>
    )
  }

  const data = [
    {
      name: 'Evaluations',
      Completed: overview.evaluationsCompleted,
      Pending: overview.pendingEvaluations,
    },
  ]

  return (
    <div
      className="rounded-2xl border border-[#DBEAFE] bg-gradient-to-br from-[#F8FBFF] to-[#F0FDFF] p-3 sm:p-5"
      aria-label="Evaluation completion chart"
    >
      <div className="mb-1 flex items-center gap-2 px-2 pt-1">
        <span className="h-2 w-2 rounded-full bg-[#8B5CF6]" />
        <p className="text-xs font-semibold uppercase tracking-[0.1em] text-[#475569]">
          Backend evaluation snapshot
        </p>
      </div>
      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 12, right: 12, left: -12, bottom: 0 }}>
            <CartesianGrid stroke="#EDE9FE" strokeDasharray="4 4" vertical={false} />
            <XAxis
              dataKey="name"
              axisLine={false}
              tickLine={false}
              tick={{ fill: '#101C36', fontSize: 12, fontWeight: 600 }}
            />
            <YAxis
              allowDecimals={false}
              axisLine={false}
              tickLine={false}
              tick={{ fill: '#64748B', fontSize: 11 }}
            />
            <Tooltip
              cursor={{ fill: '#DBEAFE', fillOpacity: 0.35 }}
              contentStyle={{
                border: '1px solid #DBEAFE',
                borderRadius: '14px',
                color: '#101C36',
                boxShadow: '0 12px 28px rgba(16, 28, 54, 0.12)',
              }}
            />
            <Legend
              verticalAlign="top"
              align="right"
              iconType="circle"
              wrapperStyle={{ fontSize: '12px', paddingBottom: '12px' }}
            />
            <Bar dataKey="Completed" fill="#2563EB" radius={[7, 7, 2, 2]} maxBarSize={76} />
            <Bar dataKey="Pending" fill="#06B6D4" radius={[7, 7, 2, 2]} maxBarSize={76} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}

export default AdminOverviewChart
