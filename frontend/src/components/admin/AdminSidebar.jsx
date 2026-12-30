import {
  BarChart3,
  ClipboardList,
  Settings2,
  ShieldCheck,
  Trophy,
  UserRoundCog,
} from 'lucide-react'
import { useSyncExternalStore } from 'react'
import { Link } from 'react-router-dom'

const navigationItems = [
  { id: 'admin-overview', label: 'Dashboard', icon: BarChart3 },
  { id: 'admin-registration', label: 'Registration', icon: ShieldCheck },
  { id: 'admin-participants', label: 'Participants', icon: ClipboardList },
  { id: 'admin-evaluator', label: 'Evaluator', icon: UserRoundCog },
  { id: 'admin-ranking', label: 'Ranking & results', icon: Trophy },
  { id: 'admin-settings', label: 'Event settings', icon: Settings2 },
]

function NavigationLinks({ activeSection, compact = false }) {
  return navigationItems.map(({ id, label, icon: Icon }) => {
    const active = activeSection === id
    const layout = compact ? 'shrink-0 px-3 py-2.5' : 'w-full px-3 py-3'
    const state = active
      ? compact
        ? 'border-b-2 border-[#A577FF] bg-white/10 text-[#F5F7FC]'
        : 'border-l-[3px] border-[#A577FF] bg-[#7C4DFF] text-[#F5F7FC] shadow-[0_8px_18px_rgba(21,10,53,0.35)]'
      : compact
        ? 'border-b-2 border-transparent text-[#E6E0F8] hover:bg-white/10 hover:text-[#F5F7FC]'
        : 'border-l-[3px] border-transparent text-[#C9BEE8] hover:border-[#A577FF]/60 hover:bg-white/8 hover:text-[#F5F7FC]'

    return (
      <a
        key={id}
        href={`#${id}`}
        aria-current={active ? 'location' : undefined}
        className={`inline-flex items-center gap-2.5 rounded-xl text-sm font-medium transition-all duration-200 ${layout} ${state}`}
      >
        <Icon size={18} strokeWidth={1.8} aria-hidden="true" />
        <span>{label}</span>
      </a>
    )
  })
}

function subscribeToSection(onChange) {
  window.addEventListener('hashchange', onChange)
  return () => window.removeEventListener('hashchange', onChange)
}

function currentSection() {
  const hash = window.location.hash.slice(1)
  return navigationItems.find(({ id }) => id === hash)?.id ?? navigationItems[0].id
}

function AdminSidebar() {
  const activeSection = useSyncExternalStore(subscribeToSection, currentSection)
  return (
    <>
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col border-r border-[#2B1B5E] bg-gradient-to-b from-[#150A35] to-[#0E0624] px-4 py-6 lg:flex">
        <Link to="/home" className="mb-9 flex items-center gap-3 px-2">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-[#7C4DFF] to-[#A577FF] text-white shadow-[0_8px_20px_rgba(165,119,255,0.28)]">
            <span className="h-2.5 w-2.5 rounded-full bg-white shadow-[0_0_12px_4px_rgba(255,255,255,0.4)]" />
          </span>
          <span className="text-sm font-bold tracking-[0.12em] text-white">
            SA-ZVERSE<span className="text-[#C4A3FF]">-AI</span>
          </span>
        </Link>

        <p className="mb-3 px-3 text-[11px] font-semibold uppercase tracking-[0.16em] text-[#A899D6]">
          Admin console
        </p>
        <nav aria-label="Admin dashboard navigation" className="space-y-1.5">
          <NavigationLinks activeSection={activeSection} />
        </nav>

        <p className="mt-auto rounded-xl border border-white/10 bg-white/5 p-3 text-xs leading-5 text-[#D8CEF4]">
          Manage registrations, evaluations, and official results securely.
        </p>
      </aside>

      <div className="sticky top-0 z-30 border-b border-[#2B1B5E] bg-[#150A35] px-3 py-3 shadow-[0_8px_20px_rgba(21,10,53,0.2)] lg:hidden">
        <div className="mb-2 flex items-center gap-2 px-1">
          <span className="h-2 w-2 rounded-full bg-[#A577FF] shadow-[0_0_10px_rgba(165,119,255,0.75)]" />
          <span className="text-xs font-bold tracking-wide text-white">SA-ZVERSE-AI · ADMIN</span>
        </div>
        <nav
          aria-label="Admin dashboard navigation"
          className="flex gap-1 overflow-x-auto [scrollbar-width:thin]"
        >
          <NavigationLinks compact activeSection={activeSection} />
        </nav>
      </div>
    </>
  )
}

export default AdminSidebar
