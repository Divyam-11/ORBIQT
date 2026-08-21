# OrbiQT physics — onboarding guide

Audience: a physicist or RF engineer joining the project who needs to know
exactly what is modelled, what is approximated, what is fabricated, and where
each number comes from. Everything here is traceable to code; worked examples
are reproducible with the snippets at the end.

`docs/PHYSICS_SPEC.md` is the one-page contract. This document is the long
form: derivations, simplifications, guards, and known defects.
For the model that consumes these features, see
[ML_ONBOARDING.md](ML_ONBOARDING.md).

---

## 1. What the system does

OrbiQT answers one question: **within a single satellite pass over a ground
station, which minute is the best moment to downlink?**

The chain is:

```
TLE ──SGP4──> geometry (range, elevation, azimuth)
                    │
   weather ─────────┼──> link budget ──> SNR, C/N0, MODCOD, bitrate
   space weather ───┘                          │
                                               ├──> label for training (offline)
                                               └──> features for ranking (online)
                                                          │
                                            XGBoost pairwise ranker
                                                          │
                                              best minute + payload windows
```

Two things must be kept mentally separate, because the codebase deliberately
separates them:

| | purpose | who consumes it |
|---|---|---|
| **`snr_db_physics`** | deterministic link budget | audit column, never a model feature |
| **`snr_db`** | `snr_db_physics` + seeded stochastic terms | the *label* the ranker learns to order |
| **rank score** | XGBoost output | the UI's "best minute" |

The physics never produces the rank directly. If the physics *did* produce the
rank, evaluation would be circular — the model would be rediscovering the
formula that generated its own target.

---

## 2. Where the physics lives

| file | role |
|---|---|
| [`backend/app/physics.py`](../backend/app/physics.py) | **canonical equations.** FSPL, rain/gas attenuation, rain height, SNR. Pure functions, no I/O. |
| [`backend/app/services/linkbudget.py`](../backend/app/services/linkbudget.py) | serving wrapper: adds MODCOD selection, bitrate, C/N0, outage short-circuit |
| [`backend/data_pipeline.py`](../backend/data_pipeline.py) | offline dataset generation: delegates to `physics.py`, then adds the stochastic label terms |
| [`backend/app/services/legacy.py`](../backend/app/services/legacy.py) | online pass construction: geometry loop + per-minute link budget |
| [`backend/config/dataset.yaml`](../backend/config/dataset.yaml) | all tunable physics constants for dataset generation |
| [`backend/app/config.py`](../backend/app/config.py) | serving-side constants (**note: a different set — see §8**) |

The single-source-of-truth invariant is enforced by a test:
`test_dataset_and_serving_physics_are_identical` in
[`backend/tests/test_ranker_serving.py`](../backend/tests/test_ranker_serving.py).
It checks FSPL, atmospheric attenuation, and SNR agree between the two call
paths. Read §11.1 before trusting it — it only tests one bandwidth.

---

## 3. Conventions

**Units.** Every quantity in the code, without exception:

| symbol | code name | unit |
|---|---|---|
| `d` | `slant_range_km` | km (not m) |
| `f` | `freq_ghz` | GHz (not Hz) |
| `θ` | `elevation_deg` | degrees above local horizon |
| `A` | `azimuth_deg` | degrees, 0 = North, clockwise |
| `B` | `bandwidth_hz` | Hz |
| `R` | `rain_rate_mmh` | mm/h |
| `RH` | `humidity` | percent (0–100), **not** a fraction |
| — | `cloud_cover` | percent (0–100) |
| `F10.7` | `f107_flux` | sfu (10⁻²² W m⁻² Hz⁻¹) |
| `Kp` | `k_index` | dimensionless, 0–9 |
| `h_R` | rain height | km |
| all losses/gains | `*_db` | dB, **losses positive** |

**Sign convention.** Attenuations are stored and returned as *positive dB* and
subtracted in the SNR equation. `rain_attenuation_db = 1.9` means 1.9 dB of
loss. The only sign exception is the noise model in §6, where `pointing_loss_db`
is a zero-mean Gaussian that can be positive (see §11.4 — this is a defect).

**Time.** Everything is timezone-aware UTC. Dataset timestamps are ISO-8601
with a `Z` suffix; serving timestamps use `+00:00`. Naive datetimes are coerced
to UTC by `app/utils.py::ensure_utc`.

**Frame.** Skyfield's `Topos` (WGS84 geodetic lat/lon/height) for the station;
`(satellite - station).at(t).altaz()` gives topocentric look angles.
`satellite.at(t).subpoint()` gives the sub-satellite geodetic point and height
above the WGS84 ellipsoid.

---

## 4. Stage 1 — orbital geometry

### 4.1 Propagation

SGP4 via Skyfield's `EarthSatellite`, initialised from a two-line element set.
No custom propagator, no numerical integration, no force model beyond what SGP4
carries internally (J2–J4 secular, atmospheric drag via B\*, lunisolar
perturbations in the deep-space variant).

The practical consequence a physicist must internalise: **SGP4 accuracy is a
function of TLE age.** Typical along-track error is a few km at epoch, growing
to tens of km within a week for LEO, and dominated by drag mismodelling
thereafter. Position error maps directly to *timing* error on a pass: a 100 km
along-track offset for an object at ~7.5 km/s is ~13 s of pass-time error.

The dataset generator uses real Celestrak TLEs, cached under
`backend/data/tle_cache/`, and the config comments explain the choice of a
recent date window for exactly this reason. **The serving path does not** — see
§11.2, this is the single largest physics defect in the system.

### 4.2 Pass detection

`satellite.find_events(station, t0, t1, altitude_degrees=min_el)` returns event
codes `0 = rise`, `1 = culmination`, `2 = set`, at the configured mask angle
(default 10°, [`data_pipeline.py:1042`](../backend/data_pipeline.py)). A pass is
an AOS→LOS pair; culminations are ignored. Passes with fewer than
`min_pass_samples` (default 5) usable samples are discarded entirely.

### 4.3 Sampling

60 s cadence. `_ceil_to_step` snaps the first sample to a step boundary measured
from UTC midnight, so sample times are reproducible and align across satellites
and stations. Each sample is re-tested against the mask angle
([`data_pipeline.py:1069`](../backend/data_pipeline.py)) — Skyfield's event
solver and the sampled grid can disagree by a few tenths of a degree at the
edges.

### 4.4 What is *not* modelled

- **Atmospheric refraction.** `altaz()` is called without `temperature_C` /
  `pressure_mbar`, so altitudes are geometric, not apparent. Refraction is
  ≈0.09° at 10° elevation and ≈0.5° at the horizon. Since the mask is 10° this
  is a sub-percent effect on range, but it does shift AOS/LOS by a second or two.
- **Light-time / aberration.** Negligible at LEO ranges (2 ms at 600 km).
- **Earth orientation beyond Skyfield's built-in model.**
- **Station keeping / manoeuvres.** SGP4 has no knowledge of a burn between the
  TLE epoch and the sample time.
- **Terrain masking.** The horizon is a clean 10° cone; no local topography.

---

## 5. Stage 2 — the link budget

All of §5 is implemented in
[`backend/app/physics.py`](../backend/app/physics.py) and wrapped by
[`linkbudget.py::link_budget`](../backend/app/services/linkbudget.py).

### 5.1 Free-space path loss

```
FSPL(dB) = 20·log₁₀(d_km) + 20·log₁₀(f_GHz) + 92.45
```

[`physics.py:25`](../backend/app/physics.py). This is Friis in engineering form.
The constant is not arbitrary:

```
20·log₁₀(4π·10⁹·10³ / c) = 20·log₁₀(4π·10¹² / 2.998×10⁸) = 20·log₁₀(4.1916×10⁴) = 92.45
```

Guards: `freq_ghz <= 0` raises; range is floored at 1e-9 km to avoid `log(0)`.
The function is vectorised — it accepts a scalar or a NumPy array and returns
the matching type. The dataset generator calls it per-sample; nothing currently
exploits the vector path, but do not break it.

### 5.2 Atmospheric attenuation

[`physics.py:39`](../backend/app/physics.py),
`calculate_atmospheric_components`, returns `(rain_loss, gas_loss)` separately
so the CSV can audit them independently. `calculate_atmospheric_attenuation` is
just their sum.

**Rain.**

```
γ_R  = k · R^α · (f / f_ref)²            [dB/km, specific attenuation]
L_s  = h_R(φ) / sin θ                    [km, slant path through the rain layer]
A_R  = γ_R · L_s                         [dB]
```

with defaults `k = 0.0188`, `α = 1.15`, `f_ref = 12 GHz`.

The `k·R^α` form is the ITU-R P.838 power law and the defaults sit in the
neighbourhood of published Ku-band coefficients. **But the code does not use
P.838's frequency-dependent `k(f)`, `α(f)` tables.** It fixes both at the Ku
reference and applies its own `(f/12)²` roll-off. Consequences:

- Near 12 GHz the model is roughly right by construction.
- At VHF the scaling is `(0.1458/12)² = 1.48×10⁻⁴`, i.e. rain attenuation is
  effectively zero. The pipeline docstring states this is intentional and it is
  physically correct in direction — VHF really is rain-insensitive.
- Far above Ku the `f²` law under-predicts; real `k(f)` steepens and then
  saturates.

**Rain height** — [`physics.py:35`](../backend/app/physics.py):

```
h_R(φ) = max(1.0, 5.0 − 0.015·|φ|)   [km]
```

A linear stand-in for ITU-R P.839's isotherm-height maps: 5.00 km at the
equator, 4.54 km at Patiala (30.34°N), 4.10 km at 60°. Real P.839 falls off
faster poleward. The 1 km floor prevents a pathological path length at extreme
latitude.

**Gaseous absorption.**

```
A_g = 0.5 · (f / f_ref)^0.5 · (RH / 100) / sin θ    [dB]
```

This is a deliberate one-line stand-in for ITU-R P.676, **not** a line-by-line
model. Absent: the 22.235 GHz water-vapour line, the 60 GHz oxygen complex,
pressure and temperature dependence, and any use of absolute water-vapour
density ρ (g/m³) — the code consumes relative humidity directly. Magnitudes are
plausible in Ku (≈0.39 dB at 40° elevation, 50% RH) but the frequency shape is
not trustworthy outside the band it was tuned for.

**Slant-path geometry.** Both terms carry a `1/sin θ` cosecant factor — the flat
-slab airmass approximation. Compared with ITU-R P.618 this omits:

- the station-height subtraction, `(h_R − h_S)/sin θ`;
- the horizontal reduction factor `r₀.₀₁` that accounts for finite rain-cell
  extent (real cells are ~2–5 km wide, so a long low-elevation path does not see
  uniform rain);
- the statistical 0.01%-of-time scaling that makes P.618 an *availability*
  model rather than an instantaneous one.

The airmass factor at the working mask angles:

| θ | 1/sin θ | rain @ 5 mm/h, 12 GHz | gas @ 70% RH |
|---|---|---|---|
| 5° | 11.47 | 6.24 dB | 4.02 dB |
| 10° | 5.76 | 3.13 dB | 2.02 dB |
| 20° | 2.92 | 1.59 dB | 1.02 dB |
| 40° | 1.56 | 0.85 dB | 0.55 dB |
| 90° | 1.00 | 0.54 dB | 0.35 dB |

**What is absent entirely from the link budget:**

- **Cloud liquid-water attenuation** (ITU-R P.840). `cloud_cover` is carried
  through the whole pipeline as an ML feature but **never enters the physics.**
- **Ionosphere.** No TEC, no Faraday rotation, no ionospheric scintillation.
  `f107_flux` and `k_index` are likewise ML-features-only. This matters most for
  the VHF ISS link, where Faraday rotation and ionospheric scintillation would
  realistically dominate the error budget and are simply not there.
- **Tropospheric scintillation** as a physical term — it appears only as an
  additive noise draw in the *label* (§6), never in `snr_db_physics`.
- **Polarisation mismatch, feeder loss, radome loss, antenna pattern.**
- **Doppler.** Range rate is computed nowhere in the serving path
  (`GeometrySample.range_rate_km_s` exists in `domain/models.py` and is always
  left at its 0.0 default).

### 5.3 Carrier-to-noise

[`physics.py:85`](../backend/app/physics.py):

```
SNR(dB) = EIRP − FSPL − A_atm + G/T + 228.6 − 10·log₁₀(B)
```

`228.6` is `−10·log₁₀(k_B)` with `k_B = 1.380649×10⁻²³ J/K`. This is the
standard C/N form: received carrier power over thermal noise `k_B·T·B`, with the
receive system's gain and noise temperature folded into the single figure of
merit G/T (dB/K).

C/N0 is then recovered in
[`linkbudget.py:122`](../backend/app/services/linkbudget.py):

```
C/N₀(dBHz) = SNR + 10·log₁₀(B) = EIRP − FSPL − A_atm + G/T + 228.6
```

Note the useful property: **C/N0 is bandwidth-independent, C/N is not.** This is
why the bandwidth defect in §11.1 corrupts `snr_db` while leaving `cn0_dbhz`
correct.

Guards: `bandwidth <= 0` raises. Elevation is clamped to ≥0.1° and `sin θ` to
≥1e-6 before the cosecant; given the 0.1° clamp the 1e-6 floor is unreachable
(`sin 0.1° = 1.75×10⁻³`). With the 10° operational mask the airmass factor never
exceeds 5.76.

`link_budget` short-circuits to a zeroed result with `snr_db = None` and
`modcod = "outage"` when `elevation_deg <= 0` or `slant_range_km <= 0`.
Downstream, `None` is coerced to `0.0` in
[`legacy.py`](../backend/app/services/legacy.py) — be aware that a
zero in `snr_db` may mean "geometrically impossible", not "0 dB".

### 5.4 MODCOD and throughput

[`linkbudget.py:19`](../backend/app/services/linkbudget.py) defines a ladder of
`(name, SNR threshold dB, bits/symbol)`:

| MODCOD | threshold | bits/sym | check |
|---|---|---|---|
| outage | −999 | 0.0 | — |
| BPSK-1/2 | 3 | 0.5 | 1 × 1/2 ✓ |
| QPSK-1/2 | 6 | 1.0 | 2 × 1/2 ✓ |
| QPSK-3/4 | 9 | 1.5 | 2 × 3/4 ✓ |
| 8PSK-2/3 | 12 | 2.0 | 3 × 2/3 ✓ |
| 16APSK-3/4 | 16 | 3.0 | 4 × 3/4 ✓ |
| 32APSK-4/5 | 21 | 4.0 | 5 × 4/5 ✓ |

The spectral efficiencies are internally consistent. Selection walks the ladder
and keeps the highest rung whose threshold is met, then
`bitrate_bps = symbol_rate × bits_per_symbol`.

**The thresholds are dimensionally mismatched with what they are compared
against** — see §11.3. Threshold tables of this shape are Es/N0 (or Eb/N0)
tables; the code compares them to C/N measured in the full 36 MHz noise
bandwidth. With `symbol_rate = 2 MSym/s`:

```
Es/N₀ = C/N + 10·log₁₀(B / R_s) = SNR + 10·log₁₀(36×10⁶ / 2×10⁶) = SNR + 12.55 dB
```

so MODCOD selection is systematically ~12.6 dB conservative.

---

## 6. Stage 3 — the observed-SNR label

Offline only, [`data_pipeline.py:1095–1134`](../backend/data_pipeline.py):

```
snr_db = snr_db_physics + scintillation + pointing_loss + station_offset
```

with, per `config/dataset.yaml`:

| term | draw | σ (dB) | cadence |
|---|---|---|---|
| `scintillation_db` | `N(0, σ)` | 0.8 | per sample, i.i.d. |
| `pointing_loss_db` | `N(0, σ)` | 0.4 | per sample, i.i.d. |
| `station_offset_db` | `N(0, σ)` | 1.2 | **once per station**, fixed for the whole dataset |

A single `np.random.default_rng(seed)` (`seed: 1337`) drives all draws
sequentially, so the dataset is bit-reproducible **only** for an identical
satellite×station iteration order and identical pass detection. Change the
station list, the date range, or the TLEs and every noise draw shifts.

Three properties of this noise model matter enormously for interpreting model
results, and a new physicist should push back on all three:

1. **Scintillation is i.i.d. and elevation-independent.** Real tropospheric
   scintillation variance scales roughly as `(1/sin θ)^1.2` and is strongly
   time-correlated over seconds-to-minutes. Modelling it as white noise means it
   carries *no* learnable structure — it is pure label noise.
2. **Station offset is constant within a pass**, so it cancels exactly in a
   within-pass pairwise ranking. Same for every per-satellite RF parameter
   (EIRP, G/T, frequency, bandwidth). None of these can help or hurt the ranker.
3. Therefore, after the constants cancel and the white noise is unlearnable,
   **the only learnable signal left in the label is the geometry** — range and
   elevation, which move monotonically together within a pass.

That is the physical explanation for the headline evaluation result: the trained
ranker scores NDCG 0.9613 against an elevation-only baseline of 0.9790
(`sat_xai_ranker.metadata.json`). The model is not underperforming because it is
badly tuned. It is underperforming because **the label, by construction,
contains almost nothing that elevation does not already capture.** Any serious
attempt to make the ranker earn its place has to start by putting learnable
structure into the label — elevation-dependent scintillation, temporally
correlated fades, a cloud-attenuation term, an ionospheric term for the VHF link
— not by tuning hyperparameters.

---

## 7. Stage 4 — the model's view

The ranker receives exactly seven columns, in this order
([`app/services/ranker.py:15`](../backend/app/services/ranker.py)):

```
slant_range_km, elevation_deg, rain_rate_mmh, humidity,
cloud_cover, f107_flux, k_index
```

The contract is enforced at load: the metadata's declared feature list *and* the
booster's own `feature_names` must both equal this tuple, else
`RankerConfigurationError`. Order matters — the matrix is built by positional
selection.

Deliberately excluded: `snr_db_physics`, `snr_db`, `fspl_db`, `l_atm_db`, and
every other derived column. Including `snr_db_physics` would hand the model the
closed-form expression that generated its own target.

**Learning setup.** `objective = rank:pairwise`, groups = passes. Relevance is
the within-pass dense rank of `snr_db`, zero-based
(`train_xgboost.py::load_training_frame`), so a 15-sample pass has relevance
labels 0…14. Splits are chronological at pass granularity — a pass is never cut
across train and test.

---

## 8. Configuration surface

**This is the trap.** There are two independent sets of physics constants and
they do not agree.

*Dataset generation* — `backend/config/dataset.yaml`, per-satellite:

```yaml
- name: "ISS (ZARYA)"     freq_ghz: 0.1458   eirp_dbw: 10.0   g_t_dbk: -5.0   bandwidth_hz: 25000
- name: "SENTINEL-1A"     freq_ghz: 12.0     eirp_dbw: 50.0   g_t_dbk: 15.0   bandwidth_hz: 36000000
```

*Serving* — [`app/config.py`](../backend/app/config.py):

- `freq_ghz`, `eirp_dbw`, `g_t_dbk` come from the **request** (user-supplied, defaults 12 GHz / 50 dBW / 15 dB/K)
- `bandwidth_hz = 36e6` — **global, line 46**, regardless of satellite
- `symbol_rate = 2e6` — global, line 47
- `contact_min_elevation_deg = 10.0`, `contact_sample_seconds = 60`
- `protocol_overhead_frac = 0.12`, `retransmission_allowance_frac = 0.05`, `acquisition_delay_s = 20`
- nominal environment: `rain 0.0 mm/h`, `humidity 50%`, `cloud 0%`, `F10.7 135 sfu`, `Kp 2.0`

Nothing reconciles the two. §11.1 is the direct consequence.

---

## 9. Worked examples

Reproduce all of these with the script in §12.

### A — Sentinel-1A, Ku-band, clear sky

Inputs: `d = 800 km`, `θ = 40°`, `f = 12 GHz`, `EIRP = 50 dBW`, `G/T = 15 dB/K`,
`R = 0`, `RH = 50%`, `φ = 30.34°N`, `B = 36 MHz`.

```
h_R      = max(1, 5.0 − 0.015×30.34)          = 4.5449 km
FSPL     = 20log₁₀(800) + 20log₁₀(12) + 92.45 = 172.095 dB
A_R      = 0 (no rain)                        = 0.0000 dB
A_g      = 0.5 × 1 × 0.5 / sin40°             = 0.3889 dB
SNR      = 50 − 172.095 − 0.389 + 15 + 228.6 − 75.563 = 45.553 dB
C/N₀     = 45.553 + 75.563                    = 121.116 dBHz
MODCOD   = 32APSK-4/5 (≥21 dB), 4.0 bits/sym
bitrate  = 2×10⁶ × 4.0                        = 8.000 Mbps
Es/N₀    = 45.553 + 12.553                    = 58.105 dB   ← what the ladder *should* see
```

### B — same geometry, heavy rain

`R = 10 mm/h`, `RH = 90%`:

```
A_R = 0.0188 × 10^1.15 × 1² × (4.5449/sin40°) = 1.878 dB
A_g = 0.5 × 1 × 0.9 / sin40°                  = 0.700 dB
SNR = 43.364 dB     (2.19 dB degradation)
MODCOD unchanged — 22 dB of margin absorbs it
```

Sanity check on the exponent: 10 mm/h is a heavy shower and costs under 2 dB at
40° elevation in Ku. That is on the low side of ITU-R P.618 for the same
conditions, consistent with the missing reduction-factor and statistical scaling
noted in §5.2.

### C — ISS, VHF — exposes the bandwidth defect

`d = 600 km`, `θ = 40°`, `f = 0.1458 GHz`, `EIRP = 10 dBW`, `G/T = −5 dB/K`:

```
FSPL       = 131.288 dB
A_R        = 0.000000 dB   ← (0.1458/12)² kills it, correctly
A_g        = 0.0429 dB
SNR @ 25 kHz (dataset)  = 58.290 dB
SNR @ 36 MHz (serving)  = 26.706 dB
                  Δ     = 31.584 dB = 10·log₁₀(36×10⁶ / 25×10³)
```

The two paths disagree by 31.6 dB on identical geometry. See §11.1.

---

## 10. Numerical guards, in one place

| guard | location | effect |
|---|---|---|
| `freq_ghz <= 0` → raise | `calculate_fspl`, `calculate_atmospheric_components` | fail loud |
| `bandwidth <= 0` → raise | `calculate_snr` | fail loud |
| range floored at 1e-9 km | `calculate_fspl` | avoids `log(0)` |
| elevation floored at 0.1° | `calculate_atmospheric_components` | caps airmass at 573× |
| `sin θ` floored at 1e-6 | same | unreachable given the 0.1° clamp |
| `R` floored at 0 | same | negative rain from a bad feed can't produce gain |
| `RH` floored at 0 | same | ditto |
| `h_R` floored at 1 km | `rain_height_km` | polar sanity |
| `θ ≤ 0` or `d ≤ 0` → outage | `link_budget` | `snr_db = None`, bitrate 0 |
| non-finite feature → raise | `PairwiseRanker._matrix` | NaN never reaches the model |

---

## 11. Known physics defects

These are live issues, verified by execution, not hypotheticals. A new
physicist should not trust the affected outputs until they are fixed.

### 11.1 Serving uses one global bandwidth; the dataset uses per-satellite

`Settings.bandwidth_hz = 36e6` applies to every request, while
`dataset.yaml` gives ISS 25 kHz. Measured over a full simulated pass:

```
ISS serving snr_db : 17.7 → 21.1 dB
ISS dataset snr_db : 48.1 → 62.3 dB
```

Exactly the 31.6 dB of §9C. The model is scored at inference on a physics that
does not match the one that produced its training labels. `cn0_dbhz` is
unaffected (bandwidth-independent).

`test_dataset_and_serving_physics_are_identical` does not catch this because it
only ever compares at 36 MHz.

### 11.2 Serving propagates 2.5–3 year old synthetic TLEs

`app/ingest/tle.py:18` hardcodes three TLEs with zero drag terms and rounded
inclinations, epochs in 2023–2024. Measured against the current date:

```
SENTINEL-1A  tle_age_hours = 25948  (3.0 yr)
ISS (ZARYA)  tle_age_hours = 23056  (2.6 yr)
NOAA 19      tle_age_hours = 23056  (2.6 yr)
```

Real Celestrak TLEs sit unused in `backend/data/tle_cache/`.
`refresh_from_celestrak` exists and is never called. At this age SGP4 output is
not a position estimate in any meaningful sense — AOS/LOS times and all live
tracker positions should be treated as fiction until this is fixed.

### 11.3 MODCOD thresholds are Es/N0 applied to C/N

§5.4. A constant ~12.6 dB pessimism in modulation selection and therefore in
every throughput figure. Fix by thresholding on `C/N₀ − 10log₁₀(R_s)`, or by
defining `bandwidth_hz` as the symbol-rate-matched noise bandwidth.

### 11.4 `pointing_loss_db` is zero-mean

A pointing *loss* is strictly non-negative — mispointing can only reduce
received power. `N(0, 0.4)` gives the spacecraft positive antenna gain from
mispointing on half of all samples. A half-normal, or a
`G(0) − G(δ)` term from an actual antenna pattern with `δ ~ Rayleigh`, would be
physical.

### 11.5 Five of seven features are frozen at inference

`legacy.py::_weather_values` returns the `Settings` nominals and never calls
the live `WeatherService`. Every online prediction sees:

| feature | live value | training range | in range? |
|---|---|---|---|
| `cloud_cover` | 0.0 | 0.93 – 100 | **no** |
| `f107_flux` | 135.0 | 94 – 116.7 | **no** |
| `humidity` | 50.0 | 49.1 – 98.6 | yes (edge) |
| `rain_rate_mmh` | 0.0 | 0 – 2.53 | yes (edge) |
| `k_index` | 2.0 | 1.25 – 2.21 | yes (edge) |

Two features are outside the training support entirely, so the tree splits on
them are extrapolation. Effectively only range and elevation drive live ranking.

### 11.6 Environmental inputs may be silently nominal

`_payload_items` in `data_pipeline.py` accepts only list-of-dicts payloads, but
NOAA SWPC's `/products/` endpoints return a header row plus array rows. The
checked-in Kp cache is dict-shaped, so it cannot have come verbatim from that
URL. A cold fetch would likely yield zero Kp rows and fall back silently to
`nominal_k_index = 2.0`. Verify with one live fetch before trusting a
regenerated dataset. The `space_weather_source` column is the audit trail —
check it reads `noaa_swpc`, not `nominal_fallback`.

---

## 12. How to validate a physics change

Run everything from `backend/`.

**Unit-level: does the change preserve the training/serving invariant?**

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest tests -q
```

(The `PYTEST_DISABLE_PLUGIN_AUTOLOAD` is unrelated to physics — an installed
`dash` plugin breaks collection.)

**Reproduce every number in §9:**

```bash
python -c "
from app.physics import *
from app.services.linkbudget import link_budget
from app.config import LinkBudgetConfig, Settings
import numpy as np
s = Settings()
c = LinkBudgetConfig(lat=30.3398, lon=76.3869, freq_ghz=12.0, eirp_dbw=50.0, g_t_dbk=15.0)
b = link_budget(800.0, 40.0, c, 0.0, 50.0, s)
print('h_R  ', rain_height_km(c.lat))
print('FSPL ', calculate_fspl(800.0, 12.0))
print('rain/gas', calculate_atmospheric_components(c.lat, c.lon, 12.0, 40.0, 0.0, 50.0))
print('SNR  ', b.snr_db, 'CN0', b.cn0_dbhz, b.modcod, b.bitrate_bps)
print('EsN0 ', b.snr_db + 10*np.log10(s.bandwidth_hz/s.symbol_rate))
"
```

**Regenerate the dataset and retrain** (network required for TLEs, weather,
space weather; cached inputs are reused when present):

```bash
python data_pipeline.py --config config/dataset.yaml
```

Then check the manifest before anything else — `manifest.json` records row and
pass counts, per-satellite/per-station breakdowns, TLE epochs and sources, and
the distribution of `weather_source` / `space_weather_source`. **If either
source column shows `nominal_fallback`, the run is not usable as evidence.**

```bash
python train_xgboost.py --data data/datasets/historical_multi_target_v1/historical_training_data.csv
```

The report prints NDCG against the elevation-only baseline. Read §6 before
interpreting a negative `ndcg_minus_elevation_baseline` as a modelling failure.

**A physics change is only complete when all four hold:**

1. `tests/` passes, including the training/serving identity test.
2. The identity test covers the parameter you changed (add a case if not — §11.1
   is exactly the failure mode of an under-specified invariant test).
3. `data_pipeline.py` and `linkbudget.py` both still route through
   `app/physics.py`. Never fork an equation into a caller.
4. The manifest shows real sources, and any changed constant is in
   `dataset.yaml` or `config.py`, not inlined at a call site.

---

## 13. Symbol glossary

| symbol | meaning | code |
|---|---|---|
| `d` | slant range, station to satellite | `slant_range_km` |
| `θ` | elevation angle above local horizon | `elevation_deg` |
| `φ` | station geodetic latitude | `station_lat` / `config.lat` |
| `f` | downlink centre frequency | `freq_ghz` |
| `f_ref` | rain-coefficient reference frequency, 12 GHz | `rain_reference_freq_ghz` |
| `B` | receiver noise bandwidth | `bandwidth_hz` |
| `R_s` | symbol rate | `symbol_rate` |
| `EIRP` | equivalent isotropically radiated power | `eirp_dbw` |
| `G/T` | receive figure of merit | `g_t_dbk` |
| `k_B` | Boltzmann constant, as `+228.6 dB` | literal in `calculate_snr` |
| `γ_R` | specific rain attenuation, dB/km | intermediate |
| `k`, `α` | P.838 power-law coefficients | `rain_k`, `rain_alpha` |
| `h_R` | rain-layer height | `rain_height_km()` |
| `L_s` | slant path through rain layer | intermediate |
| `A_R`, `A_g` | rain / gaseous attenuation | `rain_attenuation_db`, `gas_attenuation_db` |
| `A_atm` | total atmospheric loss | `l_atm_db` |
| `C/N` | carrier-to-noise in `B` | `snr_db` |
| `C/N₀` | carrier-to-noise-density | `cn0_dbhz` |
| `E_s/N₀` | symbol energy to noise density | not computed — see §11.3 |

---

## 14. Reference reading

The recommendations the model gestures at, in the order worth reading them:

- **ITU-R P.618** — propagation data and prediction methods for Earth-space
  paths. The parent document; §2.2 is the rain-attenuation method the code
  approximates.
- **ITU-R P.838** — specific attenuation model for rain. Source of the `k·R^α`
  form and of the `k(f)`, `α(f)` tables the code replaces with a fixed pair plus
  an `f²` roll-off.
- **ITU-R P.839** — rain height model. What `rain_height_km` linearises.
- **ITU-R P.676** — attenuation by atmospheric gases. What the one-line humidity
  term stands in for.
- **ITU-R P.840** — attenuation due to clouds and fog. Currently unimplemented;
  the natural home for `cloud_cover` if it is ever to be more than an ML feature.
- **ITU-R P.531** — ionospheric propagation effects. Relevant to the VHF link
  and to giving `f107_flux` / `k_index` a physical role.
- **Vallado, *Fundamentals of Astrodynamics and Applications*** — SGP4 and TLE
  semantics, including why element-set age dominates the error budget (§11.2).
- **Skyfield documentation** — the `Topos`, `altaz`, `subpoint`, and
  `find_events` semantics this codebase depends on.
