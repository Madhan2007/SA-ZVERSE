/**
 * ============================================================================
 * SA-ZVERSE-EVALUATOR · DATA SOURCE REPOSITORY
 * ============================================================================
 *
 * Single entry point for evaluator frontend data.
 *
 * Development:
 *   VITE_EVALUATOR_DATA_MODE=mock
 *
 * Production:
 *   VITE_EVALUATOR_DATA_MODE=api
 *   VITE_API_BASE_URL=https://your-backend
 *
 * ============================================================================
 */

import * as evaluatorService from "./evaluatorService";

const configuredMode = (
  import.meta.env.VITE_EVALUATOR_DATA_MODE || "mock"
).toLowerCase();

export const IS_MOCK_MODE =
  import.meta.env.DEV && configuredMode === "mock";

export const DATA_MODE = IS_MOCK_MODE ? "mock" : "api";

/**
 * Returns the selected data source.
 */
async function getBackend() {
  if (!IS_MOCK_MODE) {
    return evaluatorService;
  }

  return import("./mock/evaluatorMockService");
}

/**
 * Creates a common method wrapper.
 */
function createServiceCall(method) {
  return async (...args) => {
    const backend = await getBackend();

    const serviceMethod = backend[method];

    if (typeof serviceMethod !== "function") {
      throw new Error(
        `Evaluator service method "${method}" is not implemented in ${DATA_MODE} mode.`
      );
    }

    return serviceMethod(...args);
  };
}

// AUTHENTICATION

export const login = createServiceCall("login");
export const logout = createServiceCall("logout");
export const getCurrentEvaluator = createServiceCall("getCurrentEvaluator");

// DASHBOARD

export const getNotifications = createServiceCall("getNotifications");
export const getEventStageStatus = createServiceCall("getEventStageStatus");
export const getDashboardSummary = createServiceCall("getDashboardSummary");

// TEAM AND PROJECT

export const getTeamSubmissions = createServiceCall("getTeamSubmissions");
export const getProjectDetails = createServiceCall("getProjectDetails");

// EVALUATION

export const getEvaluationRubric = createServiceCall("getEvaluationRubric");
export const getEvaluation = createServiceCall("getEvaluation");
export const saveEvaluationDraft = createServiceCall("saveEvaluationDraft");
export const finalizeEvaluation = createServiceCall("finalizeEvaluation");

export const requestEvaluationCorrection = createServiceCall(
  "requestEvaluationCorrection"
);

// RANKINGS

export const getRankings = createServiceCall("getRankings");
export const generateRankings = createServiceCall("generateRankings");
export const adjustManualRank = createServiceCall("adjustManualRank");
export const submitRankingsToAdmin = createServiceCall("submitRankingsToAdmin");

// HISTORY

export const getEvaluationHistory = createServiceCall("getEvaluationHistory");
export const getEvaluationDetail = createServiceCall("getEvaluationDetail");
export const getRankingHistory = createServiceCall("getRankingHistory");

// FILES

export const fetchAuthorizedFile = createServiceCall("fetchAuthorizedFile");

// MOCK DEVELOPMENT CONTROLS

export const mockControls = IS_MOCK_MODE
  ? {
      resetMockState: async () => {
        const backend = await getBackend();
        return backend.resetMockState();
      },

      isMockErrorSimulationEnabled: async () => {
        const backend = await getBackend();
        return backend.isMockErrorSimulationEnabled();
      },

      setMockErrorSimulationEnabled: async (enabled) => {
        const backend = await getBackend();
        return backend.setMockErrorSimulationEnabled(enabled);
      },

      mockFinalizeAllLevel1: async () => {
        const backend = await getBackend();
        return backend.mockFinalizeAllLevel1();
      },
    }
  : null;