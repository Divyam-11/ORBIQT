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

The original v1 training dataset remains at
`data/datasets/historical_multi_target_v1/historical_training_data.csv`.
T7 generated the current-roster v2 dataset at
`data/datasets/historical_multi_target_v2/historical_training_data.csv` and
trained a separate `sat_xai_ranker_v2.json`; T8 measured it and rejected
promotion for the current geometry-dominated label. The next training task must
reframe the label before a new promotion decision.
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
Open-Meteo archive weather, and GFZ's long-history F10.7/Kp file. It never
overwrites v1 or the canonical serving model. `cloud_cover` remains in the CSV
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
