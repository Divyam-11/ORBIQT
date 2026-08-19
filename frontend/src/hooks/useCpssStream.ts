"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  FrameSchema,
  ProfileSchema,
  ReportSchema,
  RuntimeStatusSchema,
  StatusSchema,
  type Frame,
  type Profile,
  type Report,
  type RuntimeStatus,
  type Status,
  type StreamPhase,
} from "@/lib/cpss/types";

const API_BASE_URL = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "").trim().replace(/\/$/, "");

/** How many recent decision frames to retain for the activity log. */
const HISTORY_LIMIT = 240;

type StreamOptions = {
  steps?: number;
  intervalSeconds?: number;
  profileId?: string;
};

type StreamState = {
  phase: StreamPhase;
  detail: string;
  error: string | null;
  runtime: RuntimeStatus | null;
  profile: Profile | null;
  frame: Frame | null;
  history: Frame[];
  report: Report | null;
  plannedSteps: number | null;
};

const INITIAL: StreamState = {
  phase: "idle",
  detail: "The scheduling policy has not been started for this session.",
  error: null,
  runtime: null,
  profile: null,
  frame: null,
  history: [],
  report: null,
  plannedSteps: null,
};

function parseEvent<T>(schema: { safeParse: (value: unknown) => { success: boolean; data?: T } }, raw: string): T | null {
  try {
    const result = schema.safeParse(JSON.parse(raw));
    return result.success && result.data !== undefined ? result.data : null;
  } catch {
    return null;
  }
}

/**
 * Streams live CPSS scheduling decisions for a profile's fleet.
 *
 * The policy load is genuinely slow on first use, so the hook reports the
 * server's warm-up phases rather than hiding them behind a spinner.
 */
export function useCpssStream(options: StreamOptions = {}) {
  const { steps, intervalSeconds, profileId } = options;
  const [state, setState] = useState<StreamState>(INITIAL);
  const sourceRef = useRef<EventSource | null>(null);

  const configured = API_BASE_URL.length > 0;

  const close = useCallback(() => {
    sourceRef.current?.close();
    sourceRef.current = null;
  }, []);

  const stop = useCallback(() => {
    close();
    setState((current) =>
      current.phase === "streaming"
        ? { ...current, phase: "complete", detail: "Run stopped by the operator." }
        : current,
    );
  }, [close]);

  const start = useCallback(() => {
    if (!configured) {
      setState({
        ...INITIAL,
        phase: "error",
        error: "Scheduling API URL is not configured. Set NEXT_PUBLIC_API_BASE_URL.",
        detail: "No backend is configured for this deployment.",
      });
      return;
    }

    close();
    setState({ ...INITIAL, phase: "connecting", detail: "Opening the decision stream." });

    const query = new URLSearchParams();
    if (steps) query.set("steps", String(steps));
    if (intervalSeconds !== undefined) query.set("interval", String(intervalSeconds));
    if (profileId) query.set("profile_id", profileId);
    const suffix = query.toString();
    const source = new EventSource(`${API_BASE_URL}/api/cpss/stream${suffix ? `?${suffix}` : ""}`);
    sourceRef.current = source;

    source.addEventListener("phase", (event) => {
      const payload = parseEvent(
        {
          safeParse: (value: unknown) => {
            const record = value as { phase?: unknown; detail?: unknown; runtime?: unknown };
            const runtime = RuntimeStatusSchema.safeParse(record?.runtime);
            return {
              success: typeof record?.phase === "string",
              data: {
                phase: String(record?.phase) as StreamPhase,
                detail: typeof record?.detail === "string" ? record.detail : "",
                runtime: runtime.success ? runtime.data : null,
              },
            };
          },
        },
        (event as MessageEvent).data,
      );
      if (!payload) return;
      setState((current) => ({
        ...current,
        phase: payload.phase,
        detail: payload.detail || current.detail,
        runtime: payload.runtime ?? current.runtime,
      }));
    });

    source.addEventListener("started", (event) => {
      try {
        const raw = JSON.parse((event as MessageEvent).data) as {
          profile?: unknown;
          steps?: unknown;
        };
        const profile = ProfileSchema.safeParse(raw.profile);
        setState((current) => ({
          ...current,
          phase: "streaming",
          detail: "Policy is scheduling the fleet.",
          profile: profile.success ? profile.data : current.profile,
          plannedSteps: typeof raw.steps === "number" ? raw.steps : current.plannedSteps,
        }));
      } catch {
        /* a malformed start event still lets frames drive the UI */
      }
    });

    source.addEventListener("frame", (event) => {
      const frame = parseEvent(FrameSchema, (event as MessageEvent).data);
      if (!frame) return;
      setState((current) => ({
        ...current,
        phase: "streaming",
        frame,
        history: [...current.history, frame].slice(-HISTORY_LIMIT),
      }));
    });

    source.addEventListener("report", (event) => {
      const report = parseEvent(ReportSchema, (event as MessageEvent).data);
      close();
      setState((current) => ({
        ...current,
        phase: "complete",
        detail: "Run complete.",
        report: report ?? current.report,
      }));
    });

    source.addEventListener("failed", (event) => {
      let message = "The scheduling run failed.";
      try {
        const raw = JSON.parse((event as MessageEvent).data) as { message?: unknown };
        if (typeof raw.message === "string") message = raw.message;
      } catch {
        /* keep the default message */
      }
      close();
      setState((current) => ({ ...current, phase: "error", error: message, detail: message }));
    });

    source.onerror = () => {
      // EventSource retries transparently; only surface an error if nothing has
      // been received yet, which means the endpoint is unreachable.
      setState((current) => {
        if (current.phase === "streaming" || current.phase === "complete") return current;
        close();
        return {
          ...current,
          phase: "error",
          error: "The scheduling engine is unreachable.",
          detail: "The decision stream could not be opened.",
        };
      });
    };
  }, [close, configured, intervalSeconds, profileId, steps]);

  useEffect(() => close, [close]);

  return useMemo(
    () => ({ ...state, start, stop, isConfigured: configured }),
    [configured, start, state, stop],
  );
}

/** One-shot read of the policy warm-up state and run configuration. */
export function useCpssStatus() {
  const [status, setStatus] = useState<Status | null>(null);
  const [fetchError, setFetchError] = useState<string | null>(null);

  useEffect(() => {
    if (!API_BASE_URL) return;
    let cancelled = false;
    fetch(`${API_BASE_URL}/api/cpss/status`)
      .then((response) => response.json())
      .then((payload) => {
        if (cancelled) return;
        const parsed = StatusSchema.safeParse(payload);
        if (parsed.success) setStatus(parsed.data);
        else setFetchError("The scheduling engine returned an unexpected status.");
      })
      .catch(() => {
        if (!cancelled) setFetchError("The scheduling engine is offline.");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // A missing base URL is a build-time fact, so it is derived rather than
  // written into state from an effect.
  const error = API_BASE_URL
    ? fetchError
    : "Scheduling API URL is not configured. Set NEXT_PUBLIC_API_BASE_URL.";

  return { status, error };
}
