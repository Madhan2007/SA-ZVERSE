import PolicyLinks from './PolicyLinks'
import { ArrowUp, Mail, MapPin } from 'lucide-react'

function Footer() {
  return (
    <footer id="contact" className="border-t border-white/[0.08] bg-[#050914] px-5 pb-8 pt-14 sm:px-8 sm:pt-16 lg:px-12">
      <div className="mx-auto max-w-7xl">
        <div className="grid gap-12 md:grid-cols-[1.2fr_0.8fr] md:gap-16">
          <div>
            <a href="#home" className="inline-flex items-center gap-3">
              <span className="flex h-10 w-10 items-center justify-center rounded-xl border border-violet-300/30 bg-violet-300/[0.08]">
                <span className="h-2.5 w-2.5 rounded-full bg-violet-300 shadow-[0_0_16px_4px_rgba(103,232,249,0.55)]" />
              </span>
              <span className="text-sm font-bold tracking-[0.17em] text-white">
                SA-ZVERSE<span className="text-violet-300">-AI</span>
              </span>
            </a>
            <p className="mt-5 max-w-md text-sm leading-7 text-slate-400">
              A space for the next generation of ideas in artificial
              intelligence. Event and organizer information will be published
              here when available.
            </p>
          </div>

          <div>
            <h2 className="text-xs font-semibold uppercase tracking-[0.2em] text-slate-200">
              Contact
            </h2>
            <div className="mt-5 space-y-4">
              <p className="flex items-start gap-3 text-sm text-slate-400">
                <Mail size={17} className="mt-0.5 shrink-0 text-violet-300" aria-hidden="true" />
                <span>Organizer contact details to be announced</span>
              </p>
              <p className="flex items-start gap-3 text-sm text-slate-400">
                <MapPin size={17} className="mt-0.5 shrink-0 text-violet-300" aria-hidden="true" />
                <span>Event venue details to be announced</span>
              </p>
            </div>
            <p className="mt-5 text-xs font-semibold text-slate-500">
              Contact details coming soon
            </p>
          </div>
        </div>

        <div className="mt-12 flex flex-col gap-3 border-t border-white/[0.08] pt-6 text-xs text-slate-500 sm:flex-row sm:items-center sm:justify-between">
          <p>© SA-ZVERSE-AI. All rights reserved.</p>
          <div className="text-violet-200"><PolicyLinks /></div>
          <a href="#home" className="inline-flex w-fit items-center gap-1.5 transition hover:text-violet-200">
            <span>Back to top</span>
            <ArrowUp size={15} strokeWidth={1.8} aria-hidden="true" />
          </a>
        </div>
      </div>
    </footer>
  )
}

export default Footer
