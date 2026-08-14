"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { buildLiveOrbitStreamUrl, fetchLiveOrbit } from "@/lib/api/client";
import { LiveOrbitStreamEnvelopeSchema, LiveOrbitStreamErrorSchema } from "@/lib/api/schemas";
import { ApiError } from "@/lib/api/types";
import type { LinkBudgetConfig, LiveOrbitResponse } from "@/lib/api/types";
import { missionConfigKey } from "@/lib/mission/config";

export type LiveOrbitStreamStatus = "connecting" | "live" | "reconnecting" | "stale" | "offline";

export function liveOrbitQueryKey(config: LinkBudgetConfig) {
  return ["live-orbit", missionConfigKey(config)] as const;
}

export function useLiveOrbit(config: LinkBudgetConfig, enabled: boolean) {
  const queryClient = useQueryClient();
  const [data, setData] = useState<LiveOrbitResponse>();
  const [error, setError] = useState<unknown>(null);
  const [streamStatus, setStreamStatus] = useState<LiveOrbitStreamStatus>("connecting");
  const [isPending, setIsPending] = useState(true);
  const [dataUpdatedAt, setDataUpdatedAt] = useState(0);
  const dataRef = useRef<LiveOrbitResponse | undefined>(undefined);
  const lastSequenceRef = useRef(0);
  const lastDataAtRef = useRef(0);

  useEffect(() => {
    if (!enabled) return;
    const streamUrl = buildLiveOrbitStreamUrl(config);
    if (!streamUrl || typeof window === "undefined" || typeof EventSource === "undefined") {
      window.setTimeout(() => {
        setStreamStatus("offline");
        setError(new ApiError("Live streaming is not available in this browser.", "network"));
        setIsPending(false);
      }, 0);
      return;
    }

    let disposed = false;
    let source: EventSource | null = null;
    let reconnectTimer: number | undefined;
    let fallbackTimer: number | undefined;
    let fallbackController: AbortController | null = null;
    let reconnectAttempt = 0;
    let fallbackActive = false;
    const streamStatusRef = { current: "connecting" as LiveOrbitStreamStatus };
    const updateStreamStatus = (nextStatus: LiveOrbitStreamStatus) => {
      streamStatusRef.current = nextStatus;
      setStreamStatus(nextStatus);
    };

    const clearReconnectTimer = () => {
      if (reconnectTimer !== undefined) window.clearTimeout(reconnectTimer);
      reconnectTimer = undefined;
    };

    const clearFallbackTimer = () => {
      if (fallbackTimer !== undefined) window.clearTimeout(fallbackTimer);
      fallbackTimer = undefined;
    };

    const applyData = (nextData: LiveOrbitResponse, sequence: number) => {
      if (sequence <= lastSequenceRef.current) return;
      lastSequenceRef.current = sequence;
      dataRef.current = nextData;
      lastDataAtRef.current = Date.now();
      setData(nextData);
      setDataUpdatedAt(lastDataAtRef.current);
      queryClient.setQueryData(liveOrbitQueryKey(config), nextData);
      setError(null);
      setIsPending(false);
      updateStreamStatus(fallbackActive ? "reconnecting" : "live");
    };

    const runFallbackPoll = async () => {
      if (disposed) return;
      fallbackController = new AbortController();
      try {
        const nextData = await fetchLiveOrbit(config, fallbackController.signal);
        if (disposed) return;
        dataRef.current = nextData;
        lastDataAtRef.current = Date.now();
        setData(nextData);
        setDataUpdatedAt(lastDataAtRef.current);
        setError(null);
        setIsPending(false);
        updateStreamStatus("reconnecting");
      } catch (pollError) {
        if (!disposed && !fallbackController.signal.aborted) {
          setError(pollError);
          setIsPending(false);
          updateStreamStatus(dataRef.current ? "stale" : "offline");
        }
      } finally {
        fallbackController = null;
        if (!disposed && fallbackActive) fallbackTimer = window.setTimeout(runFallbackPoll, 15_000);
      }
    };

    const startFallback = () => {
      if (fallbackActive || disposed) return;
      fallbackActive = true;
      updateStreamStatus(dataRef.current ? "reconnecting" : "offline");
      void runFallbackPoll();
    };

    const scheduleReconnect = () => {
      if (disposed) return;
      reconnectAttempt += 1;
      if (reconnectAttempt >= 3) startFallback();
      const baseDelay = Math.min(1_000 * 2 ** Math.min(reconnectAttempt - 1, 4), 10_000);
      const jitter = Math.round(Math.random() * 500);
      updateStreamStatus(dataRef.current ? "reconnecting" : "connecting");
      clearReconnectTimer();
      reconnectTimer = window.setTimeout(connect, baseDelay + jitter);
    };

    const connect = () => {
      if (disposed) return;
      clearReconnectTimer();
      source?.close();
      source = new EventSource(streamUrl);
      source.onopen = () => {
        reconnectAttempt = 0;
        fallbackActive = false;
        clearFallbackTimer();
        fallbackController?.abort();
        setError(null);
        updateStreamStatus("live");
      };
      source.addEventListener("orbit", (event) => {
        try {
          const envelope = LiveOrbitStreamEnvelopeSchema.parse(JSON.parse(event.data));
          applyData(envelope.data, envelope.sequence);
        } catch {
          setError(new ApiError("The live stream returned an invalid orbit update.", "invalid"));
          setIsPending(false);
          updateStreamStatus(dataRef.current ? "stale" : "offline");
        }
      });
      source.addEventListener("orbit-error", (event) => {
        try {
          const streamError = LiveOrbitStreamErrorSchema.parse(JSON.parse(event.data));
          setError(new ApiError(streamError.message, "backend"));
        } catch {
          setError(new ApiError("The live orbit calculation failed.", "backend"));
        }
        setIsPending(false);
        updateStreamStatus(dataRef.current ? "stale" : "connecting");
      });
      source.onerror = () => {
        source?.close();
        source = null;
        scheduleReconnect();
      };
    };

    const staleTimer = window.setInterval(() => {
      if (disposed || !dataRef.current || !lastDataAtRef.current) return;
      if (Date.now() - lastDataAtRef.current > 15_000 && streamStatusRef.current === "live") updateStreamStatus("stale");
    }, 5_000);

    dataRef.current = undefined;
    lastSequenceRef.current = 0;
    lastDataAtRef.current = 0;
    updateStreamStatus("connecting");
    const resetStateTimer = window.setTimeout(() => {
      setData(undefined);
      setError(null);
      setDataUpdatedAt(0);
      setIsPending(true);
    }, 0);
    connect();

    return () => {
      disposed = true;
      source?.close();
      source = null;
      fallbackController?.abort();
      clearReconnectTimer();
      clearFallbackTimer();
      window.clearInterval(staleTimer);
      window.clearTimeout(resetStateTimer);
    };
  }, [config, enabled, queryClient]);

  return {
    data,
    error,
    isError: Boolean(error),
    isPending,
    isFetching: streamStatus === "connecting" || streamStatus === "reconnecting",
    dataUpdatedAt,
    streamStatus,
  };
}
