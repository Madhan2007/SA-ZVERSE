import DriveDemo from '../../components/DriveDemo.jsx'
import { directDemoLink } from '../../utils/driveUrl.js'
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useOutletContext, useParams } from "react-router-dom";

import {
  ArrowLeft,
  Building2,
  CalendarDays,
  Cpu,
  ExternalLink,
  FileText,
  FolderGit2,
  ListChecks,
  PlayCircle,
  Target,
  UserRound,
  Users,
} from "lucide-react";

import {
  fetchAuthorizedFile,
  finalizeEvaluation,
  getEvaluation,
  getEvaluationRubric,
  getProjectDetails,
  getTeamSubmissions,
  requestEvaluationCorrection,
  saveEvaluationDraft,
} from "../../services/evaluatorRepository";
import {
  getDemoVideoExternalUrl,
  getDemoVideoStatusLabel,
  safeWebUrl,
} from "../../utils/driveUrl.js";

import {
  formatDate,
  formatDateTime,
  normalizeObjectives,
  normalizeStringList,
} from "../../utils/evaluatorFormat";

import TeamTable from "../../components/evaluator/TeamTable";
import ProjectPreview from "../../components/evaluator/ProjectPreview";
import EvaluationRubric from "../../components/evaluator/EvaluationRubric";

import {
  ErrorState,
  LoadingState,
  SectionHeader,
  StatusBadge,
} from "../../components/evaluator/EvaluatorUI";

function InfoTile({ icon: Icon, label, value }) {
  return (
    <div className="rounded-lg border border-blue-400/12 bg-white/[0.02] p-3">
      <div className="flex items-center gap-1.5 text-[11px] text-slate-500">
        <Icon className="h-3.5 w-3.5 text-purple-400/80" />
        {label}
      </div>

      <p className="mt-1 text-xs font-medium text-slate-200">
        {value || "—"}
      </p>
    </div>
  );
}

export default function Level1Evaluation() {
  const { teamId } = useParams();
  const navigate = useNavigate();
  const outletContext = useOutletContext() || {};
  const refreshShell = outletContext.refreshShell;

  const [teams, setTeams] = useState([]);
  const [teamsLoading, setTeamsLoading] = useState(!teamId);
  const [teamsError, setTeamsError] = useState(null);

  const [team, setTeam] = useState(null);
  const [rubric, setRubric] = useState(null);
  const [evaluation, setEvaluation] = useState(null);
  const [correctionRequests, setCorrectionRequests] = useState([]);

  const [loading, setLoading] = useState(Boolean(teamId));
  const [error, setError] = useState(null);
  const [evalLoading, setEvalLoading] = useState(Boolean(teamId));
  const [evalError, setEvalError] = useState(null);

  const [saving, setSaving] = useState(false);
  const [finalizing, setFinalizing] = useState(false);
  const [requestingCorrection, setRequestingCorrection] = useState(false);
  const [streamUrl, setStreamUrl] = useState("");
  const [streamLoading, setStreamLoading] = useState(false);
  const [streamError, setStreamError] = useState("");
  const [streamProgress, setStreamProgress] = useState({ loadedBytes: 0, totalBytes: null });
  const [streamController, setStreamController] = useState(null);

  useEffect(() => {
    return () => {
      if (streamUrl) {
        URL.revokeObjectURL(streamUrl);
      }
    };
  }, [streamUrl]);

  useEffect(() => {
    setStreamError("");
    setStreamLoading(false);
    setStreamProgress({ loadedBytes: 0, totalBytes: null });
    setStreamController((prev) => {
      if (prev) prev.abort();
      return null;
    });
    setStreamUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev);
      return "";
    });
  }, [teamId]);

  const handleCancelStream = () => {
    if (streamController) {
      streamController.abort();
      setStreamController(null);
    }
    setStreamLoading(false);
    setStreamError("");
  };

  const handleStreamDemoVideo = async (fileId) => {
    if (!fileId) return;
    if (streamController) streamController.abort();
    const controller = new AbortController();
    setStreamController(controller);
    setStreamError("");
    setStreamLoading(true);
    setStreamProgress({ loadedBytes: 0, totalBytes: null });
    setStreamUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev);
      return "";
    });
    try {
      const blob = await fetchAuthorizedFile(fileId, teamId, {
        mode: "stream",
        signal: controller.signal,
        onProgress: ({ loadedBytes, totalBytes }) => {
          setStreamProgress({ loadedBytes, totalBytes });
        },
      });
      if (!controller.signal.aborted) {
        setStreamUrl(URL.createObjectURL(blob));
      }
    } catch (err) {
      if (err?.code === "ERR_CANCELED" || controller.signal.aborted) return;
      setStreamError(err?.message || "Could not stream the authorized demo video.");
    } finally {
      if (!controller.signal.aborted) {
        setStreamLoading(false);
        setStreamController(null);
      }
    }
  };

  // ---------------------------------------------------------------------------
  // LOAD TEAM LIST
  // ---------------------------------------------------------------------------

  const loadTeamList = useCallback(async () => {
    setTeamsLoading(true);
    setTeamsError(null);

    try {
      const response = await getTeamSubmissions();

      setTeams(Array.isArray(response?.items) ? response.items : []);
    } catch (err) {
      setTeamsError(err);
    } finally {
      setTeamsLoading(false);
    }
  }, []);

  // ---------------------------------------------------------------------------
  // LOAD PROJECT REVIEW
  // ---------------------------------------------------------------------------

  const reviewControllerRef = useRef(null);

  const loadReview = useCallback(async () => {
    if (!teamId) return;

    if (reviewControllerRef.current) {
      reviewControllerRef.current.abort();
    }
    const controller = new AbortController();
    reviewControllerRef.current = controller;
    const { signal } = controller;

    setLoading(true);
    setError(null);
    setEvalLoading(true);
    setEvalError(null);

    // Prevent showing another team's previous data while loading.
    setTeam(null);
    setRubric(null);
    setEvaluation(null);
    setCorrectionRequests([]);

    // Independent parallel load #1: project & team details render immediately.
    const projectPromise = getProjectDetails(teamId, { signal })
      .then((teamData) => {
        if (signal.aborted || reviewControllerRef.current !== controller) return;
        if (!teamData) {
          throw new Error("Team information was not returned.");
        }
        setTeam(teamData);
      })
      .catch((err) => {
        if (signal.aborted || err?.code === "ERR_CANCELED") return;
        setError(err);
      })
      .finally(() => {
        if (!signal.aborted && reviewControllerRef.current === controller) {
          setLoading(false);
        }
      });

    // Independent parallel load #2: evaluation + embedded rubric (avoids duplicate /rubric call).
    const evaluationPromise = getEvaluation(teamId, { signal })
      .then(async (evaluationData) => {
        if (signal.aborted || reviewControllerRef.current !== controller) return;
        let resolvedRubric = evaluationData?.rubric ?? null;
        if (!resolvedRubric) {
          resolvedRubric = await getEvaluationRubric();
          if (signal.aborted || reviewControllerRef.current !== controller) return;
        }
        setRubric(resolvedRubric);
        setEvaluation(evaluationData?.evaluation ?? null);
        setCorrectionRequests(
          Array.isArray(evaluationData?.correctionRequests)
            ? evaluationData.correctionRequests
            : []
        );
      })
      .catch((err) => {
        if (signal.aborted || err?.code === "ERR_CANCELED") return;
        setEvalError(err);
      })
      .finally(() => {
        if (!signal.aborted && reviewControllerRef.current === controller) {
          setEvalLoading(false);
        }
      });

    try {
      await Promise.all([projectPromise, evaluationPromise]);
    } finally {
      if (!signal.aborted && reviewControllerRef.current === controller) {
        reviewControllerRef.current = null;
      }
    }
  }, [teamId]);

  // ---------------------------------------------------------------------------
  // INITIAL LOAD
  // ---------------------------------------------------------------------------

  useEffect(() => {
    if (teamId) {
      loadReview();
    } else {
      loadTeamList();
    }
    return () => {
      if (reviewControllerRef.current) {
        reviewControllerRef.current.abort();
        reviewControllerRef.current = null;
      }
    };
  }, [teamId, loadReview, loadTeamList]);

  // ---------------------------------------------------------------------------
  // SAVE DRAFT
  // ---------------------------------------------------------------------------

  const handleSaveDraft = async (payload) => {
    if (!teamId || saving || finalizing) return;

    setSaving(true);
    setError(null);

    try {
      const saved = await saveEvaluationDraft(teamId, payload);

      if (!saved) {
        throw new Error("The backend did not return the saved evaluation.");
      }

      setEvaluation(saved);

      setTeam((previous) =>
        previous
          ? {
              ...previous,
              level1Status:
                saved.status === "FINALIZED" ? "FINALIZED" : "DRAFT",
            }
          : previous
      );

      if (typeof refreshShell === "function") {
        await refreshShell();
      }
    } catch (err) {
      setError(err);
      throw err;
    } finally {
      setSaving(false);
    }
  };

  // ---------------------------------------------------------------------------
  // FINALIZE EVALUATION
  // ---------------------------------------------------------------------------

  const handleFinalize = async (payload) => {
    if (!teamId || saving || finalizing) return;

    setFinalizing(true);
    setError(null);

    try {
      const finalized = await finalizeEvaluation(teamId, payload);

      if (!finalized) {
        throw new Error("The backend did not return the finalized evaluation.");
      }

      setEvaluation(finalized);

      setTeam((previous) =>
        previous
          ? {
              ...previous,
              level1Status: "FINALIZED",
            }
          : previous
      );

      if (typeof refreshShell === "function") {
        await refreshShell();
      }
    } catch (err) {
      setError(err);
      throw err;
    } finally {
      setFinalizing(false);
    }
  };

  // ---------------------------------------------------------------------------
  // REQUEST CORRECTION
  // ---------------------------------------------------------------------------

  const handleCorrectionRequest = async (reason) => {
    if (!teamId || requestingCorrection) return;

    setRequestingCorrection(true);

    try {
      const request = await requestEvaluationCorrection(teamId, reason);

      if (request) {
        setCorrectionRequests((previous) => [
          request,
          ...previous,
        ]);
      }
    } catch (err) {
      setError(err);
      throw err;
    } finally {
      setRequestingCorrection(false);
    }
  };

  // ---------------------------------------------------------------------------
  // TEAM SELECTION PAGE
  // ---------------------------------------------------------------------------

  if (!teamId) {
    return (
      <div className="animate-enter space-y-6">
        <SectionHeader
          eyebrow="Level 1 · Technical Evaluation"
          title="Select a Team to Review"
          subtitle="Choose a submitted project to view team information and evaluate it against the approved rubric."
          actions={
            <button
              type="button"
              onClick={() => navigate("/evaluator/dashboard")}
              className="btn-secondary"
            >
              <ArrowLeft className="h-4 w-4" />
              Dashboard
            </button>
          }
        />

        <TeamTable
          teams={teams}
          loading={teamsLoading}
          error={teamsError}
          onRetry={loadTeamList}
          onReview={(id) => navigate(`/evaluator/level1/${id}`)}
        />
      </div>
    );
  }

  // ---------------------------------------------------------------------------
  // LOADING PAGE
  // ---------------------------------------------------------------------------

  if (loading) {
    return (
      <div className="space-y-5">
        <button
          type="button"
          onClick={() => navigate(-1)}
          className="btn-ghost"
        >
          <ArrowLeft className="h-4 w-4" />
          Back
        </button>

        <div className="glass-panel rounded-xl">
          <LoadingState
            label="Loading project review..."
            rows={5}
          />
        </div>
      </div>
    );
  }

  // ---------------------------------------------------------------------------
  // ERROR PAGE
  // ---------------------------------------------------------------------------

  if (error || !team) {
    return (
      <div className="animate-enter space-y-5">
        <button
          type="button"
          onClick={() => navigate("/evaluator/level1")}
          className="btn-ghost"
        >
          <ArrowLeft className="h-4 w-4" />
          All teams
        </button>

        <div className="glass-panel rounded-xl">
          <ErrorState
            title="Project review unavailable"
            message={
              error?.message || "No project found for this team."
            }
            onRetry={() => loadReview()}
          />
        </div>
      </div>
    );
  }

  const project = team.project || {};

  const teamStatus =
    evaluation?.status === "FINALIZED" ||
    team.level1Status === "FINALIZED"
      ? "FINALIZED"
      : evaluation?.status === "DRAFT" ||
          team.level1Status === "DRAFT"
        ? "DRAFT"
        : "PENDING";

  // ---------------------------------------------------------------------------
  // MAIN REVIEW PAGE
  // ---------------------------------------------------------------------------

  return (
    <div className="animate-enter space-y-6">

      {/* HEADER */}

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <button
          type="button"
          onClick={() => navigate("/evaluator/dashboard")}
          className="btn-ghost self-start"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to Dashboard
        </button>

        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-xs text-violet-300">
            {team.id}
          </span>

          <StatusBadge
            tone={
              teamStatus === "FINALIZED"
                ? "success"
                : teamStatus === "DRAFT"
                  ? "warning"
                  : "info"
            }
            label={
              teamStatus === "FINALIZED"
                ? "Evaluation Finalized"
                : teamStatus === "DRAFT"
                  ? "Draft in Progress"
                  : "Pending Evaluation"
            }
          />
        </div>
      </div>

      <SectionHeader
        eyebrow="Level 1 · Complete Project Review"
        title={team.name || "Unnamed Team"}
        subtitle={project.title || "Project Details"}
      />

      {/* TEAM + PROJECT INFORMATION */}

      <div className="grid gap-5 xl:grid-cols-2">

        {/* TEAM INFORMATION */}

        <section className="glass-panel rounded-xl p-4 sm:p-5">
          <div className="mb-4 flex items-center gap-2 border-b border-blue-400/12 pb-3">
            <Users className="h-4 w-4 text-purple-400" />

            <h2 className="font-display text-sm font-semibold text-white">
              Team Information
            </h2>
          </div>

          <div className="grid gap-2.5 sm:grid-cols-2">
            <InfoTile
              icon={Users}
              label="Team ID"
              value={team.id}
            />

            <InfoTile
              icon={UserRound}
              label="Team Name"
              value={team.name}
            />

            <InfoTile
              icon={Building2}
              label="College Name"
              value={team.college}
            />

            <InfoTile
              icon={Building2}
              label="Department"
              value={team.department}
            />

            <InfoTile
              icon={FileText}
              label="Registration Code"
              value={team.registrationCode}
            />

            <InfoTile
              icon={CalendarDays}
              label="Registered On"
              value={formatDate(team.registeredAt)}
            />
          </div>

          <div className="mt-4">
            <p className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              <UserRound className="h-3.5 w-3.5 text-purple-400/80" />
              Team Members
            </p>

            <div className="space-y-1.5">
              {(team.members || []).map((member, index) => (
                <div
                  key={member.id || member.name || index}
                  className="flex items-center justify-between gap-3 rounded-lg border border-blue-400/10 bg-white/[0.02] px-3 py-2 text-xs"
                >
                  <span className="font-medium text-slate-200">
                    {member.name}
                  </span>

                  <span className="truncate text-[11px] text-slate-500">
                    {member.role}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* PROJECT INFORMATION */}

        <section className="glass-panel rounded-xl p-4 sm:p-5">
          <div className="mb-4 flex items-center gap-2 border-b border-blue-400/12 pb-3">
            <Target className="h-4 w-4 text-purple-400" />

            <h2 className="font-display text-sm font-semibold text-white">
              Project Information
            </h2>
          </div>

          <div className="grid gap-2.5 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <p className="text-[11px] text-slate-500">
                Project Title
              </p>

              <p className="mt-1 text-sm font-semibold text-white">
                {project.title || "—"}
              </p>
            </div>

            <InfoTile
              icon={Target}
              label="Selected Domain"
              value={project.domain}
            />

            <InfoTile
              icon={CalendarDays}
              label="Submitted On"
              value={formatDateTime(team.submittedAt)}
            />
          </div>

          <div className="mt-4">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Problem Statement
            </p>

            <p className="mt-1.5 text-xs leading-relaxed text-slate-300">
              {project.problemStatement || "Not provided."}
            </p>
          </div>

          <div className="mt-4">
            <p className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              <ListChecks className="h-3.5 w-3.5 text-purple-400/80" />
              Project Objectives
            </p>

            {(() => {
              const normalizedObjectives = normalizeObjectives(project.objectives);
              if (normalizedObjectives.kind === "list") {
                return (
                  <ul className="space-y-1.5">
                    {normalizedObjectives.items.map((objective, index) => (
                      <li
                        key={index}
                        className="flex gap-2 text-xs leading-relaxed text-slate-300"
                      >
                        <span className="mt-0.5 font-mono text-[10px] text-purple-400">
                          {String(index + 1).padStart(2, "0")}
                        </span>

                        <span>{objective}</span>
                      </li>
                    ))}
                  </ul>
                );
              }
              return (
                <p className="mt-1.5 text-xs leading-relaxed text-slate-300">
                  {normalizedObjectives.text}
                </p>
              );
            })()}
          </div>
        </section>
      </div>

      {/* TECHNOLOGY STACK + RESOURCES */}

      <div className="grid gap-5 lg:grid-cols-2">

        {/* TECHNOLOGY STACK */}

        <section className="glass-panel rounded-xl p-4 sm:p-5">
          <p className="mb-3 flex items-center gap-2 text-sm font-semibold text-white">
            <Cpu className="h-4 w-4 text-purple-400" />
            Technology Stack
          </p>

          <div className="flex flex-wrap gap-1.5">
            {(() => {
              const items = normalizeStringList(project.techStack ?? project.tech_stack);
              if (items.length === 0) {
                return <span className="text-xs text-slate-500">Not provided.</span>;
              }
              return items.map((item, index) => (
                <span
                  key={`${item}-${index}`}
                  className="rounded-md border border-blue-400/20 bg-blue-500/8 px-2.5 py-1 text-[11px] font-medium text-slate-200"
                >
                  {item}
                </span>
              ));
            })()}
          </div>

          <p className="mb-3 mt-5 flex items-center gap-2 text-sm font-semibold text-white">
            <Cpu className="h-4 w-4 text-purple-400" />
            AI Models &amp; Tools
          </p>

          <div className="flex flex-wrap gap-1.5">
            {(() => {
              const items = normalizeStringList(project.modelsAndTools ?? project.ai_tools);
              if (items.length === 0) {
                return <span className="text-xs text-slate-500">Not provided.</span>;
              }
              return items.map((item, index) => (
                <span
                  key={`${item}-${index}`}
                  className="rounded-md border border-purple-400/20 bg-violet-500/8 px-2.5 py-1 text-[11px] font-medium text-violet-100"
                >
                  {item}
                </span>
              ));
            })()}
          </div>
        </section>

        {/* SUBMISSION RESOURCES */}

        <section className="glass-panel rounded-xl p-4 sm:p-5">
          <p className="mb-3 text-sm font-semibold text-white">
            Submission Resources
          </p>

          <div className="space-y-2">
            {project.websiteUrl ? (
              <a
                href={project.websiteUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="flex items-center justify-between gap-3 rounded-lg border border-blue-400/12 bg-white/[0.02] p-3 text-xs transition hover:border-purple-400/35"
              >
                <span className="flex min-w-0 items-center gap-2.5">
                  <ExternalLink className="h-4 w-4 shrink-0 text-purple-400" />
                  <span className="truncate font-medium text-slate-200">
                    Application Website
                  </span>
                </span>
                <ExternalLink className="h-3.5 w-3.5 shrink-0 text-slate-500" />
              </a>
            ) : null}

            {project.githubUrl ? (
              <a
                href={project.githubUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="flex items-center justify-between gap-3 rounded-lg border border-blue-400/12 bg-white/[0.02] p-3 text-xs transition hover:border-purple-400/35"
              >
                <span className="flex min-w-0 items-center gap-2.5">
                  <FolderGit2 className="h-4 w-4 shrink-0 text-purple-400" />

                  <span className="truncate font-medium text-slate-200">
                    GitHub Repository
                  </span>
                </span>

                <ExternalLink className="h-3.5 w-3.5 shrink-0 text-slate-500" />
              </a>
            ) : (
              <InfoTile
                icon={FolderGit2}
                label="GitHub Repository"
                value="Not provided"
              />
            )}

            <div className="flex items-center justify-between gap-3 rounded-lg border border-blue-400/12 bg-white/[0.02] p-3 text-xs">
              <span className="flex min-w-0 items-center gap-2.5">
                <FileText className="h-4 w-4 shrink-0 text-purple-400" />

                <span className="truncate font-medium text-slate-200">
                  {project.documentation?.fileName ||
                    "Project Documentation PDF"}
                </span>
              </span>

              <span className="shrink-0 text-[10px] text-slate-500">
                Authorized access
              </span>
            </div>

            <div className="space-y-2 rounded-lg border border-blue-400/12 bg-white/[0.02] p-3 text-xs">
              {(() => {
                const directLink = directDemoLink(project);
                if (directLink) return <DriveDemo url={directLink} />;
                const isVerifiedCopy =
                  project.demoVideoAccessVerified === true ||
                  project.demoVideo?.accessVerified === true ||
                  String(project.demoVideoStatus || "").toLowerCase() === "copied";
                const copiedFileId = isVerifiedCopy
                  ? String(
                      project.organizerVideoCopy?.copiedFileId ||
                        project.demoVideo?.copiedFileId ||
                        project.driveFileId ||
                        project.demoVideo?.driveFileId ||
                        ""
                    ).trim()
                  : "";
                const fallbackUrl = getDemoVideoExternalUrl(project);
                return (
                  <>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="flex min-w-0 items-center gap-2.5">
                        <PlayCircle className="h-4 w-4 shrink-0 text-purple-400" />
                        <span className="truncate font-medium text-slate-200">
                          Demo Video ({getDemoVideoStatusLabel(project)})
                        </span>
                      </span>
                      {copiedFileId ? (
                        <button
                          type="button"
                          onClick={() => handleStreamDemoVideo(copiedFileId)}
                          disabled={streamLoading}
                          className="btn-secondary shrink-0 px-2.5 py-1 text-[11px]"
                        >
                          <PlayCircle className="h-3 w-3" />
                          {streamLoading ? "Loading…" : "Play Demo Video"}
                        </button>
                      ) : fallbackUrl ? (
                        <a
                          href={fallbackUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="btn-secondary shrink-0 px-2.5 py-1 text-[11px]"
                        >
                          <ExternalLink className="h-3 w-3" />
                          Open Demo Video
                        </a>
                      ) : null}
                    </div>
                    {copiedFileId ? (
                      <>
                        <p className="truncate font-mono text-[10px] text-violet-300/90">
                          Private organizer copy · File ID: {copiedFileId}
                        </p>
                        <p className="text-[10px] text-slate-500">
                          Streamed securely via authenticated backend OAuth after assignment verification.
                        </p>
                        {streamLoading && (
                          <div className="space-y-1.5 rounded-lg border border-purple-400/20 bg-violet-500/5 p-2.5 text-[11px] text-violet-100">
                            <div className="flex items-center justify-between gap-2">
                              <span>
                                Streaming demo video…{" "}
                                {(streamProgress.loadedBytes / (1024 * 1024)).toFixed(1)} MB
                                {streamProgress.totalBytes
                                  ? ` / ${(streamProgress.totalBytes / (1024 * 1024)).toFixed(1)} MB (${Math.min(
                                      100,
                                      Math.round(
                                        (streamProgress.loadedBytes / streamProgress.totalBytes) * 100
                                      )
                                    )}%)`
                                  : ""}
                              </span>
                              <button
                                type="button"
                                onClick={handleCancelStream}
                                className="font-semibold text-violet-200 underline hover:text-white"
                              >
                                Cancel
                              </button>
                            </div>
                            {streamProgress.totalBytes ? (
                              <div className="h-1.5 overflow-hidden rounded-full bg-white/10">
                                <div
                                  className="h-full rounded-full bg-purple-400 transition-all"
                                  style={{
                                    width: `${Math.min(
                                      100,
                                      Math.round(
                                        (streamProgress.loadedBytes / streamProgress.totalBytes) * 100
                                      )
                                    )}%`,
                                  }}
                                />
                              </div>
                            ) : null}
                          </div>
                        )}
                        {streamError && (
                          <div role="alert" className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-rose-300">
                            <span>{streamError}</span>
                            <button
                              type="button"
                              onClick={() => handleStreamDemoVideo(copiedFileId)}
                              className="font-semibold text-violet-300 underline hover:text-violet-200"
                            >
                              Retry
                            </button>
                          </div>
                        )}
                        {streamUrl && (
                          <video
                            controls
                            src={streamUrl}
                            className="mt-2 max-h-64 w-full rounded-lg bg-black"
                          />
                        )}
                      </>
                    ) : fallbackUrl ? (
                      <>
                        <p className="truncate font-mono text-[10px] text-violet-300/90" title={fallbackUrl}>
                          {safeWebUrl(project.sourceVideoUrl || project.demoVideoUrl) || fallbackUrl}
                        </p>
                        <p className="text-[10px] text-slate-500">
                          Requires Viewer permission in Google Drive (access not automatically verified).
                        </p>
                      </>
                    ) : (
                      <p className="text-[10px] text-slate-500">
                        No Google Drive demo video link submitted yet.
                      </p>
                    )}
                  </>
                );
              })()}
            </div>
          </div>

          {correctionRequests.length > 0 && (
            <div className="mt-4 rounded-lg border border-amber-400/20 bg-amber-500/8 p-3 text-[11px] text-amber-100">
              <p className="font-semibold">
                Correction requests ({correctionRequests.length})
              </p>

              <p className="mt-1 opacity-85">
                Latest: {correctionRequests[0].reason} ·{" "}
                {formatDateTime(correctionRequests[0].requestedAt)}
              </p>
            </div>
          )}
        </section>
      </div>

      {/* MEDIA PREVIEW */}

      <ProjectPreview project={project} />

      {/* EVALUATION RUBRIC */}

      {evalLoading && !rubric ? (
        <div className="glass-panel rounded-xl p-6">
          <div className="skeleton h-4 w-48" />
          <div className="skeleton mt-4 h-12 w-full" />
          <div className="skeleton mt-3 h-12 w-full" />
          <p className="mt-4 text-xs text-slate-500">Loading evaluation rubric and status…</p>
        </div>
      ) : rubric ? (
        <EvaluationRubric
          rubric={rubric}
          evaluation={evaluation}
          saving={saving}
          finalizing={finalizing}
          correctionPending={correctionRequests.some(
            (request) =>
              request.status === "PENDING_ADMIN_AUTHORIZATION"
          )}
          requestingCorrection={requestingCorrection}
          onSaveDraft={handleSaveDraft}
          onFinalize={handleFinalize}
          onRequestCorrection={handleCorrectionRequest}
        />
      ) : (
        <div className="glass-panel rounded-xl">
          <ErrorState
            title="Rubric not available"
            message={evalError?.message || "Evaluation criteria could not be loaded."}
            onRetry={() => loadReview()}
          />
        </div>
      )}
    </div>
  );
}