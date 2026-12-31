import { ArrowLeft, ArrowRight, Atom, Sparkles } from 'lucide-react'
import { Link } from 'react-router-dom'
import ParticipantSupportContact from './ParticipantSupportContact.jsx'

const registrationSteps = [
  { number: 1, label: 'Team details' },
  { number: 2, label: 'Project details' },
]

function RegistrationShell({ step, title, description, children }) {
  return (
    <main
      className="relative min-h-screen overflow-hidden bg-[#F8FAFF] text-slate-900"
      style={{ colorScheme: 'light' }}
    >
      <div className="pointer-events-none absolute -left-40 top-28 h-96 w-96 rounded-full bg-[#F0ABFC]/15 blur-3xl" />
      <div className="pointer-events-none absolute -right-40 top-[34rem] h-96 w-96 rounded-full bg-[#A577FF]/10 blur-3xl" />

      <header className="relative z-10 border-b border-[#E0F7FA] bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-4 sm:px-6 lg:px-8">
          <Link to="/home" className="inline-flex min-w-0 items-center gap-3" aria-label="SA-ZVERSE-AI homepage">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-[#312E81] via-[#7C3AED] to-[#A577FF] text-white shadow-[0_8px_20px_rgba(124,58,237,0.22)]">
              <Atom size={21} strokeWidth={1.8} aria-hidden="true" />
            </span>
            <span className="truncate text-sm font-bold tracking-[0.12em] text-[#312E81] sm:text-base">
              SA-ZVERSE<span className="text-[#7C3AED]">-AI</span>
              <span className="ml-2 hidden border-l border-[#E0F7FA] pl-2 text-xs font-semibold tracking-normal text-slate-500 sm:inline">
                Aurora AI registration
              </span>
            </span>
          </Link>
          <Link
            to="/home"
            className="inline-flex shrink-0 items-center gap-2 rounded-xl px-3 py-2 text-sm font-semibold text-[#312E81] transition hover:bg-[#F0F0FF] hover:text-[#7C3AED]"
          >
            <ArrowLeft size={16} aria-hidden="true" />
            <span className="hidden sm:inline">Back to homepage</span>
            <span className="sm:hidden">Home</span>
          </Link>
        </div>
      </header>

      <div className="relative z-10 mx-auto max-w-6xl px-4 py-7 sm:px-6 sm:py-9 lg:px-8">
        <section className="relative isolate mb-6 overflow-hidden rounded-3xl bg-gradient-to-br from-[#312E81] via-[#5B21B6] to-[#A577FF] px-5 py-6 text-white shadow-[0_20px_48px_rgba(49,46,129,0.2)] sm:px-8 sm:py-8">
          <div className="pointer-events-none absolute -right-12 -top-24 hidden h-72 w-72 rounded-full border border-white/15 sm:block" />
          <div className="pointer-events-none absolute -right-2 -top-14 hidden h-52 w-52 rounded-full border border-[#F0ABFC]/25 sm:block" />
          <div className="pointer-events-none absolute right-8 top-6 hidden h-2 w-2 rounded-full bg-[#F0ABFC] shadow-[0_0_18px_6px_rgba(240,171,252,0.45)] sm:block" />
          <div className="pointer-events-none absolute right-28 top-24 hidden h-1.5 w-1.5 rounded-full bg-[#E0F7FA] shadow-[0_0_14px_4px_rgba(224,247,250,0.35)] sm:block" />
          <div className="relative z-10 max-w-3xl">
            <p className="inline-flex items-center gap-2 text-xs font-bold uppercase tracking-[0.18em] text-[#E0F7FA]">
              <Sparkles size={14} aria-hidden="true" />
              Aurora AI · Participant registration
            </p>
            <h1 className="mt-3 text-2xl font-bold tracking-tight text-white sm:text-3xl">
              {title}
            </h1>
            <p className="mt-2 max-w-2xl text-sm leading-6 text-white/85 sm:text-base">
              {description}
            </p>
          </div>
          <Atom
            className="pointer-events-none absolute right-12 top-1/2 hidden -translate-y-1/2 text-white/25 sm:block"
            size={112}
            strokeWidth={0.8}
            aria-hidden="true"
          />
        </section>

        <section className="overflow-hidden rounded-3xl border border-white/90 bg-white/90 shadow-[0_18px_52px_rgba(49,46,129,0.1)] ring-1 ring-[#E0F7FA] backdrop-blur">
          <div className="border-b border-[#E0F7FA] bg-gradient-to-r from-[#F8FAFF] via-white to-[#E0F7FA]/50 px-5 py-5 sm:px-8">
            <div className="mb-5 flex items-center justify-between gap-3">
              <p className="rounded-full border border-[#DDD6FE] bg-[#F5F3FF] px-3 py-1.5 text-xs font-bold text-[#5B21B6]">
                Step {step} of 2
              </p>
              <p className="text-xs font-semibold text-slate-500">Your progress</p>
            </div>
            <ol className="grid grid-cols-2 gap-3" aria-label="Registration progress">
              {registrationSteps.map((item) => {
                const isCurrent = item.number === step
                const isComplete = item.number < step

                return (
                  <li
                    key={item.number}
                    aria-current={isCurrent ? 'step' : undefined}
                    className={`flex min-w-0 items-center gap-3 rounded-2xl border px-3 py-3 transition-all duration-300 sm:px-4 ${
                      isCurrent
                        ? 'border-[#C4B5FD] bg-white shadow-[0_8px_20px_rgba(124,58,237,0.1)]'
                        : isComplete
                          ? 'border-[#D6C2FF] bg-[#F5F2FF]'
                          : 'border-[#E0F7FA] bg-white/70'
                    }`}
                  >
                    <span
                      className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-sm font-bold transition-all duration-300 ${
                        isCurrent
                          ? 'bg-gradient-to-br from-[#7C3AED] to-[#A577FF] text-white shadow-[0_5px_14px_rgba(124,58,237,0.24)]'
                          : isComplete
                            ? 'bg-[#A577FF] text-white'
                            : 'border border-[#C7D2FE] bg-white text-[#6B7280]'
                      }`}
                    >
                      {item.number}
                    </span>
                    <span
                      className={`min-w-0 text-xs font-bold sm:text-sm ${
                        isCurrent || isComplete ? 'text-[#312E81]' : 'text-slate-500'
                      }`}
                    >
                      {item.label}
                    </span>
                  </li>
                )
              })}
            </ol>
            <div className="mt-5 h-2 overflow-hidden rounded-full bg-[#E0F7FA]">
              <div
                className={`h-full rounded-full bg-gradient-to-r from-[#7C3AED] via-[#A855F7] to-[#A577FF] transition-[width] duration-500 ${
                  step === 1 ? 'w-1/2' : 'w-full'
                }`}
              />
            </div>
          </div>

          <div className="p-4 sm:p-7 lg:p-8">{children}</div>
        </section>

        <div className="mt-5 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <ParticipantSupportContact variant="inline" />
          {step === 1 ? null : (
            <span className="hidden items-center gap-1 text-xs font-medium text-slate-400 sm:inline-flex">
              Project details <ArrowRight size={13} aria-hidden="true" />
            </span>
          )}
        </div>
      </div>
    </main>
  )
}

export default RegistrationShell
