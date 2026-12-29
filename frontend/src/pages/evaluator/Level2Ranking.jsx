import { initialRequest } from "../../utils/initialRequest";
import { useCallback, useEffect, useState } from "react";
import { useNavigate, useOutletContext } from "react-router-dom";
import {
  ArrowRight,
  CheckCircle2,
  Clock3,
  FlaskConical,
  History,
  ListOrdered,
  LockKeyhole,
  RefreshCw,
  Scale,
  Send,
  ShieldAlert,
} from "lucide-react";
import {
  adjustManualRank,
  generateRankings,
  getRankings,
  getTeamSubmissions,
  mockControls,
  submitRankingsToAdmin,
} from "../../services/evaluatorRepository";
import { formatDateTime } from "../../utils/evaluatorFormat";
import RankingTable from "../../components/evaluator/RankingTable";
import {
  ErrorState,
  InlineAlert,
  LoadingState,
  Modal,
  SectionHeader,
  StatusBadge,
} from "../../components/evaluator/EvaluatorUI";

export default function Level2Ranking() {
  const navigate = useNavigate();
  const { refreshShell } = useOutletContext() || {};
  const [rankingData, setRankingData] = useState(null);
  const [pendingTeams, setPendingTeams] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [adjusting, setAdjusting] = useState(false);
  const [actionError, setActionError] = useState("");
  const [submitModalOpen, setSubmitModalOpen] = useState(false);
  const [submitNote, setSubmitNote] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [simulating, setSimulating] = useState(false);
  const [generateModalOpen, setGenerateModalOpen] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [actionSuccess, setActionSuccess] = useState("");

  const loadRankings = useCallback(async () => {
    setLoading(true);
    setError(null);
    setActionError("");
    try {
      const data = await getRankings();
      setRankingData(data);
      if (!data.stage?.level2Unlocked) {
        try {
          const submissions = await getTeamSubmissions();
          setPendingTeams(
            (submissions.items || []).filter(
              (t) => t.submissionStatus === "SUBMITTED" && t.level1Status !== "FINALIZED"
            )
          );
        } catch {
          setPendingTeams([]);
        }
      }
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => initialRequest(loadRankings), [loadRankings]);

  const handleAdjustRank = async (teamId, payload) => {
    setAdjusting(true);
    setActionError("");
    try {
      const result = await adjustManualRank(teamId, payload);
      setRankingData((prev) => ({
        ...prev,
        rows: result.rows,
        auditHistory: result.auditHistory,
      }));
    } catch (err) {
      setActionError(err?.message || "Could not apply rank adjustment.");
      throw err;
    } finally {
      setAdjusting(false);
    }
  };

  const handleGenerateRankings = async () => {
    if (generating) return;
    setGenerating(true);
    setActionError("");
    setActionSuccess("");
    try {
      const updated = await generateRankings();
      if (updated && Array.isArray(updated.rows)) {
        setRankingData(updated);
      } else {
        await loadRankings();
      }
      setGenerateModalOpen(false);
      setActionSuccess(
        `Provisional rankings generated (${updated?.rows?.length ?? 0} eligible team${
          updated?.rows?.length === 1 ? "" : "s"
        }).`
      );
      refreshShell?.();
    } catch (err) {
      setActionError(err?.message || "Could not generate provisional rankings.");
    } finally {
      setGenerating(false);
    }
  };

  const handleSubmitToAdmin = async () => {
    setSubmitting(true);
    setActionError("");
    try {
      const submission = await submitRankingsToAdmin({ note: submitNote.trim() });
      setRankingData((prev) => ({ ...prev, submission }));
      setSubmitModalOpen(false);
      setSubmitNote("");
      refreshShell?.();
      await loadRankings();
    } catch (err) {
      setActionError(err?.message || "Could not submit rankings to Admin.");
      setSubmitModalOpen(false);
    } finally {
      setSubmitting(false);
    }
  };

  const handleMockUnlock = async () => {
    setSimulating(true);
    try {
      await mockControls?.mockFinalizeAllLevel1?.();
      refreshShell?.();
      await loadRankings();
    } finally {
      setSimulating(false);
    }
  };

  const stage = rankingData?.stage;
  const submittedToAdmin = rankingData?.submission?.status === "SUBMITTED_TO_ADMIN";
  const canAdjust = Boolean(stage?.level2Unlocked && !submittedToAdmin);

  if (loading && !rankingData) {
    return (
      <div className="space-y-5">
        <div className="skeleton h-9 w-64" />
        <div className="glass-panel rounded-xl">
          <LoadingState label="Loading Level 2 ranking workspace..." rows={5} />
        </div>
      </div>
    );
  }

  if (error && !rankingData) {
    return (
      <div className="animate-enter space-y-5">
        <SectionHeader eyebrow="Level 2 · Ranking" title="Ranking Workspace" />
        <div className="glass-panel rounded-xl">
          <ErrorState
            title="Ranking data unavailable"
            message={error.message}
            onRetry={loadRankings}
          />
        </div>
      </div>
    );
  }

  /* Locked state */
  if (!stage?.level2Unlocked) {
    const progress = stage?.requiredFinalizations
      ? Math.round((stage.finalizedCount / stage.requiredFinalizations) * 100)
      : 0;
    return (
      <div className="animate-enter space-y-6">
        <SectionHeader
          eyebrow="Level 2 · Ranking Stage"
          title="Level 2 Ranking"
          subtitle="Ranking becomes available only after the required Level 1 technical evaluations are finalized."
          actions={
            <button type="button" onClick={loadRankings} className="btn-secondary">
              <RefreshCw className="h-4 w-4" />
              Check status
            </button>
          }
        />

        <div className="glass-panel glow-edge rounded-xl p-6 sm:p-8">
          <div className="mx-auto max-w-2xl text-center">
            <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl border border-amber-400/30 bg-amber-500/10 text-amber-300">
              <LockKeyhole className="h-7 w-7" strokeWidth={1.7} />
            </div>
            <h2 className="font-display mt-5 text-xl font-semibold text-white">
              Level 2 Ranking is Currently Locked
            </h2>
            <p className="mt-2 text-sm text-slate-400">
              Finalize all required Level 1 evaluations to unlock the provisional ranking workspace.
              Level 2 is a ranking stage only — there is no second technical scoring form.
            </p>

            <div className="mt-6 rounded-xl border border-blue-400/15 bg-[#060d1e]/80 p-4 text-left">
              <div className="flex items-center justify-between text-xs">
                <span className="font-medium text-slate-300">Level 1 Finalization Progress</span>
                <span className="font-mono text-violet-300">
                  {stage?.finalizedCount ?? 0} / {stage?.requiredFinalizations ?? 0}
                </span>
              </div>
              <div className="mt-2.5 h-2 w-full overflow-hidden rounded-full bg-slate-800">
                <div
                  className="h-full rounded-full bg-gradient-to-r from-blue-500 to-purple-400 transition-all duration-500"
                  style={{ width: `${Math.min(100, progress)}%` }}
                />
              </div>
              <p className="mt-2 text-[11px] text-slate-500">{progress}% complete</p>
            </div>

            {pendingTeams.length > 0 && (
              <div className="mt-5 rounded-xl border border-blue-400/12 bg-white/[0.02] p-4 text-left">
                <p className="mb-2 text-xs font-semibold text-slate-300">
                  Pending Level 1 evaluations ({pendingTeams.length})
                </p>
                <div className="space-y-1.5">
                  {pendingTeams.map((team) => (
                    <button
                      key={team.id}
                      type="button"
                      onClick={() => navigate(`/evaluator/level1/${team.id}`)}
                      className="flex w-full items-center justify-between gap-3 rounded-lg border border-blue-400/10 bg-[#081226] px-3 py-2 text-xs transition hover:border-purple-400/35"
                    >
                      <span className="truncate text-slate-200">
                        <span className="mr-2 font-mono text-violet-300">{team.id}</span>
                        {team.name}
                      </span>
                      <ArrowRight className="h-3.5 w-3.5 shrink-0 text-purple-400" />
                    </button>
                  ))}
                </div>
              </div>
            )}

            <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
              <button
                type="button"
                onClick={() => navigate("/evaluator/level1")}
                className="btn-primary"
              >
                <ListOrdered className="h-4 w-4" />
                Go to Level 1 Evaluation
              </button>
              {mockControls && (
                <button
                  type="button"
                  onClick={handleMockUnlock}
                  disabled={simulating}
                  className="btn-secondary border-amber-400/30 text-amber-200"
                >
                  <FlaskConical className="h-4 w-4" />
                  {simulating ? "Simulating..." : "Dev mock: finalize remaining L1"}
                </button>
              )}
            </div>
            {mockControls && (
              <p className="mt-3 text-[11px] text-amber-200/70">
                Development shortcut only — simulates Level 1 finalizations in mock state to preview Level 2.
              </p>
            )}
          </div>
        </div>
      </div>
    );
  }

  /* Unlocked ranking workspace */
  const newlyEligibleTeams = Array.isArray(rankingData?.newlyEligibleTeams)
    ? rankingData.newlyEligibleTeams
    : [];
  const needsRankingRefresh = Boolean(
    rankingData?.needsRankingRefresh || newlyEligibleTeams.length > 0
  );
  const canGenerateOrUpdate = !submittedToAdmin || needsRankingRefresh;

  return (
    <div className="animate-enter space-y-6">
      <SectionHeader
        eyebrow="Level 2 · Ranking Stage"
        title="Provisional Ranking"
        subtitle="Rank teams using finalized Level 1 marks and official tie-break rules. Submit the ranking sheet to Admin for review."
        actions={
          <div className="flex flex-wrap gap-2">
            {canGenerateOrUpdate && (
              <button
                type="button"
                disabled={generating}
                onClick={() => {
                  setActionError("");
                  setActionSuccess("");
                  setGenerateModalOpen(true);
                }}
                className="btn-primary"
              >
                <RefreshCw className={`h-4 w-4 ${generating ? "animate-spin" : ""}`} />
                {generating
                  ? "Generating..."
                  : submittedToAdmin
                    ? "Update Rankings with New Teams"
                    : "Generate Provisional Rankings"}
              </button>
            )}
            <button type="button" onClick={loadRankings} className="btn-secondary">
              <RefreshCw className="h-4 w-4" />
              Refresh Rankings
            </button>
          </div>
        }
      />

      <InlineAlert tone="info">
        <span className="font-semibold">Ranking-only stage:</span> No additional scoring takes place
        here. Provisional ranks are derived from finalized Level 1 totals. Evaluators cannot publish
        official results — only Admin publishes final outcomes.
      </InlineAlert>

      {actionSuccess && <InlineAlert tone="success">{actionSuccess}</InlineAlert>}
      {actionError && <InlineAlert tone="danger">{actionError}</InlineAlert>}

      {needsRankingRefresh && (
        <InlineAlert tone="warning">
          <span className="font-semibold">
            {newlyEligibleTeams.length} newly finalized Level 1{" "}
            {newlyEligibleTeams.length === 1 ? "team is" : "teams are"} eligible for L2 ranking:
          </span>{" "}
          {newlyEligibleTeams
            .map((t) => `${t.teamName || t.teamId} (${Number(t.totalScore ?? 0).toFixed(1)}/100)`)
            .join(", ")}
          . Previous rankings and audit history are preserved.{" "}
          {submittedToAdmin ? (
            <>
              Because the current ranking sheet is already submitted to Admin and locked, Admin must
              return the submitted ranking with a reason first; then click{' '}
              <span className="font-semibold">Update Rankings with New Teams</span> to recalculate
              rankings for all eligible teams.
            </>
          ) : (
            <>
              Click <span className="font-semibold">Generate Provisional Rankings</span> to include
              all eligible teams.
            </>
          )}
        </InlineAlert>
      )}

      {generateModalOpen && canGenerateOrUpdate && (
        <Modal
          open={generateModalOpen}
          title="Generate provisional L1 rankings?"
          onClose={() => {
            if (!generating) setGenerateModalOpen(false);
          }}
        >
          <p className="text-sm text-slate-300">
            This calculates provisional rankings from finalized Level 1 evaluations. Existing
            manual rank adjustments and audit history are preserved, finalized evaluation scores
            are not modified, and rankings are not submitted to Admin or published yet.
          </p>
          <div className="mt-5 flex justify-end gap-2">
            <button
              type="button"
              disabled={generating}
              onClick={() => setGenerateModalOpen(false)}
              className="btn-secondary"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={generating}
              onClick={handleGenerateRankings}
              className="btn-primary"
            >
              <RefreshCw className={`h-4 w-4 ${generating ? "animate-spin" : ""}`} />
              {generating ? "Generating..." : "Confirm & Generate"}
            </button>
          </div>
        </Modal>
      )}

      {submittedToAdmin && (
        <div className="flex flex-col gap-2 rounded-xl border border-emerald-400/25 bg-emerald-500/8 px-4 py-3 text-xs text-emerald-100 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2 font-medium">
            <CheckCircle2 className="h-4 w-4 text-emerald-300" />
            Rankings submitted to Admin on {formatDateTime(rankingData.submission?.submittedAt)}
          </div>
          <span className="text-[11px] text-emerald-200/80">
            Locked for edits · Official results are not published by evaluators
          </span>
        </div>
      )}

      {/* Summary + tie-break rules */}
      <div className="grid gap-5 lg:grid-cols-[1fr_1.1fr]">
        <div className="glass-panel rounded-xl p-4 sm:p-5">
          <p className="mb-3 flex items-center gap-2 text-sm font-semibold text-white">
            <Scale className="h-4 w-4 text-purple-400" />
            Ranking Summary
          </p>
          <div className="grid grid-cols-2 gap-3 text-xs">
            <div className="rounded-lg border border-blue-400/12 bg-white/[0.02] p-3">
              <p className="text-slate-500">Eligible Teams</p>
              <p className="font-display mt-1 text-xl font-semibold text-white">
                {rankingData.eligibleCount ?? rankingData.rows.length}
              </p>
            </div>
            <div className="rounded-lg border border-blue-400/12 bg-white/[0.02] p-3">
              <p className="text-slate-500">Manual Adjustments</p>
              <p className="font-display mt-1 text-xl font-semibold text-amber-300">
                {rankingData.auditHistory.filter((a) => a.action === "MANUAL_RANK_ADJUSTMENT").length}
              </p>
            </div>
          </div>
          <div className="mt-3 flex items-center justify-between gap-2 rounded-lg border border-blue-400/12 bg-white/[0.02] p-3">
            <span className="text-xs text-slate-400">Submission to Admin</span>
            <StatusBadge
              tone={submittedToAdmin ? "success" : "warning"}
              label={submittedToAdmin ? "Submitted" : "Not yet submitted"}
            />
          </div>
        </div>

        <div className="glass-panel rounded-xl p-4 sm:p-5">
          <p className="mb-3 flex items-center gap-2 text-sm font-semibold text-white">
            <ShieldAlert className="h-4 w-4 text-purple-400" />
            Tie-Breaking Rules
          </p>
          <ol className="space-y-2">
            {(rankingData.tieBreakRules || []).map((rule, index) => (
              <li key={index} className="flex gap-2.5 text-xs text-slate-300">
                <span className="font-mono text-[10px] text-purple-400">
                  {String(index + 1).padStart(2, "0")}
                </span>
                <span>{rule}</span>
              </li>
            ))}
          </ol>
        </div>
      </div>

      {/* Ranking table */}
      <RankingTable
        rows={rankingData.rows}
        loading={loading}
        error={error}
        onRetry={loadRankings}
        onAdjustRank={handleAdjustRank}
        canAdjust={canAdjust}
        adjusting={adjusting}
      />

      {/* Submission bar */}
      <div className="glass-panel flex flex-col gap-3 rounded-xl p-4 sm:flex-row sm:items-center sm:justify-between sm:px-5">
        <div className="text-xs text-slate-400">
          <p className="font-semibold text-slate-200">Submit Rankings to Admin</p>
          <p className="mt-0.5">
            Sends the current ranking sheet to Admin for review. This does not publish official
            results.
          </p>
        </div>
        <button
          type="button"
          disabled={!canAdjust || submitting}
          onClick={() => setSubmitModalOpen(true)}
          className="btn-primary shrink-0"
        >
          <Send className="h-4 w-4" />
          {submittedToAdmin ? "Already Submitted" : "Submit Rankings to Admin"}
        </button>
      </div>

      {/* Ranking history */}
      <section className="glass-panel overflow-hidden rounded-xl">
        <div className="flex items-center gap-2 border-b border-blue-400/12 px-4 py-3.5 sm:px-5">
          <History className="h-4 w-4 text-purple-400" />
          <h2 className="font-display text-sm font-semibold text-white">Ranking History &amp; Audit Log</h2>
          <span className="ml-auto text-[11px] text-slate-500">
            {rankingData.auditHistory.length} events
          </span>
        </div>
        <div className="divide-y divide-blue-400/8">
          {rankingData.auditHistory.length === 0 ? (
            <p className="p-6 text-center text-xs text-slate-500">No ranking events recorded yet.</p>
          ) : (
            rankingData.auditHistory.map((entry) => (
              <div key={entry.id} className="flex flex-col gap-2 px-4 py-3 text-xs sm:flex-row sm:items-start sm:justify-between sm:px-5">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge
                      tone={
                        entry.action === "MANUAL_RANK_ADJUSTMENT"
                          ? "warning"
                          : entry.action === "SUBMITTED_TO_ADMIN"
                            ? "success"
                            : "info"
                      }
                      label={entry.action.replaceAll("_", " ")}
                    />
                    {entry.teamName && (
                      <span className="font-medium text-slate-200">
                        {entry.teamId} · {entry.teamName}
                      </span>
                    )}
                    {entry.fromRank != null && (
                      <span className="inline-flex items-center gap-1 font-mono text-violet-300">
                        #{entry.fromRank}
                        <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.8} aria-hidden="true" />
                        #{entry.toRank}
                      </span>
                    )}
                  </div>
                  <p className="mt-1.5 text-slate-400">{entry.reason}</p>
                </div>
                <div className="flex shrink-0 items-center gap-2 text-[11px] text-slate-500">
                  <Clock3 className="h-3 w-3" />
                  <span>{formatDateTime(entry.timestamp)}</span>
                  <span className="hidden text-slate-600 md:inline">· {entry.actor}</span>
                </div>
              </div>
            ))
          )}
        </div>
      </section>

      {/* Submit confirmation */}
      <Modal
        open={submitModalOpen}
        onClose={() => setSubmitModalOpen(false)}
        title="Submit Rankings to Admin"
        subtitle="Confirm submission of the provisional ranking sheet."
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setSubmitModalOpen(false)}>
              Cancel
            </button>
            <button
              type="button"
              className="btn-primary"
              onClick={handleSubmitToAdmin}
              disabled={submitting}
            >
              <Send className="h-4 w-4" />
              {submitting ? "Submitting..." : "Confirm Submission"}
            </button>
          </>
        }
      >
        <div className="space-y-3">
          <InlineAlert tone="warning" title="Publication authority">
            This submits rankings to Admin only. Evaluators do not publish official results.
            Submission locks further manual ranking adjustments.
          </InlineAlert>
          <div>
            <label htmlFor="submit-note" className="mb-1.5 block text-xs font-medium text-slate-300">
              Note to Admin <span className="text-slate-500">(optional)</span>
            </label>
            <textarea
              id="submit-note"
              rows={3}
              value={submitNote}
              onChange={(e) => setSubmitNote(e.target.value)}
              placeholder="Add context about tie-breaks or manual adjustments..."
              className="input-field resize-y"
            />
          </div>
        </div>
      </Modal>
    </div>
  );
}
