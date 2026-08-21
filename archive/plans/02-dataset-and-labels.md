# Plan 02 — Dataset & Labels

**Fixes:** BACKEND_APPROACH §2.1 (label determinism — the critical finding), §1.8 (synthetic TLE), §6.1 (reframing), §6.4 (feature set) · Tier-1 #1. **Plus §2 below, which has no BACKEND_APPROACH counterpart** — the audit measured the rain sparsity but never proposed changing the operating point that causes it.

**Depends on:** Plan 01 (labels are generated with the corrected link budget, and `freq_ghz`/`lat` are genuinely honoured).

**This is the plan that decides whether the project has a result.** Everything else is repair; this is the fix.

Two independent changes land here, and both are required. §1 gives the model a well-posed problem; §2 puts it in a regime where solving that problem is worth anything. Doing only §1 yields a correct method with a negligible effect size.

---

## 1. The change in one line

| | Now | After |
|---|---|---|
| Features | Weather **at** time *t* | Weather **forecast for** *t*, issued at *t − L* |
| Label | SNR from those same values | SNR from **observed** weather at *t* |
| Verified relationship | Closed form, max error **0.0** | Stochastic — forecast error is irreducible |

The model stops inverting an equation it was handed and starts predicting which minute will *actually* turn out best given only what was knowable at decision time.

---

## 2. Operating point — band and site

**Decide this before generating anything.** It is an input to every stage below, and regenerating is the expensive step.

### The problem nobody has stated

Plan 01 turns `freq_ghz` into a genuinely honoured parameter (P.838 coefficients from `f` and `tau`, P.839 rain height from `lat`). Its acceptance criterion even asserts that 12 → 30 GHz changes rain attenuation by roughly an order of magnitude. **But no plan ever decides to use that.** The default operating point silently stays where it was: 12 GHz Ku-band over Patiala, 30.34°N.

That operating point is close to worst-case for this product. Measured on the legacy dataset:

| | Value | Consequence |
|---|---|---|
| Rows with exactly zero rain | 86.8 % | Nothing to be weather-aware about |
| Max rain attenuation observed | ≈ 2.8 dB | Never dominates |
| Median within-pass FSPL swing | 5.82 dB | Geometry always wins |

This is the proximate cause of the elevation baseline being unbeatable — not just the label determinism. **Fix §6.1 perfectly at this operating point and the honest headline is still "regret reduced by ~0.1 dB,"** because there is almost no weather in the data for the model to reason about.

### The change

| | Now | After |
|---|---|---|
| Frequency | 12.0 GHz (Ku, broadcast allocation) | **26.0 GHz** (Ka, the real EO downlink allocation 25.5–27.0 GHz) |
| Ground station | Patiala, 30.34°N — semi-arid | **Kourou, French Guiana, 5.25°N / −52.80°** — a real ESA ground station in tropical rainforest climate |

Two multiplicative effects, both in the direction of making rain matter:

- **Band.** Rain specific attenuation `γ_R = kR^α` rises steeply with frequency. Expect roughly 3–5× more dB/km at 26 GHz than at 12 GHz for the same rain rate. At heavy rain this is the difference between a few dB of fade and a link that does not close.
- **Climate.** ITU-R P.837 `R₀.₀₁` (rain rate exceeded 0.01 % of the time) is roughly 3× higher in the equatorial tropics than at Patiala. P.839 rain height is also higher near the equator, lengthening the rain path.

> **Compute both with `itur`; do not trust the multipliers above.** They are order-of-magnitude guidance for planning, exactly the kind of memorized coefficient BACKEND_APPROACH §1.3a warns against. `itur.models.itu837.rainfall_rate(lat, lon, 0.01)` and `itur.models.itu838.rain_specific_attenuation(...)` are authoritative.

**Bonus:** moving off 30.34°N is what actually exercises Plan 01's P.839 latitude-dependent rain height. The hardcoded `5.0` km was near-correct for Patiala, which is precisely why that bug was invisible — a site change is the regression test.

### Cost of the change

Near zero. It is two config values. The code, the physics, the pipeline, and every other plan are unaffected — Plan 01 already made both parameters real. The only cost is compute for regeneration, which you are paying anyway.

### Generate both operating points

Run the pipeline twice and keep both datasets:

| Arm | Config | Role |
|---|---|---|
| **A — Ka / wet** | 26 GHz, Kourou | Primary. Where the value proposition can actually be demonstrated. |
| **B — Ku / dry** | 12 GHz, Patiala | Control. The legacy operating point, on the corrected pipeline. |

This costs one extra pipeline run and converts a weakness into a finding. "Weather-aware scheduling reduces regret by X dB at Ka-band in the tropics and by 0.05 dB at Ku-band in a semi-arid climate — the value of this system is conditional on the propagation regime" is a **better and more defensible result** than a single unqualified number. It also pre-empts the obvious examiner question: *did you only test where it works?*

Arm B additionally lets Plan 03 attribute improvement correctly between the two independent changes — reframing (§1) and operating point (§2) — instead of confounding them.

### Alternate sites

If Kourou's TLE/pass geometry proves awkward for the chosen satellite, any of these preserve the wet-climate property: Singapore (1.35°N, 103.82°E — major teleport hub), Thiruvananthapuram (8.52°N, 76.94°E — ISRO, monsoon), Manaus (−3.10°, −60.02° — equatorial Amazon). Prefer a location that is a real ground station; it keeps the mission-operations framing honest.

---

## 3. Data sources (verified)

| Source | Endpoint | Role |
|---|---|---|
| Observed weather | `https://archive-api.open-meteo.com/v1/archive` | **Label** side (ERA5 reanalysis) |
| Forecast weather | `https://previous-runs-api.open-meteo.com/v1/forecast` | **Feature** side |
| Orbital elements | Space-Track `GP_HISTORY` | Geometry |

**Hard constraint:** the previous-runs archive begins **January 2024**. The current dataset is 2023 and cannot be reused. Target window `2024-01-01` → most recent complete month (~2.5 years, ~2,850 passes — more than the 1,143 you have now).

**Lead-time quantization:** forecasts are available at whole-day offsets via the `_previous_dayN` suffix, N ∈ 1..7. So `forecast_lead_days` is a 7-valued feature, not continuous. This is a real limitation of the source, not a modelling choice — state it in the report.

---

## 4. New module: `backend/build_dataset.py`

Replaces `data_pipeline.py:generate_historical_dataset`. Four stages, each cached to disk.

### Stage 1 — Orbital geometry

**Fix §1.8 first.** The current TLE is hand-edited (B\* exactly zero, mean motion exactly 14.59, mean anomaly 360.0000) and propagated ±4 months from epoch, so pass times are wrong by minutes.

```python
def load_tle_history(norad_id: int, start: date, end: date) -> list[EarthSatellite]:
    """Space-Track GP_HISTORY, one element set per ~week. Requires a free account;
    read credentials from SPACETRACK_USER / SPACETRACK_PASS in .env.

    Cache to backend/data/tle_history_{norad_id}.json — never re-fetch during dev.
    """

def nearest_tle(tles, t) -> EarthSatellite:
    """Select minimum |epoch - t|. Keeps SGP4 error to hours-not-months of propagation."""
```

*Fallback if Space-Track credentials are unavailable:* keep one recent real TLE, and **document the idealization explicitly** rather than repeating the current claim of historical Sentinel-1A data. Geometry error adds noise but does not invalidate the setup — the signal being learned is *weather forecast* uncertainty, and geometry enters as a near-exact feature either way. Optionally add `tle_age_days` as a feature to let the model account for it.

**Vectorize Skyfield (§3.2).** The current loop propagates twice per minute, scalar. Skyfield vectorizes over time arrays:

```python
times = ts.utc(y, m, d, h, minute_array)          # one array, not a loop
topocentric = (satellite - ground_station).at(times)
alt, az, distance = topocentric.altaz()           # arrays
subpoints = satellite.at(times).subpoint()
```

Expect 10–100×. This matters: the dataset is ~2.5× longer than before and each row now costs an `itur` call.

**Also fix §1.9:** round pass start **up** to the next whole minute. Currently `.replace(second=0, microsecond=0)` rounds down, putting exactly one sub-threshold row at the start of every pass — measured at 1,143 rows (11.3 %), minimum elevation 5.00° against a 10° spec.

### Stage 2 — Observed weather (label side)

```python
def fetch_observed_weather(lat, lon, start, end) -> pd.DataFrame:
    """archive-api, hourly -> 1-minute interpolation.

    &hourly=precipitation,rain,showers,relative_humidity_2m,cloud_cover,
            temperature_2m,surface_pressure
    &timezone=UTC

    Cache to backend/data/observed_{lat}_{lon}.parquet.
    """
```

Whole date range in one request; no per-day loop. Fail loudly on gaps (Plan 01 §3c) — do **not** substitute clear sky.

### Stage 3 — Forecast weather (feature side)

```python
def fetch_forecast_weather(lat, lon, start, end, leads=(1,2,3,5,7)) -> pd.DataFrame:
    """previous-runs-api. For each lead N, request `{var}_previous_day{N}`.

    Returns long format: [time, lead_days, precip, rh, cloud, temp, pressure]

    35 variables (5 weather x 7 leads) may exceed per-request limits — chunk by lead
    and concatenate. Cache to backend/data/forecast_{lat}_{lon}.parquet.
    """
```

**Interpolation caveat:** hourly → 1-minute linear interpolation makes rain a smooth ramp, which is physically unlike real intermittent rain (§1.7). This applies to both observed and forecast sides, so it partly cancels in the feature/label pairing. Document it; do not pretend to minute-resolution precipitation truth.

### Stage 4 — Join and emit

For every `(pass_minute, lead)` pair, one row:

```
pass_id, forecast_lead_days, timestamp, minute_offset,

# geometry (near-exact, known at decision time)
slant_range_km, elevation_deg, sat_lat, sat_lon, tle_age_days,

# FORECAST weather -> model features
fc_rain_rate_mmh, fc_humidity, fc_cloud_cover, fc_temp_c, fc_pressure_hpa,

# analytic prediction from forecast -> the strongest single feature (§6.4)
physics_snr_on_forecast_db,

# OBSERVED weather -> label side only, NEVER a feature
obs_rain_rate_mmh, obs_humidity, obs_cloud_cover, obs_temp_c, obs_pressure_hpa,

# LABEL
snr_observed_db,          # link_budget() on observed weather — ground truth
fspl_db, gas_db, cloud_db, rain_db, scint_db,   # physics receipt (Plan 01)
```

**`physics_snr_on_forecast_db` is the highest-value feature in the set.** It hands the model the full analytic prediction so it only has to learn the *residual* — the genuinely stochastic part. It also makes Baseline 2 in Plan 03 free to compute.

---

## 5. The rule that must not be broken

> **No `obs_*` column may ever enter the feature matrix.**

That single rule is the entire difference between this dataset and the current one. Enforce it in code, not discipline:

```python
FEATURE_COLUMNS = [c for c in df.columns
                   if not c.startswith("obs_")
                   and c not in ("snr_observed_db", "pass_id", "timestamp", ...)]

assert not any(c.startswith("obs_") for c in FEATURE_COLUMNS), \
    "Observed weather leaked into features — this is the §2.1 bug reintroduced."
```

---

## 6. Grouping — easy to get wrong

The LTR group is **`(pass_id, forecast_lead_days)`**, not `pass_id`.

A ranking group must represent one real decision: *at this lead time, rank the minutes of this pass*. The same pass at lead 1 and lead 7 are two different decisions with different information available. Grouping by `pass_id` alone would pool them and silently corrupt the pairwise loss.

This also means the split (Plan 03) must be by **`pass_id`** — all leads of a pass go to the same fold, or a lead-7 row in train leaks the answer for the lead-1 row of the same pass in test.

---

## 7. Validate the fix landed

Re-run the exact determinism probe from BACKEND_APPROACH §2.1 against the new dataset. It returned `max error: 0.0`. It must now return a **substantial** residual:

```python
def test_label_is_not_a_closed_form_of_features():
    """The §2.1 regression test. If this passes trivially, the reframing failed."""
    residual = (df.physics_snr_on_forecast_db - df.snr_observed_db).abs()
    assert residual.mean() > 0.1, "Forecast and observed SNR are near-identical — no signal to learn."
```

And confirm the elevation baseline is no longer near-perfect:

```python
def test_elevation_baseline_is_beatable():
    """Was tau=0.9971, top-1 99.56%, regret 0.0000 dB. Must degrade materially."""
    assert elevation_only_regret_db(df) > 0.05
```

Run both assertions **per operating-point arm** (§2). Arm B (Ku/dry) is expected to fail or barely pass — that is the control behaving as predicted, not a defect. **Arm A (Ka/wet) failing is the stop condition.**

**If Arm A fails, stop.** It means forecast and observed weather are too similar at these lead times to create a learnable problem even where propagation is most sensitive to them. In that case escalate to §6.7 (honest reframing) rather than proceeding to Plan 03. Decide here, not at the end.

Mitigations to try before escalating: longer leads (7 rather than 1), stratified sampling that over-weights rainy passes, and a higher frequency still (Ka 26 → 30+ GHz sharpens rain sensitivity further). Note that "move to a rainier ground station" is no longer available as a mitigation — §2 already spent it.

---

## 8. Migration

```bash
mkdir -p backend/legacy backend/data
git mv backend/historical_training_data.csv backend/legacy/
git mv backend/sat_xai_ranker.json           backend/legacy/
git mv backend/evaluation_report.txt         backend/legacy/
```

**Do not delete these.** Plan 03 needs the old model to demonstrate the before/after regret comparison — it is the evidence that the remediation worked.

`data_pipeline.py` shrinks to nothing once Plan 01 takes the physics and this plan takes the generation; delete it and update `main.py:20`'s import.

Add to `.gitignore`: `backend/data/*.parquet`, `backend/data/tle_history_*.json`.

---

## Acceptance

- [ ] Operating point decided and recorded before generation (§2); both arms generated
- [ ] Arm A is Ka-band over a wet site; `R₀.₀₁` and `k`/`α` sourced from `itur`, not literals
- [ ] Arm A shows materially higher rain-attenuation variance than Arm B (state both)
- [ ] Dataset spans ≥ 18 months from 2024-01-01, ≥ 2,000 passes per arm
- [ ] Every row has both `fc_*` and `obs_*` weather
- [ ] `FEATURE_COLUMNS` contains no `obs_*` column (asserted in code)
- [ ] Groups are `(pass_id, forecast_lead_days)`
- [ ] `test_label_is_not_a_closed_form_of_features` passes on Arm A with mean residual > 0.1 dB
- [ ] `test_elevation_baseline_is_beatable` passes on Arm A
- [ ] No row has `elevation_deg < 10.0`
- [ ] No row has a fabricated-fallback weather value
- [ ] Generation is reproducible from cached parquet without network access
