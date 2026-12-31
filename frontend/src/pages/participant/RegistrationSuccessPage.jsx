import { useEffect, useState } from 'react'
import {
  ArrowRight,
  Atom,
  CheckCircle2,
  ExternalLink,
  MessageCircle,
  ShieldCheck,
} from 'lucide-react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import ParticipantSupportContact from '../../components/participant/ParticipantSupportContact.jsx'
import useParticipantRegistration from '../../components/participant/useParticipantRegistration.js'
import {
  getSafeWhatsAppCommunityUrl,
  isContinueAllowed,
  readWhatsAppConfirmation,
  saveWhatsAppConfirmation,
} from '../../config/communityConfig.js'
import { useEntryFlow } from '../../context/useEntryFlow.js'

const LAST_TEAM_ID_KEY = 'sazverse:last-registered-team-id'

function RegistrationSuccessPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const { session } = useEntryFlow()
  const { teamId: contextTeamId } = useParticipantRegistration()

  const stateTeamId = location.state?.teamId || ''
  const [resolvedTeamId] = useState(() => {
    const initial = String(stateTeamId || contextTeamId || '').trim()
    if (initial) return initial
    try {
      return String(globalThis.localStorage?.getItem(LAST_TEAM_ID_KEY) || '').trim()
    } catch {
      return ''
    }
  })

  useEffect(() => {
    if (!resolvedTeamId) return
    try {
      globalThis.localStorage?.setItem(LAST_TEAM_ID_KEY, resolvedTeamId)
    } catch {
      // Ignore storage quota errors in restricted browsing contexts.
    }
  }, [resolvedTeamId])

  const userId = session?.user?.id || ''
  const [hasJoined, setHasJoined] = useState(() =>
    readWhatsAppConfirmation(resolvedTeamId, userId),
  )

  const communityUrl = getSafeWhatsAppCommunityUrl()
  const canContinue = isContinueAllowed(hasJoined)

  const handleContinue = () => {
    if (!canContinue) return
    saveWhatsAppConfirmation(resolvedTeamId, userId)
    navigate('/participant/dashboard', { replace: true })
  }

  return (
    <main
      className="relative min-h-screen overflow-hidden bg-[#F8FAFF] text-slate-900"
      style={{ colorScheme: 'light' }}
    >
      <div className="pointer-events-none absolute -left-40 top-24 h-96 w-96 rounded-full bg-[#F0ABFC]/15 blur-3xl" />
      <div className="pointer-events-none absolute -right-40 top-80 h-96 w-96 rounded-full bg-[#A577FF]/10 blur-3xl" />

      <header className="relative z-10 border-b border-[#E0F7FA] bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-4xl items-center justify-between gap-4 px-4 py-4 sm:px-6">
          <Link
            to="/home"
            className="inline-flex min-w-0 items-center gap-3"
            aria-label="SA-ZVERSE-AI homepage"
          >
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-[#312E81] via-[#7C3AED] to-[#A577FF] text-white shadow-[0_8px_20px_rgba(124,58,237,0.22)]">
              <Atom size={21} strokeWidth={1.8} aria-hidden="true" />
            </span>
            <span className="truncate text-sm font-bold tracking-[0.12em] text-[#312E81] sm:text-base">
              SA-ZVERSE<span className="text-[#7C3AED]">-AI</span>
            </span>
          </Link>
        </div>
      </header>

      <div className="relative z-10 mx-auto max-w-3xl px-4 py-8 sm:px-6 sm:py-12">
        <section className="overflow-hidden rounded-3xl border border-white/90 bg-white shadow-[0_18px_52px_rgba(49,46,129,0.1)] ring-1 ring-[#E0F7FA]">
          <div className="bg-gradient-to-br from-[#312E81] via-[#5B21B6] to-[#7C3AED] px-6 py-8 text-white sm:px-8 sm:py-10">
            <div className="inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-white/15 ring-1 ring-white/25">
              <CheckCircle2 size={26} aria-hidden="true" />
            </div>
            <h1 className="mt-4 text-2xl font-bold tracking-tight sm:text-3xl">
              🎉 Your team has been successfully registered for SA-ZVERSE!
            </h1>
            {resolvedTeamId && (
              <p className="mt-3 inline-flex items-center gap-2 rounded-full border border-white/25 bg-white/10 px-3.5 py-1 text-xs font-semibold tracking-wide text-white/95">
                Team ID: <span className="font-mono">{resolvedTeamId}</span>
              </p>
            )}
          </div>

          <div className="space-y-6 p-6 sm:p-8">
            <div className="rounded-2xl border border-[#D1FAE5] bg-[#ECFDF5] p-5 sm:p-6">
              <div className="flex items-start gap-3">
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#059669] text-white">
                  <MessageCircle size={20} aria-hidden="true" />
                </span>
                <div className="min-w-0">
                  <p className="text-xs font-bold uppercase tracking-[0.14em] text-[#047857]">
                    Required Step · Team Leader
                  </p>
                  <h2 className="mt-1 text-lg font-bold text-[#064E3B]">
                    Join the Official WhatsApp Community
                  </h2>
                  <p className="mt-2 text-sm leading-6 text-[#065F46]">
                    Join our official SA-ZVERSE WhatsApp Community to receive important
                    announcements, event updates, instructions and coordination messages.
                  </p>
                </div>
              </div>

              <div className="mt-5">
                <a
                  href={communityUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-[#059669] px-6 py-3 text-sm font-bold text-white shadow-[0_8px_20px_rgba(5,150,105,0.25)] transition hover:bg-[#047857] focus:outline-none focus:ring-4 focus:ring-[#059669]/30 sm:w-auto"
                >
                  <span>💬 Join WhatsApp Community</span>
                  <ExternalLink size={16} aria-hidden="true" />
                </a>
              </div>
            </div>

            <div className="rounded-2xl border border-[#DDD6FE] bg-[#F5F3FF]/70 p-4 sm:p-5">
              <label
                htmlFor="whatsapp-community-confirmed"
                className="flex cursor-pointer items-start gap-3 text-sm font-semibold text-[#312E81]"
              >
                <input
                  id="whatsapp-community-confirmed"
                  type="checkbox"
                  checked={hasJoined}
                  onChange={(event) => setHasJoined(event.target.checked)}
                  className="mt-0.5 h-5 w-5 shrink-0 cursor-pointer rounded border-[#7C3AED] text-[#7C3AED] accent-[#7C3AED] focus:ring-2 focus:ring-[#7C3AED]/40"
                />
                <span className="leading-6">
                  I have joined the official SA-ZVERSE WhatsApp Community.
                </span>
              </label>
              <p className="mt-2 flex items-start gap-1.5 pl-8 text-xs leading-5 text-[#5B527A]">
                <ShieldCheck size={14} className="mt-0.5 shrink-0 text-[#7C3AED]" aria-hidden="true" />
                <span>
                  Team leader self-confirmation. You can return to this page later without
                  registering again.
                </span>
              </p>
            </div>

            <div className="flex flex-col-reverse gap-3 pt-1 sm:flex-row sm:items-center sm:justify-between">
              <p className="text-xs text-slate-500">
                {canContinue
                  ? 'Confirmed. You can now proceed to your participant dashboard.'
                  : 'Please confirm above to enable Continue.'}
              </p>
              <button
                type="button"
                disabled={!canContinue}
                onClick={handleContinue}
                className="inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#5B21B6] to-[#7C3AED] px-6 py-2.5 text-sm font-bold text-white shadow-[0_8px_20px_rgba(124,58,237,0.25)] transition hover:from-[#4C1D95] hover:to-[#6D28D9] disabled:cursor-not-allowed disabled:from-slate-300 disabled:to-slate-300 disabled:text-slate-500 disabled:shadow-none sm:w-auto"
              >
                <span>Continue</span>
                <ArrowRight size={16} aria-hidden="true" />
              </button>
            </div>
          </div>
        </section>

        <div className="mt-5">
          <ParticipantSupportContact variant="inline" />
        </div>
      </div>
    </main>
  )
}

export default RegistrationSuccessPage
