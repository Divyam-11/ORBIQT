# Coolify and Oracle deployment handoff

**Prepared:** 25 November 2026

**Scope:** Local deployment preparation only. Nothing in this guide claims a
deployment has been performed or verified on Oracle/Coolify.

This guide covers two GitHub-backed Coolify applications from the same
repository. It preserves the current ISS/SDGSAT-1 mission roster, canonical v2
ranker and CPSS assets. The recorded v2 nDCG margin against elevation sorting
is still negative overall (-0.0018126); do not describe it as outperforming
that baseline.

## Runtime targets and build strategy

Use **Nixpacks** as the Coolify Git build pack for both applications. In the
current Coolify documentation, Nixpacks remains supported and uses the
repository base directory and command overrides. Railpack is an alternative,
but is currently marked Beta and requires Docker Buildx on both the server and
Coolify helper. The frontend's `nixpacks.toml` selects Node 22 explicitly.
Confirm the build log uses the expected base directory,
language version and commands. If the installed Coolify version no longer
offers Nixpacks, validate its selected replacement with the same commands
before treating the image as deployment-ready.

| Application | Runtime target | Why it fits the checked requirements |
|---|---|---|
| Backend | CPython 3.12 | Torch 2.7.1 and Torchvision 0.22.1 are a matched pair that supports Python 3.12. CPU wheels are listed for Linux ARM64 and x86_64. |
| Frontend | Node.js 22 | The existing Next.js 16 package requires Node 20.9 or newer; Node 22 meets that minimum without a framework upgrade. |

Backend exact direct dependency versions are in `backend/requirements.txt`.
PyTorch is pinned to CPU wheels through the official CPU wheel index; the same
index provides the CPython 3.12 Linux ARM64 wheel pair. The Python packages are
not a universal, hash-locked transitive graph. Validate installation in the
actual Linux architecture before calling it verified. Those wheel artifacts
require glibc 2.28 or newer. Node 22 is pinned by `frontend/.nvmrc` and
`frontend/package.json`; the exact Node 22 patch comes from the build pack's
package archive, so confirm it in the Coolify build log.

References: [Next.js installation requirements](https://nextjs.org/docs/app/getting-started/installation),
[Torch and Torchvision version pairing](https://github.com/pytorch/vision/blob/main/README.md),
[official PyTorch CPU wheels](https://download.pytorch.org/whl/cpu/torch/),
[Coolify Nixpacks deployment](https://coolify.io/docs/applications/builds/nixpacks/deploy),
and [Coolify health checks](https://coolify.io/docs/applications/configuration/health-checks).

## Create the backend application

In Coolify, create a GitHub-backed **Web application** and select **Nixpacks**.
Use the repository and branch approved for the release.

| Setting | Value |
|---|---|
| Base directory | `/backend` |
| Internal port | `8000` |
| Install command | `python -m pip install -r requirements.txt` |
| Build command | Leave empty |
| Start command | `python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1` |
| Replicas | `1` |

The application version file `backend/.python-version` selects Python 3.12.
`requirements.txt` includes the official PyTorch CPU wheel index and exact
versions for the direct backend dependencies. Do not add credentials to the
build command. Set backend secrets as runtime variables in Coolify.

Add these runtime variables using the names and example values in
[`backend/.env.example`](../backend/.env.example). Replace the example domain
with the production frontend origin:

```text
ORBIQT_DATABASE_PATH=/persistent/orbiqt.db
ORBIQT_TLE_CACHE_DIR=/persistent/tle_cache
ORBIQT_SPACE_WEATHER_CACHE_DIR=/persistent/space_weather_cache
ORBIQT_CORS_ORIGINS=https://app.example.com
ORBIQT_BACKGROUND_REFRESH=true
ORBIQT_TLE_REFRESH_INTERVAL_HOURS=6
ORBIQT_BACKGROUND_WEATHER_HOURS=12
ORBIQT_LIVE_WEATHER=true
```

`https://app.example.com` is an example. Set the CORS origin to the exact
frontend origin, with no trailing slash. CORS controls which browser origins
may read responses; it does not authenticate API callers.

Optional runtime variables:

- `GEMINI_API_KEY` enables optional narrative generation. Keep it only in the
  backend's Coolify runtime environment.
- `GEMINI_MODEL` optionally selects the narrative model; the application has
  a default when it is omitted.
- `SPACETRACK_USER` and `SPACETRACK_PASSWORD` are needed only when an operator
  deliberately regenerates the historical dataset. They are not needed to
  serve the included model or get live catalog TLEs from CelesTrak.

The current roster, model and dataset paths are already configured for the
serving application. Live TLE/weather/space-weather refresh starts in the
application lifespan and repeats every six hours by default. Refresh execution
does not prove fresh provider data; review `/api/health/ingest` and its
per-input provenance. Historical dataset generation, model training and model
promotion do not run automatically.

## Create the frontend application

Create a second GitHub-backed **Web application** with Nixpacks, using the
same repository and branch.

| Setting | Value |
|---|---|
| Base directory | `/frontend` |
| Internal port | `3000` |
| Install command | Leave empty to use `nixpacks.toml`, or use `node --version && npm ci --include=dev` |
| Build command | `npm run build` |
| Start command | `npm run start -- --hostname 0.0.0.0 --port 3000` |

`frontend/.nvmrc` selects Node 22, and `package.json` declares the same major
range. The existing `package-lock.json` remains the npm dependency lock; do not
upgrade Next.js or regenerate dependencies as part of deployment setup.

Set `NEXT_PUBLIC_API_BASE_URL=https://api.example.com` in Coolify and mark it
**available during build**. `NEXT_PUBLIC_*` values are compiled into browser
code and are public; never put a secret or API key in one. The URL must be the
browser-reachable backend HTTPS origin and must not end in `/api`. Changing it
requires a frontend rebuild. The local development counterpart remains
`http://localhost:8000`; use `frontend/.env.local` for local development and
the tracked production template `frontend/.env.example` for deployment
reference.

### Firebase sign-in and My Missions

Use the same Git branch for both Coolify applications. Copy the seven
`NEXT_PUBLIC_FIREBASE_*` values from your local `frontend/.env.local` into the
frontend's Coolify environment, using `frontend/.env.example` for the names.
Make them available during the build alongside `NEXT_PUBLIC_API_BASE_URL`.
Rebuild the frontend after changing these values.

In the Firebase project for that Web App, enable Google sign-in and add the
deployed frontend hostname under **Authentication → Settings → Authorized
domains**. Enter the hostname without the scheme or path.

For saved presets, enable the default Cloud Firestore database and publish
the repository's [`firestore.rules`](../firestore.rules) in the Firebase
console. If the project has existing rules, integrate the ORBIQT rule into
that policy and check for broader rules that grant access to the same path.
After deployment, sign in, save a preset in **My Missions**, reload it, and
open it in the simulator. The simulator and backend do not require Firestore
to run.

Use these example production domains until the real domains are selected:

- Frontend: `https://app.example.com`
- Backend: `https://api.example.com`

Coolify's proxy should route HTTPS on public ports 443 (and HTTP on 80 for
redirect/certificate handling) to the internal application ports. Do not add a
host mapping for backend port 8000; in particular, do not map it over
Coolify's dashboard port. The browser calls the public backend domain, not a
container address or Oracle IP with an internal port.

## Persistent data and the historical CSV

The ORBIQT repository includes the matching v2 CSV and manifest at the
application's default dataset path. Leave `ORBIQT_DATASET_PATH` unset to use
the bundled release. In Coolify, use the GitHub source authorized for the
private `Divyam-11/ORBIQT` repository. Deploy the `main` branch for both apps.

### Dashboard-only setup

In the backend application, open **Persistent Storage → Add → Volume Mount**.
Use a named volume and set the destination to `/persistent`. Leave the host
source path blank. Save before the first backend deployment. Keep the runtime
paths in the backend environment block above.

If you deliberately configure an external dataset override, open **Files**
after the backend starts. In
`/persistent`, create `datasets`, then create `historical_multi_target_v2`
inside it. Upload `historical_training_data.csv` and `manifest.json` from the
matching v2 dataset on your PC into that folder. Live serving can start before
the upload. Historical replay becomes available once the CSV is in place.

Use the backend's **Terminal** tab in Coolify to check the bundled files and
the serving configuration from the application directory:

```bash
sha256sum data/datasets/historical_multi_target_v2/historical_training_data.csv
python scripts/check_deployment.py --require-historical
```

The Files tab requires a running container and appropriate team permissions.
If it is missing, check the installed Coolify version and your role.
[Coolify file browser](https://coolify.io/docs/core/container-file-browser) and
[volume mounts](https://coolify.io/docs/core/persistent-storage/storage-mounts/volume-mounts).

### Alternative for a server with an existing dataset directory

If a host directory has already been provisioned, add one **Directory Mount**
to the backend instead of the named volume:

| Oracle host | Backend container |
|---|---|
| `/srv/orbiqt` | `/persistent` |

The database and runtime caches use `/persistent`. The model artifact and metadata are tracked at
`backend/sat_xai_ranker.json` and `backend/sat_xai_ranker.metadata.json`. The
historical CSV is bundled with ORBIQT. For an external dataset override,
copy the exact matching v2 CSV and manifest to:

```text
/srv/orbiqt/datasets/historical_multi_target_v2/historical_training_data.csv
/srv/orbiqt/datasets/historical_multi_target_v2/manifest.json
```

Its setting inside the container is:

```text
ORBIQT_DATASET_PATH=/persistent/datasets/historical_multi_target_v2/historical_training_data.csv
```

The expected dataset is `historical-dataset-v2` from 2026-02-01 through
2026-08-20, with **8,183 rows and 1,137 passes**. Its roster is ISS NORAD
25544 at `kmitl` (2,510 rows, 418 passes) and SDGSAT-1 NORAD 49387 at `miyun`
(5,673 rows, 719 passes). The available manifest records SHA-256
`f78561661f9b7831d9ead71157b75d8b286300fbcd4a2f05907979be00f6b476`; this
value was recomputed from the CSV present in this workspace and matches that
manifest. For any separately supplied file, verify that exact file rather
than copying a checksum from this guide:

```bash
sha256sum /srv/orbiqt/datasets/historical_multi_target_v2/historical_training_data.csv
```

On Windows PowerShell, use:

```powershell
Get-FileHash backend\data\datasets\historical_multi_target_v2\historical_training_data.csv -Algorithm SHA256
```

Compare the result with the supplied `manifest.json` `output_sha256` (or
`output.sha256`) and the v2 roster/version. If the CSV is missing, historical
replay returns an unavailable response while live simulation and other live
features may continue. New model or dataset versions require a deliberate,
coordinated release of the artifact, metadata, CSV and manifest. Do not replace
only one part of that set.

The mount must not replace `/backend`, `/backend/data`, or
`/backend/data/seeds`. In particular, leave the packaged CPSS checkpoint and
seed files visible in the image. Mounting `/srv/orbiqt` at `/persistent` keeps
the mutable directory separate from the tracked CPSS assets.

### Directory ownership and permissions

Create a restricted host directory; do not use mode `777`:

```bash
sudo install -d -m 0750 \
  /srv/orbiqt \
  /srv/orbiqt/datasets/historical_multi_target_v2 \
  /srv/orbiqt/tle_cache \
  /srv/orbiqt/space_weather_cache
```

Determine the user and group that the built container actually runs as using
Coolify's application terminal (`id -u; id -g`) or the built image's configured
user. Give that UID/GID ownership of `/srv/orbiqt`, then keep directories at
`0750` and the CSV/manifest readable by that user (for example `0640`). Do not
assume a UID and do not use `chmod 777`. The directory mount is local to this
Oracle server, and persistence is not a backup. See [Coolify persistent
storage](https://coolify.io/docs/applications/configuration/persistent-storage)
for mount behavior and permission requirements.

## Health checks and post-deploy verification

Prefer a **CMD** health check using the Python command below. If configuring
an HTTP check, first confirm the image contains `curl` or `wget`:

| Field | Value |
|---|---|
| Type | HTTP |
| Scheme | `http` |
| Host | `127.0.0.1` |
| Port | `8000` |
| Method | `GET` |
| Path | `/health/ready` |
| Expected code | `200` |
| Interval / timeout / retries / start period | `30s / 5s / 3 / 60s` |

Python is present in the backend image. Use this command for the CMD check:

```bash
python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=4)"
```

`/health/live` confirms the HTTP app can answer. `/health/ready` checks the
local database and already-loaded ranker; it does not make provider calls,
reload the model, or wait for CPSS. The historical CSV is reported separately
and is not required for general live readiness. A provider outage can therefore
coexist with HTTP readiness; inspect `/api/health/ingest`, which distinguishes
refresh execution from source quality, cache provenance and nominal fallback.

After the deployment is private or access-controlled, verify:

1. `https://api.example.com/health/live` returns 200 with `{"status":"live"}`.
2. `https://api.example.com/health/ready` returns 200 and reports the database
   and ranker as available.
3. `https://api.example.com/model-info` reports the canonical v2 ranker loaded.
4. `https://api.example.com/api/health/ingest` reports each input's last
   outcome. Check `source`, TLE `freshness`, `degraded`, and space-weather
   `input_quality`; `nominal_fallback` is not successful live NOAA ingestion.
5. The browser can load the frontend and call the backend with the exact CORS
   origin configured above.
6. The live orbit event stream works through the proxy:

   ```bash
   curl -N 'https://api.example.com/live-orbit/stream?satellite_name=ISS%20%28ZARYA%29'
   ```

7. After the CPSS warm-up described below, its event stream works through the
   proxy:

   ```bash
   curl -N --max-time 120 'https://api.example.com/api/cpss/stream?steps=2&interval=0'
   ```

For both SSE streams, confirm events arrive progressively rather than after
the request completes. The proxy must preserve `text/event-stream`, avoid
response buffering, and allow a long-running connection. The orbit endpoint
emits heartbeats; CPSS emits warm-up/progress events. Test from the public HTTPS
domains, not by publishing a backend host port.

### Initial CPSS warm-up and network access

CPSS is deliberately lazy-loaded and does not participate in readiness. Its
first use may take time and Torchvision may download the ResNet-18 weights it
uses. Allow outbound access and watch the CPSS status/stream for its warm-up
phase. The packaged checkpoint and seed assets are local; the first backbone
download may be stored in the replaceable container cache and repeated after a
redeploy. No CPSS source, policy, checkpoint or seed asset was changed for this
guide.

After deployment, verify outbound access **from the backend container** to the
configured live providers: CelesTrak, Open-Meteo and NOAA SWPC. This example
reports only host names and HTTP status codes:

```bash
python - <<'PY'
import requests

checks = {
    "celestrak": "https://celestrak.org/NORAD/elements/gp.php?CATNR=25544&FORMAT=tle",
    "open-meteo": "https://api.open-meteo.com/v1/forecast?latitude=13.73&longitude=100.78&hourly=rain&forecast_days=1",
    "noaa-swpc": "https://services.swpc.noaa.gov/json/f107_cm_flux.json",
}
for name, url in checks.items():
    try:
        response = requests.get(url, timeout=15)
        print(f"{name}: HTTP {response.status_code}")
    except requests.RequestException as error:
        print(f"{name}: {type(error).__name__}")
PY
```

Historical generation uses separate sources and Space-Track credentials. These
are not checks needed for normal live serving.

## Oracle architecture and resource checks

Before calling deployment architecture-verified, run on the Oracle host:

```bash
uname -m
```

`aarch64` means Linux ARM64; `x86_64` means Linux x86_64. Confirm that the
Coolify build and resulting container use that same target architecture. This
workspace is Windows, so the Linux/ARM64 package installation, app startup and
CPSS runtime have not been validated here. If the server is ARM64, do a clean
install from `backend/requirements.txt`, run the preflight and focused runtime
checks inside an ARM64 Linux build/container, and verify the CPU Torch and
Torchvision imports before calling it verified.

The Oracle server is reported as 4 cores and 24 GB RAM. Start with the single
backend worker and replica above. Keep the frontend on one instance initially.
The model is loaded once per backend process; SQLite is a single-process
serving store and the current input refresher is lifespan-managed. Reassess
concurrency only with a deliberate architecture change.

## Public access boundary

The API currently has no general authentication. Do not expose it publicly
without an agreed access-control approach, such as a private demo gateway or a
separately scoped application-authentication task. CORS is not authentication,
and a static key in browser code is not secret. Do not add a login flow or
change the CPSS API as part of this deployment setup.

## Backups, restores and rollbacks

- Back up SQLite with its database-aware online backup API while it is active,
  or stop backend writes before copying the database. A persistent mount alone
  is not a backup. Keep a copy off the Oracle host and test restoration.
- Back up the supplied CSV and its manifest together. Preserve the exact
  version/checksum required by the model. Live TLE and space-weather caches can
  be reacquired, but cached inputs may be stale; retain them only if operational
  continuity requires it.
- Keep CPSS checkpoint/seed files and the ranker artifact/metadata in the code
  release. The v2 CSV ships with the ORBIQT release unless an explicit override is configured.
- A **code rollback** means redeploying a known Git commit. It does not restore
  files under `/persistent`. A **data restore** means stopping writes and
  restoring the selected SQLite backup, matching historical CSV/manifest and
  any cache data intentionally retained. Record the code commit and data
  version/checksum together for a release.
- Coordinate any future model/dataset change as one deliberate release. Do not
  let a new model consume an unverified old CSV or vice versa.

The live refresh job is automatic after startup. Dataset regeneration,
historical data growth, retraining and model promotion are not automatic.

## Local preflight command

From `backend/`, run the non-destructive deployment preflight before building:

```bash
python scripts/check_deployment.py
python scripts/check_deployment.py --require-historical
```

The default command warns if the historical CSV is absent and checks the
catalog, ranker contracts, database path, configured caches and packaged CPSS
files without loading the CPSS policy or contacting providers. It opens an
existing database read-only and briefly creates then removes temporary files
to verify write access to database/cache directories. Use
`--require-historical` when preparing a release that includes historical
replay. It returns nonzero for a missing or invalid CSV, or any other failed
required check.

For local development startup, use the
[first-run runbook](FIRST-RUN-RUNBOOK.md); it keeps local URLs distinct from the
production examples above. This deployment-preparation work is separate from
the historical changes dated August–October 2026.
