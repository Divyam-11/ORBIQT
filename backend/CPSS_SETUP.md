# CPSS scheduling runtime

The `/cpss` page runs the trained CPSS policy live against the satellites
attached to an operator profile. This note covers what the runtime needs, how
the packaged artefacts are produced, and how to configure it.

## What it serves

A three-gate scheduling policy — semantic (`gS`), channel (`gC`), coordination
(`gN`) — whose product decides whether a satellite downlinks on a given step.
The served checkpoint is `models/cpss_schema2.pt`, the **corrected** operating
point (`lambda = 13`, schema 2, 50 epochs).

### Why the checkpoint changed

The previous checkpoint was served against an environment that could not
support two of its own gates, and both were measured to be constants:

* the environment fixed the codec SNR at 5 dB independently of geometry, so
  decode success was statistically independent of elevation. There was no
  channel factor to learn, and a constant is what `gC` learned;
* target identity was longitude-only (`nadir_angle = (lon+180)%360`), so two
  satellites over the same meridian in opposite hemispheres shared a target
  while imaging places ~13,000 km apart. Every duplicate statistic taken under
  it was contaminated.

Across 3,000 agent-steps neither gate ever crossed 0.5. Together they moved the
transmit logit by 5.2e-4 over an entire run, and forcing either from 0 to 1
changed **2 decisions in 2,500**. The corrected checkpoint and the environment
in `app/services/cpss/environment.py` fix the cause, not the symptom.

### What schema 2 requires

| area | contract |
|---|---|
| decision rule | `a_tx = m(x) · 1[log gS + log gC + log gN > log tau]`, with visibility `m(x)` an explicit physical constraint outside the factorization |
| channel | SNR from the S-band link budget at the current elevation; a Rayleigh draw decides whether the instantaneous SNR clears the modem threshold |
| tasking | a finite population of Earth-observation requests with footprints, deadlines, priorities and delivery quotas — a capture only counts when it serves an outstanding request |
| target identity | 2D equal-area cells, 111–120 km at every latitude |
| ISL packet | 14 fields, built by the *environment* from state the sender legitimately holds — the policy consumes its own packet rather than inventing one |
| `gN` | the **analytic** marginal-value rule, not the learned gate (see below) |

The runtime reads `schema_version` off the checkpoint and refuses to load a
schema-1 policy, which expects a 5-field message and cannot read the corrected
observation. `tests/test_cpss_fleet.py` pins the whole contract, including the
ISL field order.

### The observation

| Field | Shape | Contents |
|---|---|---|
| `image` | `[3, 64, 64]` | EuroSAT tile for the current orbital bin |
| `telemetry` | `[5]` | `[battery/B_max, eclipse, (elev+90)/180, x/7000, y/7000]` |
| `neighbor_messages` | `[K, 14]` | ISL packets heard from peers inside the link range |
| `own_message` | `[14]` | this satellite's own outgoing packet |

Packet fields, in order: `valid, target_sin, target_cos, target_band,
target_cell, target_window, request_id, packet_age, tx_intent, message_age,
semantic_score, channel_score, battery, delivery_age`.

## Why `gN` reads 1.0 most of the time

It is not frozen, and it is not the learned gate.

The checkpoint carries `gn_source = "analytic"`. During training the
coordination gate was bypassed: the deployed factor is
`marginal_value(belief, peer_rank)` — P(this transmission adds ground value the
team does not already have), computed from the satellite's acknowledgement
history and the packets it received. It is as decentralised as the gate it
replaces, so the runtime honours it via `coord_override` rather than running a
head that was never optimised.

That rule returns the transmit prior, 1.0, when the satellite holds no belief
about the request. **That is the correct answer, not a stuck value**: nothing it
knows says the work is already done. It falls below 1.0 only when the satellite
believes enough peers will serve the request first — `rank >= remaining` —
mixed toward the prior by how much the evidence deserves to be trusted.

It reads 1.0 most of the time because sender election is *structurally rare* at
natural workload, which the opportunity audit measured rather than assumed:
roughly 7–25 actionable conflict groups per 4,000-step episode against ~17,000
candidate decisions, under 0.15%. About two thirds of apparent contention is not
contention at all — it is satellites holding acquisitions for requests that are
already satisfied.

Counter-intuitively, **more ground stations makes it rarer**: actionable groups
fell from 6.33 to 1.67 per 1,000 steps when the segment doubled from three
stations to six, because more throughput closes requests sooner and widely
separated stations spread the contenders apart.

To see `gN` bind, run the congested arm, which raises the sensor swath, clusters
demand, tightens deadlines and lengthens the ISL range while leaving target
identity and the policy untouched:

```bash
conda run -n satnet_v3 python -m scripts.cpss_gate_check --steps 720 --stress
```

## Checking that the gates are live

`scripts/cpss_gate_check.py` runs the policy over the profile's fleet and
reports, per gate, the spread, the observed range, the open rate, and how many
transmit decisions flip when the gate is forced to 1.0. The last of these is
the only measurement that settles it: a gate with zero counterfactual flips is
not participating, whatever its distribution looks like.

```bash
conda run -n satnet_v3 python -m scripts.cpss_gate_check --steps 720 \
    --output results/gate_check.json
```

The same figures travel on every stream frame and in the run report under
`totals.gate_activity`, and the `/cpss` page renders them.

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

## The ground segment

A profile owns a *list* of stations, not one site. A satellite's elevation is
the best elevation to any of them, and the station it is actually talking to
keeps its own delivery ledger; stations reconcile over terrestrial backhaul
after `cpss_gs_sync_delay_steps`. Two stations therefore disagree for a while,
which is what a real ground segment costs and is exactly the belief error the
coordination factor has to survive.

Stations live in `profile_stations`, seeded from the `stations` array of the
fleet seed document. A profile with no station rows falls back to the single
site on the profile itself, so seeds written before the segment became a list
still schedule.

## Packaged artefacts

| Path | Size | Produced by |
|---|---|---|
| `models/cpss_schema2.pt` | 4.8 MB | Corrected training run (`lambda_13`, schema 2, 50 epochs) |
| `models/cpss_lambda13.pt` | 18 MB | Superseded schema-1 checkpoint; the runtime refuses it |
| `data/seeds/eurosat_bins.npz` | 3 MB | `scripts/distil_eurosat_bins.py` |
| `data/seeds/cpss_fleet.json` | 4 KB | `scripts/seed_cpss_fleet.py` |
| `data/seeds/mission_config.yaml` | 1 KB | Copied from the research tree |

The policy modules themselves are vendored under `app/services/cpss/vendor/`
from the `cpss-corrected` branch of the research tree, so the served policy and
the trained one cannot drift apart on architecture or on message layout.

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
writes the profile, its ground segment, and a TLE snapshot per satellite. The
snapshot doubles as the offline fallback; the application seeds from it and a
live Celestrak refresh supersedes it.

```bash
conda run -n satnet_v3 python -m scripts.seed_cpss_fleet
```

Pass `--stations name:lat:lon:elevation_m,...` to change the ground segment.
Seeding is idempotent and never raises: a missing or unusable seed degrades the
CPSS page rather than preventing the API from starting.

## Endpoints

| Route | Purpose |
|---|---|
| `GET /api/cpss/status` | Warm-up phase, loaded parameters, checkpoint contract, run configuration |
| `POST /api/cpss/warmup` | Force the policy to load |
| `GET /api/cpss/profile` | Profile, ground segment, fleet, and per-satellite element metadata |
| `POST /api/cpss/rollout` | Fixed-length run, returns the fleet report |
| `GET /api/cpss/stream` | SSE: `phase` → `started` → `frame`* → `report` |

## Configuration

Every runtime parameter is a `Settings` field with an environment override.
Defaults reproduce the corrected operating point.

| Variable | Default | Meaning |
|---|---|---|
| `ORBIQT_CPSS_CHECKPOINT_PATH` | `models/cpss_schema2.pt` | Policy weights |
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
| `ORBIQT_CPSS_LINK_BANDWIDTH_HZ` | `1e7` | Channel bandwidth in the link budget |
| `ORBIQT_CPSS_DECODE_SNR_DB` | `3.0` | Modem decode threshold |
| `ORBIQT_CPSS_GS_SYNC_DELAY_STEPS` | `30` | Terrestrial backhaul delay between stations |
| `ORBIQT_CPSS_NOVELTY_HISTORY_STEPS` | `60` | Window inside which a re-delivery is redundant |
| `ORBIQT_CPSS_DEMAND_REQUESTS` | `800` | Active Earth-observation requests |
| `ORBIQT_CPSS_DEMAND_FOOTPRINT_DEG` | `2.0` | Angular radius a sensor must fall inside |
| `ORBIQT_CPSS_DEMAND_CLUSTER_FRACTION` | `0.5` | Share of requests drawn near an existing one |
| `ORBIQT_CPSS_DEMAND_CLUSTER_SIGMA_DEG` | `6.0` | Spread of a demand cluster |
| `ORBIQT_CPSS_DEMAND_DEADLINE_MIN_STEPS` | `120` | Shortest request deadline |
| `ORBIQT_CPSS_DEMAND_DEADLINE_MAX_STEPS` | `600` | Longest request deadline |
| `ORBIQT_CPSS_SEED` | `0` | Channel and demand streams |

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
of the mission's configured scale and a ground station is visible.

A downlink is credited only when the frame **decodes**. A transmission lost to
Rayleigh fading is consumed, its energy spent, and the request left
outstanding, so `decode_rate` is reported alongside the delivery counts rather
than folded into them.

### A note on the real fleet's link budget

The policy was trained on a Walker shell at 500 km. The seeded roster flies
higher — Landsat at 705 km, Sentinel-2 at 786, Sentinel-3 at 815 — and each
satellite's slant range is taken from its own propagated altitude, so it pays
the real path loss. At 10 MHz that costs 1.4–2 dB against the training
distribution and pushes the observed decode rate well below what the published
tables report. It is a genuine domain shift, not a defect; narrow
`ORBIQT_CPSS_LINK_BANDWIDTH_HZ` toward the 1 MHz reference budget if you want
the served fleet to sit where the policy was trained.
