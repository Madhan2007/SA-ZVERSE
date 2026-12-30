import DepartmentFilter from "./DepartmentFilter";
import { departmentCode, matchesDepartment } from "../../utils/departments.js";
import { useMemo, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ClipboardCheck,
  FilterX,
  Search,
  SlidersHorizontal,
} from "lucide-react";
import { compareValues } from "../../utils/evaluatorFormat";
import { cn } from "../../utils/cn";
import { EmptyState, ErrorState, LoadingState, Pagination, StatusBadge } from "./EvaluatorUI";

const PAGE_SIZE = 6;

const STATUS_TONES = {
  SUBMITTED: { label: "Submitted", tone: "success" },
  NOT_SUBMITTED: { label: "Not submitted", tone: "neutral" },
  FINALIZED: { label: "Finalized", tone: "success" },
  DRAFT: { label: "Draft saved", tone: "warning" },
  PENDING: { label: "Pending", tone: "info" },
};

const SORT_COLUMNS = [
  { key: "id", label: "Team ID" },
  { key: "name", label: "Team Name" },
  { key: "projectTitle", label: "Project Title" },
  { key: "domain", label: "Domain" },
  { key: "submissionStatus", label: "Submission" },
  { key: "level1Status", label: "Level 1 Status" },
];

export default function TeamTable({ teams = [], loading = false, error = null, onRetry, onReview }) {
  const [search, setSearch] = useState("");
  const [department, setDepartment] = useState("ALL");
  const [domain, setDomain] = useState("ALL");
  const [submissionStatus, setSubmissionStatus] = useState("ALL");
  const [evaluationStatus, setEvaluationStatus] = useState("ALL");
  const [sort, setSort] = useState({ key: "id", direction: "asc" });
  const [page, setPage] = useState(1);

  const domains = useMemo(
    () => Array.from(new Set(teams.map((t) => t.project?.domain).filter(Boolean))).sort(),
    [teams]
  );

  const filtered = useMemo(() => {
    const term = search.trim().toLowerCase();
    const result = teams.filter((team) => {
      if (term) {
        const haystack = [
          team.id,
          team.name,
          departmentCode(team.department) || team.department,
          team.project?.title || "",
          team.project?.domain || "",
        ]
          .join(" ")
          .toLowerCase();
        if (!haystack.includes(term)) return false;
      }
      if (!matchesDepartment(team.department, department)) return false;
      if (domain !== "ALL" && team.project?.domain !== domain) return false;
      if (submissionStatus !== "ALL" && team.submissionStatus !== submissionStatus) return false;
      if (evaluationStatus !== "ALL" && team.level1Status !== evaluationStatus) return false;
      return true;
    });

    return result.sort((a, b) => {
      const getter = (t) => {
        if (sort.key === "projectTitle") return t.project?.title || "";
        if (sort.key === "domain") return t.project?.domain || "";
        return t[sort.key];
      };
      const comparison = compareValues(getter(a), getter(b));
      return sort.direction === "asc" ? comparison : -comparison;
    });
  }, [teams, search, department, domain, submissionStatus, evaluationStatus, sort]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const pageRows = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  const hasActiveFilters =
    Boolean(search) || department !== "ALL" ||
    domain !== "ALL" ||
    submissionStatus !== "ALL" ||
    evaluationStatus !== "ALL";

  const clearFilters = () => {
    setPage(1);
    setSearch("");
    setDepartment("ALL");
    setDomain("ALL");
    setSubmissionStatus("ALL");
    setEvaluationStatus("ALL");
  };

  const toggleSort = (key) => {
    setPage(1);
    setSort((current) =>
      current.key === key
        ? { key, direction: current.direction === "asc" ? "desc" : "asc" }
        : { key, direction: "asc" }
    );
  };

  if (loading) {
    return (
      <div className="glass-panel overflow-hidden rounded-xl">
        <LoadingState label="Loading team submissions..." rows={5} />
      </div>
    );
  }

  if (error) {
    return (
      <div className="glass-panel overflow-hidden rounded-xl">
        <ErrorState message={error.message} onRetry={onRetry} title="Could not load submissions" />
      </div>
    );
  }

  return (
    <div className="glass-panel overflow-hidden rounded-xl">
      {/* Toolbar */}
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
              aria-label="Search teams"
            />
          </div>
          <div className="grid grid-cols-2 gap-2 md:grid-cols-4 xl:grid-cols-[repeat(4,minmax(0,1fr))_auto]">
            <DepartmentFilter rows={teams} value={department} onChange={(value) => { setPage(1); setDepartment(value); }} />
            <select
              value={domain}
              onChange={(e) => { setPage(1); setDomain(e.target.value); }}
              className="input-field py-2 text-xs min-w-0"
              aria-label="Filter by domain"
            >
              <option value="ALL">All domains</option>
              {domains.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
            <select
              value={submissionStatus}
              onChange={(e) => { setPage(1); setSubmissionStatus(e.target.value); }}
              className="input-field py-2 text-xs min-w-0"
              aria-label="Filter by submission status"
            >
              <option value="ALL">All submissions</option>
              <option value="SUBMITTED">Submitted</option>
              <option value="NOT_SUBMITTED">Not submitted</option>
            </select>
            <select
              value={evaluationStatus}
              onChange={(e) => { setPage(1); setEvaluationStatus(e.target.value); }}
              className="input-field min-w-0 py-2 text-xs min-w-0"
              aria-label="Filter by evaluation status"
            >
              <option value="ALL">All eval statuses</option>
              <option value="PENDING">Pending</option>
              <option value="DRAFT">Draft saved</option>
              <option value="FINALIZED">Finalized</option>
              <option value="NOT_SUBMITTED">No submission</option>
            </select>
            {hasActiveFilters && (
              <button
                type="button"
                onClick={clearFilters}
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
            {filtered.length} of {teams.length} teams · Click column headers to sort
          </span>
        </div>
      </div>

      {/* Table */}
      {pageRows.length === 0 ? (
        <EmptyState
          title={teams.length === 0 ? "No team submissions yet" : "No matching teams"}
          description={
            teams.length === 0
              ? "Submitted projects will appear here once teams complete registration and submission."
              : "No teams match the current search and filter criteria. Try clearing filters."
          }
          action={
            hasActiveFilters ? (
              <button type="button" onClick={clearFilters} className="btn-secondary">
                <FilterX className="h-4 w-4" />
                Clear all filters
              </button>
            ) : undefined
          }
        />
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                {SORT_COLUMNS.map(({ key, label }) => {
                  const active = sort.key === key;
                  return (
                    <th key={key}>
                      <button
                        type="button"
                        className="sort-button"
                        data-active={active}
                        onClick={() => toggleSort(key)}
                        aria-label={`Sort by ${label}`}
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
                <th className="text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {pageRows.map((team) => {
                const submission = STATUS_TONES[team.submissionStatus] || STATUS_TONES.NOT_SUBMITTED;
                const evaluation = STATUS_TONES[team.level1Status] || STATUS_TONES.PENDING;
                const canReview = team.submissionStatus === "SUBMITTED";
                return (
                  <tr key={team.id} className={cn(!canReview && "opacity-70")}>
                    <td className="font-mono text-[11px] font-medium text-violet-300">{team.id}</td>
                    <td>
                      <p className="font-medium text-slate-100">{team.name}</p>
                      <p className="mt-0.5 max-w-[160px] truncate text-[11px] text-slate-500">
                        {departmentCode(team.department) || team.department || "Unspecified"} · {team.college}
                      </p>
                    </td>
                    <td>
                      <p className="max-w-[190px] truncate font-medium text-slate-200" title={team.project?.title}>
                        {team.project?.title || "—"}
                      </p>
                    </td>
                    <td>
                      {team.project?.domain ? (
                        <span className="rounded-md border border-blue-400/15 bg-blue-500/8 px-2 py-1 text-[11px] text-slate-300">
                          {team.project.domain}
                        </span>
                      ) : (
                        <span className="text-slate-600">—</span>
                      )}
                    </td>
                    <td>
                      <StatusBadge label={submission.label} tone={submission.tone} />
                    </td>
                    <td>
                      <StatusBadge label={evaluation.label} tone={evaluation.tone} />
                    </td>
                    <td className="text-right">
                      {canReview ? (
                        <button
                          type="button"
                          onClick={() => onReview?.(team.id)}
                          className="btn-ghost whitespace-nowrap"
                        >
                          <ClipboardCheck className="h-3.5 w-3.5" strokeWidth={1.8} aria-hidden="true" />
                          {team.level1Status === "FINALIZED" ? "View Evaluation" : "Review Project"}
                        </button>
                      ) : (
                        <span className="text-[11px] text-slate-600">Awaiting submission</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <Pagination
        page={safePage}
        pageSize={PAGE_SIZE}
        total={filtered.length}
        onPageChange={setPage}
      />
    </div>
  );
}
