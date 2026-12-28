import { useState } from 'react'
import { ArrowUpRight, Menu, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useEntryFlow } from '../context/useEntryFlow.js'

function Navbar() {
  const [menuOpen, setMenuOpen] = useState(false)
  const { session } = useEntryFlow()
  const isParticipantAuthenticated = session?.user?.role === 'participant'

  const links = [
    { label: 'Home', to: '/home' },
    {
      label: isParticipantAuthenticated ? 'Participant Dashboard' : 'Participant',
      to: isParticipantAuthenticated ? '/participant/dashboard' : '/participant/register',
    },
    { label: 'Evaluator', to: '/evaluator/login' },
    { label: 'Admin', to: '/admin' },
  ]
  const ctaTo = isParticipantAuthenticated ? '/participant/dashboard' : '/participant/register'
  const ctaLabel = isParticipantAuthenticated ? 'Participant Dashboard' : 'Register Now'

  const closeMenu = () => setMenuOpen(false)

  return (
    <header className="relative z-20 border-b border-white/[0.08] bg-[#050a17]/75 backdrop-blur-xl">
      <nav
        aria-label="Main navigation"
        className="mx-auto flex max-w-7xl items-center justify-between px-5 py-4 sm:px-8 lg:px-12"
      >
        <Link
          to="/home"
          onClick={closeMenu}
          className="group flex items-center gap-3"
          aria-label="SA-ZVERSE-AI home"
        >
          <span className="relative flex h-10 w-10 items-center justify-center rounded-xl border border-violet-300/30 bg-violet-300/[0.08]">
            <span className="absolute inset-1 rounded-lg border border-violet-200/20" />
            <span className="h-2.5 w-2.5 rounded-full bg-violet-300 shadow-[0_0_16px_4px_rgba(103,232,249,0.65)]" />
          </span>
          <span className="text-sm font-bold tracking-[0.17em] text-white sm:text-base">
            SA-ZVERSE<span className="text-violet-300">-AI</span>
          </span>
        </Link>

        <div className="hidden items-center gap-8 md:flex">
          {links.map((link) => (
            <Link
              key={link.label}
              to={link.to}
              className="text-sm text-slate-300 transition-colors hover:text-violet-200"
            >
              {link.label}
            </Link>
          ))}
        </div>

        <Link
          to={ctaTo}
          onClick={closeMenu}
          className="hidden items-center gap-2 rounded-full border border-violet-300/40 bg-violet-300/[0.08] px-5 py-2.5 text-sm font-semibold text-violet-100 transition hover:border-violet-200 hover:bg-violet-300/[0.16] md:inline-flex"
        >
          {ctaLabel} <ArrowUpRight size={16} aria-hidden="true" />
        </Link>

        <button
          type="button"
          aria-label={menuOpen ? 'Close navigation menu' : 'Open navigation menu'}
          aria-expanded={menuOpen}
          aria-controls="mobile-navigation"
          onClick={() => setMenuOpen((open) => !open)}
          className="inline-flex h-10 w-10 items-center justify-center rounded-lg border border-white/10 text-slate-100 transition hover:border-violet-200/40 hover:text-violet-200 md:hidden"
        >
          {menuOpen ? <X size={20} /> : <Menu size={20} />}
        </button>
      </nav>

      {menuOpen && (
        <div
          id="mobile-navigation"
          className="absolute inset-x-0 top-full border-b border-white/10 bg-[#080e1d]/95 px-5 py-5 shadow-2xl backdrop-blur-xl md:hidden"
        >
          <div className="mx-auto flex max-w-7xl flex-col gap-1">
            {links.map((link) => (
              <Link
                key={link.label}
                to={link.to}
                onClick={closeMenu}
                className="rounded-lg px-3 py-3 text-sm text-slate-200 transition hover:bg-white/[0.06] hover:text-violet-200"
              >
                {link.label}
              </Link>
            ))}
            <Link
              to={ctaTo}
              onClick={closeMenu}
              className="mt-2 inline-flex items-center justify-center gap-2 rounded-full bg-violet-300 px-5 py-3 text-sm font-bold text-slate-950 transition hover:bg-violet-200"
            >
              {ctaLabel} <ArrowUpRight size={16} aria-hidden="true" />
            </Link>
          </div>
        </div>
      )}
    </header>
  )
}

export default Navbar
