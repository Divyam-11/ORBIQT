import type { HistoricalPassRecord, SimulateTestPassResponse } from "@/lib/api/types";

export type ValidationRow = HistoricalPassRecord & { sampleIndex: number; timeMs: number };
export type ValidationReplay = SimulateTestPassResponse & { rows: ValidationRow[]; actualBest: ValidationRow; predictedBest: ValidationRow };

export function normalizeValidationReplay(result: SimulateTestPassResponse): ValidationReplay {
  const rows = result.records.map((record) => ({ ...record, timeMs: Date.parse(record.timestamp), sampleIndex: 0 }));
  if (rows.some((row) => !Number.isFinite(row.timeMs))) throw new Error("Historical replay contains an invalid timestamp.");
  rows.sort((a, b) => a.timeMs - b.timeMs).forEach((row, index) => { row.sampleIndex = index; });
  if (new Set(rows.map((row) => row.timeMs)).size !== rows.length) throw new Error("Historical replay contains duplicate timestamps.");
  if (rows.some((row) => row.pass_id !== result.pass_id)) throw new Error("Historical replay contains mixed pass IDs.");
  const actual = rows.filter((row) => row.is_best_actual);
  const predicted = rows.filter((row) => row.is_best_predicted);
  if (actual.length !== 1) throw new Error("Historical replay must identify exactly one measured optimum.");
  if (predicted.length !== 1) throw new Error("This replay does not contain a valid model optimum.");
  return { ...result, rows, actualBest: actual[0], predictedBest: predicted[0] };
}

export function timingDelta(replay: ValidationReplay) {
  const sampleDelta = replay.predictedBest.sampleIndex - replay.actualBest.sampleIndex;
  const elapsedMs = replay.predictedBest.timeMs - replay.actualBest.timeMs;
  return { sampleDelta, absoluteSampleDelta: Math.abs(sampleDelta), elapsedMs, absoluteElapsedMs: Math.abs(elapsedMs), direction: sampleDelta === 0 ? "exact" : sampleDelta < 0 ? "earlier" : "later" } as const;
}

export function pinnedRow(replay: ValidationReplay, timestamp: string | null) {
  return replay.rows.find((row) => row.timestamp === timestamp) ?? replay.predictedBest;
}
