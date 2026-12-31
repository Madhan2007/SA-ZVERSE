import { Mail } from 'lucide-react'

const SUPPORT_EMAIL = 'msruthi192008@gmail.com'

function ParticipantSupportContact({ variant = 'card' }) {
  if (variant === 'inline') {
    return (
      <span className="inline-flex flex-wrap items-center gap-1.5 text-xs leading-5 text-slate-600">
        <span>For any queries or assistance, contact us at:</span>
        <a
          href={`mailto:${SUPPORT_EMAIL}`}
          className="inline-flex items-center gap-1 font-semibold text-[#5B21B6] underline decoration-[#5B21B6]/40 underline-offset-2 transition hover:text-[#312E81] hover:decoration-[#312E81]"
        >
          <Mail size={13} aria-hidden="true" />
          <span>{SUPPORT_EMAIL}</span>
        </a>
      </span>
    )
  }

  return (
    <footer
      aria-label="Participant support contact"
      className="rounded-2xl border border-[#DBEAFE] bg-white px-5 py-4 shadow-[0_8px_24px_rgba(37,99,235,0.06)] sm:px-6"
    >
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-3">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#EAF2FF] text-[#2563EB]">
            <Mail size={18} strokeWidth={1.9} aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[#2563EB]">
              Help &amp; Support
            </p>
            <p className="mt-0.5 text-sm leading-6 text-[#101C36]">
              For any queries or assistance, contact us at:{' '}
              <a
                href={`mailto:${SUPPORT_EMAIL}`}
                className="break-all font-semibold text-[#1D4ED8] underline decoration-[#2563EB]/40 underline-offset-2 transition hover:text-[#1E40AF] hover:decoration-[#1E40AF]"
              >
                {SUPPORT_EMAIL}
              </a>
            </p>
          </div>
        </div>
        <a
          href={`mailto:${SUPPORT_EMAIL}`}
          className="inline-flex min-h-10 shrink-0 items-center justify-center gap-2 self-start rounded-xl border border-[#BFDBFE] bg-[#EAF2FF] px-4 text-sm font-semibold text-[#1D4ED8] transition hover:bg-[#DBEAFE] sm:self-auto"
        >
          <Mail size={15} aria-hidden="true" />
          Email Support
        </a>
      </div>
    </footer>
  )
}

export default ParticipantSupportContact
