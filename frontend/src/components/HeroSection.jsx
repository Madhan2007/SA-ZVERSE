import { ArrowDown, ArrowUpRight, MoveUpRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useEntryFlow } from '../context/useEntryFlow.js'

function HeroSection() {
  const { session } = useEntryFlow()
  const isParticipantAuthenticated = session?.user?.role === 'participant'
  const primaryTo = isParticipantAuthenticated ? '/participant/dashboard' : '/participant/register'
  const primaryLabel = isParticipantAuthenticated ? 'Participant Dashboard' : 'Register Your Team'

  return (
    <section
      id="home"
      className="flex min-h-[calc(100svh-73px)] items-center bg-[#150A35] px-5 py-16 text-white sm:px-8 sm:py-20 lg:px-12"
    >
      <div className="mx-auto w-full max-w-7xl">
        <div className="max-w-3xl">
          <p className="mb-7 inline-flex items-center gap-2.5 rounded-full border border-violet-200/20 px-3.5 py-2 text-[10px] font-semibold uppercase tracking-[0.22em] text-violet-100/90 sm:text-xs">
            SA-ZVERSE-AI <span className="text-violet-300/50">/</span> THE NEXT FRONTIER
          </p>

          <h1 className="max-w-[660px] text-[clamp(3.2rem,7.2vw,6rem)] font-semibold leading-[0.9] tracking-[-0.075em] text-white">
            SA-ZVERSE-
            <span className="mt-2 block bg-gradient-to-r from-violet-200 via-sky-300 to-violet-300 bg-clip-text text-transparent">
              AI
            </span>
          </h1>

          <p
            id="event"
            className="mt-7 max-w-xl text-base leading-7 text-slate-200 sm:text-lg sm:leading-8"
          >
            Where human imagination meets machine intelligence. Explore the
            frontier of AI agents, new ideas, and the people shaping what comes
            next.
          </p>

          <div className="mt-9 flex flex-col gap-3 min-[420px]:flex-row">
            <Link
              to={primaryTo}
              className="group inline-flex min-h-12 items-center justify-center gap-3 rounded-full bg-violet-300 px-6 py-3 text-sm font-bold text-[#150A35] transition hover:-translate-y-0.5 hover:bg-violet-200"
            >
              {primaryLabel}
              <ArrowUpRight
                size={17}
                className="transition-transform group-hover:translate-x-0.5 group-hover:-translate-y-0.5"
                aria-hidden="true"
              />
            </Link>
            <a
              href="#event"
              className="inline-flex min-h-12 items-center justify-center gap-3 rounded-full border border-white/20 px-6 py-3 text-sm font-semibold text-white transition hover:border-violet-100/50"
            >
              Explore Event <MoveUpRight size={16} aria-hidden="true" />
            </a>
          </div>

          <div className="mt-12 flex items-center gap-4 border-t border-white/10 pt-5 sm:mt-16">
            <span className="flex h-9 w-9 items-center justify-center rounded-full border border-violet-100/25 text-violet-200">
              <ArrowDown size={16} aria-hidden="true" />
            </span>
            <p className="text-[11px] font-medium uppercase tracking-[0.2em] text-slate-300">
              Scroll to discover
            </p>
            <span className="ml-auto hidden h-px w-20 bg-violet-300/60 sm:block" />
          </div>
        </div>
      </div>
    </section>
  )
}

export default HeroSection
