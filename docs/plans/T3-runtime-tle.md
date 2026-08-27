# T3 — Real TLEs at runtime, with an age gate

**Blocks:** T6. **Estimate:** 4 hours. **Research:** R2 — **answered**.

**Roster:** ISS (25544) and SDGSAT-1 (49387). **Refresh:** every 24 h.
**Warn:** 24 h from epoch. **Hard-degrade:** 72 h from epoch.

## Goal

Delete the fabricated `BUILTIN_TLES`, make the runtime fetch real element sets
through the shared `fetch_tle` from T1, and refuse to serve a prediction built
on elements that are too old to mean anything.

## The bug being fixed

`backend/app/ingest/tle.py:18-36` is not a stale snapshot — it is **invented
data**:

```
1 39634U 14016A   23245.50000000  .00000000  00000-0  00000-0 0  9997
2 39634  98.1800  40.0000 0001000   0.0000 360.0000 14.59000000500005
```

B\* is `00000-0`, ṅ is `.00000000`, mean anomaly is `360.0000`, eccentricity is a
round `0001000`, and the epoch is day 245 of 2023. Real element sets do not look
like this. SGP4 will happily propagate them for three years with drag disabled
and return a confident, meaningless position.

`refresh_from_celestrak` (line 155) exists to fix this and **has never been
called** — no startup hook, no scheduler, no route.

---

## Step 1 — Replace the seed source

In `TLEStore.__init__`, replace `self.load_builtin()` with a catalog-driven
fetch. The satellite roster comes from `CatalogService` (T2), not from a dict in
this file.

```python
def __init__(self, db: Database, catalog: CatalogService, settings: Settings) -> None:
    self.db = db
    self.catalog = catalog
    self.settings = settings
    self.ts = load.timescale()
    self._satellites: dict[str, EarthSatellite] = {}
    self._snapshots: dict[str, TLESnapshot] = {}
    self.load_persisted()          # DB first — survives a cold network
    self.bootstrap_from_catalog()  # then fill gaps from cache/Celestrak
```

`bootstrap_from_catalog` iterates `catalog.satellites()` and for each calls
`fetch_tle(norad_id, cache_dir=settings.tle_cache_dir)` from
`app.ingest.celestrak`. That function already tries the on-disk cache first and
falls back to the newest cached record when the network fails — which is exactly
the "cache plus last-known-good fallback" requirement. Do not reimplement it.

**Delete `BUILTIN_TLES` and `load_builtin` entirely.** Delete
`refresh_from_celestrak` too — it fetches the whole `GROUP=active` catalog
(thousands of objects) to find two, and `fetch_tle` supersedes it.

Startup must not hang or crash when Celestrak is unreachable. Wrap the bootstrap
so a `TLEFetchError` for one satellite records the error on `AppServices` (there
is already a `fleet_seed_error` precedent in `container.py`) and leaves that
satellite absent rather than killing the app.

## Step 2 — Add the age gate

Add to `Settings` in `app/config.py`, with the values you chose in R2:

```python
tle_warn_age_hours: float = Field(default=24.0, gt=0.0)
tle_max_age_hours: float = Field(default=72.0, gt=0.0)
tle_refresh_interval_hours: float = Field(default=24.0, gt=0.0)
tle_cache_dir: str = str(BACKEND_DIR / "data" / "tle_cache")
```

**These ages are measured from the TLE epoch, not from fetch time.** A freshly
fetched element set can already be 36 h past its epoch, and it is the epoch that
governs propagation error. Getting this backwards would make the gate
meaningless — `TLESnapshot.age_hours` already computes it from the epoch, so
use it as-is and do not substitute `fetched_at`.

Justification for the 72 h limit, for the report: a LEO element set accumulates
along-track error from unmodelled drag at roughly 1–3 km/day. Past 72 h the AOS
uncertainty exceeds the length of the pass itself, so a confidently stated pass
time is no longer meaningful.

`TLESnapshot.age_hours` already exists (`app/ingest/tle.py:52`) and is already
returned by `/live-orbit` as `tle_age_hours` — it is computed and then ignored.
Add a status derived from it:

```python
@property
def freshness(self) -> str:
    """One of: fresh, stale, expired."""
```

In the pass and orbit paths, when `freshness == "expired"`, raise an
`HTTPException(status_code=409, detail={"code": "TLE_EXPIRED", ...})` including
the epoch and age. **Do not return a number.** A wrong pass time presented
confidently is worse than an error.

When `freshness == "stale"`, serve the result but mark it — T6 renders this.

## Step 3 — Refresh on demand, not on a timer

Do not add a background scheduler or APScheduler. It is one more moving part and
this app has no long-running worker.

Instead, refresh lazily at the point of use: before a pass computation, if the
snapshot's `fetched_at` is older than `tle_refresh_interval_hours`, call
`fetch_tle(..., force_refresh=True)` inline. It is one HTTP request, cached, and
respects the Celestrak interval from R2. Guard it so a failed refresh keeps the
existing snapshot rather than raising.

Add a manual route for operations and for your demo:

```python
@router.post("/api/tle/refresh")
def refresh_tles(request: Request) -> dict[str, Any]:
    """Force-refresh every catalog satellite. Returns per-satellite outcome."""
```

## Step 4 — Delete the stale-data lie in `/satellites`

`app/api/legacy.py:37` returns `{"degraded": False, "source": "builtin_tle_snapshot"}`
unconditionally. `degraded` has never been anything but `False` and the source
string is now wrong. Make both reflect the real snapshot state.

---

## Verification

Offline behaviour, which matters most:

```bash
cd backend
# with the network available
python -c "from app.main import create_app; a=create_app(); print('warm start ok')"
```

Then disconnect (or block `celestrak.org` in your hosts file) and restart. The
app must start, serve from `data/tle_cache`, and report `stale` or `expired`
rather than crashing.

Check the real epoch is being used:

```bash
curl -s localhost:8000/api/tle/25544 | python -m json.tool
curl -s localhost:8000/api/tle/49387 | python -m json.tool
```

`epoch` must be a recent date, `age_hours` small, `hash` different from the
built-in values. If `epoch` is still `2024-001`, step 1 did not take. Both
roster satellites must be present; `39634` (Sentinel-1A) must **not** be.

The expired path:

```bash
# temporarily set tle_max_age_hours very low
ORBIQT_TLE_MAX_AGE_HOURS=0.001 python -m uvicorn app.main:app
curl -s -X POST localhost:8000/simulate-pass -d '{"satellite_name":"ISS (ZARYA)"}' -H 'content-type: application/json'
```

Expect HTTP 409 with `TLE_EXPIRED`, not a pass.

New test at `backend/tests/test_tle_freshness.py`:

- a snapshot with an epoch 200 h old reports `expired`
- an expired snapshot causes `/simulate-pass` to 409
- with `fetch_tle` monkeypatched to raise, `build_services` still succeeds and
  records the error
- `BUILTIN_TLES` no longer exists (`assert not hasattr(tle, "BUILTIN_TLES")`)

## Sanity check on the physics

Before and after this task, run the same pass request for ISS and record the AOS
time. **They will differ by a large amount** — that difference is the bug you
just fixed, and it is worth putting in your report.

Cross-check the new AOS against a public pass predictor (Heavens-Above, N2YO)
for **ISS at 13.7277° N, 100.7768° E** (KMITL) and **SDGSAT-1 at 40.4° N,
116.8° E** (Miyun). If your AOS is within a minute or two, the fix is real. If
it is hours off, something else is wrong — stop and investigate.

Use the roster's own minimum elevations when comparing (10° for ISS, 5° for
SDGSAT-1); a predictor defaulting to a different horizon will disagree on pass
*duration* even when AOS is correct.

## Commit

```
T3: fetch real TLEs from the shared ingest layer, add freshness gate
```

## Observed, not fixed
