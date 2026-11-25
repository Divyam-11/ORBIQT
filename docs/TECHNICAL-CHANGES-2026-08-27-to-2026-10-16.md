# Technical changes to the satellite prediction pipeline

For installing and running the project on a new PC, use the
[first-run onboarding runbook](FIRST-RUN-RUNBOOK.md).

The separate [Coolify/Oracle deployment handoff](COOLIFY-ORACLE-DEPLOYMENT.md)
was added 25 November 2026. It records deployment-preparation work after this
document's historical period and does not change the August–October timeline.

**Period:** 27 August–16 October 2026

**Repository snapshot:** `main` at `f618b45`

**Prepared:** 16 October 2026

## 1. Technical outcome

The principal change was connecting the serving application to the data
ingestion and physics used by the training pipeline. Runtime predictions now
use catalog-resolved mission parameters, provider-derived orbital and
environmental inputs, and explicit provenance/fallback states. The model was
retrained for the selected mission roster and promoted with matching feature
metadata and dataset-path configuration.

This was a reliability and data-validity upgrade. It did not demonstrate that
the learned ranker outperforms the elevation-only baseline. RF configuration
and some physical-model coefficients remain documented assumptions rather than
live measurements.

The implementation changes in this period are dated 27–28 August and
2 September. Later session activity includes local execution and deployment
planning; no subsequent implementation commits through 16 October appear in
the inspected `main` history.

## 2. Architecture: before and after

| Area | Earlier implementation | Resulting implementation |
|---|---|---|
| Ingestion | Data-generation code acquired real inputs separately from runtime | Reusable modules under `app/ingest/` support training and serving |
| Mission configuration | Runtime defaults and earlier mission combinations could diverge from training | One YAML catalog defines supported satellite/station pairs and RF settings |
| Orbital inputs | Fabricated/stale runtime catalog elements | Real provider/cache TLEs with epoch-age checks |
| Weather | Runtime nominal values rather than time-aligned observations/forecasts | Runtime weather series, cache, and explicit fallback provenance |
| Space weather | Nominal feature values; no causal physical contribution from F10.7/Kp | NOAA runtime inputs and ionospheric contribution to the link budget |
| Training evidence | v1: 527 rows and 74 passes over seven days for a different roster | v2: 8,183 rows and 1,137 passes over approximately six months |
| Model inputs | Seven features, including non-causal cloud cover | Six checked features shared by training and serving |
| Data health | Frontend inferred degradation from roster size | Backend computes degradation; frontend consumes that flag |
| Refresh | No proactive refresh loop | Application-lifespan background task refreshes inputs every six hours |
| Explainability | Feature values could be nominal/out of training distribution | Provider-backed features, structured provenance, and actual tree contributions |

## 3. Shared ingestion and configuration

### Shared ingestion modules

Reusable acquisition code was extracted from `backend/data_pipeline.py`:

- `backend/app/ingest/catalog.py`: typed dataset/catalog configuration.
- `backend/app/ingest/http.py`: shared HTTP handling.
- `backend/app/ingest/celestrak.py`: current TLE acquisition/cache integration.
- `backend/app/ingest/environment.py`: historical environmental ingestion.
- `backend/app/ingest/spacetrack.py`: historical Space-Track element retrieval.

Runtime services reuse these components instead of maintaining an independent
set of input definitions. Runtime forecasting and historical archive retrieval
still have different provider/time-selection requirements; sharing ingestion
does not mean they use identical API endpoints.

### Backend mission catalog

`backend/config/dataset.yaml` is the configuration source for satellite
identity, station pairing, location, elevation mask, RF settings, and citations.
`backend/app/services/catalog.py` resolves request values against that catalog.

| Configuration | ISS → IAAI/KMITL | SDGSAT-1 → Miyun |
|---|---|---|
| NORAD | 25544 | 49387 |
| Frequency | 0.1458 GHz | 8.212 GHz |
| EIRP used | 14 dBW | 28 dBW |
| Receiver G/T | −17.07 dB/K | 35 dB/K |
| Noise bandwidth | 10,000 Hz | 370,000,000 Hz, assumed proxy |
| Latitude, longitude | 13.7276519, 100.7768016 | 40.4, 116.8 |
| Station altitude | 7 m | 109 m |
| Elevation mask | 10° | 5° |
| Mode | FM analog voice | 8PSK + LDPC 7/8 |
| Polarization loss used | 3 dB | 0.5 dB |

The backend exposes `/api/mission-config` and `/api/stations`. The frontend
loads mission defaults from the backend rather than independently defining
each satellite's RF/station parameters. Supported pairing is validated.

Mission parameters are sourced configuration, not API measurements. The KMITL
altitude is terrain-derived, Miyun coordinates are rounded research values,
and the SDGSAT-1 bandwidth is explicitly unverified. Its measured 28.2 dBW
EIRP is supporting metadata; calculations use 28 dBW.

## 4. Orbital data: acquisition, age, and expiry

`backend/app/ingest/tle.py` now manages provider-derived snapshots, cache and
last-known-good retention, source metadata, and catalog health. CelesTrak is
the live provider path; historical training uses Space-Track `gp_history`.

TLE freshness is measured from the **element epoch**, separately from the
time the file was fetched. Fetching an old element set again does not make
its orbital information current.

| Condition | Intended treatment |
|---|---|
| Element age within warning threshold | Fresh state |
| Age beyond 24 hours but within maximum age | Stale/degraded state |
| Age beyond 72 hours | Expired; dependent prediction paths enforce an expiry gate |
| Provider unavailable | Retain available cached data and expose its actual source/freshness |

The expiry path uses HTTP 409 with a structured `TLE_EXPIRED` error for
affected calculations. Frontend error handling preserves the error code and
detail and presents an actionable refresh message.

Relevant routes are `GET /api/tle/{norad}`, `POST /api/tle/refresh`, and
`GET /satellites`. The satellite-list response includes `degraded` and
`source`, rather than implying health from how many names are returned.

## 5. Environmental inputs

### Weather

`backend/app/services/weather.py` supplies time-aligned weather series to
runtime pass calculations. Rain rate and humidity affect attenuation rather
than always using the nominal settings. Open-Meteo archive data supplies
historical training samples; runtime uses the forecast path.

Cache/fallback handling preserves service availability while provenance
distinguishes live/forecast or cached values from nominal inputs. A fallback
is not presented as a successful live observation.

### Space weather

`backend/app/services/space_weather.py` supplies runtime F10.7 flux and
planetary Kp from NOAA. The historical dataset uses GFZ's long-history feed.
Retrieval time, age, source, and degradation are exposed where applicable.

Configured nominal fallbacks are F10.7 = 103.2 SFU and Kp = 1.76. Their
availability does not mean NOAA is reachable: provenance must be checked to
distinguish nominal fallback from provider data.

## 6. Link-budget and feature-generation changes

`backend/app/physics.py` is the canonical numerical implementation. Both
dataset generation and runtime link-budget services call this module,
reducing training/serving drift.

The core relationships are:

```text
FSPL_dB = 20 log10(range_km) + 20 log10(frequency_GHz) + 92.45

L_atm_dB = rain_loss_dB + gas_loss_dB + ionospheric_loss_dB

SNR_dB = EIRP_dBW - FSPL_dB - L_atm_dB + G/T_dB/K
         + 228.6 - 10 log10(bandwidth_Hz) - polarization_loss_dB
```

The upgrade added ionospheric loss so F10.7 and Kp influence the computed
target through a physical-model path. It includes a TEC proxy/Faraday-related
polarization term and configured Kp scintillation allowances, with bounded
loss and explicitly configured engineering assumptions.

The rain model is bounded below 1 GHz so its higher-frequency scaling does
not manufacture inappropriate rain loss on the ISS VHF link. Atmospheric
components are retained separately for auditing and tested for consistency.

The generated dataset recorded ISS ionospheric loss from 0.46 to 13.96 dB,
while SDGSAT-1 stayed below 0.045 dB. This is a modelled frequency-dependent
effect, not measured receiver attenuation.

The serving link budget also respects declared communication modes:
analog FM does not receive a fabricated digital bitrate, and SDGSAT-1's
declared 8PSK/LDPC mode is kept distinct from the generic adaptive MODCOD ladder.

## 7. Dataset-generation changes

The v2 generator uses the final two satellite/station pairs and a larger time
window. For each sample it selects the latest historical TLE epoch at or
before the sample timestamp, subject to an age gate. This avoids generating
six months of geometry by propagating a single recent TLE backward.

| Dataset property | v2 value |
|---|---:|
| Sampling period | 1 February–20 August 2026 |
| Sampling interval | 60 seconds |
| Rows | 8,183 |
| Passes | 1,137 |
| ISS rows / passes | 2,510 / 418 |
| SDGSAT-1 rows / passes | 5,673 / 719 |
| Training / test passes | 909 / 228 |
| Maximum selected TLE age | 59.54 hours |

Data retains identity, station/RF settings, orbital/environmental provenance,
geometry, environmental values, individual loss terms, and target components.
`cloud_cover` remains in the CSV but is excluded from model inputs.

`backend/t7_gate_check.py` checks minimum pass coverage, exact mission pairs,
TLE age, space-weather variation, absence of nominal environmental fallback
rows, ISS ionospheric variation, and the atmospheric-component sum.

The training target is physics-derived with seeded scintillation, pointing,
and station-offset terms. It is not measured link telemetry. The six-month
window improved evidence coverage but did not change that target's nature.

## 8. Model, inference, and explanation changes

### Feature and roster contracts

The XGBoost pairwise ranker now expects exactly these ordered features:

```text
slant_range_km, elevation_deg, rain_rate_mmh,
humidity, f107_flux, k_index
```

`PairwiseRanker.load()` checks the metadata contract and model feature names.
Input construction checks required columns and finite numeric values.
The service container also checks model satellite/station roster metadata
against the live catalog before enabling learned ranking.

If loading or compatibility checks fail, the API reports an explicit fallback
or retraining state rather than silently treating an incompatible artifact as
the current learned model. `/model-info` exposes the model, feature contract,
metrics, split, and status.

### v2 promotion

The candidate was initially rejected because its nDCG was below the baseline.
The decision was subsequently reversed on 28 August, and v2 was installed at
`backend/sat_xai_ranker.json` with matching metadata and evaluation report.
v1 was archived and the historical replay default was pointed to the v2 CSV.

| Blind chronological evaluation | Result |
|---|---:|
| v2 nDCG | 0.9756 |
| Elevation baseline nDCG | 0.9774 |
| Difference | −0.0018 |
| Kendall tau | 0.8297 |

The split is chronological by complete pass, preventing adjacent samples
from the same pass leaking between training and test. v1 used a different
roster and dataset, so its scores do not provide a controlled comparison.

The promoted model satisfies the new contract, but **does not beat the
elevation baseline**. Label redesign remains unfinished research work.

### Explainability

The serving ranker exposes XGBoost tree contributions using `pred_contribs`:
the base value and six feature contributions form the numerical receipt.
These explain the ordinal ranking score; they are not independent measured
SNR losses. Gemini narrative integration was updated to reflect the changed
physics/explanation inputs; numerical contributions remain authoritative.

## 9. Provenance and API contracts

Prediction responses carry structured input/model provenance. Frontend types
and validation schemas were extended to consume it, and shared badges expose
the state in analytics, simulator context, and inference history.

| Route | Technical role in the updated pipeline |
|---|---|
| `GET /api/mission-config` | Publish supported missions, stations, and RF defaults |
| `GET /api/stations` | Publish catalog stations |
| `GET /satellites` | Publish supported names and actual TLE degradation/source |
| `GET /api/tle/{norad}` | Inspect TLE metadata |
| `POST /api/tle/refresh` | Refresh catalog elements through provider/cache handling |
| `POST /live-orbit` | Resolve mission config and compute orbit output |
| `POST /simulate-pass` | Resolve mission config and simulate/rank a pass |
| `POST /simulate-test-pass` | Replay held-out historical evidence using the dataset |
| `GET /model-info` | Inspect the loaded artifact and evaluation metadata |
| `GET /api/health/ingest` | Inspect the background refresher and its input outcomes |

This table describes relevant resulting contracts; not every listed route
was introduced during this period. Existing routes were also updated.

Historical replay reports HTTP 503 with `TRAINING_DATA_MISSING` when its CSV
is unavailable. API error handling preserves structured codes/details rather
than flattening every failure into a generic network message.

## 10. Scheduling and observability

`backend/app/services/refresher.py` adds an `InputRefresher` managed by the
FastAPI lifespan. Startup schedules work asynchronously; provider reachability
does not block application startup.

Each tick refreshes catalog TLEs, warms station weather, and requests current
space weather. Each input has isolated exception handling so one provider's
failure does not prevent the others from being attempted. Shutdown cancels
the scheduling task.

| Runtime setting | Default |
|---|---|
| `ORBIQT_BACKGROUND_REFRESH` | `true` |
| `ORBIQT_TLE_REFRESH_INTERVAL_HOURS` | `6` |
| `ORBIQT_BACKGROUND_WEATHER_HOURS` | `12` |

The six-hour interval supersedes the original 24-hour refresh plan. Epoch-age
thresholds remain separate from acquisition frequency.

`/api/health/ingest` reports enabled/running state, last completed tick, errors,
and input outcomes. A successful HTTP response alone does not prove healthy
providers: cached or nominal fallback states can still occur. Immediately
after startup, per-input objects can be empty until the first tick finishes.

## 11. Frontend changes

### Mission form and state

- Removed fixed numeric step increments that rejected valid defaults with
  higher precision, including KMITL coordinates and VHF frequency.
- Retained schema validation for numeric ranges.
- Fixed submitted operator values being overwritten with catalog defaults.
- Switching satellite loads its catalog defaults. On page reload, hydration
  restores the supported satellite identity and refreshes RF/station defaults
  from the backend; session edits are not promised to survive reload unchanged.

### Backend/TLE status

The old condition marked any roster of two or fewer satellites as degraded,
which incorrectly flagged the intentionally two-satellite project. The badge
now reads `degraded` from `/satellites`, handles unavailable status, and polls
every 60 seconds with a 30-second stale time.

Although `/api/health/ingest` was discussed as a possible badge source, the
implemented badge uses the satellite-list health flag.

### Homepage and presentation

- Promoted the beta video/scroll experience to `/` and retained `/beta`.
- Moved the earlier landing page to `/old-landing`.
- Added hero/follow-up/gravity/orbit scenes, video/poster assets, scene
  handoffs, light transitions, solutions content, and footer components.
- Added responsive and reduced-motion behaviour and scene-transition tests.
- Updated validation/inference copy for the final roster and serving state.
- Added scoped space-cursor CSS and body wiring in the root layout.

The cursor PNGs referenced by that CSS are not tracked. Also, the hero
idle/hover motion reported in an earlier session is absent from the current
tracked `BetaHero` implementation. Neither should be described as a complete
shipped feature in this snapshot.

## 12. Verification and operational changes

The changes added coverage for feature contracts, catalog resolution, TLE
freshness, historical ingestion, runtime weather/space weather, ionospheric
loss, provenance, ranker compatibility, scheduled refresh, and frontend status
and scene transitions.

The T9 execution record reports 73 backend tests passing and successful
frontend build/type checks on 28 August. Cursor integration checks on
2 September passed lint and TypeScript, with existing image-element warnings.
These are historical results; this document does not claim a new full test run.

Local runs established frontend port 3001 and backend port 8000. On
5 September the executable environment required correction: system Python
lacked Uvicorn and base Conda lacked scikit-learn; the Conda `DL` environment
loaded the v2 ranker. No dependency installation or code change is recorded
for that correction. That day's live refresh still returned degraded cached TLEs.

Coolify was planned as two GitHub-backed applications from the same repo,
with separate base directories, a browser-reachable API URL, CORS settings,
and persistent backend state. No completed Coolify deployment is evidenced.

### Local environment files

- Frontend: [`frontend/.env.local`](../frontend/.env.local) sets
  `NEXT_PUBLIC_API_BASE_URL`, the backend base URL used by browser requests.
  Because Next.js exposes `NEXT_PUBLIC_*` values to client code, set the
  production backend URL in Coolify's frontend build environment and rebuild
  the frontend when it changes.
- Backend: [`backend/.env`](../backend/.env) is loaded by the backend settings
  and historical Space-Track client. It currently contains `GEMINI_API_KEY`,
  `SPACETRACK_USER`, and `SPACETRACK_PASSWORD`; the Gemini key is used for the
  optional narrative, while Space-Track credentials support historical TLE
  retrieval. These are server-side values and must not be exposed through a
  `NEXT_PUBLIC_*` variable.

Both files are local, Git-ignored configuration and are not included in a
clone or deployment from GitHub. Add their equivalent values in each Coolify
application's environment settings; use the frontend value as a build variable
and backend credentials as runtime variables. The repository's
`frontend/.env.example` is also currently ignored, so it is not a tracked
template in this snapshot.

## 13. Technical limitations still open

1. **Target quality:** the promoted ranker does not beat elevation sorting;
   target redesign and retraining remain necessary to establish learned value.
2. **Artifact packaging:** model files are tracked, but the local v2 CSV is
   ignored by Git. A fresh clone cannot replay historical passes without it.
3. **RF/model assumptions:** SDGSAT-1 bandwidth, some station values, and
   ionospheric proxy coefficients are not verified live measurements.
4. **Fallback interpretation:** provider cache/fallback can keep the API up
   while prediction inputs are degraded. Health must be read from the payload.
5. **Expired environment UI:** the T9 record notes expired weather/space
   weather can still leave results displayed with warnings; TLE expiry is gated.
6. **Incomplete UI assets:** custom cursor images are missing from Git;
   reported hero idle/hover changes are absent from the current tracked tree.
7. **Documentation drift:** some older result documents preserve the initial
   rejection. The later promotion commit and canonical metadata define the
   final artifact state.

CPSS policy/service source and its API module were not modified in the
inspected period. Shared backend infrastructure did change, as described above.

## 14. Source map

| Technical area | Primary files |
|---|---|
| Catalog/configuration | `backend/config/dataset.yaml`, `backend/app/services/catalog.py`, `backend/app/config.py` |
| Ingestion | `backend/app/ingest/` |
| Weather/space weather | `backend/app/services/weather.py`, `backend/app/services/space_weather.py` |
| Shared physics | `backend/app/physics.py`, `backend/app/services/linkbudget.py` |
| Dataset generation/gates | `backend/data_pipeline.py`, `backend/t7_gate_check.py` |
| Training/model | `backend/train_xgboost.py`, `backend/app/services/ranker.py`, `backend/sat_xai_ranker.metadata.json` |
| Serving/assembly | `backend/app/services/legacy.py`, `backend/app/services/container.py`, `backend/app/api/legacy.py`, `backend/app/main.py` |
| Scheduled refresh | `backend/app/services/refresher.py` |
| Frontend mission state | `frontend/src/lib/mission/`, `frontend/src/components/mission/` |
| Frontend API/provenance | `frontend/src/lib/api/`, `frontend/src/components/shared/ProvenanceBadge.tsx` |
| Homepage/cursor | `frontend/src/components/beta/`, `frontend/src/components/SpaceCursor.css`, `frontend/src/app/layout.tsx` |

For dates, commit IDs, and the full operational timeline, see the
[chronological change record](CHANGELOG-2026-08-27-to-2026-10-16.md).
For original evaluation evidence, see [T7 results](T7-results.md),
[the initial T8 decision](T8-results.md), and
[the later promotion execution record](plans/T9-promote-v2-and-live-refresh.md).
