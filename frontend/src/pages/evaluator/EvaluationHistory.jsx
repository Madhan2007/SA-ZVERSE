import DepartmentFilter from "../../components/evaluator/DepartmentFilter";
import { departmentCode, matchesDepartment } from "../../utils/departments.js";
import { initialRequest } from "../../utils/initialRequest";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ArrowDown,
  ArrowRight,
  ArrowUp,
  ArrowUpDown,
  Eye,
  FilterX,
  History,
  Search,
  SlidersHorizontal,
} from "lucide-react";
import {
  getEvaluationDetail,
  getEvaluationHistory,
  getEvaluationRubric,
} from "../../services/evaluatorRepository";
import { compareValues, formatDate, formatDateTime } from "../../utils/evaluatorFormat";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  Modal,
  Pagination,
  SectionHeader,
  StatusBadge,
} from "../../components/evaluator/EvaluatorUI";

const PAGE_SIZE = 7;

const EVAL_TONES = {
  FINALIZED: { label: "Finalized", tone: "success" },
  DRAFT: { label: "Draft saved", tone: "warning" },
  PENDING: { label: "Pending", tone: "info" },
};

const RANK_TONES = {
  SUBMITTED_TO_ADMIN: { label: "Submitted to Admin", tone: "success" },
  MANUALLY_ADJUSTED: { label: "Manually adjusted", tone: "warning" },
  PROVISIONAL: { label: "Provisional", tone: "info" },
  NOT_ELIGIBLE: { label: "Not eligible", tone: "neutral" },
};

const COLUMNS = [
  { key: "teamId", label: "Team ID" },
  { key: "teamName", label: "Team Name" },
  { key: "projectTitle", label: "Project Title" },
  { key: "level1Marks", label: "Level 1 Marks" },
  { key: "evaluationStatus", label: "Evaluation Status" },
  { key: "evaluationDate", label: "Evaluation Date" },
  { key: "rankingStatus", label: "Ranking Status" },
  { key: "finalRank", label: "Final Rank" },
];

export default function EvaluationHistory() {
  const navigate = useNavigate();
  const [rows, setRows] = useState([]);
  const [rubric, setRubric] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [search, setSearch] = useState("");
  const [department, setDepartment] = useState("ALL");
  const [domain, setDomain] = useState("ALL");
  const [evalStatus, setEvalStatus] = useState("ALL");
  const [rankStatus, setRankStatus] = useState("ALL");
  const [sort, setSort] = useState({ key: "teamId", direction: "asc" });
  const [page, setPage] = useState(1);

  const [detailOpen, setDetailOpen] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState(null);
  const [detail, setDetail] = useState(null);

  const loadHistory = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [historyResult, rubricResult] = await Promise.allSettled([
        getEvaluationHistory(),
        getEvaluationRubric(),
      ]);
      if (historyResult.status === "fulfilled") {
        setRows(historyResult.value.items || []);
      } else {
        throw historyResult.reason;
      }
      if (rubricResult.status === "fulfilled") setRubric(rubricResult.value);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => initialRequest(loadHistory), [loadHistory]);

  const domains = useMemo(
    () => Array.from(new Set(rows.map((r) => r.domain).filter(Boolean))).sort(),
    [rows]
  );

  const filtered = useMemo(() => {
    const term = search.trim().toLowerCase();
    const result = rows.filter((row) => {
      if (term) {
        const haystack = `${row.teamId} ${row.teamName} ${departmentCode(row.department) || row.department || ""} ${row.projectTitle}`.toLowerCase();
        if (!haystack.includes(term)) return false;
      }
      if (!matchesDepartment(row.department, department)) return false;
      if (domain !== "ALL" && row.domain !== domain) return false;
      if (evalStatus !== "ALL" && row.evaluationStatus !== evalStatus) return false;
      if (rankStatus !== "ALL" && row.rankingStatus !== rankStatus) return false;
      return true;
    });
    return result.sort((a, b) => {
      const comparison = compareValues(a[sort.key], b[sort.key]);
      return sort.direction === "asc" ? comparison : -comparison;
    });
  }, [rows, search, department, domain, evalStatus, rankStatus, sort]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const pageRows = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);
  const hasFilters =
    Boolean(search) || department !== "ALL" || domain !== "ALL" || evalStatus !== "ALL" || rankStatus !== "ALL";

  const openDetail = async (teamId) => {
    setDetailOpen(true);
    setDetailLoading(true);
    setDetailError(null);
    setDetail(null);
    try {
      setDetail(await getEvaluationDetail(teamId));
    } catch (err) {
      setDetailError(err);
    } finally {
      setDetailLoading(false);
    }
  };

  const toggleSort = (key) => {
    setPage(1);
    setSort((current) =>
      current.key === key
        ? { key, direction: current.direction === "asc" ? "desc" : "asc" }
        : { key, direction: "asc" }
    );
  };

  return (
    <div className="animate-enter space-y-6">
      <SectionHeader
        eyebrow="Audit & Records"
        title="Evaluation History"
        subtitle="Search and inspect finalized and draft evaluations alongside Level 2 ranking status and history."
      />

      <div className="glass-panel overflow-hidden rounded-xl">
        {/* Filters */}
        <div className="border-b border-blue-400/12 p-4 sm:p-5">
          <div className="flex flex-col gap-3">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
              <input
                type="search"
                value={search}
                onChange={(e) => { setPage(1); setSearch(e.target.value); }}
                placeholder="Search team ID, name, or project..."
                className="input-field pl-9"
                aria-label="Search history"
              />
            </div>
            <div className="grid grid-cols-2 gap-2 md:grid-cols-4 xl:grid-cols-[repeat(4,minmax(0,1fr))_auto]">
              <DepartmentFilter rows={rows} value={department} onChange={(value) => { setPage(1); setDepartment(value); }} />
            <select
                value={domain}
                onChange={(e) => { setPage(1); setDomain(e.target.value); }}
                className="input-field py-2 text-xs"
                aria-label="Filter history by domain"
              >
                <option value="ALL">All domains</option>
                {domains.map((item) => (
                  <option key={item} value={item}>
                    {item}
                  </option>
                ))}
              </select>
              <select
                value={evalStatus}
                onChange={(e) => { setPage(1); setEvalStatus(e.target.value); }}
                className="input-field py-2 text-xs"
                aria-label="Filter by evaluation status"
              >
                <option value="ALL">All eval statuses</option>
                <option value="FINALIZED">Finalized</option>
                <option value="DRAFT">Draft saved</option>
                <option value="PENDING">Pending</option>
              </select>
              <select
                value={rankStatus}
                onChange={(e) => { setPage(1); setRankStatus(e.target.value); }}
                className="input-field min-w-0 py-2 text-xs"
                aria-label="Filter by ranking status"
              >
                <option value="ALL">All ranking statuses</option>
                <option value="PROVISIONAL">Provisional</option>
                <option value="MANUALLY_ADJUSTED">Manually adjusted</option>
                <option value="SUBMITTED_TO_ADMIN">Submitted to Admin</option>
                <option value="NOT_ELIGIBLE">Not eligible</option>
              </select>
              {hasFilters && (
                <button
                  type="button"
                  onClick={() => {
                    setPage(1);
                    setSearch("");
                    setDepartment("ALL");
                    setDomain("ALL");
                    setEvalStatus("ALL");
                    setRankStatus("ALL");
                  }}
                  className="btn-secondary col-span-2 px-3 py-2 text-xs md:col-span-4 xl:col-span-1"
                >
                  <FilterX className="h-3.5 w-3.5" />
                  Clear
                </button>
              )}
            </div>
          </div>
          <div className="mt-3 flex items-center gap-2 text-[11px] text-slate-500">
            <SlidersHorizontal className="h-3.5 w-3.5" />
            <span>
              {filtered.length} of {rows.length} evaluation records · Click headers to sort
            </span>
          </div>
        </div>

        {loading ? (
          <LoadingState label="Loading evaluation history..." rows={5} />
        ) : error ? (
          <ErrorState
            title="History unavailable"
            message={error.message}
            onRetry={loadHistory}
          />
        ) : pageRows.length === 0 ? (
          <EmptyState
            title={rows.length === 0 ? "No evaluation history yet" : "No matching records"}
            description={
              rows.length === 0
                ? "Completed evaluations and ranking records will appear here."
                : "Try adjusting your search or filters to find evaluation records."
            }
            action={
              hasFilters ? (
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => {
                    setPage(1);
                    setSearch("");
                    setDepartment("ALL");
                    setDomain("ALL");
                    setEvalStatus("ALL");
                    setRankStatus("ALL");
                  }}
                >
                  Clear filters
                </button>
              ) : undefined
            }
          />
        ) : (
          <>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    {COLUMNS.map(({ key, label }) => {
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
                                <ArrowUp className="h-3 w-3" />
                              ) : (
                                <ArrowDown className="h-3 w-3" />
                              )
                            ) : (
                              <ArrowUpDown className="h-3 w-3 opacity-45" />
                            )}
                          </button>
                        </th>
                      );
                    })}
                    <th className="text-right">Details</th>
                  </tr>
                </thead>
                <tbody>
                  {pageRows.map((row) => {
                    const evalTone = EVAL_TONES[row.evaluationStatus] || EVAL_TONES.PENDING;
                    const rankTone = RANK_TONES[row.rankingStatus] || RANK_TONES.NOT_ELIGIBLE;
                    return (
                      <tr key={row.teamId}>
                        <td className="font-mono text-[11px] font-medium text-violet-300">
                          {row.teamId}
                        </td>
                        <td className="font-medium text-slate-100">{row.teamName}<div className="text-xs text-slate-400">{departmentCode(row.department) || row.department || "Unspecified"}</div></td>
                        <td>
                          <p className="max-w-[230px] truncate" title={row.projectTitle}>
                            {row.projectTitle}
                          </p>
                        </td>
                        <td className="font-mono font-semibold text-white">
                          {row.level1Marks != null ? row.level1Marks : "—"}
                        </td>
                        <td>
                          <StatusBadge label={evalTone.label} tone={evalTone.tone} />
                        </td>
                        <td className="whitespace-nowrap text-xs text-slate-400">
                          {formatDate(row.evaluationDate)}
                        </td>
                        <td>
                          <StatusBadge label={rankTone.label} tone={rankTone.tone} />
                        </td>
                        <td className="font-display font-semibold text-violet-200">
                          {row.finalRank != null ? `#${row.finalRank}` : "—"}
                        </td>
                        <td className="text-right">
                          <button
                            type="button"
                            className="btn-ghost whitespace-nowrap"
                            onClick={() => openDetail(row.teamId)}
                          >
                            <Eye className="h-3.5 w-3.5" />
                            View Details
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <Pagination
              page={safePage}
              pageSize={PAGE_SIZE}
              total={filtered.length}
              onPageChange={setPage}
            />
          </>
        )}
      </div>

      {/* Evaluation & ranking detail modal */}
      <Modal
        open={detailOpen}
        onClose={() => setDetailOpen(false)}
        title="Evaluation & Ranking Details"
        subtitle={detail ? `${detail.team.id} · ${detail.team.name}` : "Loading record..."}
        maxWidth="max-w-3xl"
        footer={
          detail && (
            <>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => {
                  setDetailOpen(false);
                  navigate(`/evaluator/level1/${detail.team.id}`);
                }}
              >
                Open Project Review
              </button>
              <button type="button" className="btn-primary" onClick={() => setDetailOpen(false)}>
                Close
              </button>
            </>
          )
        }
      >
        {detailLoading ? (
          <LoadingState label="Loading evaluation detail..." rows={3} />
        ) : detailError ? (
          <ErrorState message={detailError.message} onRetry={() => openDetail(detail?.team?.id)} />
        ) : detail ? (
          <div className="space-y-5 text-xs">
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="rounded-lg border border-blue-400/12 bg-white/[0.02] p-3">
                <p className="text-slate-500">Project Title</p>
                <p className="mt-1 font-medium text-slate-100">{detail.team.project?.title}</p>
              </div>
              <div className="rounded-lg border border-blue-400/12 bg-white/[0.02] p-3">
                <p className="text-slate-500">Evaluation Status</p>
                <div className="mt-1.5">
                  <StatusBadge
                    label={(detail.evaluation?.status || "PENDING").replace("_", " ")}
                    tone={
                      detail.evaluation?.status === "FINALIZED"
                        ? "success"
                        : detail.evaluation?.status === "DRAFT"
                          ? "warning"
                          : "info"
                    }
                  />
                </div>
              </div>
              <div className="rounded-lg border border-blue-400/12 bg-white/[0.02] p-3">
                <p className="text-slate-500">Evaluator / Date</p>
                <p className="mt-1 text-slate-200">
                  {detail.evaluation?.evaluatorName || "—"} ·{" "}
                  {formatDateTime(detail.evaluation?.finalizedAt || detail.evaluation?.updatedAt)}
                </p>
              </div>
              <div className="rounded-lg border border-blue-400/12 bg-white/[0.02] p-3">
                <p className="text-slate-500">Ranking Status / Final Rank</p>
                <p className="mt-1 text-slate-200">
                  {(detail.ranking?.rankingStatus || "NOT_ELIGIBLE").replaceAll("_", " ")}
                  {detail.ranking?.finalRank ? ` · #${detail.ranking.finalRank}` : ""}
                </p>
              </div>
            </div>

            {/* Criteria breakdown */}
            <div>
              <p className="mb-2 text-sm font-semibold text-white">Level 1 Criteria Breakdown</p>
              <div className="overflow-hidden rounded-lg border border-blue-400/12">
                <table className="w-full text-left">
                  <thead className="bg-[#081226] text-[10px] uppercase tracking-wider text-slate-400">
                    <tr>
                      <th className="px-3 py-2">Criterion</th>
                      <th className="px-3 py-2 text-right">Marks</th>
                      <th className="px-3 py-2 text-right">Max</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-blue-400/8">
                    {(rubric?.criteria || []).map((criterion) => (
                      <tr key={criterion.id}>
                        <td className="px-3 py-2 text-slate-300">{criterion.label}</td>
                        <td className="px-3 py-2 text-right font-mono text-white">
                          {detail.evaluation?.scores?.[criterion.id] ?? "—"}
                        </td>
                        <td className="px-3 py-2 text-right font-mono text-slate-500">
                          {criterion.maxMarks}
                        </td>
                      </tr>
                    ))}
                    <tr className="bg-blue-500/8 font-semibold">
                      <td className="px-3 py-2.5 text-violet-200">Total</td>
                      <td className="px-3 py-2.5 text-right font-mono text-violet-200">
                        {detail.evaluation ? Object.values(detail.evaluation.scores || {}).reduce((a, b) => a + (Number(b) || 0), 0) : "—"}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono text-violet-200">
                        {(rubric?.criteria || []).reduce((a, c) => a + c.maxMarks, 0)}
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
              {detail.evaluation?.comments && (
                <div className="mt-3 rounded-lg border border-blue-400/12 bg-white/[0.02] p-3">
                  <p className="font-semibold text-slate-300">Evaluator Comments</p>
                  <p className="mt-1 leading-relaxed text-slate-400">{detail.evaluation.comments}</p>
                </div>
              )}
            </div>

            {/* Ranking history */}
            <div>
              <p className="mb-2 flex items-center gap-2 text-sm font-semibold text-white">
                <History className="h-4 w-4 text-purple-400" />
                Ranking History
              </p>
              <div className="space-y-2">
                {(detail.rankingAudit || []).length === 0 ? (
                  <p className="rounded-lg border border-blue-400/10 p-3 text-slate-500">
                    No ranking events recorded.
                  </p>
                ) : (
                  detail.rankingAudit.map((event) => (
                    <div
                      key={event.id}
                      className="rounded-lg border border-blue-400/12 bg-white/[0.02] p-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="inline-flex flex-wrap items-center gap-1.5 font-medium text-slate-200">
                          <span>{event.action.replaceAll("_", " ")}</span>
                          {event.fromRank != null && (
                            <span className="inline-flex items-center gap-1 text-violet-300">
                              <span>· #{event.fromRank}</span>
                              <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.8} aria-hidden="true" />
                              <span>#{event.toRank}</span>
                            </span>
                          )}
                        </span>
                        <span className="text-[10px] text-slate-500">
                          {formatDateTime(event.timestamp)}
                        </span>
                      </div>
                      <p className="mt-1 text-slate-400">{event.reason}</p>
                      <p className="mt-1 text-[10px] text-slate-500">By {event.actor}</p>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
