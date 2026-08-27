import {
  ErrorResponseSchema,
  LinkBudgetConfigSchema,
  LiveOrbitResponseSchema,
  MissionConfigResponseSchema,
  ModelInfoSchema,
  SatelliteListResponseSchema,
  SimulatePassResponseSchema,
  SimulateTestPassResponseSchema,
  TleRefreshResponseSchema,
} from "@/lib/api/schemas";
import type {
  LinkBudgetConfig,
  LiveOrbitResponse,
  MissionConfigResponse,
  ModelInfo,
  SatelliteListResponse,
  SimulatePassResponse,
  SimulateTestPassResponse,
  TleRefreshResponse,
} from "@/lib/api/types";
import { ApiError } from "@/lib/api/types";
import { beginInferenceRun, completeInferenceRun, failInferenceRun } from "@/lib/inference/history";

const API_BASE_URL = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "").trim().replace(/\/$/, "");

async function readJson(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    throw new ApiError("The backend returned an unreadable response.", "invalid", response.status);
  }
}

type BackendErrorInfo = {
  message: string;
  code?: string;
  detail?: unknown;
};

function backendErrorInfo(payload: unknown): BackendErrorInfo | null {
  const parsed = ErrorResponseSchema.safeParse(payload);
  if (!parsed.success) return null;
  const message = typeof parsed.data.error === "string"
    ? parsed.data.error
    : String(parsed.data.error.message ?? parsed.data.error.detail ?? "Backend request failed.");
  return { message, code: parsed.data.code, detail: parsed.data.detail };
}

function formatElementAge(ageHours: unknown) {
  const hours = Number(ageHours);
  if (!Number.isFinite(hours) || hours < 0) return "too old";
  if (hours >= 48) return `${Math.max(1, Math.round(hours / 24))} days`;
  if (hours >= 1) return `${Math.max(1, Math.round(hours))} hours`;
  return `${Math.max(1, Math.round(hours * 60))} minutes`;
}

function actionableBackendMessage(error: BackendErrorInfo) {
  if (error.code !== "TLE_EXPIRED") return error.message;
  const detail = error.detail && typeof error.detail === "object"
    ? error.detail as Record<string, unknown>
    : {};
  const satellite = String(detail.satellite_name ?? "the selected satellite");
  return `Element set for ${satellite} is ${formatElementAge(detail.age_hours)} old; refresh required.`;
}

async function request<T>(path: string, init: RequestInit, parse: (payload: unknown) => T): Promise<T> {
  if (!API_BASE_URL) throw new ApiError("Analytics API URL is not configured. Set NEXT_PUBLIC_API_BASE_URL.", "network");

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init.headers ?? {}) },
    });
  } catch {
    throw new ApiError("The analytics engine is offline.", "network");
  }

  const payload = await readJson(response);
  const backendError = backendErrorInfo(payload);
  if (backendError) {
    throw new ApiError(
      actionableBackendMessage(backendError),
      "backend",
      response.status,
      backendError.code,
      backendError.detail,
    );
  }
  if (!response.ok) throw new ApiError(`Backend request failed (${response.status}).`, "http", response.status);

  try {
    return parse(payload);
  } catch {
    throw new ApiError("The backend returned an unexpected response.", "invalid", response.status);
  }
}

export function getApiBaseUrl() {
  return API_BASE_URL;
}

export function buildLiveOrbitStreamUrl(config: LinkBudgetConfig) {
  if (!API_BASE_URL) return null;
  const validatedConfig = LinkBudgetConfigSchema.parse(config);
  const url = new URL(`${API_BASE_URL}/live-orbit/stream`);
  Object.entries(validatedConfig).forEach(([key, value]) => url.searchParams.set(key, String(value)));
  return url.toString();
}

export async function fetchSatellites(signal?: AbortSignal): Promise<SatelliteListResponse> {
  return request("/satellites", { method: "GET", signal }, (payload) => SatelliteListResponseSchema.parse(payload));
}

export async function fetchMissionConfig(signal?: AbortSignal): Promise<MissionConfigResponse> {
  return request(
    "/api/mission-config",
    { method: "GET", signal },
    (payload) => MissionConfigResponseSchema.parse(payload),
  );
}

export async function refreshTles(signal?: AbortSignal): Promise<TleRefreshResponse> {
  return request(
    "/api/tle/refresh",
    { method: "POST", signal },
    (payload) => TleRefreshResponseSchema.parse(payload),
  );
}

export async function fetchLiveOrbit(config: LinkBudgetConfig, signal?: AbortSignal): Promise<LiveOrbitResponse> {
  const validatedConfig = LinkBudgetConfigSchema.parse(config);
  return request(
    "/live-orbit",
    { method: "POST", body: JSON.stringify(validatedConfig), signal },
    (payload) => LiveOrbitResponseSchema.parse(payload),
  );
}

export async function simulatePass(config: LinkBudgetConfig, signal?: AbortSignal): Promise<SimulatePassResponse> {
  const validatedConfig = LinkBudgetConfigSchema.parse(config);
  const run = beginInferenceRun(validatedConfig);
  try {
    const result = await request(
      "/simulate-pass",
      { method: "POST", body: JSON.stringify(validatedConfig), signal },
      (payload) => SimulatePassResponseSchema.parse(payload),
    );
    completeInferenceRun(run, validatedConfig, result);
    return result;
  } catch (error) {
    failInferenceRun(run, validatedConfig, error);
    throw error;
  }
}

export async function simulateTestPass(passId?: string, signal?: AbortSignal): Promise<SimulateTestPassResponse> {
  const query = passId?.trim() ? `?pass_id=${encodeURIComponent(passId.trim())}` : "";
  return request(
    `/simulate-test-pass${query}`,
    { method: "POST", signal },
    (payload) => SimulateTestPassResponseSchema.parse(payload),
  );
}

export async function fetchModelInfo(signal?: AbortSignal): Promise<ModelInfo> {
  return request("/model-info", { method: "GET", signal }, (payload) => ModelInfoSchema.parse(payload));
}
