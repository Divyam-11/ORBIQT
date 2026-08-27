import { FEATURE_META } from "@/lib/analytics/derivations";
import type { InferenceRecord } from "@/lib/inference/history";

export type FeatureInfluenceSummary = {
  name: string;
  label: string;
  unit: string;
  runs: number;
  dominantRuns: number;
  positiveRuns: number;
  negativeRuns: number;
  meanAbsoluteContribution: number;
  meanSignedContribution: number;
  maxAbsoluteContribution: number;
};

export function buildFeatureInfluence(records: InferenceRecord[]): FeatureInfluenceSummary[] {
  const buckets = new Map<string, { values: number[]; dominantRuns: number }>();
  records.forEach((record) => {
    const contributions = record.shap_receipt?.additive_contributions ?? [];
    const dominant = contributions.reduce<typeof contributions[number] | null>((current, item) => !current || Math.abs(item.contribution) > Math.abs(current.contribution) ? item : current, null);
    contributions.forEach((item) => {
      const bucket = buckets.get(item.name) ?? { values: [], dominantRuns: 0 };
      bucket.values.push(item.contribution);
      if (dominant?.name === item.name) bucket.dominantRuns += 1;
      buckets.set(item.name, bucket);
    });
  });

  return [...buckets.entries()].map(([name, bucket]) => {
    const meta = FEATURE_META[name] ?? { label: name, unit: "" };
    const absolute = bucket.values.map(Math.abs);
    return {
      name,
      label: meta.label,
      unit: meta.unit,
      runs: bucket.values.length,
      dominantRuns: bucket.dominantRuns,
      positiveRuns: bucket.values.filter((value) => value > 0).length,
      negativeRuns: bucket.values.filter((value) => value < 0).length,
      meanAbsoluteContribution: absolute.length ? absolute.reduce((sum, value) => sum + value, 0) / absolute.length : 0,
      meanSignedContribution: bucket.values.length ? bucket.values.reduce((sum, value) => sum + value, 0) / bucket.values.length : 0,
      maxAbsoluteContribution: absolute.length ? Math.max(...absolute) : 0,
    };
  }).sort((a, b) => b.meanAbsoluteContribution - a.meanAbsoluteContribution);
}

function percentile(values: number[], fraction: number) {
  if (!values.length) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  const index = Math.min(sorted.length - 1, Math.max(0, Math.ceil(sorted.length * fraction) - 1));
  return sorted[index];
}

export function latencySummary(records: InferenceRecord[]) {
  const values = records.map((record) => record.latency_ms).filter(Number.isFinite);
  return {
    average: values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : 0,
    p95: percentile(values, 0.95),
    fastest: values.length ? Math.min(...values) : 0,
    slowest: values.length ? Math.max(...values) : 0,
  };
}

export function receiptValues(record: InferenceRecord) {
  const contributionSum = record.shap_receipt?.additive_contributions.reduce((sum, item) => sum + item.contribution, 0) ?? 0;
  const receiptTotal = (record.shap_receipt?.base_value ?? 0) + contributionSum;
  return {
    contributionSum,
    receiptTotal,
    residual: record.best_time_instance.rank_score - receiptTotal,
    available: Boolean(record.shap_receipt),
  };
}
