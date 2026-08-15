import {
  ErrorResponseSchema,
  LinkBudgetConfigSchema,
  LiveOrbitResponseSchema,
  CalibrationReportSchema,
  CommitmentSchema,
  CommitmentsResponseSchema,
  ExplanationResponseSchema,
  SatelliteListResponseSchema,
  SnrHistoryResponseSchema,
  ProductSchema,
  ProductsResponseSchema,
  PlanSchema,
  PlanTimelineSchema,
  ReplayResultSchema,
  SnrReadingSchema,
  SimulatePassResponseSchema,
  SimulateTestPassResponseSchema,
} from "@/lib/api/schemas";
import type { CalibrationReport, Commitment, ExplanationResponse, LinkBudgetConfig, LiveOrbitResponse, Plan, PlanTimeline, Product, ProductInput, ReplayResult, SatelliteListResponse, SimulatePassResponse, SimulateTestPassResponse, SnrHistoryResponse, SnrReading } from "@/lib/api/types";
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

function backendErrorMessage(payload: unknown): string | null {
  const parsed = ErrorResponseSchema.safeParse(payload);
  if (!parsed.success) return null;
  return typeof parsed.data.error === "string" ? parsed.data.error : String(parsed.data.error.message ?? parsed.data.error.detail ?? "Backend request failed.");
}

async function request<T>(path: string, init: RequestInit, parse: (payload: unknown) => T): Promise<T> {
  if (!API_BASE_URL) {
    throw new ApiError("Analytics API URL is not configured. Set NEXT_PUBLIC_API_BASE_URL.", "network");
  }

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
  const backendMessage = backendErrorMessage(payload);
  if (backendMessage) throw new ApiError(backendMessage, "backend", response.status);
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

export async function simulateTestPass(passId?: number, signal?: AbortSignal): Promise<SimulateTestPassResponse> {
  const query = typeof passId === "number" ? `?pass_id=${encodeURIComponent(String(passId))}` : "";
  return request(
    `/simulate-test-pass${query}`,
    { method: "POST", signal },
    (payload) => SimulateTestPassResponseSchema.parse(payload),
  );
}

export async function fetchSnr(norad: number, signal?: AbortSignal): Promise<SnrReading> {
  return request(`/api/satellite/${encodeURIComponent(String(norad))}/snr`, { method: "GET", signal }, (payload) => SnrReadingSchema.parse(payload));
}

export async function fetchSnrHistory(norad: number, days = 30, signal?: AbortSignal): Promise<SnrHistoryResponse> {
  return request(`/api/satellite/${encodeURIComponent(String(norad))}/snr/history?days=${encodeURIComponent(String(days))}`, { method: "GET", signal }, (payload) => SnrHistoryResponseSchema.parse(payload));
}

export async function fetchProducts(state?: string, signal?: AbortSignal): Promise<Product[]> {
  const query = state ? `?state=${encodeURIComponent(state)}` : "";
  return request(`/api/products${query}`, { method: "GET", signal }, (payload) => ProductsResponseSchema.parse(payload));
}

export async function createProduct(input: ProductInput, signal?: AbortSignal): Promise<Product> {
  return request("/api/products", { method: "POST", body: JSON.stringify(input), signal }, (payload) => ProductSchema.parse(payload));
}

export async function updateProduct(productId: string, input: Partial<ProductInput> & { state?: Product["state"] }, signal?: AbortSignal): Promise<Product> {
  return request(`/api/products/${encodeURIComponent(productId)}`, { method: "PATCH", body: JSON.stringify(input), signal }, (payload) => ProductSchema.parse(payload));
}

export async function deleteProduct(productId: string, signal?: AbortSignal): Promise<{ deleted: boolean; product_id: string }> {
  return request(`/api/products/${encodeURIComponent(productId)}`, { method: "DELETE", signal }, (payload) => payload as { deleted: boolean; product_id: string });
}

export async function fetchCurrentPlan(signal?: AbortSignal): Promise<Plan> {
  return request("/api/plan/current", { method: "GET", signal }, (payload) => PlanSchema.parse(payload));
}

export async function fetchPlan(planId: string, signal?: AbortSignal): Promise<Plan> {
  return request(`/api/plan/${encodeURIComponent(planId)}`, { method: "GET", signal }, (payload) => PlanSchema.parse(payload));
}

export async function fetchPlanTimeline(planId: string, signal?: AbortSignal): Promise<PlanTimeline> {
  return request(`/api/plan/${encodeURIComponent(planId)}/timeline`, { method: "GET", signal }, (payload) => PlanTimelineSchema.parse(payload));
}

export async function solvePlan(input: { horizon_start?: string; horizon_end?: string; satellite_names?: string[]; station_ids?: string[]; product_ids?: string[]; publish?: boolean; mode?: "p10" | "p50" }, signal?: AbortSignal): Promise<{ plan_id: string; status: string; objective_value: number; allocation_count: number; confidence: Record<string, number>; commitments: Commitment[]; escalation_events: Array<Record<string, unknown>> }> {
  return request("/api/plan/solve", { method: "POST", body: JSON.stringify(input), signal }, (payload) => payload as { plan_id: string; status: string; objective_value: number; allocation_count: number; confidence: Record<string, number>; commitments: Commitment[]; escalation_events: Array<Record<string, unknown>> });
}

export async function fetchPlanExplanations(planId: string, signal?: AbortSignal): Promise<ExplanationResponse> {
  return request(`/api/plan/${encodeURIComponent(planId)}/explanations`, { method: "GET", signal }, (payload) => ExplanationResponseSchema.parse(payload));
}

export async function whyNot(planId: string, productId: string, signal?: AbortSignal): Promise<Record<string, unknown>> {
  return request(`/api/plan/${encodeURIComponent(planId)}/why-not`, { method: "POST", body: JSON.stringify({ product_id: productId }), signal }, (payload) => payload as Record<string, unknown>);
}

export async function whatIf(planId: string, input: { product_id?: string; priority?: Product["priority"]; required_confidence?: number; deadline?: string; splittable?: boolean }, signal?: AbortSignal): Promise<Record<string, unknown>> {
  return request(`/api/plan/${encodeURIComponent(planId)}/whatif`, { method: "POST", body: JSON.stringify(input), signal }, (payload) => payload as Record<string, unknown>);
}

export async function fetchCommitments(status?: Commitment["status"], signal?: AbortSignal): Promise<Commitment[]> {
  const query = status ? `?status=${encodeURIComponent(status)}` : "";
  return request(`/api/commitments${query}`, { method: "GET", signal }, (payload) => CommitmentsResponseSchema.parse(payload));
}

export async function releaseCommitment(commitmentId: string, reason = "operator_requested", signal?: AbortSignal): Promise<Commitment> {
  return request(`/api/commitments/${encodeURIComponent(commitmentId)}/release?reason=${encodeURIComponent(reason)}`, { method: "POST", signal }, (payload) => CommitmentSchema.parse(payload));
}

export async function fetchCalibration(signal?: AbortSignal): Promise<CalibrationReport> {
  return request("/api/calibration", { method: "GET", signal }, (payload) => CalibrationReportSchema.parse(payload));
}

export async function replayPass(contactId: string, input: { plan_id?: string; factor?: number; outage?: boolean; scripted_capacity?: number; seed?: number }, signal?: AbortSignal): Promise<ReplayResult> {
  return request(`/api/replay/pass/${encodeURIComponent(contactId)}`, { method: "POST", body: JSON.stringify(input), signal }, (payload) => ReplayResultSchema.parse(payload));
}

export async function sampleRealisation(input: { plan_id?: string; seed?: number; correlation?: number }, signal?: AbortSignal): Promise<Record<string, unknown>> {
  return request("/api/replay/realisation", { method: "POST", body: JSON.stringify(input), signal }, (payload) => payload as Record<string, unknown>);
}

export function buildPlanStreamUrl() {
  if (!API_BASE_URL) return null;
  return `${API_BASE_URL}/api/stream/plan`;
}
