# T5 — Runtime space weather

**Blocks:** T6. **Requires:** T2 **and T2B**. **Estimate:** 3 hours.
**Research:** R4 — **policy answered** (keep both features, source from NOAA).

## Goal

Stop serving `f107_flux = 135.0` to a model whose training data never exceeded
116.7, and serve a real observation with provenance instead.

## Why T2B blocks this task

**Do not start T5 until T2B has landed.** Until the ionospheric term exists,
F10.7 and Kp have no causal path to the link budget (F6) — they are written to
the CSV and never enter the label computation. Plumbing a live feed into a
feature that provably does nothing would be a more expensive version of the bug
this plan exists to remove.

T2B gives them a mechanism. T5 gives them real values. In that order.

## The bug being fixed

This is the worst instance of F4. From the training CSV:

| | train mean | train σ | train max | served |
|---|---|---|---|---|
| `f107_flux` | 103.2 | 8.4 | **116.7** | **135.0** |
| `k_index` | 1.76 | 0.27 | 2.21 | 2.0 |

135.0 is **outside the training range entirely** and 3.8σ from the mean.
XGBoost extrapolates flat past its last split, so `f107_flux` contributes an
identical constant to every prediction the system has ever made. The SHAP
receipt then presents that constant as physics.

Corroboration: `_fallback_contributions` in `app/services/legacy.py:146-147`
already hardcodes both contributions to `0.0`.

---

## The fork is resolved — keep the features

The earlier draft offered "drop them; they're negligible at Ku-band". **The
roster change killed that argument.** ISS downlinks at 145.800 MHz, where
ionospheric Faraday rotation and scintillation are the *dominant* propagation
effects — not negligible ones. F10.7 and Kp are physically justified inputs for
that link, and remain genuinely negligible for SDGSAT-1's X-band.

That asymmetry is the reportable result: **a feature that matters for one
satellite and not the other.** It is a better finding than either plumbing a
dead feature or quietly deleting one.

`cloud_cover` is the one that gets dropped, and T2B step 4 does it — no physical
mechanism at either frequency, and no causal path. Do not re-litigate it here.

---

## Implementation

### Step 1 — A space weather service

Create `backend/app/services/space_weather.py`, structured like
`WeatherService`:

```python
class SpaceWeatherService:
    def __init__(self, db: Database, settings: Settings) -> None: ...

    def current(self) -> tuple[dict[str, float], dict[str, Any]]:
        """Latest F10.7 and Kp, plus provenance."""

    def series_for(self, start: datetime, end: datetime) -> tuple[dict[str, dict[str, float]], dict[str, Any]]:
        """Per-minute values across a pass, plus provenance."""
```

Back it with `_load_space_weather` / `fetch_historical_space_weather` from
`app/ingest/environment.py` (T1).

**On the URLs:** R4's coverage check is still open, but it only gates T7. For
the runtime you need the *latest* observation, not a multi-month history, and
the two NOAA SWPC endpoints already in `config/dataset.yaml` are recent-window
products — which is exactly right for this task. Use them. The open coverage
question is about whether they can also serve T7's historical window; do not
let it block T5.

Cadence trap from R4: F10.7 is daily, Kp is 3-hourly. A pass is ~10 minutes.
Within a single pass both are effectively constant, so `series_for` may legitimately
return the same value for every minute — but it must be the value **for that
day**, sourced and dated, not a config constant. Hold values step-wise (Kp is a
banded index; do not linearly interpolate across bands).

Cache aggressively: F10.7 changes once a day. Reuse the on-disk JSON cache the
pipeline already writes to `backend/data/space_weather_cache/`.

### Step 2 — Wire it in

Add `SpaceWeatherService` to `AppServices` and `build_services`. In
`fetch_live_api_pass`, replace the `f107_flux` / `k_index` constants with the
per-minute lookup, exactly as T4 did for weather.

Keep `nominal_f107_flux` and `nominal_k_index` in `Settings` as the labelled
fallback only. **Reset their defaults to the training-set means** (103.2 and
1.76) rather than 135.0 and 2.0 — if the fallback ever fires, it should land
inside the distribution rather than outside it.

### Step 3 — Provenance

Same shape as T4:

```python
{"source": "noaa_swpc" | "gfz_potsdam" | "nominal_fallback",
 "retrieved_at": ..., "observation_date": ..., "degraded": bool}
```

The pipeline's `_load_space_weather` already emits `noaa_swpc`,
`noaa_swpc_f107_only`, `noaa_swpc_kp_only` — preserve those distinctions.

---

## Verification

```bash
curl -s -X POST localhost:8000/simulate-pass -H 'content-type: application/json' \
  -d '{"satellite_name":"ISS (ZARYA)"}' \
  | python -c "
import json,sys
r=json.load(sys.stdin)
print('f107', {m['f107_flux'] for m in r['pass_data']})
print('kp  ', {m['k_index'] for m in r['pass_data']})
print('iono', {round(m.get('ionospheric_loss_db',0),3) for m in r['pass_data']})
print(r.get('space_weather'))
"
```

`f107` must not be `{135.0}`. It should be a real recent observation, and
provenance must name its source.

**The check that proves T2B and T5 are wired together:** `iono` must be
non-zero and must *vary across the pass* (elevation changes even though F10.7
is constant within a day). If `f107` is live but `iono` is `{0.0}`, the feed is
plumbed into a dead end — T2B did not land.

Run the same request for `SDGSAT-1` and expect a live `f107` with a negligible
`iono`. That contrast is the deliverable.

**The completion signal for the whole first half of this plan:**

```bash
cd backend && python -m pytest tests/test_feature_contract.py -q
```

This must now **pass**, with the parametrised list covering the 5 surviving
features (`cloud_cover` removed in T2B). The test written in T0 to fail is now
the proof the pipeline is honest.

New tests in `backend/tests/test_runtime_space_weather.py`:

- a mocked NOAA payload yields the expected F10.7 for the pass date
- an unreachable endpoint yields `nominal_fallback` at the training mean, and a
  200 response
- a payload with `time_tag` but no flux value does not crash
- an expired cache triggers a refetch

## Do not

- Do not linearly interpolate Kp across its bands.
- Do not leave `nominal_f107_flux` at 135.0. That number is the bug.
- Do not start this task before T2B. A live feed into a feature with no causal
  path is the bug wearing a better costume.

## Commit

```
T5: serve real F10.7 and Kp with provenance
```

## Observed, not fixed
