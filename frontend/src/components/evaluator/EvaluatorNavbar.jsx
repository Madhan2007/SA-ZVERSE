import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Bell,
  ChevronDown,
  FlaskConical,
  LogOut,
  Menu,
  ShieldCheck,
  UserRound,
} from "lucide-react";
import { useEvaluatorAuth } from "../../context/EvaluatorAuthContext";
import { formatDateTime } from "../../utils/evaluatorFormat";
import { StatusBadge } from "./EvaluatorUI";
import { mockControls } from "../../services/evaluatorRepository";

export default function EvaluatorNavbar({ onOpenSidebar, notifications = [], stageStatus, onDevControlChange }) {
  const { evaluator, logout, isMockMode } = useEvaluatorAuth();
  const navigate = useNavigate();
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [simulateError, setSimulateError] = useState(false);
  const [mockConfig, setMockConfig] = useState(null);
  const [mockControlError, setMockControlError] = useState("");

  useEffect(() => {
    if (!import.meta.env.DEV || !isMockMode) return undefined;
    let active = true;
    import("../../services/mock/evaluatorMockConfig.js")
      .then((config) => {
        if (active) setMockConfig(config);
      })
      .catch((error) => {
        if (active) {
          setMockControlError(error?.message || "Development mock configuration could not load.");
        }
      });
    mockControls?.isMockErrorSimulationEnabled?.()
      .then((enabled) => {
        if (active) setSimulateError(enabled);
      })
      .catch((error) => {
        if (active) {
          setMockControlError(error?.message || "Mock controls could not load.");
        }
      });
    return () => {
      active = false;
    };
  }, [isMockMode]);

  const handleLogout = async () => {
    await logout();
    navigate("/evaluator/login", { replace: true });
  };

  const toggleErrorSimulation = async () => {
    const next = !simulateError;
    setMockControlError("");
    try {
      await mockControls?.setMockErrorSimulationEnabled?.(next);
      setSimulateError(next);
      onDevControlChange?.();
    } catch (error) {
      setMockControlError(error?.message || "Could not update mock error simulation.");
    }
  };

  const resetMock = async () => {
    setMockControlError("");
    try {
      await mockControls?.resetMockState?.();
      await mockControls?.setMockErrorSimulationEnabled?.(false);
      setSimulateError(false);
      onDevControlChange?.();
      window.location.reload();
    } catch (error) {
      setMockControlError(error?.message || "Could not reset mock data.");
    }
  };

  return (
    <header className="sticky top-0 z-20 border-b border-blue-400/12 bg-[#060c1b]/85 backdrop-blur-xl">
      {/* Development mock banner — never shown when connected to FastAPI */}
      {isMockMode && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-amber-400/20 bg-amber-500/8 px-4 py-1.5 text-[11px] text-amber-200 sm:px-6">
            <div className="flex items-center gap-2">
              <FlaskConical className="h-3.5 w-3.5 shrink-0" />
              <span className="font-semibold uppercase tracking-wider">
                {mockConfig?.MOCK_MODE_LABEL || "DEVELOPMENT MOCK MODE"}
              </span>
              <span className="hidden text-amber-200/75 md:inline">
                · {mockConfig?.MOCK_MODE_NOTICE || "Simulated evaluator data; not official event results."}
              </span>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={toggleErrorSimulation}
                className="rounded border border-amber-400/30 px-2 py-0.5 text-[10px] font-medium transition hover:bg-amber-400/15"
                title="Toggle simulated backend failure to verify error states"
              >
                {simulateError ? "Error sim: ON" : "Test error state"}
              </button>
              <button
                type="button"
                onClick={resetMock}
                className="rounded border border-amber-400/30 px-2 py-0.5 text-[10px] font-medium transition hover:bg-amber-400/15"
                title="Reset simulated data to initial snapshot"
              >
                Reset mock
              </button>
            </div>
          </div>
          {mockControlError && (
            <p className="border-t border-rose-400/20 px-4 py-1.5 text-[11px] text-rose-200 sm:px-6" role="alert">
              {mockControlError}
            </p>
          )}
        </>
      )}

      <div className="flex h-16 items-center justify-between gap-3 px-4 sm:px-6">
        <div className="flex min-w-0 items-center gap-3">
          <button
            type="button"
            onClick={onOpenSidebar}
            className="rounded-lg border border-blue-400/20 p-2 text-slate-300 hover:bg-blue-500/10 lg:hidden"
            aria-label="Open navigation"
          >
            <Menu className="h-5 w-5" />
          </button>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-purple-400 lg:hidden" />
              <span className="font-display truncate text-sm font-bold tracking-wide text-white">
                SA-ZVERSE<span className="text-purple-400">-AI</span>
              </span>
              <span className="hidden text-slate-600 sm:inline">/</span>
              <span className="hidden truncate text-xs font-medium text-slate-400 sm:inline">
                Evaluator Module
              </span>
            </div>
            <p className="hidden text-[11px] text-slate-500 lg:block">
              {stageStatus?.eventName || "SA-ZVERSE-AI 2026"} ·{" "}
              {stageStatus?.eventSubtitle || "College AI Agent Challenge"}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 sm:gap-3">
          <div className="hidden md:block">
            <StatusBadge
              tone={stageStatus?.level2Unlocked ? "success" : "cyan"}
              label={stageStatus?.currentStageLabel || "Level 1 · Technical Evaluation"}
            />
          </div>

          {/* Notifications */}
          <div className="relative">
            <button
              type="button"
              onClick={() => {
                setNotificationsOpen((v) => !v);
                setProfileOpen(false);
              }}
              className="relative rounded-lg border border-blue-400/15 bg-white/[0.02] p-2 text-slate-300 transition hover:border-purple-400/35 hover:text-white"
              aria-label="Notifications"
            >
              <Bell className="h-4 w-4" />
              {notifications.length > 0 && (
                <span className="absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-purple-400 px-1 text-[9px] font-bold text-slate-950">
                  {notifications.length}
                </span>
              )}
            </button>
            {notificationsOpen && (
              <div className="glass-panel absolute right-0 top-11 z-30 w-80 max-w-[90vw] rounded-xl p-3 shadow-2xl">
                <div className="flex items-center justify-between border-b border-blue-400/12 pb-2.5">
                  <span className="text-xs font-semibold text-white">Notifications</span>
                  <span className="text-[10px] text-slate-500">{notifications.length} items</span>
                </div>
                <div className="mt-2 max-h-72 space-y-2 overflow-y-auto">
                  {notifications.length === 0 ? (
                    <p className="py-6 text-center text-xs text-slate-500">No notifications.</p>
                  ) : (
                    notifications.map((item) => (
                      <div
                        key={item.id}
                        className="rounded-lg border border-blue-400/10 bg-white/[0.02] p-2.5"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <p className="text-xs font-medium text-slate-100">{item.title}</p>
                          <span
                            className={`mt-1 h-1.5 w-1.5 shrink-0 rounded-full ${
                              item.tone === "success"
                                ? "bg-emerald-400"
                                : item.tone === "warning"
                                  ? "bg-amber-400"
                                  : "bg-purple-400"
                            }`}
                          />
                        </div>
                        <p className="mt-1 text-[11px] leading-relaxed text-slate-400">{item.detail}</p>
                        <p className="mt-1.5 text-[10px] text-slate-500">{formatDateTime(item.timestamp)}</p>
                      </div>
                    ))
                  )}
                </div>
              </div>
            )}
          </div>

          {/* Profile */}
          <div className="relative">
            <button
              type="button"
              onClick={() => {
                setProfileOpen((v) => !v);
                setNotificationsOpen(false);
              }}
              className="flex items-center gap-2 rounded-lg border border-blue-400/15 bg-white/[0.02] py-1.5 pl-1.5 pr-2 text-left transition hover:border-purple-400/35"
            >
              <div className="flex h-7 w-7 items-center justify-center rounded-full border border-purple-400/30 bg-blue-600/25 text-[11px] font-semibold text-violet-200">
                {evaluator?.initials || "EV"}
              </div>
              <div className="hidden sm:block">
                <p className="max-w-[130px] truncate text-xs font-medium text-slate-100">
                  {evaluator?.name || "Evaluator"}
                </p>
                <p className="text-[10px] text-slate-500">{evaluator?.role || "Technical Evaluator"}</p>
              </div>
              <ChevronDown className="h-3.5 w-3.5 text-slate-500" />
            </button>
            {profileOpen && (
              <div className="glass-panel absolute right-0 top-12 z-30 w-64 rounded-xl p-3 shadow-2xl">
                <div className="border-b border-blue-400/12 pb-3">
                  <p className="text-sm font-semibold text-white">{evaluator?.name}</p>
                  <p className="mt-0.5 text-xs text-slate-400">{evaluator?.email}</p>
                  <p className="mt-1 text-[11px] text-slate-500">{evaluator?.designation}</p>
                  <div className="mt-2 flex flex-wrap gap-1">
                    {(evaluator?.accessLevels || []).map((level) => (
                      <span
                        key={level}
                        className="rounded border border-purple-400/25 bg-violet-500/10 px-1.5 py-0.5 text-[10px] font-medium text-violet-300"
                      >
                        {level.replace("_", " ")}
                      </span>
                    ))}
                  </div>
                </div>
                <div className="mt-2 space-y-1">
                  <div className="flex items-center gap-2 rounded-lg px-2.5 py-2 text-xs text-slate-400">
                    <UserRound className="h-3.5 w-3.5" />
                    ID: {evaluator?.id}
                  </div>
                  <button
                    type="button"
                    onClick={handleLogout}
                    className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-xs font-medium text-rose-300 transition hover:bg-rose-500/10"
                  >
                    <LogOut className="h-3.5 w-3.5" />
                    Logout
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </header>
  );
}
