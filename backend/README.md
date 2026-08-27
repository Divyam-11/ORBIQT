# OrbiQT backend

The backend is a small FastAPI service for satellite pass ranking. It uses a
deterministic link-budget calculation to build pass features and serves the
seven-feature XGBoost pairwise ranker saved in `sat_xai_ranker.json`.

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

The training dataset is
`data/datasets/historical_multi_target_v1/historical_training_data.csv`.
The model feature contract is intentionally small and shared by training and
serving:

```text
slant_range_km, elevation_deg, rain_rate_mmh, humidity,
cloud_cover, f107_flux, k_index
```

Rebuild the dataset, model, and evaluation report with:

```powershell
python data_pipeline.py --config config/dataset.yaml
python train_xgboost.py --data data/datasets/historical_multi_target_v1/historical_training_data.csv
python evaluate_model.py --data data/datasets/historical_multi_target_v1/historical_training_data.csv
```

The historical replay uses a chronological 80/20 pass split and the actual
ranker predictions. `snr_db_physics` remains in the CSV for auditability, but
it is not a model feature. Live simulation uses the same ranker when the
artifact loads and reports an explicit `physics-fallback` source otherwise.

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
