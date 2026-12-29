import { initialRequest } from "../../utils/initialRequest";
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowRight,
  ClipboardCheck,
  ClipboardList,
  FolderKanban,
  ListOrdered,
  LockKeyhole,
  RefreshCw,
  Timer,
  Users,
} from "lucide-react";
import {
  getDashboardSummary,
  getTeamSubmissions,
} from "../../services/evaluatorRepository";
import TeamTable from "../../components/evaluator/TeamTable";
import { ErrorState, SectionHeader, StatCard, StatusBadge } from "../../components/evaluator/EvaluatorUI";

export default function EvaluatorDashboard() {
  const navigate = useNavigate();
  const [summary, setSummary] = useState(null);
  const [teams, setTeams] = useState([]);
  const [loading, setLoading] = useState(true);
  const [teamsLoading, setTeamsLoading] = useState(true);
  const [error, setError] = useState(null);
  const [teamsError, setTeamsError] = useState(null);

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setSummary(await getDashboardSummary());
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  const loadTeams = useCallback(async () => {
    setTeamsLoading(true);
    setTeamsError(null);
    try {
      const response = await getTeamSubmissions();
      setTeams(response.items || []);
    } catch (err) {
      setTeamsError(err);
    } finally {
      setTeamsLoading(false);
    }
  }, []);

  useEffect(() => initialRequest(() => { loadSummary(); loadTeams(); }), [loadSummary, loadTeams]);

  const level2 = summary?.level2Status;

  return (
    <div className="animate-enter space-y-6">
      <SectionHeader
        eyebrow="Evaluation Overview"
        title="Evaluator Dashboard"
        subtitle="Monitor submissions, track Level 1 technical review progress, and access the Level 2 ranking workspace."
        actions={
          <button
            type="button"
            onClick={() => {
              loadSummary();
              loadTeams();
            }}
            className="btn-secondary"
          >
            <RefreshCw className="h-4 w-4" />
            Refresh
          </button>
        }
      />

      {error && !summary ? (
        <div className="glass-panel rounded-xl">
          <ErrorState
            title="Dashboard unavailable"
            message={error.message}
            onRetry={() => {
              loadSummary();
              loadTeams();
            }}
          />
        </div>
      ) : (
        <>
          {/* Statistics cards */}
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
            {loading && !summary
              ? Array.from({ length: 5 }).map((_, index) => (
                  <div key={index} className="glass-panel rounded-xl p-5">
                    <div className="skeleton h-3 w-24" />
                    <div className="skeleton mt-4 h-8 w-16" />
                    <div className="skeleton mt-4 h-3 w-32" />
                  </div>
                ))
              : (
                <>
                  <StatCard
                    label="Total Registered Teams"
                    value={summary?.totalRegisteredTeams ?? 0}
                    sublabel="Teams registered for the event"
                    icon={Users}
                    tone="blue"
                  />
                  <StatCard
                    label="Submitted Projects"
                    value={summary?.totalSubmittedProjects ?? 0}
                    sublabel="Projects available for review"
                    icon={FolderKanban}
                    tone="cyan"
                  />
                  <StatCard
                    label="Pending Level 1"
                    value={summary?.pendingLevel1Evaluations ?? 0}
                    sublabel="Awaiting final evaluation"
                    icon={Timer}
                    tone="amber"
                  />
                  <StatCard
                    label="Completed Level 1"
                    value={summary?.completedLevel1Evaluations ?? 0}
                    sublabel="Finalized technical evaluations"
                    icon={ClipboardCheck}
                    tone="emerald"
                  />
                  <div
                    onClick={() => navigate("/evaluator/level2")}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") navigate("/evaluator/level2");
                    }}
                    className="glass-panel glass-panel-hover glow-edge animate-enter cursor-pointer rounded-xl p-4 text-left sm:p-5"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="text-[11px] font-medium uppercase tracking-[0.1em] text-slate-400">
                          Level 2 Ranking Status
                        </p>
                        <div className="mt-2.5">
                          <StatusBadge
                            tone={level2?.unlocked ? "success" : "warning"}
                            label={level2?.unlocked ? "Unlocked" : "Locked"}
                          />
                        </div>
                      </div>
                      <div className="rounded-lg border border-violet-400/25 bg-gradient-to-br from-violet-500/20 to-indigo-400/5 p-2.5 text-violet-300">
                        {level2?.unlocked ? (
                          <ListOrdered className="h-5 w-5" strokeWidth={1.8} />
                        ) : (
                          <LockKeyhole className="h-5 w-5" strokeWidth={1.8} />
                        )}
                      </div>
                    </div>
                    <p className="mt-3 truncate text-xs text-slate-400">
                      {level2?.label || "Loading stage status..."}
                    </p>
                  </div>
                </>
              )}
          </div>

          {/* Stage readiness banner */}
          {level2 && (
            <div className="glass-panel flex flex-col gap-3 rounded-xl p-4 sm:flex-row sm:items-center sm:justify-between sm:px-5">
              <div className="flex items-start gap-3">
                <div className="rounded-lg border border-purple-400/25 bg-violet-500/10 p-2 text-violet-300">
                  <ClipboardList className="h-4 w-4" />
                </div>
                <div>
                  <p className="text-sm font-semibold text-white">
                    {level2.unlocked
                      ? "Level 2 ranking workspace is available"
                      : "Level 2 ranking unlocks after Level 1 finalization"}
                  </p>
                  <p className="mt-0.5 text-xs text-slate-400">
                    {level2.unlocked
                      ? "Rankings are provisional until submitted to Admin. Official results are published by Admin only."
                      : `${level2.finalizedCount} of ${level2.requiredCount} required Level 1 evaluations finalized. Level 2 is a ranking stage, not a second scoring form.`}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => navigate("/evaluator/level2")}
                className={level2.unlocked ? "btn-primary shrink-0" : "btn-secondary shrink-0"}
              >
                {level2.unlocked ? "Open Ranking" : "View Stage Status"}
                <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          )}

          {/* Submissions table */}
          <div>
            <div className="mb-3 flex items-center justify-between gap-3">
              <div>
                <h2 className="font-display text-base font-semibold text-white">
                  Team Submissions
                </h2>
                <p className="mt-0.5 text-xs text-slate-400">
                  Search, filter, sort, and open projects for Level 1 technical evaluation.
                </p>
              </div>
            </div>
            <TeamTable
              teams={teams}
              loading={teamsLoading}
              error={teamsError}
              onRetry={loadTeams}
              onReview={(teamId) => navigate(`/evaluator/level1/${teamId}`)}
            />
          </div>
        </>
      )}
    </div>
  );
}
