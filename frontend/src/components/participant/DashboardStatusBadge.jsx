function DashboardStatusBadge({ status = 'pending', children }) {
  const styles = {
    completed: 'border-[#99F6E4] bg-[#CCFBF1] text-[#0F766E]',
    in_progress: 'border-[#BFDBFE] bg-[#DBEAFE] text-[#1D4ED8]',
    pending: 'border-[#FCD34D] bg-[#FFFBEB] text-[#92400E]',
  }
  const labels = {
    completed: 'Complete',
    in_progress: 'In progress',
    pending: 'Pending',
  }

  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-1 text-xs font-semibold ${styles[status] || styles.pending}`}
    >
      {children || labels[status] || labels.pending}
    </span>
  )
}

export default DashboardStatusBadge
