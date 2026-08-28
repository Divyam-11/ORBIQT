# OrbiQT backend

The backend is a small FastAPI service for satellite pass ranking. It uses a
deterministic link-budget calculation to build pass features and can serve the
six-feature XGBoost pairwise ranker saved in `sat_xai_ranker.json` when its
artifact matches the catalog roster.

Run from this directory:

```powershell
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload
```

The default service uses `data/orbiqt.db`, the checked-in historical dataset,
and the checked-in ranker artifact. Override paths with
`ORBIQT_DATABASE_PATH`, `ORBIQT_DATASET_PATH`, or `ORBIQT_RANKER_PATH`.
Set `ORBIQT_LIVE_WEATHER=true` only when the optional Open-Meteo snapshot
service should use live forecast data; the pass ranker remains deterministic
with nominal weather defaults unless the serving path is changed explicitly.

## Live inputs are refreshed on a schedule

TLEs, weather and space weather are refreshed by a background task started on
the application lifespan, not on the request path. Without it the first caller
after the refresh interval elapsed paid the provider latency, and a provider
outage at that moment left every later response degraded until somebody
happened to retry.

| Variable | Default | Meaning |
| --- | --- | --- |
| `ORBIQT_BACKGROUND_REFRESH` | `true` | Run the scheduled refresh at all. Off in tests. |
| `ORBIQT_TLE_REFRESH_INTERVAL_HOURS` | `6` | Tick interval, floored at 60 s. |
| `ORBIQT_BACKGROUND_WEATHER_HOURS` | `12` | Hours of weather series warmed per station per tick. |

The task reuses `TLEStore.refresh_catalog` and the weather / space-weather
services rather than adding a third fetch path, so cache behaviour,
last-known-good retention and provenance are unchanged. Each input is isolated:
one provider outage is recorded and does not stop the others, and nothing
propagates out of the task. Startup never depends on a provider being
reachable.

`GET /api/health/ingest` reports the last tick. Provenance on a prediction says
*this answer is degraded*; this says *why the last refresh failed*, which is the
operator's question rather than the user's.

## Optional Gemini narrative

The Analytics page can add a short Gemini explanation beside the numeric SHAP
receipt. Configure the server-side key in `backend/.env` or the process
environment, then restart the backend:

```text
GEMINI_API_KEY=your-key-here
GEMINI_MODEL=gemini-2.5-flash
GEMINI_TIMEOUT_S=30
```

The API keeps the SHAP receipt as the source of truth. If the key is missing
or the provider is unavailable, the response reports the LLM status and the
Analytics page keeps the deterministic explanation and feature contributions.

## Model and dataset

`sat_xai_ranker.json` is the **v2** artifact, trained by T7 on
`data/datasets/historical_multi_target_v2/historical_training_data.csv` and
promoted by T8 on 2026-08-28. The model and the dataset must always move
together: `/simulate-test-pass` replays rows from `ORBIQT_DATASET_PATH`, so a
mismatch would replay one roster's passes against another roster's model.

The v1 artifact and its dataset remain on disk as evidence and are never served:
`archive/models/sat_xai_ranker_v1.json` and
`data/datasets/historical_multi_target_v1/`. v1 cannot be loaded at all under
the six-feature contract -- it declares seven, including `cloud_cover` --
and `tests/test_ranker_serving.py` pins that so it cannot be re-promoted.

**Promotion was made with a negative margin, and that number is published, not
buried.** v2 scores `ndcg_minus_elevation_baseline = -0.0018` overall
(-0.0155 on the SDGSAT-1 holdout): the learned ranker is still slightly worse
than sorting by elevation on the current geometry-dominated label. It is ~10x
closer than v1 (-0.0176) on 15x the evidence, and v1 could not be served at
all, so the choice was v2 or no learned ranking. An earlier T8 pass rejected
promotion on this same margin; that decision was reversed on 2026-08-28. The
label reframe remains the work that would make the margin positive, and the
elevation baseline must stay visible beside the model score wherever it is
shown.

The model feature contract is intentionally small and shared by training and
serving:

```text
slant_range_km, elevation_deg, rain_rate_mmh, humidity,
f107_flux, k_index
```

Regenerate v2, validate its hard gates, and retrain the separate artifact with:

```powershell
python data_pipeline.py --config config/dataset.yaml
python t7_gate_check.py
python train_xgboost.py --data data/datasets/historical_multi_target_v2/historical_training_data.csv --model-output sat_xai_ranker_v2.json --report-output evaluation_report_v2.txt
```

The generator uses Space-Track `gp_history` element sets selected per sample,
Open-Meteo archive weather, and GFZ's long-history F10.7/Kp file. It never overwrites v1, and it writes
to a candidate filename rather than the canonical serving model -- promotion
stays a deliberate step. `cloud_cover` remains in the CSV
for auditability but is not a model feature because it has no causal path to
the label at the two operating frequencies.

The historical replay uses a chronological 80/20 pass split and the actual
ranker predictions. `snr_db_physics` remains in the CSV for auditability, but
it is not a model feature. Live simulation keeps the roster/feature-contract
guard and reports an explicit fallback while the rejected v2 artifact remains
an evaluation artifact.

## API surface

The active routes are:

```text
GET  /satellites
GET  /live-orbit
GET  /live-orbit/stream
POST /simulate-pass
POST /simulate-test-pass
GET  /model-info
GET  /api/satellites/search
GET  /api/tle/{norad}
POST /api/tle/refresh
GET  /api/stations
POST /api/analyze
POST /api/explain
POST /api/explain-narrative
GET  /api/inference/history
POST /api/inference/backfill
GET  /api/stream/position
```

Orbit streams are retained for the tracker and simulator. Capacity planning,
commitments, product plans, measured-SNR ingestion, scheduled jobs, and the
old multi-model ML stack are no longer part of the application.
