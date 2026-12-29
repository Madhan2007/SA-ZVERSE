import { useMemo, useState } from "react";
import { ArrowDownUp, ArrowRight, LockKeyhole, SlidersHorizontal } from "lucide-react";
import { compareValues, formatDateTime } from "../../utils/evaluatorFormat";
import { EmptyState, ErrorState, LoadingState, Modal, StatusBadge } from "./EvaluatorUI";

const RANKING_TONES = {
  SUBMITTED_TO_ADMIN: { label: "Submitted to Admin", tone: "success" },
  MANUALLY_ADJUSTED: { label: "Manually adjusted", tone: "warning" },
  ELIGIBLE_PENDING_RANKING: { label: "Eligible · Pending rank", tone: "warning" },
  PROVISIONAL: { label: "Provisional", tone: "info" },
};

export default function RankingTable({
  rows = [],
  loading = false,
  error = null,
  onRetry,
  onAdjustRank,
  canAdjust = false,
  adjusting = false,
}) {
  const [sort, setSort] = useState({ key: "finalRank", direction: "asc" });
  const [adjustTarget, setAdjustTarget] = useState(null);
  const [updatedRank, setUpdatedRank] = useState("");
  const [reason, setReason] = useState("");
  const [formError, setFormError] = useState("");

  const sorted = useMemo(() => {
    return [...rows].sort((a, b) => {
      const comparison = compareValues(a[sort.key], b[sort.key]);
      return sort.direction === "asc" ? comparison : -comparison;
    });
  }, [rows, sort]);

  const toggleSort = (key) => {
    setSort((current) =>
      current.key === key
        ? { key, direction: current.direction === "asc" ? "desc" : "asc" }
        : { key, direction: "asc" }
    );
  };

  const openAdjust = (row) => {
    setAdjustTarget(row);
    setUpdatedRank(String(row.finalRank));
    setReason("");
    setFormError("");
  };

  const handleConfirmAdjust = async () => {
    const rank = Number(updatedRank);
    if (!Number.isInteger(rank) || rank < 1 || rank > rows.length) {
      setFormError(`Enter a rank between 1 and ${rows.length}.`);
      return;
    }
    if (reason.trim().length < 10) {
      setFormError("A reason of at least 10 characters is required for every manual adjustment.");
      return;
    }
    try {
      await onAdjustRank?.(adjustTarget.teamId, { updatedRank: rank, reason: reason.trim() });
      setAdjustTarget(null);
    } catch (err) {
      setFormError(err?.message || "Could not apply rank adjustment.");
    }
  };

  if (loading) {
    return (
      <div className="glass-panel overflow-hidden rounded-xl">
        <LoadingState label="Computing provisional rankings..." rows={5} />
      </div>
    );
  }

  if (error) {
    return (
      <div className="glass-panel overflow-hidden rounded-xl">
        <ErrorState message={error.message} onRetry={onRetry} title="Could not load rankings" />
      </div>
    );
  }

  if (rows.length === 0) {
    return (
      <div className="glass-panel overflow-hidden rounded-xl">
        <EmptyState
          title="No ranked teams yet"
          description="Provisional rankings appear once Level 1 evaluations are finalized."
        />
      </div>
    );
  }

  return (
    <div className="glass-panel overflow-hidden rounded-xl">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-blue-400/12 px-4 py-3.5 sm:px-5">
        <div className="flex items-center gap-2 text-xs font-medium text-slate-300">
          <SlidersHorizontal className="h-3.5 w-3.5 text-purple-400" />
          Provisional order computed from finalized Level 1 marks and official tie-break rules
        </div>
        <span className="text-[11px] text-slate-500">{rows.length} eligible teams</span>
      </div>

      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              {[
                { key: "teamId", label: "Team ID" },
                { key: "teamName", label: "Team Name" },
                { key: "projectTitle", label: "Project Title" },
                { key: "domain", label: "Domain" },
                { key: "level1TotalMarks", label: "L1 Total" },
                { key: "toolIntegrationScore", label: "Tool Integration" },
                { key: "reasoningScore", label: "Reasoning" },
                { key: "provisionalRank", label: "Provisional Rank" },
                { key: "finalRank", label: "Final Rank" },
                { key: "rankingStatus", label: "Ranking Status" },
              ].map(({ key, label }) => {
                const active = sort.key === key;
                return (
                  <th key={key}>
                    <button
                      type="button"
                      className="sort-button"
                      data-active={active}
                      onClick={() => toggleSort(key)}
                    >
                      {label}
                      {active ? (
                        sort.direction === "asc" ? (
                          <ArrowDownUp className="h-3 w-3" />
                        ) : (
                          <ArrowDownUp className="h-3 w-3 rotate-180" />
                        )
                      ) : (
                        <ArrowDownUp className="h-3 w-3 opacity-40" />
                      )}
                    </button>
                  </th>
                );
              })}
              <th className="text-right">Adjustment</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((row) => {
              const status = RANKING_TONES[row.rankingStatus] || RANKING_TONES.PROVISIONAL;
              return (
                <tr key={row.teamId}>
                  <td className="font-mono text-[11px] font-medium text-violet-300">{row.teamId}</td>
                  <td className="font-medium text-slate-100">{row.teamName}</td>
                  <td>
                    <p className="max-w-[240px] truncate" title={row.projectTitle}>
                      {row.projectTitle}
                    </p>
                  </td>
                  <td>
                    <span className="rounded-md border border-blue-400/15 bg-blue-500/8 px-2 py-1 text-[11px] text-slate-300">
                      {row.domain}
                    </span>
                  </td>
                  <td className="font-mono font-semibold text-white">{row.level1TotalMarks}</td>
                  <td className="font-mono text-slate-300">
                    {row.toolIntegrationScore != null ? row.toolIntegrationScore : "—"}
                  </td>
                  <td className="font-mono text-slate-300">
                    {row.reasoningScore != null ? row.reasoningScore : "—"}
                  </td>
                  <td className="tabular-nums text-slate-300">
                    {row.provisionalRank != null ? `#${row.provisionalRank}` : "—"}
                  </td>
                  <td>
                    {row.dbFinalRank !== undefined ? (
                      row.dbFinalRank != null ? (
                        <span className="inline-flex h-7 min-w-7 items-center justify-center rounded-lg border border-purple-400/30 bg-violet-500/10 px-2 font-display text-sm font-semibold text-violet-200">
                          #{row.dbFinalRank}
                        </span>
                      ) : (
                        <span className="inline-flex h-7 min-w-7 items-center justify-center rounded-lg border border-slate-600/40 bg-slate-800/40 px-2 font-display text-sm font-medium text-slate-400">
                          —
                        </span>
                      )
                    ) : (
                      <span className="inline-flex h-7 min-w-7 items-center justify-center rounded-lg border border-purple-400/30 bg-violet-500/10 px-2 font-display text-sm font-semibold text-violet-200">
                        #{row.finalRank}
                      </span>
                    )}
                  </td>
                  <td>
                    <StatusBadge label={status.label} tone={status.tone} />
                    {row.manualAdjustment && (
                      <p
                        className="mt-1 max-w-[180px] truncate text-[10px] text-slate-500"
                        title={row.manualAdjustment.reason}
                      >
                        Prev #{row.manualAdjustment.previousRank} · {formatDateTime(row.manualAdjustment.timestamp)}
                      </p>
                    )}
                  </td>
                  <td className="text-right">
                    {canAdjust ? (
                      <button
                        type="button"
                        className="btn-ghost whitespace-nowrap"
                        onClick={() => openAdjust(row)}
                        disabled={adjusting}
                      >
                        <ArrowDownUp className="h-3.5 w-3.5" />
                        Adjust rank
                      </button>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
                        <LockKeyhole className="h-3 w-3" />
                        Locked
                      </span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <Modal
        open={Boolean(adjustTarget)}
        onClose={() => setAdjustTarget(null)}
        title="Manual Ranking Adjustment"
        subtitle={adjustTarget ? `${adjustTarget.teamId} · ${adjustTarget.teamName}` : ""}
        footer={
          <>
            <button type="button" className="btn-secondary" onClick={() => setAdjustTarget(null)}>
              Cancel
            </button>
            <button
              type="button"
              className="btn-primary"
              onClick={handleConfirmAdjust}
              disabled={adjusting}
            >
              {adjusting ? "Applying..." : "Apply Adjustment"}
            </button>
          </>
        }
      >
        {adjustTarget && (
          <div className="space-y-4">
            <div className="flex items-center justify-between rounded-xl border border-blue-400/15 bg-white/[0.02] p-3 text-xs">
              <div>
                <p className="text-slate-500">Previous final rank</p>
                <p className="font-display mt-0.5 text-lg font-semibold text-slate-300">
                  #{adjustTarget.finalRank}
                </p>
              </div>
              <ArrowRight className="h-4 w-4 text-purple-400" />
              <div className="text-right">
                <p className="text-slate-500">Updated rank</p>
                <p className="font-display mt-0.5 text-lg font-semibold text-violet-300">
                  #{updatedRank || "—"}
                </p>
              </div>
            </div>

            <div>
              <label htmlFor="adjust-rank-select" className="mb-1.5 block text-xs font-medium text-slate-300">
                New final rank <span className="text-rose-400">*</span>
              </label>
              <select
                id="adjust-rank-select"
                value={updatedRank}
                onChange={(e) => {
                  setUpdatedRank(e.target.value);
                  setFormError("");
                }}
                className="input-field"
              >
                {rows.map((_, index) => (
                  <option key={index} value={String(index + 1)}>
                    Rank #{index + 1}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="adjust-rank-reason" className="mb-1.5 block text-xs font-medium text-slate-300">
                Reason for adjustment <span className="text-rose-400">*</span>
              </label>
              <textarea
                id="adjust-rank-reason"
                rows={4}
                value={reason}
                onChange={(e) => {
                  setReason(e.target.value);
                  setFormError("");
                }}
                placeholder="Document the justification for this manual ranking change..."
                className="input-field resize-y"
              />
              <p className="mt-1 text-[11px] text-slate-500">
                Required for the permanent ranking audit history.
              </p>
            </div>

            {formError && <p className="text-xs text-rose-300">{formError}</p>}
          </div>
        )}
      </Modal>
    </div>
  );
}
