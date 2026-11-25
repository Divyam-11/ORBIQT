# First-run onboarding runbook

This guide takes a new developer from a fresh clone to a working local
OrbiQT application. Commands below use Windows PowerShell, with macOS/Linux
equivalents at the end. Prepared 30 October 2026 against the repository's
current source; this guide is not a claim that a new-machine install was tested.

## 1. What you will run

The separate [Coolify/Oracle deployment handoff](COOLIFY-ORACLE-DEPLOYMENT.md)
was prepared 25 November 2026. It covers production URLs, persistent storage,
and Coolify build settings; the commands here remain for local development.

| Component | Folder | Local address |
|---|---|---|
| Next.js frontend | `frontend/` | http://localhost:3001 |
| FastAPI backend | `backend/` | http://localhost:8000 |
| Interactive API documentation | Backend | http://localhost:8000/docs |

Keep two terminals open, one per service. Use `frontend/`, not the separate
`frontend2.0/` folder. No retraining or Docker installation is required for
the normal local setup.

The mission catalog supports ISS (25544) at IAAI/KMITL and SDGSAT-1 (49387)
at Miyun. A trained v2 XGBoost ranker is included. CPSS has its own packaged
checkpoint and loads its policy when first requested.

## 2. Install prerequisites

Install these on the new PC:

- Git.
- Python 3.12, with its Windows Python launcher. Use a project virtual
  environment rather than relying on an existing global/Conda installation.
- Node.js 22 and its bundled npm. The repository now declares this target in
  `frontend/.nvmrc` and `frontend/package.json`.
- A text editor, such as VS Code.

Open a new PowerShell window after installation:

```powershell
git --version
py -3.12 --version
node --version
npm --version
```

Each command should print a version. If a command is missing, fix its
installation/PATH before proceeding. If PowerShell blocks `npm.ps1`, use
`npm.cmd` in place of `npm` throughout this guide.

Internet is needed to install packages and acquire live TLEs/weather. On
first CPSS use, Torchvision may also download ResNet-18 weights. Allow room
for scientific Python packages, PyTorch, Node dependencies, and video assets.
A GPU is not required by the default CPU configuration.

## 3. Clone the repository

Choose a parent directory you can write to:

```powershell
git clone https://github.com/JDass05/capstone_sat_xai.git
cd capstone_sat_xai
git branch --show-current
git rev-parse --short HEAD
```

Use `main` unless the maintainer gives you another branch. If the repo is
private, authenticate with a GitHub account that has access. Record the commit
hash when reporting a setup problem.

All paths below are relative to this clone. They do not depend on the original
developer's `D:` drive or Conda environment.

## 4. Obtain the data absent from Git

The clone includes these serving assets:

```text
backend/sat_xai_ranker.json
backend/sat_xai_ranker.metadata.json
backend/config/dataset.yaml
backend/models/cpss_schema2.pt
backend/data/seeds/eurosat_bins.npz
backend/data/seeds/mission_config.yaml
backend/data/seeds/cpss_fleet.json
```

**The v2 historical dataset is not tracked.** Ask the maintainer for the
existing v2 dataset folder, preferably with its manifest, and place it here:

```text
backend/data/datasets/historical_multi_target_v2/
    historical_training_data.csv
    manifest.json
```

The recorded build contains 8,183 rows and 1,137 passes. Use the dataset that
matches the included model and mission catalog; do not substitute v1.

From the clone root, check required files:

```powershell
Test-Path backend/sat_xai_ranker.json
Test-Path backend/sat_xai_ranker.metadata.json
Test-Path backend/data/datasets/historical_multi_target_v2/historical_training_data.csv
Test-Path backend/models/cpss_schema2.pt
Test-Path backend/data/seeds/eurosat_bins.npz
```

Each should return `True` for complete functionality. Without the CSV, live
simulation can still run, but historical replay/validation that needs the
dataset returns `TRAINING_DATA_MISSING` (HTTP 503). You can start the services
while awaiting it, but onboarding is incomplete for those features.

An alternative is regeneration, described in section 13. Obtaining the
matching existing dataset is the normal first-run path.

## 5. Set up the backend Python environment

In **Terminal A**, starting at the clone root:

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

Keep this terminal in `backend/`. The explicit interpreter path means you
do not need virtual-environment activation or a PowerShell policy change.
It also prevents accidentally launching Uvicorn from a different Python install.

The direct backend dependencies, including the CPU Torch/Torchvision pair used
by CPSS, have exact pins in `requirements.txt`. Installation can take longer
than the rest of setup. Keep local installs in this project environment and do
not generate deployment dependencies from a global or Conda environment.

## 6. Create the two environment files

Real environment files are Git-ignored and must be created on each new PC. The
tracked `.env.example` files are production templates; do not copy their
production URLs unchanged into a local setup. Use your editor to create the
exact real filenames; avoid accidentally adding a `.txt` extension.

### Backend: `backend/.env`

While Terminal A is in `backend/`, this file is `.env` in that directory.
Start with:

```dotenv
ORBIQT_CORS_ORIGINS=http://localhost:3001
ORBIQT_BACKGROUND_REFRESH=true
ORBIQT_TLE_REFRESH_INTERVAL_HOURS=6
ORBIQT_BACKGROUND_WEATHER_HOURS=12
ORBIQT_LIVE_WEATHER=true
```

The following values are optional for normal live startup. Add actual values
only if using the associated feature; omit unused keys rather than entering
literal placeholder credentials:

| Variable | When needed |
|---|---|
| `GEMINI_API_KEY` | Optional Gemini narrative in Analytics |
| `GEMINI_MODEL` | Optional model override; default is configured in backend settings |
| `SPACETRACK_USER` | Historical dataset regeneration using Space-Track |
| `SPACETRACK_PASSWORD` | Historical dataset regeneration using Space-Track |

The live catalog uses CelesTrak; Space-Track credentials are not required just
to start live simulation. Without Gemini credentials, deterministic numerical
explanations remain available. Keep credentials server-side.

### Frontend: `frontend/.env.local`

Create this file in the frontend directory:

```dotenv
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
```

Do not add `/api` to the base URL: the client adds each route path itself.
Do not put keys/passwords in a `NEXT_PUBLIC_*` variable; it is exposed to the
browser. `frontend/.env.example` documents the production API URL; this local
`.env.local` value is intentionally different.

Backend settings load `backend/.env`. Next.js loads `frontend/.env.local`.
Restart the corresponding service after changing either file. A production
frontend also needs rebuilding when its public API URL changes.

## 7. Start the backend

In Terminal A, still in `backend/`:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Wait for `Application startup complete` and Uvicorn's listening address.
Leave the terminal running. Open http://localhost:8000/docs to confirm the
server is reachable. `/` and `/health` are not the application health endpoints;
a 404 there does not mean startup failed.

The background refresh begins on startup and may take time to complete its
first pass. Empty ingestion status objects immediately after startup are
possible. Provider timeouts may extend that wait; check the final payload.

## 8. Install and start the frontend

Open **Terminal B** at the clone root:

```powershell
cd frontend
npm ci
npm run dev -- --hostname 127.0.0.1 --port 3001
```

`npm ci` uses the checked-in lockfile. The development script automatically
copies Cesium assets into `public/cesium` before Next.js starts.

Wait for `Ready`, then open **http://localhost:3001**. Keep Terminal B running.
Use `localhost` consistently in the browser because backend CORS above allows
that exact frontend origin. If using `http://127.0.0.1:3001` instead, add it
to `ORBIQT_CORS_ORIGINS` and restart the backend.

## 9. Check readiness

Open a third PowerShell terminal for these read-only checks:

```powershell
Invoke-RestMethod http://localhost:8000/model-info | ConvertTo-Json -Depth 6
Invoke-RestMethod http://localhost:8000/satellites | ConvertTo-Json -Depth 6
Invoke-RestMethod http://localhost:8000/api/health/ingest | ConvertTo-Json -Depth 10
```

| Check | Expected result |
|---|---|
| `/model-info` | `status: loaded`, `model_version: xgboost-pairwise:sat_xai_ranker.json`, six features |
| `/satellites` | ISS (ZARYA) and SDGSAT-1; ideally `degraded: false` after provider refresh |
| `/api/health/ingest` | Scheduler enabled/running; after first tick, inspect TLE/weather/space-weather outcomes |

`200 OK` and `running: true` prove the service/scheduler is responding, not
that all inputs are live. Inspect each source, freshness, and degradation
value. `nominal_fallback` is not a live NOAA result. Cached TLEs may be valid,
stale, or expired depending on their element epochs.

If refresh has completed but TLEs remain degraded, inspect them:

```powershell
Invoke-RestMethod http://localhost:8000/api/tle/25544 | ConvertTo-Json -Depth 6
Invoke-RestMethod http://localhost:8000/api/tle/49387 | ConvertTo-Json -Depth 6
```

After resolving connectivity/provider errors, request one manual refresh:

```powershell
Invoke-RestMethod -Method Post http://localhost:8000/api/tle/refresh | ConvertTo-Json -Depth 8
```

Do not repeatedly hammer the refresh endpoint. Do not increase the 72-hour
expiry threshold to make an expired element set appear healthy.

## 10. Walk through the application

1. Open the homepage and use navigation to enter the simulator.
2. Select ISS. Confirm the catalog loads KMITL coordinates and 0.1458 GHz.
3. Apply and simulate. Allow the backend time to search for a pass and fetch
   inputs. Inspect the input provenance alongside results.
4. Select SDGSAT-1. Confirm Miyun and 8.212 GHz load, then simulate.
5. Open Analytics and inspect the rank contributions. Gemini text is optional;
   its absence should not remove the numerical explanation.
6. Open Validation/historical replay after installing the v2 CSV.
7. If using CPSS, open its scheduling view and allow the lazy policy warm-up
   and possible first-time ResNet weight download. Inspect its displayed state
   and backend logs if warm-up fails.

The ranker is v2, but its recorded nDCG remains slightly below an elevation-only
baseline. A loaded model is a setup check, not proof of improved ranking.
SDGSAT-1 bandwidth and some station/physics inputs are stated assumptions.

## 11. Stop and restart

Press `Ctrl+C` in Terminal B and Terminal A to stop the services.

On later days, dependencies do not need reinstalling unless they changed:

**Terminal A**, from the clone root:

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Terminal B**, from the clone root:

```powershell
cd frontend
npm run dev -- --hostname 127.0.0.1 --port 3001
```

The backend creates a local SQLite database and caches under `backend/data/`.
Keep these if you want local history/cache persistence; no separate database
server or manual database initialization is required for the default setup.

For a local production frontend instead of development mode, stop the dev
server first, then run from `frontend/`:

```powershell
npm run build
npm run start -- --hostname 127.0.0.1 --port 3001
```

## 12. Troubleshooting

| Symptom | What to check / action |
|---|---|
| `No module named uvicorn`, `sklearn` missing, or ranker falls back | Run through `.venv\Scripts\python.exe`; install requirements using that same interpreter. Check `/model-info` message. |
| NumPy/Torch DLL or binary incompatibility | Confirm you are in the new project environment. Record `pip freeze` and the traceback; avoid mixing global/Conda packages or arbitrary package downgrades. |
| Port 3001 or 8000 already in use | Find the owning process; stop only your own previous service or choose another port and update API URL/CORS accordingly. |
| `Analytics API URL is not configured` | Check `frontend/.env.local`, exact filename and variable, then restart Next.js. |
| Browser CORS error | Match the exact frontend origin in backend `.env`; restart backend. `localhost` and `127.0.0.1` are different origins. |
| Browser cannot reach backend | Confirm `/docs` opens and frontend API base URL has correct protocol/port and no extra `/api`. |
| `TLE_EXPIRED` / HTTP 409 | Check element epochs and refresh outcomes; restore provider access and obtain fresh elements. |
| `Degraded TLE data` | Read the backend health payload; roster size is intentionally two. Cache age/provider failure may be real. |
| `TRAINING_DATA_MISSING` / HTTP 503 | Install the matching v2 CSV in section 4 or configure `ORBIQT_DATASET_PATH` to its absolute path. |
| `NO_PASS_FOUND` | Read the API detail; a running server need not find a qualifying pass in every search window/configuration. |
| CPSS is loading or reports a download error | Allow warm-up; inspect network access for Torchvision weights and the checkpoint/seed files. See `backend/CPSS_SETUP.md`. |
| Cursor artwork missing | Referenced custom cursor PNGs are absent from Git in this snapshot; native cursors are the fallback. |
| Homepage videos/Cesium assets missing | Confirm `npm ci` and the predev asset-copy step succeeded; inspect browser network errors. |

To inspect occupied ports on Windows:

```powershell
netstat -ano | Select-String ':3001|:8000'
```

Record the PID and inspect it before terminating anything. Another project
may be using that port.

For a support handoff, provide the commit hash, OS, Node/Python versions,
interpreter path, startup error, and redacted health/model responses. Never
send the contents of your backend `.env` or credentials in logs/screenshots.

## 13. Optional: regenerate the historical dataset

Only use this if the matching dataset cannot be supplied or regeneration is
part of your work. This calls external archives and may take substantial time.
You need working Space-Track credentials in `backend/.env` and access to the
configured Open-Meteo/GFZ historical providers.

From `backend/`:

```powershell
.\.venv\Scripts\python.exe data_pipeline.py --config config/dataset.yaml
.\.venv\Scripts\python.exe t7_gate_check.py
```

Review the generated manifest and gates before treating the result as matching
the recorded dataset. Regeneration does not require retraining just to launch
the existing application. Changes to the catalog, physics, time window, or
target require a separate evaluation/model-compatibility decision; do not
overwrite the canonical model as an onboarding step.

## 14. macOS/Linux command equivalents

Use the same folders, environment-file contents, ports, npm commands, and
browser checks. Replace Windows Python setup/startup with:

```bash
cd backend
python3.12 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In another terminal, from the clone root:

```bash
cd frontend
npm ci
npm run dev -- --hostname 127.0.0.1 --port 3001
```

For endpoint inspection, use a browser or `curl`, for example:

```bash
curl --fail http://localhost:8000/model-info
curl --fail http://localhost:8000/api/health/ingest
```

These are command equivalents; this runbook does not establish that every
OS/CPU/dependency combination has been validated.

## Completion checklist

- [ ] Prerequisites available; repository cloned and commit recorded.
- [ ] Backend dependencies installed in the project `.venv`.
- [ ] Both environment files created with local URLs.
- [ ] Matching v2 dataset installed for historical features.
- [ ] Frontend loads at http://localhost:3001.
- [ ] Backend `/docs` responds and `/model-info` reports the ranker loaded.
- [ ] First background refresh completed; sources/freshness reviewed.
- [ ] ISS and SDGSAT-1 simulation paths exercised.
- [ ] Historical replay opens with the supplied data.
- [ ] CPSS warm-up exercised if that feature is required.
- [ ] Know how to stop and restart both services.

For implementation details, see the
[technical changes document](TECHNICAL-CHANGES-2026-08-27-to-2026-10-16.md).
For the historical decisions, see the
[dated change record](CHANGELOG-2026-08-27-to-2026-10-16.md).
