# Plan 01 — Physics Core

**Fixes:** BACKEND_APPROACH §1.2 (rain noise temp), §1.3 (rain attenuation, 3 defects), §1.4 (gaseous attenuation), §1.5 (space weather), §1.6 (cloud attenuation), §1.7 (weather variables), §1.9 (below-horizon) · Tier-2 items 10–18.

**Premise:** `itur` is already a dependency and unused. This plan is mostly deletion — replacing ~15 lines of hand-rolled approximation with calls into a validated implementation.

**Blocks:** Plans 02, 04, 05.

---

## 1. New module: `backend/link_budget.py`

Single source of truth for all RF physics. `data_pipeline.py` and `main.py` both import from here and neither computes attenuation itself.

### 1.1 Configuration

Extend `LinkBudgetConfig` (currently duplicated in `main.py:30` and `data_pipeline.py:10` — **collapse to one definition in `link_budget.py`** and import it in both).

New fields required by the corrected physics:

| Field | Type | Default | Why it is needed |
|---|---|---|---|
| `t_sys_clear_k` | float | `150.0` | Rain noise-temperature rise (§1.2) — cannot be derived from `g_t_dbk` alone |
| `polarization_tilt_deg` | float | `45.0` | `tau` for ITU-R P.838; 45° = circular |
| `antenna_diameter_m` | float | `3.0` | Required by `itur` for the scintillation term |
| `required_margin_db` | float | `10.0` | Window feasibility threshold (Plan 04) |

Add bounds to all existing fields — currently absent (§3.1):

```python
lat:         float = Field(default=30.3398, ge=-90.0,  le=90.0)
lon:         float = Field(default=76.3869, ge=-180.0, le=180.0)
elevation_m: float = Field(default=250.0,   ge=-430.0, le=9000.0)
freq_ghz:    float = Field(default=12.0,    gt=0.1,    le=350.0)   # itur P.676 approx-mode range
```

### 1.2 Functions

```python
def free_space_path_loss_db(slant_range_km: float, freq_ghz: float) -> float:
    """UNCHANGED — the existing formula is correct (§1.1). Copy as-is."""
    return 20*log10(slant_range_km) + 20*log10(freq_ghz) + 92.45
```

```python
def water_vapour_density_gm3(temp_c: float, relative_humidity_pct: float) -> float:
    """RH% -> absolute humidity, for itur's `rho` parameter.

    Magnus:  e_s = 6.1121 * exp(17.502*T / (T + 240.97))   [hPa]
             e   = (RH/100) * e_s
             rho = 216.7 * e / (T + 273.15)                 [g/m^3]

    Replaces the `0.5*(humidity/100)/sin(el)` proxy, which was ~5x too high (§1.4).
    """
```

```python
def atmospheric_attenuation_db(
    lat: float, lon: float, freq_ghz: float, elevation_deg: float,
    rain_rate_mmh: float, temp_c: float, relative_humidity_pct: float,
    pressure_hpa: float, station_height_km: float,
    tau_deg: float = 45.0, antenna_diameter_m: float = 3.0,
) -> AttenuationBreakdown:
    """Replaces calculate_atmospheric_attenuation() entirely.

    Delegates to itur.atmospheric_attenuation_slant_path(..., return_contributions=True),
    which returns (gas, cloud, rain, scintillation, total) in dB.

    That 5-tuple IS the physics receipt of BACKEND_APPROACH §6.3 — surface it, do not
    collapse it to a scalar.

    This single call subsumes four Tier-2 items, because itur applies them internally:
      #10  P.838-3  frequency/polarization-dependent k, alpha   <- from `f`, `tau`
      #11  P.839    latitude-dependent rain height              <- from `lat`, `lon`
      #12  P.618    path-length reduction factors r_001/v_001   <- internal
      #15  P.840    cloud attenuation                           <- CLIMATOLOGICAL ONLY, see §4

    Prefer passing V_t (total column water vapour, kg/m^2) over deriving rho from surface
    RH: Open-Meteo exposes `total_column_integrated_water_vapour`, which is exactly itur's
    V_t parameter and is a far better input for P.676 than a Magnus-derived surface value.
    Keep water_vapour_density_gm3() as the fallback when V_t is unavailable.
    """
```

Return a dataclass, not a float — Plan 04 and the frontend both need the breakdown:

```python
@dataclass(frozen=True)
class AttenuationBreakdown:
    gas_db: float
    cloud_db: float
    rain_db: float
    scintillation_db: float
    total_db: float
```

```python
def snr_db(
    fspl_db: float, attenuation: AttenuationBreakdown, config: LinkBudgetConfig,
) -> float:
    """Link equation — the algebra is CORRECT (§1.2), but G/T must now degrade under rain.

        T_sky_excess = T_m * (1 - 10**(-attenuation.rain_db/10))      # T_m ~= 275 K
        T_sys_rain   = config.t_sys_clear_k + T_sky_excess
        g_t_eff      = config.g_t_dbk - 10*log10(T_sys_rain / config.t_sys_clear_k)

        return (config.eirp_dbw - fspl_db - attenuation.total_db
                + g_t_eff + 228.6 - 10*log10(BANDWIDTH_HZ))

    Only T_sys_clear_k is needed, not antenna gain: the correction is a ratio, so G cancels.
    This roughly DOUBLES the effective dB impact of rain — the highest-value physics fix
    in the whole audit per line of code.
    """
```

```python
def link_budget(config, slant_range_km, elevation_deg, weather) -> LinkResult | None:
    """Top-level entry point. Returns None when elevation_deg <= 0 (§1.9).

    NEVER return 0.0 for a below-horizon SNR. `None` propagates to the API as null and
    to the dataset as a dropped row, keeping train and serve consistent.
    """
```

`LinkResult` carries `snr_db`, `fspl_db`, the `AttenuationBreakdown`, and the effective `g_t_eff_dbk`, so the receipt survives to the API.

---

## 2. Delete

| Target | Reason |
|---|---|
| `data_pipeline.py:24-36` `calculate_atmospheric_attenuation` | Superseded — every one of §1.3(a-d) and §1.4 |
| `data_pipeline.py:38-41` `calculate_snr` | Moves to `link_budget.snr_db` with the rain-noise term |
| `data_pipeline.py:21-22` `calculate_fspl` | Moves unchanged (correct) |
| `data_pipeline.py:10-17` `LinkBudgetConfig` | Duplicate of `main.py:30-37` |
| `main.py:125-129` inline FSPL + `snr_db` + `rain_atten` | §3.1 — the C/N₀ mislabel and the fabricated `rain_atten` |
| `main.py:59-61` `fetch_historical_space_weather` | Empty `pass` stub, never called |

**Sanity check on `k`/`α`:** after wiring, assert `itur.models.itu838.rain_specific_attenuation_coefficients(12.0, 30.0, 45.0)` returns `k` meaningfully above the hardcoded `0.0188`. If it does not, the delegation is not actually taking effect.

---

## 3. Weather ingestion

Both fetchers (`data_pipeline.py:43`, `main.py:77`) need the same three corrections (§1.7):

**(a) Request the right variables.** Currently `rain,relative_humidity_2m,cloud_cover`.

```
&hourly=precipitation,rain,showers,relative_humidity_2m,cloud_cover,
        temperature_2m,surface_pressure,total_column_integrated_water_vapour
&timezone=UTC
```

`total_column_integrated_water_vapour` maps directly to `itur`'s `V_t` parameter and is a better P.676 input than surface RH (§1.2). Verify it is exposed on the archive and previous-runs endpoints, not just the forecast one — if it is missing from either, fall back to `water_vapour_density_gm3()` consistently on **both** sides so features and labels stay comparable.

Use `precipitation` (or `rain + showers`) as the rain rate — `rain` alone **excludes convective showers**, which are exactly the events that cause deep Ku-band fades. `temperature_2m` and `surface_pressure` are newly required by `itur`; they are not currently fetched at all.

**(b) `&timezone=UTC` explicitly.** The `.loc[]` lookup silently depends on Open-Meteo's GMT default matching naive-UTC timestamps.

**(c) Fail loudly.** Replace:

```python
except KeyError:
    rain, hum, cloud = 0.0, 50.0, 0.0     # fabricates clear sky INTO TRAINING LABELS
```

with a raise (pipeline) or an explicit `None`-carrying record (serving). Never substitute fair weather for missing data.

---

## 4. Space-weather features

Per §1.5, `f107_flux` and `k_index` are constant in training, physically negligible above ~3 GHz, and will show **identically zero SHAP contribution forever**.

- Remove both from `FEATURES` (`main.py:75`, `train_xgboost.py:19`, `evaluate_model.py:22`).
- Keep `fetch_live_space_weather()` — Plan 05 still reports `k_index` as **context**, clearly not as a model input.
- Make it band-conditional: below 3 GHz, reinstate them and add a real scintillation term. Leave a comment saying so; do not silently drop the capability.
- Delete the `f107 = 135.0` hardcode and its misleading *"Replace Mock Synthetic Space Weather with Live Ingestion"* comment (`main.py:94-95`), which describes work that was never done.

### `cloud_cover` — read this before assuming §1.6 is fixed

**`itur`'s cloud and scintillation terms are climatological, not data-driven.** `atmospheric_attenuation_slant_path` takes no liquid-water parameter: its P.840 cloud term is driven by `lat`/`lon` and `p` (percentage of time exceeded), and its scintillation term by `p`, `D` and climatology. Neither consumes your `cloud_cover` forecast.

Two consequences:

1. **Delegation alone does NOT give `cloud_cover` a causal path to the label.** Left as-is, it stays a feature that provably cannot affect SNR — the §1.6 spurious-SHAP bug, reintroduced.
2. `cloud_db` and `scint_db` will be **constant across a pass** (same lat/lon, same `p`), so they contribute nothing to within-pass ranking. Harmless in the receipt, but do not present them as live values.

**Open-Meteo has no liquid-water-path variable** (only `cloud_cover`, `cloud_cover_low/mid/high`), so a physically rigorous P.840 term is not available from the current data source. Pick one:

| Option | Action | Verdict |
|---|---|---|
| **(a)** Drop `cloud_cover` from features | Consistent with dropping `f107_flux`/`k_index` | Clean, but loses real information |
| **(b)** Empirical `cloud_cover` → LWP mapping, then `itu840.specific_attenuation_coefficients(f, T)` with explicit `L` | Gives a causal path | A modelling assumption, not physics — must be documented as such |
| **(c)** Keep as a **forecast-reliability** feature, no causal path required | See below | **Recommended** |

**(c) is correct under Plan 02's reframing, and this is the key insight:** once the label is *observed* SNR and the features are *forecasts*, a feature no longer needs a causal path to the label — it needs **predictive value for forecast error**. Cloud cover plausibly predicts when a rain forecast is unreliable. That makes it legitimate, and its SHAP attribution truthful, without any P.840 term.

This distinction only holds after Plan 02. **Under the current framing, option (c) is invalid** — so if Plan 02 is deferred and §6.7 is adopted instead, fall back to option (a).

---

## 5. Tests — `backend/tests/test_link_budget.py`

```python
def test_fspl_reference_value():
    # 700 km, 12 GHz -> 170.9 dB (+/- 0.1)

def test_rain_coefficients_track_frequency():
    """The bug that motivated this plan: k must change with frequency (§1.3a)."""
    k12, _ = rain_specific_attenuation_coefficients(12.0, 30.0, 45.0)
    k30, _ = rain_specific_attenuation_coefficients(30.0, 30.0, 45.0)
    assert k30 > 5 * k12          # ~order of magnitude apart

def test_rain_height_tracks_latitude():
    """The hardcoded 5.0 km was only ever right for Patiala (§1.3b)."""
    assert rain_height(0.0, 0.0) > rain_height(60.0, 0.0)

def test_gaseous_attenuation_magnitude():
    """Old proxy gave 0.25 dB at zenith/50% RH; truth is ~0.05-0.1 dB (§1.4)."""
    assert 0.02 < gas_attenuation_zenith(12.0, rho=7.5) < 0.15

def test_rain_raises_system_noise_temperature():
    """G/T must degrade under rain (§1.2)."""
    assert snr_with_rain < snr_without_rain - rain_attenuation_db   # strictly worse than attenuation alone

def test_below_horizon_returns_none():
    assert link_budget(cfg, slant_range_km=3000, elevation_deg=-5.0, weather=w) is None

def test_low_elevation_path_reduction():
    """No unbounded 28.8 km rain path at the 10-degree threshold (§1.3c)."""
    assert effective_rain_path_km(elevation_deg=10.0) < 15.0
```

---

## 6. Two caveats to carry forward

**P.618's reduction factors are statistical, not instantaneous.** `r_0.01` / `v_0.01` are empirical fits for the 0.01 %-exceeded case, and this system applies them to a per-minute instantaneous rain rate. That is a repurposing. It is far better than `5.0/sin(θ)` with no reduction at all, but it is an approximation and should be documented as one in the report — do not claim strict P.618 compliance.

**`itur` is not fast, and Plan 02 will call it ~10⁵–10⁶ times.** Benchmark a single call before generating the dataset. If it exceeds ~1 ms, either use `itur`'s numpy-array support to vectorize over the whole pass at once, or precompute a lookup table over the `(elevation, rain_rate)` grid and interpolate. `itur` also returns astropy `Quantity` objects — strip to floats (`.value`) at the module boundary so nothing downstream inherits the units machinery.

---

## Acceptance

- [ ] `grep -rn "0.0188\|alpha = 1.15\|5.0 / np.sin" backend/` → no matches
- [ ] `grep -rn "calculate_atmospheric_attenuation\|calculate_snr" backend/` → no matches outside `legacy/`
- [ ] `LinkBudgetConfig` defined exactly once
- [ ] `link_budget()` is the **only** path to an SNR value in the codebase
- [ ] Changing `freq_ghz` 12 → 30 changes rain attenuation by roughly an order of magnitude
- [ ] Changing `lat` 30 → 60 changes rain height
- [ ] All tests in §5 pass
- [ ] Single-call latency benchmarked and recorded in the module docstring
