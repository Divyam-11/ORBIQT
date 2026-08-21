# OrbiQT code guide

OrbiQT is a physics-driven satellite pass simulator with one learned decision
layer: the XGBoost pairwise ranker. The runtime lives under `backend/app/` and
the frontend talks to it through the small client in
`frontend/src/lib/api/client.ts`.

## Runtime flow

```text
FastAPI app
  -> AppServices (settings, SQLite, TLE store, weather, pairwise ranker)
  -> legacy pass/orbit adapters
  -> canonical link-budget physics
  -> seven-feature ranker
  -> pass response with rank scores and provenance
```

`app/services/container.py` loads `sat_xai_ranker.json` once at startup. The
loader checks both the metadata file and the saved booster against the feature
contract in `app/services/ranker.py`. If loading fails, live simulation uses a
documented physics fallback and returns `model_version: physics-fallback` and
`snr_source: physics_fallback`.

The historical replay reads
`backend/data/datasets/historical_multi_target_v1/historical_training_data.csv`,
selects the chronological final 20% as the blind-test set, and predicts each
row with the same loaded ranker. It never uses the measured `snr_db` as the
prediction.

## Active API

The application intentionally exposes only the following areas:

- `/satellites`, `/live-orbit`, `/live-orbit/stream`
- `/simulate-pass`, `/simulate-test-pass`, `/model-info`
- `/api/satellites/search`, `/api/tle/{norad}`, `/api/stations`
- `/api/analyze`, `/api/explain`, `/api/explain-narrative`
- `/api/inference/history`, `/api/inference/backfill`
- `/api/stream/position`

The frontend pages are Home, Tracker, Analytics, Simulator, Payloads, AI Logs,
and Validation. The old product, plan, commitment, calibration, measured-SNR,
CP-SAT, and multi-model residual stack is not part of this runtime.

## Training workflow

```powershell
cd backend
python data_pipeline.py --config config/dataset.yaml
python train_xgboost.py --data data/datasets/historical_multi_target_v1/historical_training_data.csv
python evaluate_model.py --data data/datasets/historical_multi_target_v1/historical_training_data.csv
```

Training and serving import the same `FEATURES` tuple. Model metrics and split
metadata are served by `GET /model-info`; the Validation page consumes that
endpoint rather than embedding a second set of numbers.
