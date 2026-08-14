import { isWindowAvailable, type BestTimeInstance, type LinkBudgetConfig, type PayloadWindow, type ShapReceipt, type SimulatePassResponse } from "@/lib/api/types";

const HISTORY_STORAGE_KEY = "orbiqt:inference-history:v1";
const EVENTS_STORAGE_KEY = "orbiqt:inference-events:v1";
const MAX_HISTORY_RECORDS = 80;
const MAX_EVENTS = 320;

export const INFERENCE_HISTORY_CHANGED = "orbiqt:inference-history-changed";

export type LlmExplanationStatus = "received" | "failed" | "skipped";
export type InferenceEventSeverity = "info" | "success" | "warning" | "error";
export type InferenceEventType = "request_issued" | "pass_found" | "minutes_scored" | "best_minute" | "windows_computed" | "shap_computed" | "llm_explanation" | "request_failed";

export type InferenceRecord = {
  id: string;
  runAt: string;
  satellite: string;
  config: LinkBudgetConfig;
  pass_id: string;
  latency_ms: number;
  best_time_instance: BestTimeInstance;
  payload_windows: {
    telemetry_1min: PayloadWindow;
    imagery_3min: PayloadWindow;
    sar_5min: PayloadWindow;
  };
  shap_receipt: ShapReceipt;
  minutes_scored: number;
  llm_status: LlmExplanationStatus;
};

export type InferenceEvent = {
  id: string;
  runId: string;
  recordId?: string;
  at: string;
  severity: InferenceEventSeverity;
  type: InferenceEventType;
  title: string;
  detail: string;
};

export type InferenceRunToken = {
  id: string;
  issuedAt: string;
};

function uniqueId(prefix: string) {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return `${prefix}-${crypto.randomUUID()}`;
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function readStoredArray<T>(key: string): T[] {
  if (typeof window === "undefined") return [];
  try {
    const parsed: unknown = JSON.parse(window.localStorage.getItem(key) ?? "[]");
    return Array.isArray(parsed) ? parsed as T[] : [];
  } catch {
    return [];
  }
}

function writeStoredArray<T>(key: string, value: T[]) {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Keep inference calls functional when storage is blocked or full.
  }
}

function notifyHistoryChanged() {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent(INFERENCE_HISTORY_CHANGED));
}

function appendEvents(events: InferenceEvent[]) {
  if (!events.length || typeof window === "undefined") return;
  const current = readStoredArray<InferenceEvent>(EVENTS_STORAGE_KEY);
  writeStoredArray(EVENTS_STORAGE_KEY, [...events, ...current].slice(0, MAX_EVENTS));
}

function explanationStatus(receipt: ShapReceipt): LlmExplanationStatus {
  if (!receipt.llm_explanation) return "skipped";
  return receipt.llm_explanation.startsWith("Explanation generation failed:") ? "failed" : "received";
}

function event(run: InferenceRunToken, at: string, type: InferenceEventType, severity: InferenceEventSeverity, title: string, detail: string, recordId?: string): InferenceEvent {
  return { id: uniqueId("event"), runId: run.id, recordId, at, type, severity, title, detail };
}

export function getInferenceHistory() {
  return readStoredArray<InferenceRecord>(HISTORY_STORAGE_KEY).sort((a, b) => Date.parse(b.runAt) - Date.parse(a.runAt));
}

export function getInferenceEvents() {
  return readStoredArray<InferenceEvent>(EVENTS_STORAGE_KEY).sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
}

export function beginInferenceRun(config: LinkBudgetConfig): InferenceRunToken {
  const run = { id: uniqueId("run"), issuedAt: new Date().toISOString() };
  appendEvents([
    event(run, run.issuedAt, "request_issued", "info", "Pass analysis requested", `${config.satellite_name} · ${config.freq_ghz.toFixed(2)} GHz · station ${config.lat.toFixed(3)}°, ${config.lon.toFixed(3)}°`),
  ]);
  notifyHistoryChanged();
  return run;
}

export function completeInferenceRun(run: InferenceRunToken, config: LinkBudgetConfig, result: SimulatePassResponse) {
  if (typeof window === "undefined") return;
  const completedAt = new Date().toISOString();
  const llmStatus = explanationStatus(result.shap_receipt);
  const record: InferenceRecord = {
    id: run.id,
    runAt: run.issuedAt,
    satellite: config.satellite_name,
    config: { ...config },
    pass_id: result.pass_id,
    latency_ms: result.latency_ms,
    best_time_instance: { ...result.best_time_instance },
    payload_windows: { ...result.payload_windows },
    shap_receipt: {
      ...result.shap_receipt,
      additive_contributions: result.shap_receipt.additive_contributions.map((contribution) => ({ ...contribution })),
    },
    minutes_scored: result.pass_data.length,
    llm_status: llmStatus,
  };
  const history = getInferenceHistory().filter((item) => item.id !== record.id);
  writeStoredArray(HISTORY_STORAGE_KEY, [record, ...history].slice(0, MAX_HISTORY_RECORDS));

  const availableWindows = Object.values(result.payload_windows).filter(isWindowAvailable).length;
  const llmEvent = llmStatus === "received"
    ? event(run, completedAt, "llm_explanation", "success", "LLM explanation received", "The optional narrative was stored with the numeric SHAP receipt.", record.id)
    : llmStatus === "failed"
      ? event(run, completedAt, "llm_explanation", "warning", "LLM explanation failed", result.shap_receipt.llm_explanation ?? "The numeric SHAP receipt remains available.", record.id)
      : event(run, completedAt, "llm_explanation", "info", "LLM explanation skipped", "The run completed with the numeric SHAP receipt only.", record.id);

  appendEvents([
    event(run, completedAt, "pass_found", "success", "Pass found", result.pass_id, record.id),
    event(run, completedAt, "minutes_scored", "success", `${result.pass_data.length} minutes scored`, "Every returned pass minute received an ordinal rank score.", record.id),
    event(run, completedAt, "best_minute", "success", `Best minute selected at +${result.best_time_instance.minute_offset}`, `Rank score ${result.best_time_instance.rank_score.toFixed(3)} · ${result.best_time_instance.timestamp}`, record.id),
    event(run, completedAt, "windows_computed", availableWindows === 3 ? "success" : "warning", `${availableWindows} payload windows computed`, `${3 - availableWindows} payload duration${3 - availableWindows === 1 ? " was" : "s were"} unavailable for this pass.`, record.id),
    event(run, completedAt, "shap_computed", "success", "SHAP receipt computed", `${result.shap_receipt.additive_contributions.length} signed feature contributions reconcile the decision.`, record.id),
    llmEvent,
  ]);
  notifyHistoryChanged();
}

export function failInferenceRun(run: InferenceRunToken, config: LinkBudgetConfig, error: unknown) {
  if (typeof window === "undefined") return;
  const message = error instanceof Error ? error.message : "The pass request failed for an unknown reason.";
  const title = message === "Could not find an upcoming pass." ? "No usable pass found" : "Pass analysis failed";
  appendEvents([event(run, new Date().toISOString(), "request_failed", "error", title, `${config.satellite_name} · ${message}`)]);
  notifyHistoryChanged();
}

export function clearInferenceHistory() {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(HISTORY_STORAGE_KEY);
  window.localStorage.removeItem(EVENTS_STORAGE_KEY);
  notifyHistoryChanged();
}
