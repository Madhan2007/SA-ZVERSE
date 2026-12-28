function AdminCard({ id, title, description, icon: Icon, action, children, className = '' }) {
  return (
    <section
      id={id}
      className={`scroll-mt-24 overflow-hidden rounded-2xl border border-[#E5DCFF] bg-white shadow-[0_12px_30px_rgba(16,28,54,0.06)] transition-shadow duration-200 hover:shadow-[0_16px_38px_rgba(16,28,54,0.09)] ${className}`}
    >
      <div className="flex items-start justify-between gap-4 border-b border-[#F5F7FC] bg-gradient-to-r from-[#F5F7FC] via-white to-[#F5F2FF] px-5 py-5 sm:px-6">
        <div className="flex min-w-0 items-start gap-3">
          {Icon && (
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-[#E5DCFF] bg-white text-[#7C4DFF] shadow-sm">
              <Icon size={19} strokeWidth={1.8} aria-hidden="true" />
            </span>
          )}
          <div className="min-w-0">
            <h2 className="text-base font-bold tracking-tight text-[#150A35] sm:text-lg">{title}</h2>
            {description && <p className="mt-1 text-sm leading-5 text-slate-600">{description}</p>}
          </div>
        </div>
        {action}
      </div>
      <div className="p-5 sm:p-6">{children}</div>
    </section>
  )
}

const metricStyles = {
  ice: {
    surface: 'from-white to-[#F5F7FC]',
    border: 'border-[#E5DCFF]',
    icon: 'bg-[#E5DCFF] text-[#7C4DFF]',
    accent: 'bg-[#7C4DFF]',
  },
  blue: {
    surface: 'from-[#F5F7FC] to-white',
    border: 'border-[#DDD1FF]',
    icon: 'bg-white text-[#7C4DFF]',
    accent: 'bg-[#7C4DFF]',
  },
  cyan: {
    surface: 'from-white to-[#F5F2FF]',
    border: 'border-[#D6C2FF]',
    icon: 'bg-[#CFFAFE] text-[#0891B2]',
    accent: 'bg-[#A577FF]',
  },
}

export function AdminMetricCard({
  label,
  value,
  detail,
  icon: Icon,
  statusBadge,
  variant = 'ice',
}) {
  const styles = metricStyles[variant] || metricStyles.ice

  return (
    <article
      className={`group overflow-hidden rounded-2xl border ${styles.border} bg-gradient-to-br ${styles.surface} shadow-[0_10px_24px_rgba(16,28,54,0.05)] transition-all duration-200 hover:-translate-y-0.5 hover:shadow-[0_16px_30px_rgba(37,99,235,0.12)]`}
    >
      <div className={`h-1 w-full ${styles.accent}`} />
      <div className="p-5">
        <div className="flex items-start justify-between gap-3">
          <p className="text-[11px] font-bold uppercase tracking-[0.12em] text-[#475569]">
            {label}
          </p>
          <span className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl shadow-sm ${styles.icon}`}>
            <Icon size={20} strokeWidth={1.9} aria-hidden="true" />
          </span>
        </div>
        <p className="mt-2 break-words text-2xl font-bold tracking-tight text-[#150A35] sm:text-[1.7rem]">
          {value}
        </p>
        <div className="mt-4 flex min-h-8 flex-wrap items-center gap-2">
          {statusBadge}
          <p className="text-xs leading-5 text-slate-600">{detail}</p>
        </div>
      </div>
    </article>
  )
}

export default AdminCard
