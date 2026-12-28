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
      <div className="flex min-h-64 items-center justify-center rounded-2xl border border-dashed border-[#DDD1FF] bg-gradient-to-br from-[#F5F7FC] to-[#F5F2FF] px-5 text-center">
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
      className="rounded-2xl border border-[#E5DCFF] bg-gradient-to-br from-[#F8FBFF] to-[#F5F2FF] p-3 sm:p-5"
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
              tick={{ fill: '#150A35', fontSize: 12, fontWeight: 600 }}
            />
            <YAxis
              allowDecimals={false}
              axisLine={false}
              tickLine={false}
              tick={{ fill: '#64748B', fontSize: 11 }}
            />
            <Tooltip
              cursor={{ fill: '#E5DCFF', fillOpacity: 0.35 }}
              contentStyle={{
                border: '1px solid #E5DCFF',
                borderRadius: '14px',
                color: '#150A35',
                boxShadow: '0 12px 28px rgba(16, 28, 54, 0.12)',
              }}
            />
            <Legend
              verticalAlign="top"
              align="right"
              iconType="circle"
              wrapperStyle={{ fontSize: '12px', paddingBottom: '12px' }}
            />
            <Bar dataKey="Completed" fill="#7C4DFF" radius={[7, 7, 2, 2]} maxBarSize={76} />
            <Bar dataKey="Pending" fill="#A577FF" radius={[7, 7, 2, 2]} maxBarSize={76} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}

export default AdminOverviewChart
