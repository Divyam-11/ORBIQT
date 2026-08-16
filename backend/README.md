# OrbiQT backend

Run from this directory:

```powershell
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload
```

The default service uses `data/orbiqt.db` and seeds deterministic TLE and
ground-station snapshots, so the legacy demo works without external API keys.
Set `ORBIQT_LIVE_WEATHER=true` to enable Open-Meteo forecast reads and
`ORBIQT_DATABASE_PATH` to point at another SQLite file. Set
`ORBIQT_SNR_MODEL_DIR=data/models/d1_v1` to serve the three quantile heads
produced by the training command; if the artifact is missing, the runtime
stays on the physics bridge. OR-Tools and
APScheduler are optional at runtime; when installed they enable CP-SAT solves
and scheduled refresh/health jobs respectively.

The original `/satellites`, `/live-orbit`, `/live-orbit/stream`,
`/simulate-pass`, and `/simulate-test-pass` routes remain available.  The
capacity/planning API is under `/api`, including products, contacts, plans,
commitments, measured SNR, replay, calibration, and plan SSE.

## Dataset and scenario builds

The historical pairwise-ranker dataset is built separately from the D1
measured-data path. Its YAML configuration defines satellites, stations,
dates, link budgets, noise, and cache locations. The builder retrieves real
Celestrak TLEs and NOAA/Open-Meteo inputs, writes a versioned CSV plus
`manifest.json`, and marks any degraded weather join explicitly:

```powershell
python data_pipeline.py --config config/dataset.yaml
python train_xgboost.py --data data/datasets/historical_multi_target_v1/historical_training_data.csv
python evaluate_model.py --data data/datasets/historical_multi_target_v1/historical_training_data.csv
```

The ranker uses a chronological pass split, reports per-satellite metrics,
leave-one-satellite/station holdouts, and compares against elevation-only
ranking. `snr_db_physics` is retained for auditability but is intentionally
excluded from the model features.

The dataset path is explicit and reproducible.  D1 keeps raw bins in
`snr_observations` and writes five-degree segment rows plus a manifest.  The
physics path is a separate cold-start baseline; it is never mixed into the
measured residual dataset.

Physics pass generation uses a deterministic 70% NOAA APT / 20% Meteor-style /
10% ISS composition, while the default satellite holdout keeps ISS visible as
an explicit evaluation slice. Measured builds preserve their observed mix.

```powershell
python -m scripts.build_dataset --source measured --out data/datasets/d1_v1
python -m scripts.build_dataset --source measured --input tests/fixtures/satnogs/observation.json --out data/datasets/d1_fixture
python -m scripts.build_dataset --source physics --n-passes 500 --out data/datasets/d1_physics_v1
python -m scripts.build_capacity --input data/datasets/d1_v1 --out data/datasets/d2_v1
python -m scripts.build_scenarios --library standard --out data/scenarios
python -m app.ml.train_snr_residual data/datasets/d1_v1 data/models/d1_v1 --estimators 600
```

Every D1 build contains `segments.csv`, an optional `segments.parquet`, and
`manifest.json` with gate counts, coverage, split definitions, extraction
sources, and SHA-256.  The HTTP API can now run the same builds; jobs are
asynchronous because measured joins and model training can take a while:

```powershell
# Optional: fetch the last seven days of ISS observations first.
Invoke-RestMethod -Method Post http://localhost:8000/api/datasets/harvest `
  -ContentType 'application/json' -Body '{"norad_id":25544,"limit":25}'

# D1 measured build from the server database.
$job = Invoke-RestMethod -Method Post http://localhost:8000/api/datasets/build `
  -ContentType 'application/json' -Body '{"source":"measured","dataset_id":"d1_iss_v1"}'
$jobUrl = "http://localhost:8000$($job.poll)"
Invoke-RestMethod $jobUrl

# D1 physics cold-start build, then D2 capacity and D1 residual training.
$job = Invoke-RestMethod -Method Post http://localhost:8000/api/datasets/build `
  -ContentType 'application/json' -Body '{"source":"physics","dataset_id":"d1_physics_v1","n_passes":500}'
Invoke-RestMethod "http://localhost:8000$($job.poll)"
Invoke-RestMethod -Method Post http://localhost:8000/api/datasets/capacity `
  -ContentType 'application/json' -Body '{"input_dataset_id":"d1_physics_v1","output_dataset_id":"d2_physics_v1"}'
Invoke-RestMethod -Method Post http://localhost:8000/api/datasets/train `
  -ContentType 'application/json' -Body '{"input_dataset_id":"d1_iss_v1","model_id":"d1_iss_v1","estimators":600}'
```

The job can be polled at `GET /api/datasets/jobs/{job_id}`; completed
manifests are listed by `GET /api/datasets`.  The full interactive endpoint
catalogue is available at `/docs`.  Standard D3 scenario files can be written
through `POST /api/datasets/scenarios/build`.  The measured SNR path is
`POST /api/snr/harvest` (or the equivalent `/api/datasets/harvest` alias),
followed by `/api/satellite/{norad}/snr` and its history endpoint.
