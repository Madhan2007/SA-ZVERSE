function normalizeStatus(value) {
  return typeof value === 'string' ? value.trim() : ''
}

function AdminStatusBadge({ status }) {
  const rawStatus = normalizeStatus(status)
  const normalized = rawStatus.toLowerCase().replace(/[\s-]+/g, '_')
  const styles = {
    completed: 'border-[#99F6E4] bg-[#CCFBF1] text-[#0F766E]',
    complete: 'border-[#99F6E4] bg-[#CCFBF1] text-[#0F766E]',
    copied: 'border-[#99F6E4] bg-[#CCFBF1] text-[#0F766E]',
    submitted: 'border-[#99F6E4] bg-[#CCFBF1] text-[#0F766E]',
    approved: 'border-[#99F6E4] bg-[#CCFBF1] text-[#0F766E]',
    published: 'border-[#99F6E4] bg-[#CCFBF1] text-[#0F766E]',
    registration_open: 'border-[#99F6E4] bg-[#CCFBF1] text-[#0F766E]',
    in_progress: 'border-[#BFDBFE] bg-[#DBEAFE] text-[#1D4ED8]',
    under_review: 'border-[#BFDBFE] bg-[#DBEAFE] text-[#1D4ED8]',
    pending: 'border-[#FCD34D] bg-[#FFFBEB] text-[#92400E]',
    not_submitted: 'border-[#FCD34D] bg-[#FFFBEB] text-[#92400E]',
    draft: 'border-[#DBEAFE] bg-[#EAF2FF] text-[#334155]',
    rejected: 'border-[#FECDD3] bg-[#FFF1F2] text-[#BE123C]',
    registration_closed: 'border-[#FECDD3] bg-[#FFF1F2] text-[#BE123C]',
  }
  const label = rawStatus
    ? rawStatus.replace(/[_-]+/g, ' ').replace(/\b\w/g, (letter) => letter.toUpperCase())
    : 'Not reported'

  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-1 text-xs font-semibold ${
        styles[normalized] || 'border-[#DBEAFE] bg-[#EAF2FF] text-[#334155]'
      }`}
    >
      {label}
    </span>
  )
}

export default AdminStatusBadge
