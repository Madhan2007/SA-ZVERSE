/**
 * ============================================================================
 * DEVELOPMENT-ONLY MOCK SERVICE · SA-ZVERSE-EVALUATOR
 * ============================================================================
 * Implements the exact same interface as ../evaluatorService.js.
 *
 * DEVELOPMENT BEHAVIOUR:
 * - All submitted teams can be edited in mock mode.
 * - Previously finalized mock evaluations can be reopened as drafts.
 * - Saving a reopened evaluation changes its status to DRAFT.
 * - Finalizing it again locks it.
 * - Production API behaviour is NOT changed.
 *
 * All data is simulated. Never use in production.
 * ============================================================================
 */

import { EvaluatorApiError } from "../evaluatorService";
import { MOCK_DEV_ACCOUNT } from "./evaluatorMockConfig";
import { mockInitialState } from "./evaluatorMockData";

const STATE_KEY = "sazverse.evaluator.mockState.v1";
const ERROR_FLAG_KEY = "sazverse.evaluator.mockSimulateError";
const AUTH_KEY = "sazverse.evaluator.mockAuthenticated.v1";

const memoryStorage = new Map();

function getStorage() {
  try {
    if (typeof sessionStorage !== "undefined") {
      return sessionStorage;
    }
  } catch {
    // Storage access can be blocked.
  }

  return {
    getItem: (key) => memoryStorage.get(key) ?? null,
    setItem: (key, value) => memoryStorage.set(key, String(value)),
    removeItem: (key) => memoryStorage.delete(key),
  };
}

const delay = (ms = 220) =>
  new Promise((resolve) => setTimeout(resolve, ms));

function loadState() {
  try {
    const stored = getStorage().getItem(STATE_KEY);

    if (stored) {
      return JSON.parse(stored);
    }
  } catch {
    // Fall back to initial mock data.
  }

  return structuredClone(mockInitialState);
}

let state = loadState();

function persistState() {
  try {
    getStorage().setItem(
      STATE_KEY,
      JSON.stringify(state)
    );
  } catch {
    // Ignore unavailable storage.
  }
}

export function resetMockState() {
  state = structuredClone(mockInitialState);
  persistState();
}

export function isMockErrorSimulationEnabled() {
  return getStorage().getItem(ERROR_FLAG_KEY) === "true";
}

export function setMockErrorSimulationEnabled(enabled) {
  getStorage().setItem(
    ERROR_FLAG_KEY,
    enabled ? "true" : "false"
  );
}

async function guard(ms = 220) {
  await delay(ms);

  if (isMockErrorSimulationEnabled()) {
    throw new EvaluatorApiError(
      "Simulated backend failure (development mock test mode). Disable the error simulation toggle to continue.",
      "MOCK_SIMULATED_ERROR",
      503
    );
  }
}

function nowIso() {
  return new Date().toISOString();
}

function sumScores(scores, criteria) {
  return criteria.reduce((sum, criterion) => {
    const value = Number(scores?.[criterion.id]);

    return sum + (
      Number.isFinite(value) ? value : 0
    );
  }, 0);
}

/**
 * Returns stage status.
 * Stage progression still depends on finalized evaluations.
 */
export function getStageStatusFromState(currentState = state) {
  const submitted = currentState.teams.filter(
    (team) => team.submissionStatus === "SUBMITTED"
  );

  const finalized = submitted.filter(
    (team) => team.level1Status === "FINALIZED"
  );

  const required =
    currentState.event.level1RequiredFinalizations;

  const unlocked =
    submitted.length >= required &&
    finalized.length >= required;

  return {
    currentStage: unlocked
      ? "LEVEL_2"
      : currentState.event.currentStage,

    currentStageLabel: unlocked
      ? "Level 2 · Ranking"
      : currentState.event.currentStageLabel,

    requiredFinalizations: required,
    finalizedCount: finalized.length,
    submittedCount: submitted.length,
    level2Unlocked: unlocked,

    rankingSubmissionStatus:
      currentState.rankingSubmission?.status ||
      "NOT_SUBMITTED",

    tieBreakRules: currentState.event.tieBreakRules,
    eventName: currentState.event.eventName,
    eventSubtitle: currentState.event.eventSubtitle,
  };
}

function buildRankingRows(currentState = state) {
  const criteria = currentState.event.rubric.criteria;

  const finalizedTeams = currentState.teams.filter(
    (team) =>
      team.submissionStatus === "SUBMITTED" &&
      team.level1Status === "FINALIZED"
  );

  const scored = finalizedTeams.map((team) => {
    const evaluation =
      currentState.evaluations[team.id];

    return {
      teamId: team.id,
      teamName: team.name,
      projectTitle: team.project?.title || "—",
      domain: team.project?.domain || "—",

      level1TotalMarks: sumScores(
        evaluation?.scores,
        criteria
      ),

      toolIntegrationMarks: Number(
        evaluation?.scores?.tool_integration || 0
      ),

      reasoningMarks: Number(
        evaluation?.scores?.reasoning_decision || 0
      ),

      submittedAt: team.submittedAt || "",
    };
  });

  const provisionalOrder = scored.sort((a, b) => {
    if (b.level1TotalMarks !== a.level1TotalMarks) {
      return b.level1TotalMarks - a.level1TotalMarks;
    }

    if (b.toolIntegrationMarks !== a.toolIntegrationMarks) {
      return b.toolIntegrationMarks - a.toolIntegrationMarks;
    }

    if (b.reasoningMarks !== a.reasoningMarks) {
      return b.reasoningMarks - a.reasoningMarks;
    }

    if (a.submittedAt !== b.submittedAt) {
      return a.submittedAt.localeCompare(b.submittedAt);
    }

    return a.teamId.localeCompare(b.teamId);
  });

  return provisionalOrder.map((row, index) => ({
    ...row,
    provisionalRank: index + 1,
  }));
}

export function buildFinalRankings(currentState = state) {
  const provisional = buildRankingRows(currentState);

  const orderedIds = provisional.map(
    (row) => row.teamId
  );

  const overrides =
    currentState.manualRankOverrides || {};

  Object.values(overrides)
    .sort(
      (a, b) =>
        new Date(a.timestamp) - new Date(b.timestamp)
    )
    .forEach((override) => {
      const fromIndex = orderedIds.indexOf(
        override.teamId
      );

      if (fromIndex === -1) return;

      orderedIds.splice(fromIndex, 1);

      const targetIndex = Math.max(
        0,
        Math.min(
          override.updatedRank - 1,
          orderedIds.length
        )
      );

      orderedIds.splice(
        targetIndex,
        0,
        override.teamId
      );
    });

  const finalRankById = Object.fromEntries(
    orderedIds.map((id, index) => [
      id,
      index + 1,
    ])
  );

  return provisional
    .map((row) => ({
      ...row,

      finalRank:
        finalRankById[row.teamId] ??
        row.provisionalRank,

      manualAdjustment:
        overrides[row.teamId] || null,

      rankingStatus:
        currentState.rankingSubmission?.status ===
        "SUBMITTED_TO_ADMIN"
          ? "SUBMITTED_TO_ADMIN"
          : overrides[row.teamId]
            ? "MANUALLY_ADJUSTED"
            : "PROVISIONAL",
    }))
    .sort((a, b) => a.finalRank - b.finalRank);
}

/* ============================================================================
   AUTHENTICATION
============================================================================ */

export async function login(identifier, password) {
  await guard(260);

  const cleanId = String(identifier || "")
    .trim()
    .toLowerCase();

  if (
    cleanId !==
      MOCK_DEV_ACCOUNT.identifier.toLowerCase() ||
    password !== MOCK_DEV_ACCOUNT.password
  ) {
    throw new EvaluatorApiError(
      "Development mock credentials do not match. Use the credentials shown in the mock access panel.",
      "MOCK_INVALID_CREDENTIALS",
      401
    );
  }

  getStorage().setItem(AUTH_KEY, "true");

  return {
    access_token:
      "mock-dev-session-token-not-for-production",

    evaluator: state.evaluator,
    dataMode: "mock",
  };
}

export async function logout() {
  await delay(80);

  getStorage().removeItem(AUTH_KEY);

  return { success: true };
}

export async function getCurrentEvaluator() {
  await guard(120);

  return getStorage().getItem(AUTH_KEY) === "true"
    ? state.evaluator
    : null;
}

/* ============================================================================
   DASHBOARD
============================================================================ */

export async function getNotifications() {
  await guard(140);
  return state.notifications;
}

export async function getEventStageStatus() {
  await guard(140);
  return getStageStatusFromState();
}

export async function getEvaluationRubric() {
  await guard(140);
  return state.event.rubric;
}

export async function getDashboardSummary() {
  await guard(220);

  const stage = getStageStatusFromState();

  return {
    totalRegisteredTeams: state.teams.length,
    totalSubmittedProjects: stage.submittedCount,

    pendingLevel1Evaluations:
      stage.submittedCount - stage.finalizedCount,

    completedLevel1Evaluations:
      stage.finalizedCount,

    level2Status: {
      unlocked: stage.level2Unlocked,

      label: stage.level2Unlocked
        ? "Unlocked · Awaiting ranking submission"
        : `Locked · ${stage.finalizedCount}/${stage.requiredFinalizations} Level 1 evaluations finalized`,

      finalizedCount: stage.finalizedCount,
      requiredCount: stage.requiredFinalizations,

      submissionStatus:
        stage.rankingSubmissionStatus,
    },

    eventName: stage.eventName,
  };
}

/* ============================================================================
   TEAM SUBMISSIONS
============================================================================ */

export async function getTeamSubmissions(query = {}) {
  await guard(220);

  let items = state.teams.map((team) => ({
    ...team,

    level1TotalMarks:
      team.level1Status === "FINALIZED"
        ? sumScores(
            state.evaluations[team.id]?.scores,
            state.event.rubric.criteria
          )
        : null,
  }));

  if (query.search) {
    const term = String(query.search).toLowerCase();

    items = items.filter(
      (team) =>
        team.id.toLowerCase().includes(term) ||
        team.name.toLowerCase().includes(term) ||
        (team.project?.title || "")
          .toLowerCase()
          .includes(term)
    );
  }

  if (query.domain && query.domain !== "ALL") {
    items = items.filter(
      (team) => team.project?.domain === query.domain
    );
  }

  if (
    query.submissionStatus &&
    query.submissionStatus !== "ALL"
  ) {
    items = items.filter(
      (team) =>
        team.submissionStatus ===
        query.submissionStatus
    );
  }

  if (
    query.evaluationStatus &&
    query.evaluationStatus !== "ALL"
  ) {
    items = items.filter(
      (team) =>
        team.level1Status === query.evaluationStatus
    );
  }

  return {
    items,
    total: items.length,
    dataMode: "mock",
  };
}

export async function getProjectDetails(teamId) {
  await guard(200);

  const team = state.teams.find(
    (item) => item.id === teamId
  );

  if (!team) {
    throw new EvaluatorApiError(
      "Team not found.",
      "NOT_FOUND",
      404
    );
  }

  if (!team.project) {
    throw new EvaluatorApiError(
      "No project has been submitted for this team yet.",
      "NO_SUBMISSION",
      404
    );
  }

  return team;
}

/* ============================================================================
   EVALUATION
============================================================================ */

/**
 * IMPORTANT DEVELOPMENT BEHAVIOUR:
 *
 * A submitted team's previous finalized evaluation is returned as DRAFT
 * to the mock UI. This allows the evaluator to edit every submitted team's
 * marks during development.
 *
 * The stored evaluation is not changed just by opening the page.
 * The actual stored status changes only when Save Draft or Finalize is used.
 */
export async function getEvaluation(teamId) {
  await guard(180);

  const team = state.teams.find(
    (item) => item.id === teamId
  );

  if (!team) {
    throw new EvaluatorApiError(
      "Team not found.",
      "NOT_FOUND",
      404
    );
  }

  const storedEvaluation =
    state.evaluations[teamId] || null;

  const editableEvaluation =
    storedEvaluation
      ? {
          ...storedEvaluation,

          status:
            team.submissionStatus === "SUBMITTED"
              ? "DRAFT"
              : storedEvaluation.status,
        }
      : null;

  return {
    teamId,
    rubric: state.event.rubric,
    evaluation: editableEvaluation,

    correctionRequests:
      state.correctionRequests.filter(
        (request) => request.teamId === teamId
      ),
  };
}

/**
 * Save Draft:
 * Mock mode permits reopening previously finalized evaluations.
 */
export async function saveEvaluationDraft(
  teamId,
  payload
) {
  await guard(300);

  const team = state.teams.find(
    (item) => item.id === teamId
  );

  if (!team) {
    throw new EvaluatorApiError(
      "Team not found.",
      "NOT_FOUND",
      404
    );
  }

  if (team.submissionStatus !== "SUBMITTED") {
    throw new EvaluatorApiError(
      "Only submitted projects can be evaluated.",
      "NO_SUBMISSION",
      409
    );
  }

  const existing = state.evaluations[teamId];
  const timestamp = nowIso();

  state.evaluations[teamId] = {
    ...(existing || {}),

    teamId,
    scores: { ...payload.scores },
    comments: payload.comments || "",

    status: "DRAFT",

    evaluatorName: state.evaluator.name,
    evaluatorId: state.evaluator.id,

    createdAt:
      existing?.createdAt || timestamp,

    updatedAt: timestamp,
    finalizedAt: null,
  };

  team.level1Status = "DRAFT";

  persistState();

  return state.evaluations[teamId];
}

/**
 * Finalize:
 * Once finalized, the evaluation is locked in the UI until reopened
 * through the mock development workflow.
 */
export async function finalizeEvaluation(
  teamId,
  payload
) {
  await guard(340);

  const team = state.teams.find(
    (item) => item.id === teamId
  );

  if (!team) {
    throw new EvaluatorApiError(
      "Team not found.",
      "NOT_FOUND",
      404
    );
  }

  if (team.submissionStatus !== "SUBMITTED") {
    throw new EvaluatorApiError(
      "Only submitted projects can be finalized.",
      "NO_SUBMISSION",
      409
    );
  }

  const existing = state.evaluations[teamId];
  const timestamp = nowIso();

  state.evaluations[teamId] = {
    ...(existing || {}),

    teamId,
    scores: { ...payload.scores },
    comments: payload.comments || "",

    status: "FINALIZED",

    evaluatorName: state.evaluator.name,
    evaluatorId: state.evaluator.id,

    createdAt:
      existing?.createdAt || timestamp,

    updatedAt: timestamp,
    finalizedAt: timestamp,
  };

  team.level1Status = "FINALIZED";

  const stage = getStageStatusFromState();

  state.notifications = [
    {
      id: `N-${Date.now()}`,

      title: `Level 1 finalized · ${teamId}`,

      detail: `${
        team.name || teamId
      } evaluation finalized. ${
        stage.level2Unlocked
          ? "Level 2 ranking is now unlocked."
          : `${stage.finalizedCount}/${stage.requiredFinalizations} required evaluations complete.`
      }`,

      timestamp,
      tone: "success",
    },

    ...state.notifications,
  ].slice(0, 8);

  persistState();

  return state.evaluations[teamId];
}

/* ============================================================================
   CORRECTION REQUESTS
============================================================================ */

export async function requestEvaluationCorrection(
  teamId,
  reason
) {
  await guard(240);

  const request = {
    id: `CORR-${Date.now()}`,
    teamId,
    reason,

    status: "PENDING_ADMIN_AUTHORIZATION",

    requestedBy: state.evaluator.name,
    requestedAt: nowIso(),
  };

  state.correctionRequests = [
    request,
    ...state.correctionRequests,
  ];

  persistState();

  return request;
}

/* ============================================================================
   RANKINGS
============================================================================ */

export async function getRankings() {
  await guard(240);

  return {
    stage: getStageStatusFromState(),

    tieBreakRules: state.event.tieBreakRules,

    rows: buildFinalRankings(),

    auditHistory: [...state.rankingAudit].sort(
      (a, b) =>
        new Date(b.timestamp) -
        new Date(a.timestamp)
    ),

    submission: state.rankingSubmission,

    canPublishOfficialResults: false,
  };
}

export async function adjustManualRank(
  teamId,
  { updatedRank, reason }
) {
  await guard(260);

  const stage = getStageStatusFromState();

  if (!stage.level2Unlocked) {
    throw new EvaluatorApiError(
      "Level 2 ranking is locked until Level 1 is complete.",
      "STAGE_LOCKED",
      403
    );
  }

  if (
    state.rankingSubmission?.status ===
    "SUBMITTED_TO_ADMIN"
  ) {
    throw new EvaluatorApiError(
      "Rankings have been submitted to Admin and are locked for further edits.",
      "RANKINGS_LOCKED",
      409
    );
  }

  if (!reason || String(reason).trim().length < 10) {
    throw new EvaluatorApiError(
      "A reason of at least 10 characters is required for manual rank adjustments.",
      "VALIDATION_ERROR",
      422
    );
  }

  const before = buildFinalRankings();

  const target = before.find(
    (row) => row.teamId === teamId
  );

  if (!target) {
    throw new EvaluatorApiError(
      "Team is not eligible for Level 2 ranking.",
      "NOT_FOUND",
      404
    );
  }

  const boundedRank = Math.max(
    1,
    Math.min(Number(updatedRank), before.length)
  );

  const previousRank = target.finalRank;

  state.manualRankOverrides[teamId] = {
    teamId,
    previousRank,
    updatedRank: boundedRank,
    reason: String(reason).trim(),

    actor: state.evaluator.name,
    timestamp: nowIso(),
  };

  const after = buildFinalRankings();

  const updatedRow = after.find(
    (row) => row.teamId === teamId
  );

  state.rankingAudit = [
    {
      id: `AUD-${Date.now()}`,

      action: "MANUAL_RANK_ADJUSTMENT",

      teamId,
      teamName: target.teamName,

      fromRank: previousRank,

      toRank:
        updatedRow?.finalRank ?? boundedRank,

      reason: String(reason).trim(),

      actor: state.evaluator.name,
      timestamp: nowIso(),
    },

    ...state.rankingAudit,
  ];

  persistState();

  return {
    rows: after,
    auditHistory: state.rankingAudit,
  };
}

export async function submitRankingsToAdmin(
  payload = {}
) {
  await guard(320);

  const stage = getStageStatusFromState();

  if (!stage.level2Unlocked) {
    throw new EvaluatorApiError(
      "Level 2 ranking is locked.",
      "STAGE_LOCKED",
      403
    );
  }

  const timestamp = nowIso();

  state.rankingSubmission = {
    status: "SUBMITTED_TO_ADMIN",

    submittedBy: state.evaluator.name,
    submittedAt: timestamp,

    note: payload.note || "",

    noteAboutPublication:
      "Submission to Admin only. Official results are published exclusively by Admin.",
  };

  state.rankingAudit = [
    {
      id: `AUD-${Date.now()}`,

      action: "SUBMITTED_TO_ADMIN",

      teamId: null,

      reason:
        payload.note ||
        "Ranking sheet submitted to Admin for review. Not published.",

      actor: state.evaluator.name,
      timestamp,
    },

    ...state.rankingAudit,
  ];

  persistState();

  return state.rankingSubmission;
}

/* ============================================================================
   EVALUATION HISTORY
============================================================================ */

export async function getEvaluationHistory(query = {}) {
  await guard(220);

  const criteria = state.event.rubric.criteria;

  const rankingsById = Object.fromEntries(
    buildFinalRankings().map((row) => [
      row.teamId,
      row,
    ])
  );

  let items = state.teams
    .filter(
      (team) =>
        team.submissionStatus === "SUBMITTED"
    )
    .map((team) => {
      const evaluation =
        state.evaluations[team.id];

      const ranking =
        rankingsById[team.id];

      return {
        teamId: team.id,
        teamName: team.name,
        department: team.department,

        projectTitle:
          team.project?.title || "—",

        domain:
          team.project?.domain || "—",

        level1Marks:
          evaluation &&
          team.level1Status === "FINALIZED"
            ? sumScores(
                evaluation.scores,
                criteria
              )
            : null,

        evaluationStatus: team.level1Status,

        evaluationDate:
          evaluation?.finalizedAt ||
          evaluation?.updatedAt ||
          null,

        rankingStatus:
          ranking?.rankingStatus ||
          "NOT_ELIGIBLE",

        finalRank:
          ranking?.finalRank ?? null,
      };
    });

  if (query.search) {
    const term = String(query.search).toLowerCase();

    items = items.filter(
      (item) =>
        item.teamId.toLowerCase().includes(term) ||
        item.teamName.toLowerCase().includes(term) ||
        item.projectTitle.toLowerCase().includes(term)
    );
  }

  if (query.domain && query.domain !== "ALL") {
    items = items.filter(
      (item) => item.domain === query.domain
    );
  }

  if (
    query.evaluationStatus &&
    query.evaluationStatus !== "ALL"
  ) {
    items = items.filter(
      (item) =>
        item.evaluationStatus ===
        query.evaluationStatus
    );
  }

  if (
    query.rankingStatus &&
    query.rankingStatus !== "ALL"
  ) {
    items = items.filter(
      (item) =>
        item.rankingStatus ===
        query.rankingStatus
    );
  }

  return {
    items,
    total: items.length,
    dataMode: "mock",
  };
}

export async function getEvaluationDetail(teamId) {
  await guard(180);

  const team = state.teams.find(
    (item) => item.id === teamId
  );

  if (!team) {
    throw new EvaluatorApiError(
      "Team not found.",
      "NOT_FOUND",
      404
    );
  }

  return {
    team,

    evaluation:
      state.evaluations[teamId] || null,

    rubric: state.event.rubric,

    ranking:
      buildFinalRankings().find(
        (row) => row.teamId === teamId
      ) || null,

    rankingAudit: [...state.rankingAudit]
      .filter(
        (entry) =>
          entry.teamId === teamId ||
          entry.action !== "MANUAL_RANK_ADJUSTMENT"
      )
      .sort(
        (a, b) =>
          new Date(b.timestamp) -
          new Date(a.timestamp)
      ),

    submission: state.rankingSubmission,
  };
}

export async function getRankingHistory(
  teamId = null
) {
  await guard(160);

  return [...state.rankingAudit]
    .filter(
      (entry) =>
        !teamId ||
        entry.teamId === teamId ||
        entry.action !== "MANUAL_RANK_ADJUSTMENT"
    )
    .sort(
      (a, b) =>
        new Date(b.timestamp) -
        new Date(a.timestamp)
    );
}

/* ============================================================================
   AUTHORIZED FILE ACCESS
============================================================================ */

export async function fetchAuthorizedFile(fileId) {
  await guard(380);

  const team = state.teams.find(
    (item) =>
      item.project?.documentation?.fileId === fileId
  );

  const title =
    team?.project?.title ||
    "SA-ZVERSE-AI Project Document";

  const lines = [
    "SA-ZVERSE-AI · EVALUATOR MODULE (DEVELOPMENT MOCK DOCUMENT)",
    "------------------------------------------------------------",

    `Authorized file ID: ${fileId}`,
    `Project: ${title}`,

    `Team: ${team?.id || "N/A"} · ${team?.name || "N/A"}`,

    "",

    "This simulated PDF represents an authenticated backend file stream.",
    "No real event documents or private Drive URLs are exposed in mock mode.",

    "",

    "Problem Statement:",

    team?.project?.problemStatement || "",

    "",

    "Objectives:",

    ...(team?.project?.objectives || []).map(
      (objective, index) =>
        `${index + 1}. ${objective}`
    ),

    "",

    "Simulated content only. Not an official event submission.",
  ];

  const stream = [
    "BT /F1 10 Tf 14 TL 48 756 Td",

    ...lines.map((line) => {
      const escaped = line.replace(
        /[()\\]/g,
        (match) => `\\${match}`
      );

      return `(${escaped}) Tj T*`;
    }),

    "ET",
  ].join("\n");

  const pdf = `%PDF-1.4
1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj
2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj
3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj
4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj
5 0 obj << /Length ${stream.length} >> stream
${stream}
endstream endobj
trailer << /Root 1 0 R >>
%%EOF`;

  return new Blob(
    [pdf],
    { type: "application/pdf" }
  );
}

/* ============================================================================
   DEVELOPMENT SHORTCUT
============================================================================ */

export async function mockFinalizeAllLevel1() {
  await guard(260);

  const submitted = state.teams.filter(
    (team) =>
      team.submissionStatus === "SUBMITTED"
  );

  const criteria = state.event.rubric.criteria;

  submitted.forEach((team, index) => {
    const scores = {};

    criteria.forEach((criterion) => {
      scores[criterion.id] = Math.max(
        1,
        Math.round(
          criterion.maxMarks *
          (0.72 + (index % 4) * 0.06)
        )
      );
    });

    const timestamp = nowIso();

    state.evaluations[team.id] = {
      teamId: team.id,
      scores,

      comments:
        "Simulated finalization (development mock shortcut).",

      status: "FINALIZED",

      evaluatorName: state.evaluator.name,
      evaluatorId: state.evaluator.id,

      createdAt: timestamp,
      updatedAt: timestamp,
      finalizedAt: timestamp,
    };

    team.level1Status = "FINALIZED";
  });

  persistState();

  return getStageStatusFromState();
}