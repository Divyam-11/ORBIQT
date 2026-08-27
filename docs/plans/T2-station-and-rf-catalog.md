# T2 — Station and RF catalog as one source

**Blocks:** T2B, T4, T5. **Estimate:** 5 hours. **Research:** R5 — **answered**.

## Goal

Delete three duplicated definitions of "where the stations are and what the
radio looks like", and replace them with one served from `config/dataset.yaml`
via `app.ingest.catalog` (built in T1).

This task fixes the **largest single numeric error in the product**: selecting
ISS in the UI computes a 12 GHz Ku-band link budget for a 145.8 MHz VHF
spacecraft — roughly **38 dB of free-space path loss error**, far larger than
any weather term.

It also swaps the roster to ISS + SDGSAT-1 (R0), which is why it blocks T2B.

## The three duplicates being removed

| Location | What it duplicates |
|---|---|
| `backend/app/api/legacy.py:92` | hardcoded Patiala/Bengaluru list inside the route handler |
| `backend/app/config.py:32-40` (`LinkBudgetConfig` defaults) | one global lat/lon/freq/EIRP/G-T for all satellites |
| `frontend/src/lib/mission/config.ts:4` (`DEFAULT_MISSION_CONFIG`) | the same numbers again, in TypeScript |

`backend/config/dataset.yaml` is the survivor — but its **contents** change too,
because the roster changed.

---

## Step 1 — Replace the catalog contents

Per R5, **G/T moves from the satellite to the station** — it is a property of
the receiving antenna and its band, not of the spacecraft. Rewrite the
`stations:` and `satellites:` blocks of `backend/config/dataset.yaml`:

```yaml
stations:
  - id: kmitl
    name: "IAAI / KMITL, Thailand"
    lat: 13.7276519
    lon: 100.7768016
    elevation_m: 7.0            # supplied terrain estimate, not a surveyed antenna height
    min_elevation_deg: 10.0
    g_t_dbk: -17.07             # VHF receive chain
    polarization_loss_db: 3.0
    source: "https://www.mdpi.com/2226-4310/12/2/105"
    accuracy_note: "institution location, not the verified antenna position"

  - id: miyun
    name: "Miyun, China"
    lat: 40.4
    lon: 116.8
    elevation_m: 109.0
    min_elevation_deg: 5.0
    g_t_dbk: 35.0               # X-band receive chain
    polarization_loss_db: 0.5
    source: "https://www.cjss.ac.cn/cn/article/doi/10.11728/cjss2025.06.2024-0083"
    accuracy_note: "rounded research-model coordinates"

satellites:
  - name: "ISS (ZARYA)"
    norad_id: 25544
    station_id: kmitl           # NEW — each satellite has one receiving station
    freq_ghz: 0.1458            # 145.800 MHz, ARISS VHF FM voice
    eirp_dbw: 14.0
    bandwidth_hz: 10000
    modulation: "FM"
    coding: null
    analog_voice: true          # NEW — see step 6
    source: "https://www.mdpi.com/2226-4310/12/2/105"

  - name: "SDGSAT-1"
    norad_id: 49387
    station_id: miyun
    freq_ghz: 8.212             # 8212 MHz X-band science downlink
    eirp_dbw: 28.0
    bandwidth_hz: 370000000
    bandwidth_assumption: >-
      Occupied-bandwidth proxy for receiver noise bandwidth. Assumes 810 Mbps
      information rate per polarization channel and 0.20 roll-off. NEITHER
      ASSUMPTION IS VERIFIED. SNR derived from this value is assumption-based.
    modulation: "8PSK"
    coding: "LDPC-7/8"
    analog_voice: false
    eirp_experimental_dbw: 28.2   # supporting metadata only — NOT used in the link budget
    source: "https://onlinelibrary.wiley.com/doi/10.1155/mmce/6652786"
```

Add the new fields to `StationConfig` and `SatelliteConfig` in
`app/ingest/catalog.py` and to their validation. `g_t_dbk`,
`polarization_loss_db` and `station_id` are **required**; give them the
required-with-clear-error treatment the other numeric fields already get
(`_as_float` raises a useful message). `source` is required too — an uncited
RF number is the bug this task exists to remove.

`bandwidth_assumption`, when present, must be **carried through to the API
response** (T6), not just stored. Rule 7 in the index.

**Consequence to record, not to act on yet:** every RF column in the training
CSV just changed, so the v1 dataset and model no longer describe this mission.
That is F7. Handling is step 7 below; regeneration is T7, which now runs
immediately after T2B.

## Step 2 — Add a catalog service

Create `backend/app/services/catalog.py`:

```python
class CatalogService:
    """Stations and per-satellite RF parameters, loaded once from YAML."""

    def __init__(self, config_path: str) -> None: ...

    def stations(self) -> list[StationConfig]: ...
    def station(self, station_id: str) -> StationConfig: ...   # KeyError with suggestions
    def satellites(self) -> list[SatelliteConfig]: ...
    def satellite(self, name_or_norad: str | int) -> SatelliteConfig: ...
```

Follow the error style already used in `TLEStore.get` (`app/ingest/tle.py:130`):
raise `KeyError` with a message that lists near matches. The API layer already
maps `KeyError` to a 404 in `app/main.py`, so this needs no new error plumbing.

Add it to `AppServices` in `app/services/container.py` and construct it in
`build_services`. Add `catalog_config_path` to `Settings` in `app/config.py`,
defaulting to `BACKEND_DIR / "config" / "dataset.yaml"`, with an
`ORBIQT_CATALOG_PATH` env override following the existing `env_map` pattern.

## Step 3 — Give `LinkBudgetConfig` an identity

This is the change that unblocks T4 and T5: **the runtime currently has no way
to say which station it is talking about.** `WeatherService.snapshot_for`
requires `station["id"]`.

In `app/config.py`, add to `LinkBudgetConfig`:

```python
station_id: str | None = Field(default=None, max_length=64)
```

Then add a resolver — put it in `app/services/catalog.py`, not in the route:

```python
def resolve_link_budget(
    catalog: CatalogService, config: LinkBudgetConfig
) -> tuple[LinkBudgetConfig, StationConfig, SatelliteConfig]:
    """Fill lat/lon/elevation/G-T from the station and freq/EIRP/bandwidth from the satellite."""
```

Rules, in this order:

1. **The satellite determines the station.** Each satellite now declares its
   `station_id`. If the request omits `station_id`, use the satellite's. If the
   request names a *different* station, see rule 5.
2. The station's `lat` / `lon` / `elevation_m` / `g_t_dbk` /
   `polarization_loss_db` **override** whatever the request sent. The catalog
   wins.
3. `freq_ghz`, `eirp_dbw`, and `bandwidth_hz` always come from the satellite
   entry. **A request may not override these** — they are physical properties of
   the spacecraft. If a client sends a conflicting value, ignore it and record
   the override in the response provenance (T6).
4. If `satellite_name` or `station_id` is unknown, raise `KeyError` with
   suggestions.
5. **A satellite/station pair that is not the declared one is still allowed**,
   because the geometry is real and the UI may want to explore it — but the
   response must carry `pairing: "non_nominal"` in provenance. Miyun cannot
   actually receive ARISS VHF and KMITL cannot receive SDGSAT-1's X-band; a
   number computed for such a pair is geometry, not a mission prediction. Do not
   silently present it as one.

`link_budget()` takes `settings.bandwidth_hz` today
(`app/services/linkbudget.py:120`) and hardcodes a `36e6` default in
`calculate_snr` (line 73). Change both to take the per-satellite bandwidth from
the resolved `SatelliteConfig`. Keep `Settings.bandwidth_hz` as the fallback for
a satellite with no bandwidth declared, and **delete the `36e6` default
argument** — a silent Ku-band default is the same class of bug as the rest of
this task.

Also apply `polarization_loss_db` in `calculate_snr`. It is currently absent
from the link budget entirely, and at 3 dB for ISS it is not a rounding error.

## Step 4 — Rewrite the routes

Replace the hardcoded list in `app/api/legacy.py:92`:

```python
@router.get("/api/stations")
def stations(request: Request) -> list[dict[str, Any]]:
    services = services_from(request)
    return [station.to_dict() for station in services.catalog.stations()]
```

Add a new route so the frontend can stop hardcoding RF values:

```python
@router.get("/api/mission-config")
def mission_config(request: Request) -> dict[str, Any]:
    """Stations, satellites, and their RF parameters — the client's source of truth."""
```

Include `source` and `bandwidth_assumption` in both payloads. The citation is
part of the data, per the "make every assumption live" objective.

Call `resolve_link_budget` at the top of `simulate_pass_route` and
`live_orbit_route`, and pass the resolved config downstream.

## Step 5 — Make the frontend consume it

In `frontend/src/lib/mission/config.ts`:

- Delete the literal values from `DEFAULT_MISSION_CONFIG`.
- Fetch `/api/mission-config` and derive defaults from the first station and
  first satellite.
- Keep `missionConfigKey` working — add `station_id` to the key so the query
  cache does not collide between stations.
- Add `station_id` to `LinkBudgetConfigSchema` in `frontend/src/lib/api/schemas.ts`
  and to the type in `frontend/src/lib/api/types.ts`.

If a loading state is needed while the config fetches, use whatever pattern the
surrounding components already use. Do not introduce a new state library.

## Step 6 — Do not give FM voice a throughput number

ISS's downlink is **analog FM voice**. `select_modcod` in
`app/services/linkbudget.py:78` will happily assign it `8PSK-2/3` and a
`bitrate_bps`, which is meaningless — there is no digital modulation to select.

When `satellite.analog_voice` is true:

- skip `select_modcod` entirely
- return `modcod: "FM-voice"`, `spectral_efficiency: None`, `bitrate_bps: None`
- keep `snr_db` — it is still the right figure of merit, and for FM voice the
  useful threshold is intelligibility, not a MODCOD table

Equally, **SDGSAT-1's modulation is fixed** at 8PSK rate-7/8 LDPC. Do not run
the generic `select_modcod` ladder for it either. Return the declared
`modulation`/`coding` and compute link margin against that scheme's required
SNR rather than picking a scheme from a table.

`select_modcod` survives only as a fallback for a satellite that declares
neither. Given the roster is two satellites and both declare, expect it to be
dead code — note that under `## Observed, not fixed` rather than deleting it in
this task.

## Step 7 — Add the roster guard (index §2.1)

The model on disk is trained on `SENTINEL-1A`/`ISS` at `patiala`/`bengaluru`.
After step 1 those parameters no longer exist. Serving it would put every
feature out of distribution at once.

The ranker is being **retained**, so this is a **temporary, self-clearing
pause** until T7 retrains for the new roster — not a permanent withholding.

In `RankerService` (`app/services/ranker.py`), compare the roster recorded in
`sat_xai_ranker.metadata.json` against `catalog.satellites()`. On mismatch:

- log once at startup, do not raise
- serve `None` for predictions
- have the API emit `ranker_status: "retraining_for_new_roster"` and omit the
  SHAP receipt rather than emitting a fabricated one

**Write the check so it clears itself.** When T7 writes a model whose metadata
roster matches the catalog, this comparison passes and the ranker returns with
no further code change. Do not hardcode the paused state, and do not delete the
check after T7 — it is the guard that stops this class of mismatch recurring the
next time the roster moves.

`RankerConfigurationError` (`ranker.py:53`) will also fire once T2B changes
`FEATURES`. Route it to the same paused path, not a 500.

**The physics path is unaffected.** Link budget, geometry, weather and space
weather all still flow. Only the learned ranking pauses.

---

## Verification

```bash
cd backend && python -m pytest tests/ -q --ignore=tests/test_feature_contract.py
```

Manual checks with the server running:

```bash
curl -s localhost:8000/api/stations | python -m json.tool
```

Expect `kmitl` and `miyun`, each with `g_t_dbk`, `polarization_loss_db` and
`source`. Patiala and Bengaluru must be gone.

```bash
curl -s -X POST localhost:8000/simulate-pass -H 'content-type: application/json' -d '{"satellite_name":"ISS (ZARYA)"}' | python -m json.tool | head -40
```

**The decisive checks:**

1. The link budget used `freq_ghz = 0.1458`, not `12.0`. Compare `fspl_db` for
   the same slant range between ISS and SDGSAT-1 — the difference should be
   **~35 dB** (`20·log10(8212/145.8)`). If ISS still reports a Ku-band FSPL,
   step 3 rule 3 is not wired.
2. `station_id` resolved to `kmitl` without the request naming it (step 3 rule 1).
3. `modcod` is `"FM-voice"` with a null bitrate, not `"8PSK-2/3"` (step 6).
4. `ranker_status` is present and the SHAP receipt is absent (step 7).
5. SDGSAT-1's response carries `bandwidth_assumption` text.

Write a test at `backend/tests/test_catalog_resolution.py` asserting:

- `resolve_link_budget` returns `freq_ghz == 0.1458` for ISS regardless of what
  the request sent
- ISS resolves to `kmitl` and SDGSAT-1 to `miyun` with no `station_id` in the request
- an unknown `station_id` raises `KeyError` whose message names a real station
- an ISS/miyun pairing succeeds but is flagged `pairing: "non_nominal"`
- `bandwidth_hz` is 10 000 for ISS and 370 000 000 for SDGSAT-1 — the `36e6`
  default is unreachable
- an analog-voice satellite returns `bitrate_bps is None`

## Do not

- Do not delete `config/dataset.yaml` fields the pipeline reads — the pipeline
  must keep loading even though its output is now for a different mission.
- Do not add satellites to the catalog without a verified RF source. An uncited
  number here is the same class of bug you are fixing.
- Do not use `eirp_experimental_dbw` (28.2) in the link budget. It is metadata.
- Do not regenerate the training dataset in this task. That is T7.

## Commit

```
T2: serve stations and per-satellite RF from one catalog, swap roster to ISS + SDGSAT-1
```

## Observed, not fixed
