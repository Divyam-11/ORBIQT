# CPSS scheduling runtime

The `/cpss` page runs the trained CPSS policy live against the satellites
attached to an operator profile. This note covers what the runtime needs, how
the packaged artefacts are produced, and how to configure it.

## What it serves

A three-gate scheduling policy — semantic (`gS`), channel (`gC`), coordination
(`gN`) — whose product decides whether a satellite downlinks on a given step.
The served checkpoint is the published operating point (`lambda = 13`, `N = 10`).

Orbital state comes from the real elements of the profile's satellites,
propagated with skyfield. The observation contract the policy was trained
against is preserved exactly:

| Field | Shape | Contents |
|---|---|---|
| `image` | `[3, 64, 64]` | EuroSAT tile for the current orbital bin |
| `telemetry` | `[5]` | `[battery/B_max, eclipse, (elev+90)/180, x/7000, y/7000]` |
| `neighbor_messages` | `[K, 5]` | ISL messages from peers inside the link range |

`tests/test_cpss_fleet.py` pins that contract.

## Dependencies

`torch` and `torchvision` are required for the CPSS endpoints only. They are
imported lazily on first use, so the rest of the API starts and serves normally
without them; the page reports the missing runtime instead of failing the app.

Run the backend from an environment that carries them:

```bash
conda run -n satnet_v3 python -m uvicorn app.main:app --port 8017
```

Point the frontend at whichever port you choose via `frontend/.env.local`:

```bash
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8017
```

### macOS note

torch ships its own OpenMP runtime. When a BLAS-linked module (numpy, via
skyfield) is imported before torch, the process ends up with two OpenMP
runtimes and torch's thread pool can deadlock while loading weights. The
runtime pins the pool size before importing torch to avoid this; the size is
configurable through `cpss_torch_threads` and defaults to 1, which costs
nothing because each step batches one row per satellite.

## Packaged artefacts

| Path | Size | Produced by |
|---|---|---|
| `models/cpss_lambda13.pt` | 18 MB | Training run (`lambda_13/cpss_final.pt`) |
| `data/seeds/eurosat_bins.npz` | 3 MB | `scripts/distil_eurosat_bins.py` |
| `data/seeds/cpss_fleet.json` | 4 KB | `scripts/seed_cpss_fleet.py` |
| `data/seeds/mission_config.yaml` | 1 KB | Copied from the research tree |

### Regenerating the tile pack

The environment reads one EuroSAT tile per orbital bin, so the full 223 MB
dataset is unnecessary at serving time. The distiller rebuilds the grid with
the same loader, seed, and bin count used for the published results and keeps
only the tiles the grid actually selects — the served imagery is identical to
what the policy was evaluated against.

```bash
conda run -n satnet_v3 python -m scripts.distil_eurosat_bins \
  --simulation-dir /path/to/simulation --data-root /path/to/simulation/data
```

### Regenerating the fleet

Resolves a roster of real Earth-observation spacecraft against Celestrak and
writes the profile, its ground station, and a TLE snapshot per satellite. The
snapshot doubles as the offline fallback; the application seeds from it and a
live Celestrak refresh supersedes it.

```bash
conda run -n satnet_v3 python -m scripts.seed_cpss_fleet
```

Seeding is idempotent and never raises: a missing or unusable seed degrades the
CPSS page rather than preventing the API from starting.

## Endpoints

| Route | Purpose |
|---|---|
| `GET /api/cpss/status` | Warm-up phase, loaded parameters, run configuration |
| `POST /api/cpss/warmup` | Force the policy to load |
| `GET /api/cpss/profile` | Profile, fleet, and per-satellite element metadata |
| `POST /api/cpss/rollout` | Fixed-length run, returns the fleet report |
| `GET /api/cpss/stream` | SSE: `phase` → `started` → `frame`* → `report` |

## Configuration

Every runtime parameter is a `Settings` field with an environment override.
Defaults reproduce the published operating point.

| Variable | Default | Meaning |
|---|---|---|
| `ORBIQT_CPSS_CHECKPOINT_PATH` | `models/cpss_lambda13.pt` | Policy weights |
| `ORBIQT_CPSS_BINS_PATH` | `data/seeds/eurosat_bins.npz` | Distilled tile pack |
| `ORBIQT_CPSS_FLEET_SEED_PATH` | `data/seeds/cpss_fleet.json` | Fleet seed document |
| `ORBIQT_CPSS_PROFILE_ID` | `orbiqt-eo-fleet` | Profile the page runs against |
| `ORBIQT_CPSS_DEVICE` | `cpu` | torch device |
| `ORBIQT_CPSS_STEP_SECONDS` | `60` | Simulated seconds per decision |
| `ORBIQT_CPSS_STREAM_STEPS` | `720` | Steps in a streamed run |
| `ORBIQT_CPSS_STREAM_INTERVAL_S` | `0.25` | Pacing between streamed frames |
| `ORBIQT_CPSS_ISL_RANGE_KM` | `5000` | Coordination-gate link range |
| `ORBIQT_CPSS_GS_ELEVATION_DEG` | `5` | Minimum elevation for a downlink |
| `ORBIQT_CPSS_LAMBDA` | `13` | Energy-penalty coefficient (reported) |

## Metrics

Efficiency follows the published protocol: value-of-information is charged
against the energy the *scheduler controls* — the imager while sensing and the
transmitter while downlinking — not the always-on bus. This is what makes
always-sense baselines cost what they actually cost.

```
tx_energy_wh     = transmissions * P_tx  * dt/3600
imager_energy_wh = sense_count   * P_img * dt/3600
voi_per_joule    = total_voi / (tx_energy_wh + imager_energy_wh)
```

A tile counts as a priority opportunity when its value weight reaches the top
of the mission's configured scale and the ground station is visible.
