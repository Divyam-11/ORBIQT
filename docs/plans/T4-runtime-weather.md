# T4 — Runtime weather

**Blocks:** T6. **Requires:** T2 (needs `station_id`). **Estimate:** 3 hours.
**Research:** R3 — **answered** (runtime uses the forecast API; refresh
interval still open, suggested 1 h).

**Prediction window is 2 hours** (R0). Request only the span the pass actually
needs, not a multi-day forecast.

## Goal

Make `/simulate-pass` and `/live-orbit` compute attenuation from real
per-minute weather instead of three constants, and make the fallback visible
when it happens.

## The bug being fixed

`backend/app/services/legacy.py:28`:

```python
def _weather_values(services: AppServices) -> dict[str, float]:
    settings = services.settings
    return {
        "rain_rate_mmh": settings.nominal_rain_rate_mmh,   # 0.0
        "humidity": settings.nominal_humidity,             # 50.0
        "cloud_cover": settings.nominal_cloud_cover,       # 0.0
        ...
    }
```

Called once per pass, returning the same dict for every minute. Meanwhile
`WeatherService` (`app/services/weather.py`) implements exactly the right
thing — per-minute snapshots, cached, DB-persisted, with a labelled fallback —
and **nothing calls it**. `live_weather_enabled` also defaults `False`
(`app/config.py:65`), so even wiring it up without flipping that flag changes
nothing.

Training data means: humidity 81.6, cloud cover 68.9, rain 0.17. Serving 50 / 0
/ 0 puts two features roughly 2σ below anything the model saw.

---

## Step 1 — Fetch once per pass, not once per minute

Add to `WeatherService`:

```python
def series_for(
    self, station: StationConfig, start: datetime, end: datetime
) -> tuple[dict[str, dict[str, float]], dict[str, Any]]:
    """Per-minute weather across a pass, keyed by ISO timestamp, plus provenance."""
```

One HTTP request covering the whole window, interpolated to minutes. The
pipeline already has this exact logic in `_weather_frame`
(`app/ingest/environment.py` after T1) — reindexing to a minute grid with
`interpolate(method="time").ffill().bfill()`. **Reuse it.** Do not write a
second interpolation.

The existing per-call `snapshot_for` stays for `/live-orbit`, which needs a
single instant.

The provenance dict returned alongside:

```python
{
  "source": "open_meteo_forecast" | "open_meteo_archive" | "nominal_fallback",
  "retrieved_at": "<iso>",
  "valid_from": "<iso>", "valid_until": "<iso>",
  "station_id": "kmitl",
  "degraded": bool,
}
```

## Step 2 — Decide forecast vs archive (from R3)

The pipeline uses `archive-api.open-meteo.com/v1/archive` (ERA5 reanalysis);
`WeatherService._fetch_open_meteo` uses `api.open-meteo.com/v1/forecast`.

For a **future** pass only the forecast API can answer, so the runtime keeps
using it. Record R3's decision about the reanalysis-vs-forecast distribution gap
as a comment in `weather.py` — it is a known, deliberate limitation and it
belongs in your report, not hidden.

R3's argument for why the gap is acceptable, which belongs in that comment:
**the 2-hour prediction window makes forecast skill close to analysis quality.**
The reanalysis-vs-forecast objection is serious at T+3 days and minor at T+2 h.
Do not let this note drift into claiming the gap is zero — it is small and
bounded, and the honest statement is that it is recorded in `weather_source` and
auditable.

Align the requested variables with what the pipeline requests so the feature
semantics match: `rain`, `relative_humidity_2m`, `cloud_cover`. The current
runtime call also asks for `temperature_2m`, which is not a model feature —
harmless, keep or drop.

## Step 3 — Wire it into the pass path

In `app/services/legacy.py`, `fetch_live_api_pass` (line ~94):

- resolve the station via `resolve_link_budget` (T2)
- call `weather.series_for(station, pass_start, pass_end)` once
- inside the per-minute loop, look up that minute's values instead of the
  constant dict
- pass the per-minute `rain_rate_mmh` and `humidity` into `link_budget(...)`,
  which already accepts them
- write the real `rain_rate_mmh`, `humidity`, `cloud_cover` into each row

Do the same in `live_orbit` (line ~38) using `snapshot_for`.

Delete `_weather_values`. Keep the `nominal_*` settings — they are the fallback
values, used only when the fetch fails, and the fallback must be labelled
`"nominal_fallback"` in provenance when used.

## Step 4 — Flip the default

`live_weather_enabled: bool = False` → `True` in `app/config.py`. The
`ORBIQT_LIVE_WEATHER` env override stays, so offline development can turn it
back off. Update `backend/.env.example` if one exists.

---

## Verification

```bash
curl -s -X POST localhost:8000/simulate-pass -H 'content-type: application/json' \
  -d '{"satellite_name":"SDGSAT-1"}' \
  | python -c "
import json,sys
r=json.load(sys.stdin)
h=[m['humidity'] for m in r['pass_data']]
print('humidity', min(h), max(h))
print('provenance', r.get('weather'))
"
```

**The decisive check: humidity must vary across the pass and must not be 50.0.**
If min == max == 50.0, the constant is still in the path.

Use SDGSAT-1 for this check, not ISS: rain and humidity drive real attenuation
at 8.212 GHz, whereas after T2B the VHF link zeroes those terms, so ISS would
show varying weather inputs with no effect on the link budget. Both behaviours
are correct — pick the satellite that makes the wiring visible.

Failure behaviour — block `api.open-meteo.com` and repeat. Expect a successful
response with `"source": "nominal_fallback"` and `"degraded": true`. It must not
500.

The `humidity` and `rain_rate_mmh` cases in `tests/test_feature_contract.py`
should now pass. Update `_served_values()` in that test to call the real runtime
path rather than the deleted `_weather_values`. `f107_flux` and `k_index` still
fail — that is T5. (`cloud_cover` was dropped from the contract in T2B; if it is
still parametrised, T2B step 4 was not applied.)

New tests in `backend/tests/test_runtime_weather.py`:

- a mocked Open-Meteo response produces per-minute varying humidity
- a raising `requests.get` produces `nominal_fallback` and a 200 response
- a malformed payload (missing `hourly`) produces `nominal_fallback`, not a
  `KeyError`
- provenance carries `source` and `retrieved_at`

## Do not

- Do not call Open-Meteo once per minute of the pass. That is ~10 requests per
  simulation and will get you rate-limited.
- Do not silently substitute nominal values without setting `degraded: true`.

## Commit

```
T4: compute attenuation from live per-minute weather, label the fallback
```

## Observed, not fixed
