import type { LiveOrbitResponse } from "@/lib/api/types";

export type TrackerConnectionState = "live" | "connecting" | "reconnecting" | "offline" | "stale";

export type TrackerEventSeverity = "info" | "success" | "warning" | "error";

export type TrackerEvent = {
  id: string;
  at: string;
  severity: TrackerEventSeverity;
  title: string;
  detail: string;
};

export type OrbitSnapshot = NonNullable<LiveOrbitResponse["current_position"]>;

export function trackerEventId() {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `tracker-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export function horizonState(elevation: number): "Above horizon" | "Below horizon" {
  return elevation > 0 ? "Above horizon" : "Below horizon";
}

export function formatAge(isoTimestamp: string | null, now = Date.now()) {
  if (!isoTimestamp) return "Waiting for first fix";
  const parsed = Date.parse(isoTimestamp);
  if (!Number.isFinite(parsed)) return "Update time unavailable";
  const seconds = Math.max(0, Math.round((now - parsed) / 1000));
  if (seconds < 2) return "Updated just now";
  if (seconds < 60) return `Updated ${seconds}s ago`;
  return `Updated ${Math.floor(seconds / 60)}m ago`;
}

export function formatCoordinate(value: number, positive: string, negative: string) {
  return `${Math.abs(value).toFixed(3)}° ${value >= 0 ? positive : negative}`;
}

export function orbitPointKey(point: { lat: number; lng: number; alt: number }) {
  return `${point.lat.toFixed(4)}:${point.lng.toFixed(4)}:${point.alt.toFixed(2)}`;
}
