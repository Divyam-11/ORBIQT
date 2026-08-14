import { isWindowAvailable, type PassMinute, type PayloadWindow, type SimulatePassResponse, type WindowResult } from "@/lib/api/types";
import { PAYLOADS, meanWindowRank, windowEndOffset, windowMinutes, type PayloadKey } from "@/lib/analytics/derivations";

export type PayloadScheduleRow = {
  key: PayloadKey;
  label: string;
  shortLabel: string;
  description: string;
  requiredDuration: number;
  available: boolean;
  unavailableReason?: string;
  startOffset?: number;
  endOffset?: number;
  startTimestamp?: string;
  endTimestamp?: string;
  duration?: number;
  rawWindowScore?: number;
  meanRank?: number | null;
  rankSpread?: number | null;
  meanSnr?: number | null;
  minimumElevation?: number | null;
  peakRain?: number | null;
  minutes: PassMinute[];
};

export type PayloadConflict = {
  first: PayloadKey;
  second: PayloadKey;
  hasConflict: boolean;
  overlapStart?: number;
  overlapEnd?: number;
  overlapMinutes: number;
  gapMinutes: number;
};

export function sortedPassData(passData: PassMinute[]) {
  return [...passData].sort((a, b) => a.minute_offset - b.minute_offset);
}

function payloadDefinition(key: PayloadKey) {
  return PAYLOADS.find((payload) => payload.key === key) ?? PAYLOADS[0];
}

function endTimestamp(passData: PassMinute[], window: WindowResult) {
  const minutes = windowMinutes(passData, window);
  return minutes[minutes.length - 1]?.timestamp ?? window.start_timestamp;
}

function unavailableReason(window: PayloadWindow, requiredDuration: number, passDuration: number) {
  if ("error" in window) return window.error;
  return `Requires ${requiredDuration} scored minutes; this pass contains ${passDuration}.`;
}

export function normalizePayloadRows(result: SimulatePassResponse): PayloadScheduleRow[] {
  const passData = sortedPassData(result.pass_data);
  return PAYLOADS.map((payload) => {
    const window = result.payload_windows[payload.key];
    if (!isWindowAvailable(window)) {
      return {
        key: payload.key,
        label: payload.label,
        shortLabel: payload.shortLabel,
        description: payload.description,
        requiredDuration: payload.duration,
        available: false,
        unavailableReason: unavailableReason(window, payload.duration, passData.length),
        minutes: [],
      };
    }

    const minutes = windowMinutes(passData, window);
    const ranks = minutes.map((minute) => minute.rank_score);
    const snr = minutes.map((minute) => minute.snr_db);
    const elevations = minutes.map((minute) => minute.elevation_deg);
    const rain = minutes.map((minute) => minute.rain_rate_mmh);
    return {
      key: payload.key,
      label: payload.label,
      shortLabel: payload.shortLabel,
      description: payload.description,
      requiredDuration: payload.duration,
      available: true,
      startOffset: window.start_minute_offset,
      endOffset: windowEndOffset(window),
      startTimestamp: window.start_timestamp,
      endTimestamp: endTimestamp(passData, window),
      duration: window.duration_mins,
      rawWindowScore: window.window_score,
      meanRank: meanWindowRank(passData, window),
      rankSpread: ranks.length ? Math.max(...ranks) - Math.min(...ranks) : null,
      meanSnr: snr.length ? snr.reduce((sum, value) => sum + value, 0) / snr.length : null,
      minimumElevation: elevations.length ? Math.min(...elevations) : null,
      peakRain: rain.length ? Math.max(...rain) : null,
      minutes,
    };
  });
}

export function payloadRow(rows: PayloadScheduleRow[], key: PayloadKey | null) {
  return key ? rows.find((row) => row.key === key) : undefined;
}

export function availableRows(rows: PayloadScheduleRow[]) {
  return rows.filter((row) => row.available && row.startOffset !== undefined && row.endOffset !== undefined);
}

export function comparePair(first: PayloadScheduleRow, second: PayloadScheduleRow): PayloadConflict {
  if (!first.available || !second.available || first.startOffset === undefined || first.endOffset === undefined || second.startOffset === undefined || second.endOffset === undefined) {
    return { first: first.key, second: second.key, hasConflict: false, overlapMinutes: 0, gapMinutes: 0 };
  }
  const overlapStart = Math.max(first.startOffset, second.startOffset);
  const overlapEnd = Math.min(first.endOffset, second.endOffset);
  if (overlapStart <= overlapEnd) {
    return {
      first: first.key,
      second: second.key,
      hasConflict: true,
      overlapStart,
      overlapEnd,
      overlapMinutes: overlapEnd - overlapStart + 1,
      gapMinutes: 0,
    };
  }
  const gapMinutes = first.endOffset < second.startOffset
    ? second.startOffset - first.endOffset - 1
    : first.startOffset - second.endOffset - 1;
  return { first: first.key, second: second.key, hasConflict: false, overlapMinutes: 0, gapMinutes: Math.max(0, gapMinutes) };
}

export function buildConflicts(rows: PayloadScheduleRow[]) {
  const available = availableRows(rows);
  const conflicts: PayloadConflict[] = [];
  for (let i = 0; i < available.length; i += 1) {
    for (let j = i + 1; j < available.length; j += 1) {
      conflicts.push(comparePair(available[i], available[j]));
    }
  }
  return conflicts;
}

export function conflictFor(conflicts: PayloadConflict[], key: PayloadKey) {
  return conflicts.filter((conflict) => conflict.first === key || conflict.second === key);
}

export function conflictWith(conflict: PayloadConflict, key: PayloadKey) {
  return conflict.first === key ? conflict.second : conflict.first;
}

export function timelineBounds(passData: PassMinute[]) {
  const sorted = sortedPassData(passData);
  const start = sorted[0]?.minute_offset ?? 0;
  const end = sorted[sorted.length - 1]?.minute_offset ?? start;
  return { start, end, span: Math.max(1, end - start + 1) };
}

export function timelineGeometry(row: PayloadScheduleRow, bounds: { start: number; span: number }) {
  if (!row.available || row.startOffset === undefined || row.duration === undefined) return null;
  return {
    left: ((row.startOffset - bounds.start) / bounds.span) * 100,
    width: (row.duration / bounds.span) * 100,
  };
}

export function rowByWindow(result: SimulatePassResponse, key: PayloadKey) {
  const window = result.payload_windows[key];
  return isWindowAvailable(window) ? window : null;
}

export function payloadLabel(key: PayloadKey) {
  return payloadDefinition(key).label;
}
