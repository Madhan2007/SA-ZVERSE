import { NavLink, useNavigate } from "react-router-dom";
import {
  ClipboardCheck,
  History,
  LayoutDashboard,
  ListOrdered,
  LockKeyhole,
  LogOut,
  ShieldCheck,
  X,
} from "lucide-react";
import { cn } from "../../utils/cn";
import { useEvaluatorAuth } from "../../context/EvaluatorAuthContext";

const NAV_ITEMS = [
  { to: "/evaluator/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { to: "/evaluator/level1", label: "Level 1 Evaluation", icon: ClipboardCheck },
  { to: "/evaluator/level2", label: "Level 2 Ranking", icon: ListOrdered, requiresLevel2: true },
  { to: "/evaluator/history", label: "Evaluation History", icon: History },
];

export default function EvaluatorSidebar({ open, onClose, stageStatus }) {
  const { evaluator, logout } = useEvaluatorAuth();
  const navigate = useNavigate();
  const level2Unlocked = Boolean(stageStatus?.level2Unlocked);

  const handleLogout = async () => {
    await logout();
    onClose?.();
    navigate("/evaluator/login", { replace: true });
  };

  const navContent = (
    <div className="flex h-full flex-col">
      {/* Branding */}
      <div className="flex items-center justify-between gap-3 border-b border-blue-400/12 px-5 py-5">
        <div className="flex items-center gap-3">
          <div className="relative flex h-10 w-10 items-center justify-center rounded-xl border border-purple-400/35 bg-gradient-to-br from-blue-600/35 to-violet-500/15 text-violet-300 shadow-[0_0_20px_-6px_rgba(34,211,238,0.55)]">
            <ShieldCheck className="h-5 w-5" strokeWidth={1.8} />
          </div>
          <div className="min-w-0">
            <div className="font-display text-sm font-bold tracking-wide text-white">
              SA-ZVERSE<span className="text-purple-400">-AI</span>
            </div>
            <div className="text-[10px] font-medium uppercase tracking-[0.14em] text-slate-400">
              Evaluator Portal
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded-lg p-1.5 text-slate-400 hover:bg-white/5 hover:text-white lg:hidden"
          aria-label="Close navigation"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      {/* Navigation */}
      <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-5" aria-label="Evaluator navigation">
        <p className="px-3 pb-2 text-[10px] font-semibold uppercase tracking-[0.15em] text-slate-500">
          Evaluation Workspace
        </p>
        {NAV_ITEMS.map(({ to, label, icon: Icon, requiresLevel2 }) => {
          const locked = requiresLevel2 && !level2Unlocked;
          return (
            <NavLink
              key={to}
              to={to}
              onClick={onClose}
              className={({ isActive }) =>
                cn(
                  "group relative flex items-center justify-between gap-2 rounded-lg px-3 py-2.5 text-sm font-medium transition-all",
                  isActive
                    ? "bg-gradient-to-r from-blue-600/25 to-violet-500/8 text-white ring-1 ring-purple-400/25"
                    : "text-slate-400 hover:bg-blue-500/8 hover:text-slate-100",
                  locked && "opacity-75"
                )
              }
            >
              {({ isActive }) => (
                <>
                  {isActive && (
                    <span className="absolute inset-y-2 left-0 w-0.5 rounded-full bg-purple-400 shadow-[0_0_10px_rgba(34,211,238,0.9)]" />
                  )}
                  <span className="flex items-center gap-3">
                    <Icon className="h-[18px] w-[18px]" strokeWidth={1.8} />
                    <span>{label}</span>
                  </span>
                  {locked && <LockKeyhole className="h-3.5 w-3.5 text-amber-400/80" />}
                </>
              )}
            </NavLink>
          );
        })}

        <div className="pt-5">
          <p className="px-3 pb-2 text-[10px] font-semibold uppercase tracking-[0.15em] text-slate-500">
            Session
          </p>
          <button
            type="button"
            onClick={handleLogout}
            className="flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium text-slate-400 transition hover:bg-rose-500/10 hover:text-rose-300"
          >
            <LogOut className="h-[18px] w-[18px]" strokeWidth={1.8} />
            Logout
          </button>
        </div>
      </nav>

      {/* Stage footer */}
      <div className="border-t border-blue-400/12 p-4">
        <div className="rounded-xl border border-blue-400/15 bg-[#071024]/90 p-3">
          <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500">
            Active Stage
          </p>
          <p className="mt-1 flex items-center gap-2 text-xs font-semibold text-violet-300">
            <span className="h-1.5 w-1.5 rounded-full bg-purple-400 shadow-[0_0_8px_rgba(34,211,238,0.9)]" />
            {stageStatus?.currentStageLabel || "Level 1 · Technical Evaluation"}
          </p>
          {stageStatus && !stageStatus.level2Unlocked && (
            <p className="mt-2 text-[11px] text-slate-400">
              L1 finalized:{" "}
              <span className="font-medium text-slate-200">
                {stageStatus.finalizedCount}/{stageStatus.requiredFinalizations}
              </span>
            </p>
          )}
        </div>
        <div className="mt-3 flex items-center gap-2.5 px-1">
          <div className="flex h-8 w-8 items-center justify-center rounded-full border border-purple-400/25 bg-blue-600/20 text-[11px] font-semibold text-violet-200">
            {evaluator?.initials || "EV"}
          </div>
          <div className="min-w-0">
            <p className="truncate text-xs font-medium text-slate-200">
              {evaluator?.name || "Evaluator"}
            </p>
            <p className="truncate text-[10px] text-slate-500">{evaluator?.role || "Technical Evaluator"}</p>
          </div>
        </div>
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-blue-400/12 bg-[#060c1b]/95 backdrop-blur-xl lg:block">
        {navContent}
      </aside>

      {/* Mobile / tablet drawer */}
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div
            className="absolute inset-0 bg-black/70 backdrop-blur-sm"
            onClick={onClose}
            aria-hidden="true"
          />
          <aside className="absolute inset-y-0 left-0 w-72 max-w-[85vw] border-r border-blue-400/15 bg-[#060c1b] shadow-2xl">
            {navContent}
          </aside>
        </div>
      )}
    </>
  );
}
