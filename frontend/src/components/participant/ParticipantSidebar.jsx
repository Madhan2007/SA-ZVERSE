import {
  Bell,
  ClipboardCheck,
  FileText,
  LayoutDashboard,
  LogOut,
  UsersRound,
  Video,
} from 'lucide-react'
import { Link } from 'react-router-dom'

const navigationItems = [
  { id: 'dashboard-overview', label: 'Dashboard', icon: LayoutDashboard },
  { id: 'team-profile', label: 'Team Profile', icon: UsersRound },
  { id: 'demo-video-submission', label: 'Demo Video', icon: Video },
  { id: 'project-details', label: 'Project Details', icon: FileText },
  { id: 'submission-status', label: 'Submission Status', icon: ClipboardCheck },
  { id: 'notifications', label: 'Notifications', icon: Bell },
]

function NavigationItems({ activeSection, onSelect, onLogout, compact = false }) {
  const linkClass = (active) =>
    `inline-flex items-center gap-2.5 rounded-xl text-sm font-medium transition-all duration-200 ${
      compact ? 'shrink-0 px-3 py-2.5' : 'w-full px-3 py-3'
    } ${
      active
        ? compact
          ? 'border-b-2 border-[#A577FF] bg-white/10 text-[#F5F7FC]'
          : 'border-l-[3px] border-[#A577FF] bg-[#7C4DFF] text-[#F5F7FC] shadow-[0_8px_18px_rgba(21,10,53,0.35)]'
        : compact
          ? 'border-b-2 border-transparent text-[#E6E0F8] hover:bg-white/10 hover:text-[#F5F7FC]'
          : 'border-l-[3px] border-transparent text-[#C9BEE8] hover:border-[#A577FF]/60 hover:bg-white/8 hover:text-[#F5F7FC]'
    }`

  return (
    <>
      {navigationItems.map(({ id, label, icon: Icon }) => {
        const active = activeSection === id

        return (
          <a
            key={id}
            href={`#${id}`}
            onClick={(event) => {
              if (id === 'team-profile' || id === 'project-details') {
                event.preventDefault()
                window.scrollTo({ top: 0, behavior: 'smooth' })
              }
              onSelect(id)
            }}
            aria-current={active ? 'location' : undefined}
            className={linkClass(active)}
          >
            <Icon size={18} strokeWidth={1.8} aria-hidden="true" />
            <span>{label}</span>
          </a>
        )
      })}
      <button
        type="button"
        onClick={onLogout}
        title="End this participant session and return to sign in"
        className={`${linkClass(false)} ${compact ? '' : 'mt-3 border-t border-white/10 pt-4'}`}
      >
        <LogOut size={18} strokeWidth={1.8} aria-hidden="true" />
        <span>Logout</span>
      </button>
    </>
  )
}

function ParticipantSidebar({ activeSection, onSelect, onLogout }) {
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
          Participant portal
        </p>
        <nav aria-label="Participant dashboard navigation" className="space-y-1.5">
          <NavigationItems
            activeSection={activeSection}
            onSelect={onSelect}
            onLogout={onLogout}
          />
        </nav>

        <p className="mt-auto rounded-xl border border-white/10 bg-white/5 p-3 text-xs leading-5 text-[#D8CEF4]">
          Your participant session is active in this browser.
        </p>
      </aside>

      <div className="sticky top-0 z-30 border-b border-[#2B1B5E] bg-[#150A35] px-3 py-3 shadow-[0_8px_20px_rgba(21,10,53,0.2)] lg:hidden">
        <div className="mb-2 flex items-center gap-2 px-1">
          <span className="h-2 w-2 rounded-full bg-[#A577FF] shadow-[0_0_10px_rgba(165,119,255,0.75)]" />
          <span className="text-xs font-bold tracking-wide text-white">SA-ZVERSE-AI · PARTICIPANT</span>
        </div>
        <nav
          aria-label="Participant dashboard navigation"
          className="flex gap-1 overflow-x-auto [scrollbar-width:thin]"
        >
          <NavigationItems
            compact
            activeSection={activeSection}
            onSelect={onSelect}
            onLogout={onLogout}
          />
        </nav>
      </div>
    </>
  )
}

export default ParticipantSidebar
