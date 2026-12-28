/**
 * ============================================================================
 * SA-ZVERSE-EVALUATOR · PRODUCTION API SERVICE
 * ============================================================================
 * All network communication with the future SA-ZVERSE-AI FastAPI backend lives
 * here. UI components must never call Axios or hardcode endpoints directly.
 *
 * INTEGRATION STATUS: PENDING OFFICIAL FASTAPI CONTRACT
 * ----------------------------------------------------------------------------
 * No production endpoints have been invented. When the FastAPI contract is
 * finalised, fill in the URL + HTTP method for each entry in API_ENDPOINTS
 * below and adjust payload mapping where necessary. Until then, calling any
 * function in `api` data mode returns a structured BACKEND_CONTRACT_PENDING
 * error which the UI renders as a clean error state.
 * ============================================================================
 */

import axios from "axios";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");
const API_TIMEOUT_MS = Number(import.meta.env.VITE_API_TIMEOUT_MS) || 15000;
const MEDIA_TIMEOUT_MS = Number(import.meta.env.VITE_MEDIA_TIMEOUT_MS) || 120000;
const RUBRIC_CACHE_TTL_MS = 5 * 60 * 1000;
const TOKEN_STORAGE_KEY = "sazverse.evaluator.accessToken";
const IS_DEV = Boolean(import.meta.env.DEV);

let rubricCache = null;
let rubricInFlight = null;

export function invalidateEvaluatorCache() {
  rubricCache = null;
  rubricInFlight = null;
}

export class EvaluatorApiError extends Error {
  constructor(message, code = "API_ERROR", status = null, details = null) {
    super(message);
    this.name = "EvaluatorApiError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

export const evaluatorHttpClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: API_TIMEOUT_MS,
  headers: {
    Accept: "application/json",
  },
});

evaluatorHttpClient.interceptors.request.use((config) => {
  config.metadata = { startTime: typeof performance !== "undefined" ? performance.now() : Date.now() };
  const token = getAuthToken();
  if (token) {
    config.headers = { ...config.headers, Authorization: `Bearer ${token}` };
  }
  return config;
});

function logRequestTiming(method, url, status, startTime, reason = "") {
  if (!IS_DEV || typeof console === "undefined") return;
  const now = typeof performance !== "undefined" ? performance.now() : Date.now();
  const durationMs = Math.round(now - (startTime || now));
  const suffix = reason ? ` (${reason})` : "";
  console.info(
    `[Evaluator API] ${String(method || "GET").toUpperCase()} ${url} -> ${status ?? "ERR"} ${durationMs}ms${suffix}`
  );
}

evaluatorHttpClient.interceptors.response.use(
  (response) => {
    logRequestTiming(
      response.config?.method,
      response.config?.url,
      response.status,
      response.config?.metadata?.startTime
    );
    return response;
  },
  (error) => {
    const isCanceled = error?.code === "ERR_CANCELED" || error?.name === "CanceledError";
    logRequestTiming(
      error?.config?.method,
      error?.config?.url,
      error?.response?.status ?? (isCanceled ? "CANCELED" : "ERR"),
      error?.config?.metadata?.startTime,
      error?.code || ""
    );
    if (error.response?.status === 401) {
      clearAuthToken();
      if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent("sazverse:unauthorized"));
      }
    }
    const apiMessage =
      error.response?.data?.detail ||
      error.response?.data?.message ||
      (error.code === "ECONNABORTED"
        ? "The request timed out. Please retry."
        : error.message) ||
      "Unable to reach the evaluation service.";
    return Promise.reject(
      new EvaluatorApiError(
        apiMessage,
        error.code || "NETWORK_ERROR",
        error.response?.status ?? null,
        error.response?.data ?? null
      )
    );
  }
);

export function setAuthToken(token) {
  if (token) {
    sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    clearAuthToken();
  }
}

export function getAuthToken() {
  return sessionStorage.getItem(TOKEN_STORAGE_KEY);
}

export function clearAuthToken() {
  sessionStorage.removeItem(TOKEN_STORAGE_KEY);
}

/**
 * INTEGRATION POINT · Populate once the official FastAPI OpenAPI contract is issued.
 * Values: { method: 'get'|'post'|'put'|'patch', path: '/exact/contract/path' }
 */
export const API_ENDPOINTS = {
  login: { method: "post", path: "/api/auth/login" },
  logout: { method: "post", path: "/api/evaluator/logout" },
  currentEvaluator: { method: "get", path: "/api/evaluator/me" },
  notifications: { method: "get", path: "/api/evaluator/notifications" },
  eventStageStatus: { method: "get", path: "/api/evaluator/stage-status" },
  rubric: { method: "get", path: "/api/evaluator/rubric" },
  dashboardSummary: { method: "get", path: "/api/evaluator/dashboard-summary" },
  teamSubmissions: { method: "get", path: "/api/evaluator/teams" },
  projectDetails: { method: "get", path: "/api/evaluator/teams/{teamId}/project" },
  evaluation: { method: "get", path: "/api/evaluator/teams/{teamId}/evaluation" },
  evaluationDetail: { method: "get", path: "/api/evaluator/teams/{teamId}/evaluation-detail" },
  saveEvaluationDraft: { method: "put", path: "/api/evaluator/teams/{teamId}/evaluation/draft" },
  finalizeEvaluation: { method: "post", path: "/api/evaluator/teams/{teamId}/evaluation/finalize" },
  requestCorrection: { method: "post", path: "/api/evaluator/teams/{teamId}/evaluation/correction-request" },
  rankings: { method: "get", path: "/api/evaluator/rankings" },
  generateRankings: { method: "post", path: "/api/evaluator/rankings/generate" },
  rankingHistory: { method: "get", path: "/api/evaluator/ranking-history" },
  adjustRank: { method: "patch", path: "/api/evaluator/rankings/{teamId}/adjust" },
  submitRankings: { method: "post", path: "/api/evaluator/rankings/submit" },
  evaluationHistory: { method: "get", path: "/api/evaluator/history" },
  authorizedFile: { method: "get", path: "/api/evaluator/files/{fileId}" },
};

function requireEndpoint(key) {
  const endpoint = API_ENDPOINTS[key];
  if (!endpoint?.path || !endpoint?.method || !API_BASE_URL) {
    throw new EvaluatorApiError(
      `Backend contract for "${key}" is not configured yet. Set VITE_API_BASE_URL and complete API_ENDPOINTS in src/services/evaluatorService.js once the FastAPI contract is available.`,
      "BACKEND_CONTRACT_PENDING"
    );
  }
  return endpoint;
}

function normalizeAbortSignal(candidate) {
  if (!candidate || typeof candidate !== "object") return undefined;
  if (
    typeof candidate.addEventListener === "function" &&
    typeof candidate.removeEventListener === "function" &&
    "aborted" in candidate
  ) {
    return candidate;
  }
  return undefined;
}

async function request(
  endpointKey,
  { pathParams = {}, params, data, responseType, signal, timeout } = {}
) {
  const { method, path } = requireEndpoint(endpointKey);
  let resolvedPath = path;
  for (const [paramKey, paramValue] of Object.entries(pathParams)) {
    resolvedPath = resolvedPath.replace(
      `{${paramKey}}`,
      encodeURIComponent(String(paramValue))
    );
  }
  const validSignal = normalizeAbortSignal(signal);
  const response = await evaluatorHttpClient.request({
    method,
    url: resolvedPath,
    params,
    data,
    responseType,
    ...(validSignal ? { signal: validSignal } : {}),
    ...(timeout ? { timeout } : {}),
  });
  return response.data;
}

/** Authentication — one evaluator account for both stages; real auth via FastAPI. */
export async function login(identifier, password) {
  const result = await request("login", {
    data: { identifier, password, role: "evaluator" },
  });
  if (result?.access_token) {
    setAuthToken(result.access_token);
  }
  return result;
}

export async function logout() {
  try {
    await request("logout");
  } finally {
    clearAuthToken();
  }
}

export async function getCurrentEvaluator() {
  return request("currentEvaluator");
}

export async function getNotifications() {
  return request("notifications");
}

/** Dashboard, submissions and project review */
export async function getEventStageStatus() {
  return request("eventStageStatus");
}

export async function getEvaluationRubric(options = {}) {
  const now = Date.now();
  if (!options?.force && rubricCache && now - rubricCache.ts < RUBRIC_CACHE_TTL_MS) {
    return rubricCache.data;
  }
  if (!options?.force && rubricInFlight) {
    return rubricInFlight;
  }
  // Shared in-flight rubric fetch MUST NOT attach a single caller's AbortSignal,
  // otherwise one page navigating away would abort another concurrent caller.
  rubricInFlight = request("rubric")
    .then((data) => {
      rubricCache = { data, ts: Date.now() };
      return data;
    })
    .finally(() => {
      rubricInFlight = null;
    });
  return rubricInFlight;
}

export async function getDashboardSummary() {
  return request("dashboardSummary");
}

export async function getTeamSubmissions(query = {}) {
  const hasExplicitPagination =
    query?.page !== undefined || query?.pageSize !== undefined;
  if (hasExplicitPagination) {
    return request("teamSubmissions", { params: query });
  }

  const batchSize = 200;
  let currentPage = 1;
  const allItems = [];
  let total = 0;

  while (true) {
    const response = await request("teamSubmissions", {
      params: { ...query, page: currentPage, pageSize: batchSize },
    });
    const pageItems = Array.isArray(response?.items) ? response.items : [];
    total = typeof response?.total === "number" ? response.total : pageItems.length;
    allItems.push(...pageItems);

    if (pageItems.length === 0 || allItems.length >= total) {
      break;
    }
    currentPage += 1;
  }

  return {
    items: allItems,
    total: allItems.length,
    page: 1,
    pageSize: allItems.length,
  };
}

export async function getProjectDetails(teamId, options = {}) {
  return request("projectDetails", { pathParams: { teamId }, signal: options?.signal });
}

/** Level 1 evaluation */
export async function getEvaluation(teamId, options = {}) {
  return request("evaluation", { pathParams: { teamId }, signal: options?.signal });
}

export async function saveEvaluationDraft(teamId, payload) {
  return request("saveEvaluationDraft", { pathParams: { teamId }, data: payload });
}

export async function finalizeEvaluation(teamId, payload) {
  return request("finalizeEvaluation", { pathParams: { teamId }, data: payload });
}

export async function requestEvaluationCorrection(teamId, reason) {
  return request("requestCorrection", { pathParams: { teamId }, data: { reason } });
}

/** Level 2 ranking (ranking stage only — no second scoring form) */
export async function getRankings() {
  return request("rankings");
}

export async function generateRankings(hackathonId = null) {
  return request("generateRankings", {
    params: hackathonId ? { hackathonId } : undefined,
  });
}

export async function adjustManualRank(teamId, { updatedRank, reason }) {
  return request("adjustRank", {
    pathParams: { teamId },
    data: { updatedRank, reason },
  });
}

export async function submitRankingsToAdmin(payload = {}) {
  return request("submitRankings", { data: payload });
}

/** History */
export async function getEvaluationHistory(query = {}) {
  return request("evaluationHistory", { params: query });
}

export async function getEvaluationDetail(teamId) {
  return request("evaluationDetail", { pathParams: { teamId } });
}

export async function getRankingHistory(teamId = null) {
  return request("rankingHistory", {
    params: teamId ? { teamId } : undefined,
  });
}

/**
 * Authorized file access — backend streams private documents/videos after auth.
 * Uses `fetch()` with streaming progress, `AbortSignal` cancellation, and a
 * dedicated media timeout (`MEDIA_TIMEOUT_MS`, default 120s) so large videos
 * never fail under the short JSON API timeout.
 */
export async function fetchAuthorizedFile(fileId, teamId = null, options = {}) {
  const { path } = requireEndpoint("authorizedFile");
  const resolvedPath = path.replace("{fileId}", encodeURIComponent(String(fileId)));
  const search = new URLSearchParams();
  if (teamId) search.set("team_id", String(teamId));
  if (options?.mode) search.set("mode", String(options.mode));
  const query = search.toString();
  const fullUrl = `${API_BASE_URL}${resolvedPath}${query ? `?${query}` : ""}`;

  const controller = new AbortController();
  let timedOut = false;
  const timeoutMs = Number(options?.timeoutMs) || MEDIA_TIMEOUT_MS;
  const timeoutId = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  const externalSignal = normalizeAbortSignal(options?.signal);
  const handleExternalAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) {
      clearTimeout(timeoutId);
      controller.abort();
    } else {
      externalSignal.addEventListener("abort", handleExternalAbort, { once: true });
    }
  }

  const startTime = typeof performance !== "undefined" ? performance.now() : Date.now();
  const token = getAuthToken();

  try {
    const response = await fetch(fullUrl, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      signal: controller.signal,
    });
    logRequestTiming("GET", resolvedPath, response.status, startTime);

    if (response.status === 401) {
      clearAuthToken();
      if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent("sazverse:unauthorized"));
      }
    }
    if (!response.ok) {
      const errJson = await response.json().catch(() => null);
      throw new EvaluatorApiError(
        errJson?.detail ||
          errJson?.message ||
          `Could not stream the authorized file (HTTP ${response.status}).`,
        `HTTP_${response.status}`,
        response.status,
        errJson
      );
    }

    const contentType = response.headers.get("Content-Type") || "application/octet-stream";
    if (contentType.toLowerCase().includes("application/json")) {
      const jsonPayload = await response.json().catch(() => null);
      throw new EvaluatorApiError(
        jsonPayload?.detail ||
          jsonPayload?.note ||
          "The backend returned metadata instead of a media stream.",
        "UNEXPECTED_JSON_RESPONSE",
        response.status,
        jsonPayload
      );
    }

    const lengthHeader = response.headers.get("Content-Length");
    const totalBytes =
      lengthHeader && /^\d+$/.test(lengthHeader.trim()) ? Number(lengthHeader.trim()) : null;

    if (!response.body || typeof response.body.getReader !== "function") {
      const blob = await response.blob();
      if (typeof options?.onProgress === "function") {
        options.onProgress({ loadedBytes: blob.size, totalBytes: totalBytes || blob.size });
      }
      return blob;
    }

    const reader = response.body.getReader();
    const chunks = [];
    let loadedBytes = 0;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      if (value) {
        chunks.push(value);
        loadedBytes += value.byteLength;
        if (typeof options?.onProgress === "function") {
          options.onProgress({ loadedBytes, totalBytes });
        }
      }
    }
    return new Blob(chunks, { type: contentType });
  } catch (error) {
    if (timedOut) {
      logRequestTiming("GET", resolvedPath, "TIMEOUT", startTime, `${timeoutMs}ms`);
      throw new EvaluatorApiError(
        "Timed out while streaming the authorized video. Please retry.",
        "MEDIA_TIMEOUT"
      );
    }
    if (error?.name === "AbortError") {
      logRequestTiming("GET", resolvedPath, "CANCELED", startTime);
      throw new EvaluatorApiError("Video loading canceled.", "ERR_CANCELED");
    }
    throw error;
  } finally {
    clearTimeout(timeoutId);
    if (externalSignal) {
      externalSignal.removeEventListener("abort", handleExternalAbort);
    }
  }
}
