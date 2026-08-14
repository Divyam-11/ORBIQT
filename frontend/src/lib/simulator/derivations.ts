import type { PassMinute, PayloadWindow, SimulatePassResponse, WindowResult } from "@/lib/api/types";
import { isWindowAvailable } from "@/lib/api/types";
import { PAYLOADS, type PayloadKey, windowEndOffset } from "@/lib/analytics/derivations";
import type { PlaybackLogEntry, PlaybackSpeed } from "@/lib/simulator/types";

export function clampPlaybackIndex(index: number, length: number) {
  if (!length) return 0;
  return Math.min(Math.max(Math.round(index), 0), length - 1);
}

export function playbackIntervalMs(speed: PlaybackSpeed) {
  return 1000 / speed;
}

export function minuteAtIndex(passData: PassMinute[], index: number) {
  return passData[clampPlaybackIndex(index, passData.length)];
}

export function minutesThroughIndex(passData: PassMinute[], index: number) {
  if (!passData.length) return [];
  return passData.slice(0, clampPlaybackIndex(index, passData.length) + 1);
}

export function isMinuteInsideWindow(minuteOffset: number, window?: PayloadWindow) {
  if (!window || !isWindowAvailable(window)) return false;
  return minuteOffset >= window.start_minute_offset && minuteOffset <= windowEndOffset(window);
}

export function positionInsideWindow(minuteOffset: number, window?: PayloadWindow) {
  if (!window || !isWindowAvailable(window) || !isMinuteInsideWindow(minuteOffset, window)) return null;
  return minuteOffset - window.start_minute_offset + 1;
}

export function windowTrackPoints(passData: PassMinute[], window?: PayloadWindow) {
  if (!window || !isWindowAvailable(window)) return [];
  return passData.filter((minute) => isMinuteInsideWindow(minute.minute_offset, window));
}

export function formatPlaybackPosition(index: number, length: number) {
  if (!length) return "No pass loaded";
  return `Minute ${clampPlaybackIndex(index, length) + 1} of ${length}`;
}

/** Split a ground track at the antimeridian so Cesium does not draw a false chord. */
export function passTrackSegments(passData: PassMinute[]) {
  const segments: PassMinute[][] = [];
  let segment: PassMinute[] = [];
  passData.forEach((point, index) => {
    const previous = passData[index - 1];
    if (previous && Math.abs(point.sat_lon - previous.sat_lon) > 180 && segment.length) {
      segments.push(segment);
      segment = [];
    }
    segment.push(point);
  });
  if (segment.length) segments.push(segment);
  return segments;
}

function payloadLabel(key: string) {
  return PAYLOADS.find((payload) => payload.key === key)?.label ?? key;
}

export function buildPlaybackEntries(
  result: SimulatePassResponse,
  currentIndex: number,
  selectedPayload: PayloadKey | null,
): PlaybackLogEntry[] {
  const current = minuteAtIndex(result.pass_data, currentIndex);
  if (!current) return [];
  const selectedWindow = selectedPayload ? result.payload_windows[selectedPayload] : undefined;
  const entries: PlaybackLogEntry[] = minutesThroughIndex(result.pass_data, currentIndex).map((minute) => ({
    id: `minute-${minute.minute_offset}`,
    minute,
    event: "replay" as const,
    detail: `Replayed minute ${minute.minute_offset} · rank ${minute.rank_score.toFixed(2)} · SNR ${minute.snr_db.toFixed(2)} dB`,
  }));

  const best = result.best_time_instance.minute_offset <= current.minute_offset
    ? { id: "best-minute", minute: result.pass_data[result.best_time_instance.minute_offset] ?? current, event: "best" as const, detail: "Model-selected best minute reached." }
    : null;
  if (best) entries.push(best);

  if (selectedPayload && selectedWindow && isWindowAvailable(selectedWindow) && windowEndOffset(selectedWindow) <= current.minute_offset) {
    const windowMinute = result.pass_data[selectedWindow.start_minute_offset] ?? current;
    entries.push({
      id: `window-${selectedPayload}`,
      minute: windowMinute,
      event: "window",
      detail: `${payloadLabel(selectedPayload)} window completed.`,
    });
  }

  return entries.reverse();
}

export function availablePayloadKeys(result: SimulatePassResponse) {
  return PAYLOADS.filter((payload) => isWindowAvailable(result.payload_windows[payload.key])).map((payload) => payload.key);
}

export function defaultSimulatorPayload(result: SimulatePassResponse): PayloadKey | null {
  return availablePayloadKeys(result)[0] ?? null;
}

export function formatWindowOffset(window: WindowResult) {
  return `+${window.start_minute_offset}–+${windowEndOffset(window)} min`;
}
