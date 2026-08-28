# T8 results — promotion decision and modelling direction

Decision date: 2026-08-28. T8 measured the T7 artifact against the elevation
baseline on the same chronological test split and decided whether it should
replace the canonical serving artifact.

## Decision

**Do not promote `backend/sat_xai_ranker_v2.json` to
`backend/sat_xai_ranker.json`. Choose Option 1: reframe the label before the
next training run.**

The ranker implementation, provenance path, and XAI receipt remain in scope.
The decision is about this artifact and this target, not about deleting CPSS or
removing the ranker infrastructure. The v2 model remains available as a
measured evaluation artifact; the canonical v1 artifact remains unchanged and
must not be served against the current ISS + SDGSAT-1 roster.

## Before and after

| | Before: v1 | After: T7 v2 |
|---|---|---|
| Dataset | 527 rows, 74 passes, 7 days | 8,183 rows, 1,137 passes, 6 months |
| Roster | retired Sentinel-1A/ISS combinations | ISS@KMITL and SDGSAT-1@Miyun only |
| TLEs | synthetic/stale elements | historical Space-Track elements selected per epoch |
| Environment | nominal/constant runtime values, no complete provenance | Open-Meteo archive + GFZ history with source columns |
| Model inputs | seven features, including non-causal `cloud_cover` | six features; F10.7/Kp have an ionospheric path |
| Overall nDCG | 0.9613 | 0.9756 |
| Elevation baseline | 0.9790 | 0.9774 |
| nDCG − baseline | **−0.0176** | **−0.0018** |

The v2 chronological split contains 909 training passes and 228 blind test
passes. Its per-satellite holdout deltas are −0.0042 for ISS and −0.0155 for
SDGSAT-1. Therefore T7 substantially improved the data and reduced the gap,
but did not demonstrate a positive learned-ranking contribution.

## What the result means

The negative delta is consistent with the current label: selecting the best
minute inside one pass is largely an elevation/slant-range ordering problem.
Adding real TLEs, weather, F10.7/Kp, and the ionospheric term fixes the data
validity problems, but it cannot make a geometry-dominated label non-degenerate.
This separates two claims:

1. **The pipeline is now materially more trustworthy.** It uses the current
   roster, historical per-epoch TLEs, archived weather, long-range space
   weather, provenance, and a six-feature contract.
2. **The current ML target is not yet worth promoting.** The model does not
   beat the simple elevation baseline on the blind chronological test.

The key distribution evidence from v1 was the runtime skew: humidity was served
at 50.0 versus a training mean of 81.6, F10.7 was served at 135.0 versus a
training maximum of 116.7, and cloud cover was served at 0.0 versus a training
mean of 68.9. T7 addresses those distribution and roster failures; the remaining
limitation is the target definition, not an excuse to hide the result.

## Serving consequence and next direction

- Keep `backend/sat_xai_ranker_v2.json` and its evaluation report as evidence.
- Do not overwrite the canonical v1 artifact.
- Keep the roster/feature-contract guard and the explicit fallback status.
- Define a new target before retraining: pass-level scheduling, station choice
  under differing weather, or achievable bytes under weather uncertainty are
  candidate directions.
- Compare the next model against a baseline appropriate to that new target,
  not against elevation alone if elevation is no longer the decision rule.

T8 is complete when this decision is recorded. Any label redesign and its
telemetry-archive validation belong to the next research task.
