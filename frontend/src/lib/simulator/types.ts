import type { PassMinute, PayloadWindow, SimulatePassResponse } from "@/lib/api/types";

export type PlaybackSpeed = 0.5 | 1 | 2 | 4;

export type PlaybackStatus = "ready" | "playing" | "paused" | "complete";

export type PlaybackLogEntry = {
  id: string;
  minute: PassMinute;
  event: "replay" | "best" | "window";
  detail: string;
};

export type SelectedPayload = {
  key: string;
  label: string;
  window: PayloadWindow;
};

export type SimulatorResult = SimulatePassResponse;
