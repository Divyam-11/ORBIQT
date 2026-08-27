# ORBIT-XAI ML Pipeline and Serving Guide

## Purpose

This document describes the complete path from source data and orbital geometry to model training, ranker inference, explanations, and HTTP/SSE endpoints. It is the operational companion to the physics reference in **docs/orbiqt-physics-reference.tex**.

The current implementation has two distinct responsibilities:

1. The deterministic link-budget physics calculates physically interpretable quantities such as slant range, free-space path loss, atmospheric attenuation, SNR, and capacity.
2. The pairwise XGBoost ranker learns which time samples within the same satellite pass should be preferred, using the physics and environmental features as context.

The ranker does not replace the link budget. It orders candidate time samples; the physics layer remains the source of the capacity estimate and the fallback when a model is unavailable.

## System flow

~~~text
dataset.yaml / environment
        |
        v
TLE + station coordinates + weather + space weather
        |
        v
data_pipeline.py
  - pass geometry
  - canonical physics
  - weather and solar caches
  - per-row label and provenance
        |
        v
dataset CSV
        |
        v
train_xgboost.py
  - chronological pass split
  - group-aware ranking data
  - XGBRanker pairwise objective
  - metrics and metadata
        |
        v
model artifact + metadata
        |
        v
ranker.py
  - artifact validation
  - feature ordering
  - score/contribution inference
        |
        +--------------------+
        |                    |
        v                    v
legacy service             CPSS runtime
  - live orbit             - profile/rollout
  - pass simulation        - frame stream
  - explanations
        |
        v
FastAPI HTTP and SSE endpoints
        |
        v
Next.js client
~~~

## Repository map

| Concern | Primary location | Responsibility |
| --- | --- | --- |
| Dataset configuration | **backend/config/dataset.yaml** | Date range, stations, satellites, physics constants, providers, fallbacks |
| Offline dataset generation | **backend/data_pipeline.py** | Build timestamped pass samples with geometry, weather, physics, labels, and provenance |
| Physics | **backend/app/physics.py** | Canonical FSPL, rain/gas attenuation, total loss, SNR, and capacity primitives |
| Learned ranking features | **backend/app/services/ranker.py** | Exact six-feature contract and model inference |
| Model training | **backend/train_xgboost.py** | Grouped pairwise training, chronological split, evaluation, artifact metadata |
| Live orchestration | **backend/app/services/legacy.py** | TLE lookup, live pass simulation, ranker/physics fallback, explanation receipts |
| Link-budget aggregation | **backend/app/services/linkbudget.py** | MODCOD selection, usable bitrate, overhead, retransmission, acquisition, pass capacity |
| Weather | **backend/app/services/weather.py** | Open-Meteo retrieval, hourly alignment, cache, database persistence, nominal fallback |
| Service wiring | **backend/app/services/container.py** | Shared service instances and runtime dependencies |
| FastAPI application | **backend/app/main.py** | Router registration, lifespan, health, and application startup |
| CPSS API | **backend/app/api/cpss.py** | Runtime status, warmup, profiles, rollout, and stream |
| Frontend API client | **frontend/src/lib/api/client.ts** | Base URL and HTTP/SSE calls |
| Frontend validation | **frontend/src/lib/api/schemas.ts** | Runtime response validation |
| CPSS stream hook | **frontend/src/hooks/useCpssStream.ts** | EventSource lifecycle and frame/report state |

## 1. Configuration and physical profiles

The dataset configuration is the shared contract for reproducible generation. The current v2 profile contains:

- Stations: IAAI/KMITL and Miyun.
- Satellites: ISS at 145.8 MHz and SDGSAT-1 at 8.212 GHz.
- Sample interval: 60 seconds.
- Minimum elevation: station-specific 10 degrees for KMITL and 5 degrees for Miyun.
- Date range: 2026-02-01 through 2026-08-20.
- Seed: 1337 for deterministic noise and sampling.
- Weather providers: Open-Meteo archive for local weather and GFZ long-history
  Kp/F10.7 for training; NOAA remains the runtime space-weather provider.

The frequency is part of every satellite profile and is passed into the canonical physics. Frequency changes FSPL and atmospheric scaling; it does not require a separate ranker algorithm. The current learned feature set does not include frequency or a satellite identity feature, so cross-band comparisons should be interpreted cautiously. The recommended production improvement is to add a validated band/profile feature and evaluate metrics separately by satellite and band.

Keep deployment configuration aligned with dataset configuration. A model trained with one profile can still run against another profile syntactically, but its calibration and ranking behavior may not be valid unless the feature distribution and physical assumptions are compatible.

## 2. Data acquisition and provenance

### Orbital data

The pipeline retrieves TLE data for the configured NORAD IDs. Cached TLE data are reused when available. A generated row records enough provenance to identify the orbital source and the time at which it was used.

Live code uses Skyfield-compatible orbital propagation to calculate:

- Timestamp.
- Satellite latitude and longitude.
- Elevation above the station.
- Azimuth.
- Slant range in kilometres.
- Pass identifier and pass boundaries.

The minimum elevation filter prevents below-horizon or very low-angle samples from entering the training set.

### Weather data

The weather service aligns hourly observations to the requested timestamp and caches the result by station and valid time. The main fields are:

- Rain rate in millimetres per hour.
- Relative humidity in percent.
- Cloud cover in percent.
- Temperature.
- Provider and retrieval metadata.

If a live provider is unavailable, the configured nominal fallback is used. This behavior is explicit in provenance and must not be confused with a live observation.

The legacy service currently has a separate nominal _weather_values() path for some live simulations. That path returns configured defaults rather than calling **WeatherService.snapshot_for**. A production wiring change should route all live attenuation inputs through the weather service so the UI, simulation, dataset, and explanations agree on the same weather snapshot.

### Space weather

The pipeline retrieves or caches solar flux and geomagnetic activity values. The current learned fields are:

- F10.7 solar flux.
- K-index.

Provider status and fallback usage should be retained in row-level provenance. These fields may be weak predictors for an individual pass, but retaining them allows later stratified analysis and better scientific traceability.

## 3. Feature construction

The v2 generated dataset contains 8,183 rows and 1,137 pass groups. The row
count is not a fixed model requirement: it is the result of the configured date
range, pass visibility, one-minute sample interval, and minimum-elevation filter.

The ranker consumes exactly six features, in this order:

1. **slant_range_km**
2. **elevation_deg**
3. **rain_rate_mmh**
4. **humidity**
5. **f107_flux**
6. **k_index**

### Why these features are used

| Feature | Physical or operational meaning | Expected relationship with link quality |
| --- | --- | --- |
| **slant_range_km** | Spacecraft-to-station path length | Longer path generally lowers received SNR |
| **elevation_deg** | Look angle above horizon | Higher elevation generally improves range and atmospheric path |
| **rain_rate_mmh** | Instantaneous precipitation intensity | Usually degrades Ku-band more strongly than VHF |
| **humidity** | Relative atmospheric moisture | Used by the current gas-loss approximation |
| **f107_flux** | Solar radio flux proxy | Drives the VHF ionospheric TEC proxy; negligible at X-band |
| **k_index** | Geomagnetic activity | Drives the stepwise VHF scintillation allowance; negligible at X-band |

The canonical physics also uses satellite frequency, bandwidth, latitude, antenna gains, EIRP, ionospheric loss, and other profile values. Those values are not all ranker features. They affect the physics label and serving calculations, while the ranker sees the six-feature contract above. `cloud_cover` remains an audit column but was removed because it is physically negligible at both operating frequencies and had no causal path to the label.

### Labels and groups

Each row receives a pass-local relevance label:

~~~text
rank_label = dense_rank(snr_db) within pass_id, descending, minus 1
~~~

The best sample in a pass therefore receives the highest relevance value, and ties share a rank. The **pass_id** is the ranking group: comparisons should happen among timestamps from the same pass, not across unrelated passes or satellites.

The raw SNR label is assembled from canonical physics plus the simulation terms configured by the pipeline:

~~~text
snr_db_label =
    snr_db_physics
  + scintillation
  + pointing_loss
  + station_offset
~~~

The label definition must remain documented with the artifact. If the label changes, retrain and invalidate or version the previous model.

## 4. Training workflow

### Preconditions

Before training:

1. Confirm the configuration dates, stations, satellite frequencies, bandwidths, and provider settings.
2. Generate a fresh dataset or verify the dataset hash and provenance.
3. Check for missing, duplicated, or out-of-order timestamps within each pass.
4. Confirm that each ranking group has at least two usable samples.
5. Confirm that the feature names and units match the ranker contract.
6. Record the git revision, configuration hash, dataset hash, random seed, and provider/fallback status.

### Chronological split

The current trainer splits by complete pass groups in chronological order, with 80 percent of the pass groups for training and 20 percent for testing. This avoids putting samples from the same pass into both sets and better reflects deployment on future passes.

Do not use a random row split for this problem. A random row split can leak the same pass geometry and weather regime into both partitions and make ranking performance appear better than it will be in live use.

### XGBoost ranker

The current training configuration is:

| Parameter | Current value |
| --- | --- |
| Estimator | XGBRanker |
| Objective | rank:pairwise |
| Tree method | hist |
| Learning rate | 0.05 |
| Max depth | 5 |
| Estimators | 150 |
| Subsample | 0.9 |
| Column sample | 0.9 |
| Random seed | 42 |
| Evaluation metric | NDCG |

The pairwise objective learns relative ordering within a group. It does not produce a calibrated probability that a pass will succeed, and its raw score is not a dB value. Present it to users as a ranking score or preference score.

### Reproducible training sequence

~~~text
1. Load dataset and artifact configuration.
2. Validate required columns and units.
3. Sort rows by timestamp within pass_id.
4. Create rank_label within each pass.
5. Split complete pass groups chronologically.
6. Build X_train, X_test using the exact FEATURES order.
7. Build group-size arrays for XGBoost.
8. Fit XGBRanker with the pairwise objective.
9. Predict held-out rows.
10. Compute overall and per-satellite NDCG.
11. Save model, metadata, feature list, metrics, hashes, and training receipt.
~~~

The model artifact must not be served by filename alone. The metadata should contain the feature names and order, training configuration, dataset/configuration hashes, git revision, label definition, split policy, metrics, and model version.

## 5. Evaluation and acceptance criteria

The primary question is: does the model rank the best samples within each future pass higher than the alternatives?

At minimum, report:

- Overall NDCG on held-out pass groups.
- NDCG by satellite and by RF band.
- NDCG by station.
- Top-1 or top-k hit rate for the best physical sample.
- Pairwise accuracy within pass groups.
- Performance against an elevation-only baseline.
- Performance against the physics capacity ranking.
- Missing-weather and fallback-weather slices.

The current artifact metadata records overall and per-satellite metrics. Keep these metrics attached to the exact model version. A single aggregate score can hide a failure on the high-frequency link or a station-specific bias.

### Band-aware evaluation

Because ISS is at VHF and Sentinel-1A is at Ku band, evaluate the model separately for each band. Rain attenuation is frequency-dependent, while the current ranker feature set has no frequency field. If a single shared ranker is retained, add frequency or a categorical profile/band feature, retrain, and test:

- Shared model with band/profile feature.
- Separate model per band.
- Shared model with band-specific normalization.

Choose based on time-based held-out results, not training fit. Keep the link-budget physics band-specific in every case.

## 6. Artifact loading and inference contract

**backend/app/services/ranker.py** is the serving boundary. It should:

1. Locate the configured model artifact.
2. Load saved metadata.
3. Verify that the artifact feature list exactly equals **FEATURES**.
4. Verify feature order before constructing inference matrices.
5. Convert incoming values to finite numeric values.
6. Produce ranking scores and optional feature contributions.
7. Expose model version and metadata in the response.

If the artifact is absent or fails validation, the service should remain available and use the deterministic physics capacity fallback. That fallback must be visible in the response provenance, not silently presented as a learned result.

Never accept arbitrary frontend feature ordering. The API should construct the seven fields server-side from the live simulation record, and the frontend should render the returned result rather than reimplementing model math.

## 7. Live simulation path

The live simulation path in **backend/app/services/legacy.py** is conceptually:

~~~text
request
  -> resolve satellite and station profile
  -> fetch/propagate TLE
  -> generate visible pass windows
  -> sample timestamps
  -> obtain weather and space-weather snapshots
  -> calculate geometry and canonical physics
  -> build seven ranker features
  -> rank samples when the artifact is valid
  -> calculate link budget/capacity from physics and MODCOD
  -> build explanation and provenance receipts
  -> return JSON
~~~

The response should distinguish:

- **snr_source**: learned/ranker-assisted ordering versus physics fallback.
- **model_version**: exact model metadata version, or null when not used.
- **provenance**: TLE, weather, space-weather, fallback, and timestamps.
- **physics_receipt**: inputs and equations used for deterministic calculations.
- **shap_receipt**: contribution data when the artifact supports it.

The ranker chooses an ordering. The reported capacity should continue to come from the link-budget service so bandwidth, MODCOD threshold, overhead, retransmission, acquisition, and pass window logic remain explicit.

## 8. Endpoint surface

### Core live endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | /satellites | List supported satellite profiles |
| POST | /live-orbit | Return current or sampled live-orbit state |
| POST | /simulate-pass | Simulate a pass and return ranked windows/capacity |
| POST | /simulate-test-pass | Deterministic test-pass simulation |
| GET | /model-info | Return loaded model metadata and feature contract |
| GET | /api/satellites/search | Search satellite catalog |
| GET | /api/tle/{norad} | Retrieve TLE information |
| GET | /api/stations | List configured ground stations |
| POST | /api/analyze | Analysis payload for the frontend |
| POST | /api/explain | Structured explanation |
| POST | /api/explain-narrative | Human-readable explanation |

### Streaming endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | /live-orbit/stream | Server-sent live-orbit updates |
| GET | /api/stream/position | Server-sent position stream |
| GET | /api/cpss/stream | CPSS phase/frame/report SSE stream |

### CPSS operational endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | /api/cpss/status | Runtime, profile, channel model, bandwidth, thresholds, seed, and state |
| POST | /api/cpss/warmup | Initialize or warm the CPSS runtime |
| GET | /api/cpss/profile | Read the active profile |
| POST | /api/cpss/rollout | Start a configured rollout |

The exact request and response schemas should be treated as the API contract. The frontend validates responses with Zod schemas and should surface a clear error when a backend response changes incompatibly.

## 9. Frontend-to-backend wiring

The frontend base URL is configured by **NEXT_PUBLIC_API_BASE_URL**, currently expected to be **http://localhost:8000** for local development. The Next.js application itself runs on port 3000.

The client layer owns:

- Base URL construction.
- HTTP methods and request serialization.
- SSE URL construction.
- Response parsing through Zod.
- Error normalization.

The UI should not:

- Recompute FSPL, atmospheric loss, SNR, or ranker scores.
- Assume Sentinel-1A values when the selected satellite is ISS.
- Treat nominal fallback weather as live weather.
- Treat a ranker score as dB, probability, or capacity.

For local integration:

~~~text
Terminal A: start FastAPI on localhost:8000
Terminal B: start Next.js on localhost:3000
Browser: open http://localhost:3000
Frontend API base: http://localhost:8000
~~~

Validate that the browser can reach the backend, that CORS permits the frontend origin, and that SSE connections close/reconnect cleanly. A 3000 page loading successfully is not proof that the API is synchronized; verify the model-info, satellites, simulate-pass, and CPSS status requests as well.

## 10. Weather and dynamic attenuation

Rain attenuation should be dynamic only when the input weather is dynamic. The canonical service uses:

~~~text
rain_specific_db_per_km =
    k_rain * rain_rate_mmh ^ alpha_rain
                  * (frequency_ghz / 12)^2

rain_loss_db =
    rain_specific_db_per_km * rain_height_km / sin(elevation)
~~~

The current nominal defaults are rain rate 0 millimetres per hour and humidity 50 percent. These defaults are valid as an explicit offline fallback, but they are not live observations.

To wire live weather consistently:

1. Fetch a weather snapshot using station and valid timestamp.
2. Pass the same snapshot into canonical physics.
3. Save provider, retrieval time, valid time, and fallback status.
4. Include weather inputs in the physics receipt.
5. Use those same fields for ranker inference and explanations.
6. Add provider failure and stale-cache metrics.

The current legacy nominal path is a known integration gap: it can return configured defaults instead of the shared weather service. Resolve this before claiming that live rain attenuation is fully wired.

## 11. Security, reliability, and operations

### Input validation

Reject or clamp invalid values at the service boundary:

- Frequency and bandwidth must be positive.
- Elevation must be handled with a lower-angle guard.
- Rain, humidity, and cloud values must be finite and within configured physical bounds.
- NORAD IDs and station names must resolve to configured profiles.
- Timestamps must include an explicit timezone or be normalized consistently.

### Failure behavior

Expected degraded modes should return useful responses:

- TLE provider unavailable: use a valid cached TLE or return a typed upstream error.
- Weather provider unavailable: use marked nominal or stale fallback according to policy.
- Model artifact unavailable: use physics capacity fallback and report the source.
- SSE client disconnects: cancel the producer and release resources.
- Invalid model metadata: fail closed for learned inference, not silently with mismatched columns.

### Observability

Log or emit metrics for:

- Request ID and endpoint latency.
- Satellite, station, band, and pass ID.
- TLE, weather, and model source.
- Fallback counts and stale-cache age.
- Model version and feature schema.
- Ranker inference latency.
- Physics capacity and selected MODCOD.
- SSE connection count and disconnect reason.

Do not log secrets or raw provider credentials. Keep receipts free of sensitive tokens.

## 12. Testing strategy

### Unit tests

Test:

- FSPL monotonicity with distance and frequency.
- Rain attenuation monotonicity with rain rate and frequency.
- Elevation guard near the horizon.
- SNR and capacity equations against hand-calculated fixtures.
- Weather timestamp alignment and cache keys.
- Ranker feature order and metadata validation.
- Physics fallback when the model is unavailable.
- MODCOD threshold and overhead calculations.

### Dataset tests

Check:

- No row below the minimum elevation.
- Each pass has ordered timestamps.
- Pass IDs do not overlap split partitions.
- Required fields are finite or explicitly nullable.
- Units are consistent.
- Provenance identifies live, cached, and fallback sources.
- Satellite and band counts match the configured experiment.

### API contract tests

Exercise every endpoint listed above, including:

- Valid and invalid satellite/station requests.
- Model-info with and without an artifact.
- Simulated pass with live weather enabled or disabled.
- Explanation receipt consistency.
- SSE first event, frame events, completion, error, and disconnect.
- CPSS status before and after warmup.

### Frontend integration tests

Confirm:

- **NEXT_PUBLIC_API_BASE_URL** is read at build/runtime as intended.
- Zod validation rejects incompatible payloads.
- Loading, empty, fallback, and error states are visible.
- The selected satellite profile flows into requests.
- The UI labels ranker scores, SNR, capacity, and fallback status correctly.
- EventSource cleanup occurs when the component unmounts or the request changes.

## 13. Deployment checklist

~~~text
[ ] Pin Python and frontend dependency versions.
[ ] Store model artifacts outside the source tree or version them deliberately.
[ ] Record git revision, config hash, dataset hash, and model version.
[ ] Configure live provider credentials through environment or secret management.
[ ] Set explicit request timeouts and retry/backoff policies.
[ ] Enable CORS only for approved frontend origins.
[ ] Verify /model-info and /api/cpss/status after startup.
[ ] Run a known pass fixture and compare physics receipts.
[ ] Run band- and station-stratified offline evaluation.
[ ] Confirm fallback behavior with providers disabled.
[ ] Monitor SSE connections and provider failure rates.
[ ] Keep old artifacts and receipts available for rollback and audit.
~~~

## 14. Recommended next implementation sequence

1. Unify the live simulation weather path with **WeatherService.snapshot_for**.
2. Make satellite profile, frequency, and bandwidth explicit in every request and response.
3. Add band/profile to the ranker feature contract, or deploy separate band-specific rankers.
4. Regenerate a larger, balanced dataset with more dates, stations, weather regimes, and passes.
5. Retrain with chronological, group-aware evaluation and publish per-band metrics.
6. Add artifact/config/dataset compatibility checks at application startup.
7. Add API contract and SSE integration tests.
8. Add provider, fallback, model-version, and latency observability.
9. Only then expose live-provider credentials and production endpoints.

## 15. Final contract

The stable serving contract is:

~~~text
live inputs
  -> validated profile + geometry + provider snapshots
  -> canonical physics receipt
  -> seven ordered ranker features
  -> validated model score or explicit physics fallback
  -> physics-derived SNR/MODCOD/capacity
  -> explanation + provenance
  -> typed HTTP/SSE response
~~~

If any stage is unavailable, the response should identify the degraded stage and its source. Reproducibility and scientific interpretability depend on keeping the learned ranking output separate from deterministic link-budget calculations.
