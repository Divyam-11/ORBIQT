# Legacy handoff — data sources, APIs, and what we learned

Written 2026-08-28, at the end of the T0–T9 reliability programme, for a
successor project that reframes **SNR prediction as a supervised regression
problem** instead of pairwise ranking.

This document is self-contained on purpose. You should be able to rebuild the
entire data layer in a new repository from this file alone, without reading the
old codebase. Where a detail only exists in code, the file and line are cited so
you can go and copy it.

**Nothing here is a recommendation to reuse the old code.** The parts worth
carrying are the *provider knowledge* and the *findings*. Those took the longest
to establish and are the easiest to lose.

---

## 1. Read this before you design the new label

This is the single most important section in the document. Everything else is
plumbing you can rebuild; this is the thing that will silently invalidate months
of work if you miss it.

### How `snr_db` is currently built

`backend/data_pipeline.py:750-754`:

```python
snr_db_physics = calculate_snr(fspl, l_atm, link_config)   # closed form, deterministic
snr_db = snr_db_physics + scintillation + pointing_loss + station_offset
```

and `calculate_snr` (`backend/app/physics.py:210`) is exactly:

```python
snr_db = eirp_dbw - fspl_db - l_atm_db + g_t_dbk + 228.6
         - 10*log10(bandwidth_hz) - polarization_loss_db
```

with

```python
fspl_db  = 20*log10(range_km) + 20*log10(freq_ghz) + 92.45
l_atm_db = rain_db + gas_db + ionospheric_db
```

### Why this makes regression look easy and mean nothing

The label is a **closed-form deterministic function of the features**, plus
noise. Concretely, for a fixed satellite/station pair, `eirp`, `g_t`,
`bandwidth`, `polarization_loss` and `freq` are all **constants from
configuration**. So the entire label reduces to:

```
snr_db = C(satellite, station) - 20*log10(range_km) - l_atm_db + noise
```

A regression model will learn this almost perfectly and tell you nothing about
the real world. It is a curve-fit to an equation we wrote ourselves.

### The noise floor — your actual RMSE ceiling

The three additive terms are drawn from `np.random.default_rng(1337)`, with
standard deviations in `backend/config/dataset.yaml:82-85`:

| Term | Std (dB) | Drawn |
|---|---:|---|
| `scintillation_db` | 0.8 | **per row** — irreducible |
| `pointing_loss_db` | 0.4 | **per row** — irreducible |
| `station_offset_db` | 1.2 | **once per station** — fully learnable |

Measured on the v2 dataset (8,183 rows):

```
scintillation std = 0.8010     pointing std = 0.4028
station_offset:  kmitl = +0.0459 (1 unique value)
                 miyun = +0.5687 (1 unique value)
label - physics residual: mean = +0.4140, std = 0.9361
```

**Therefore: the best achievable RMSE against this label is
`sqrt(0.8² + 0.4²) = 0.894 dB`, and no model can beat it.** The station offset
is a single constant per station, so any model with access to `station_id`
absorbs it into an intercept.

If your new model reports RMSE meaningfully below ~0.89 dB, you have a leak, not
a result. If it reports ~0.9 dB, it has perfectly recovered a formula we wrote.
Neither outcome is a finding.

### What this means for your reframe

The old project hit exactly this wall from the ranking side. Recorded in
`00-INDEX.md` as F5/F6 and confirmed twice:

- v1 ranker: nDCG **−0.0176** vs. sorting by elevation.
- v2 ranker (6 months, 1,137 passes, correct roster): nDCG **−0.0018** vs. the
  same baseline. Better, still negative.

The learned model never beat `sort by elevation_deg`, because with this label
**elevation essentially *is* the answer**:

```
corr(slant_range_km, snr_db) = -0.8651
corr(elevation_deg,  snr_db) = +0.7105
```

Regression will not escape this by changing the loss function. Your options, in
descending order of how much they'd actually be worth:

1. **Get measured SNR.** Real telemetry, a SatNOGS-style receiver, or any
   observed link measurement. Then the physics becomes a *feature* (or a
   baseline to beat) rather than the target, and the residual is a genuine
   learning problem. This is the only option that makes the ML claim real.
2. **Predict the residual, not the level.** Target
   `snr_measured - snr_physics`. With the current synthetic label this is
   provably pure noise, so it only works with option 1's data. This was the
   "residual reframe" the old project selected as future work.
3. **Keep the synthetic label but be explicit** that the exercise is
   *surrogate modelling* — learning a fast approximation of a known simulator.
   That is a legitimate framing with real uses (speed, differentiability), but
   you must not present it as prediction. State the 0.894 dB floor up front.

If you go with (3), say so in your abstract. The failure mode that destroyed the
credibility of the old ranker was presenting a curve-fit as a prediction.

---

## 2. Data sources — the full research record

Every provider below was verified working. No key is needed for anything except
Space-Track.

### 2.1 Space-Track — historical TLEs (`gp_history`)

**The one that took the most work, and the one you cannot replace.**

The problem it solves: fetching a *current* TLE and propagating it backwards
across months reintroduces enormous error (unmodelled drag ≈ 1–3 km/day
along-track). For any historical dataset spanning more than ~1 week you need
**the element set that was current on each sample's date**. Celestrak's live GP
endpoint cannot give you that. Space-Track's `gp_history` class can.

**Auth is a session cookie, not basic auth.** A plain `GET` with credentials
fails. Implementation: `backend/app/ingest/spacetrack.py:140-156`.

```
POST https://www.space-track.org/ajaxauth/login
     data: identity=<SPACETRACK_USER>, password=<SPACETRACK_PASSWORD>
     → sets a session cookie; reuse the same requests.Session

GET  https://www.space-track.org/basicspacedata/query/class/gp_history/
       NORAD_CAT_ID/25544/
       EPOCH/2026-01-29--2026-08-20/
       orderby/EPOCH%20asc/format/json
```

| Detail | Value |
|---|---|
| Credentials | `SPACETRACK_USER` / `SPACETRACK_PASSWORD` in `backend/.env` (gitignored, untracked — **keep it that way**) |
| Rate limits | **< 30 queries/minute and < 300/hour** ([documentation](https://www.space-track.org/documentation)) |
| Policy | `GP_HISTORY` is a one-time-per-object history download — **cache the raw JSON on disk and never re-fetch** |
| User-Agent | `orbiqt-historical-dataset-builder/1` |
| Timeout | 30 s |
| Rows returned | ISS 732 element sets, SDGSAT-1 858, for a padded 6-month window |
| Response fields | `TLE_LINE0` / `TLE_LINE1` / `TLE_LINE2` (also accepts `LINE1`/`LINE2`, `OBJECT_NAME`) |

**Join rule that matters:** for each sample timestamp, select the **latest epoch
at or before** that timestamp — never the nearest, which would use elements from
the future. Then assert the resulting age is under your gate. The old pipeline
used a 72 h gate and the worst observed age was 59.54 h.

**Failure policy: fail the build.** A missing history or an epoch gap above the
age limit raises. Never silently substitute a nearest cached epoch — that is the
bug the whole programme existed to remove.

Pad your query window ~3 days before your dataset start so the first samples
have a preceding epoch.

### 2.2 Celestrak — live TLEs

Runtime only. No key, no auth.

```
GET https://celestrak.org/NORAD/elements/gp.php?CATNR=25544&FORMAT=TLE
```

`backend/app/ingest/celestrak.py:127`.

| Detail | Value |
|---|---|
| Refresh interval | 6 h (was 24 h — see §5, "the interval trap") |
| Warn threshold | 24 h **from the element epoch** |
| Hard degrade | 72 h **from the element epoch** |
| Cache | one `.tle` file per `{norad}_{epoch}` |
| Failure policy | serve the cached element set and report its real age and source; never substitute silently |

**Ages are measured from the TLE epoch, not from fetch time.** A freshly fetched
TLE can already be 36 h old. This distinction caused a real bug: a 24 h *fetch*
interval let served elements reach ~29 h past epoch before a refresh was even
considered.

Justification for the 72 h gate, if you need to defend it: past 72 h the
along-track uncertainty exceeds the length of the pass itself, so a confident
AOS time is no longer meaningful.

### 2.3 Open-Meteo — weather

No API key. Free for non-commercial use. **Two different APIs, and which is
correct depends on which side of the system you are on.**

| | Use | Endpoint |
|---|---|---|
| **Archive** | training / historical | `https://archive-api.open-meteo.com/v1/archive` |
| **Forecast** | runtime / future passes | `https://api.open-meteo.com/v1/forecast` |

Archive query (`backend/app/ingest/environment.py:89`):

```
?latitude={lat}&longitude={lon}
&start_date=2026-02-01&end_date=2026-08-20
&hourly=rain,relative_humidity_2m,cloud_cover
&timezone=UTC
```

Runtime adds `temperature_2m` (`backend/app/services/weather.py:20,50`).

**Keep the variable names aligned between the two** or your training and serving
distributions silently differ.

Notes:

- Hourly data, **interpolated to minute** resolution in the pipeline.
- Archive is ERA5 reanalysis; forecast is a forecast. There *is* a
  reanalysis-vs-forecast distribution gap. The old project accepted it and
  recorded it honestly in a `weather_source` column. The defence: at a **2-hour
  prediction horizon** forecast skill is close to analysis quality. That is not
  true at T+3 days — if you widen the horizon, revisit this.
- Coverage verified: complete minute grids for both stations,
  2026-02-01 → 2026-08-20, 289,440 rows/station, no missing values after
  interpolation.
- **Still unverified** (was open at handoff): the archive API's exact lag behind
  "now", and the free-tier rate limit. Check both before a large backfill.

### 2.4 NOAA SWPC — F10.7 and Kp, runtime

No key. `backend/app/ingest/catalog.py:135-136`.

```
F10.7:  https://services.swpc.noaa.gov/json/f107_cm_flux.json
Kp:     https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json
```

**Use the `flux` field** from the F10.7 product — the reported 2800 MHz
observation. Do **not** substitute the adjusted, smoothed, or predicted series;
keeping the semantics identical between training and serving is the whole point.

**These are not usable as a long history.** Measured during T7: the F10.7
endpoint returned only **35 dates** (34 usable rows) covering 2026-07-17 →
2026-08-20, and the Kp endpoint did not cover the same interval completely. For
anything longer than about a month, use GFZ.

### 2.5 GFZ Potsdam — F10.7 and Kp, long history

No key. A single fixed-width text file covering 1932 → present.

```
https://www-app3.gfz-potsdam.de/kp_index/Kp_ap_Ap_SN_F107_since_1932.txt
```

`backend/app/ingest/catalog.py:137`.

- Returned **1,608 native 3-hour records** for 2026-02-01 → 2026-08-20.
- Each row carries the observed daily F10.7 and one native Kp band.
- **Kp is step-wise at 3-hour cadence and must never be linearly
  interpolated.** Join by selecting the most recent timestamp at or before each
  sample.
- A rare day with missing F10.7 is carried forward from the nearest real daily
  observation and labelled `gfz_kp_f107_carry_forward` — *not* replaced with a
  nominal mean. Preserve that distinction; it is the difference between a gap
  you can audit and a fabricated number.
- Resulting spread: F10.7 σ ≈ **23.8 SFU** over the window, versus **8.4 SFU**
  in the old 7-day v1 dataset. That widening was the point.

[Dataset citation](https://dataservices.gfz-potsdam.de/panmetaworks/showshort.php?id=escidoc%3A5216888)

---

## 3. Mission configuration — sourced, not fetched

These are **cited configuration**, not live measurements. They carry citations,
not freshness timestamps. All of it lives in one file, `backend/config/dataset.yaml`,
which is the right pattern to keep.

### Satellites

| Parameter | ISS (ZARYA) | SDGSAT-1 |
|---|---|---|
| NORAD | 25544 | 49387 |
| Station | IAAI/KMITL, Thailand | Miyun, China |
| Downlink | **145.800 MHz** (`0.1458` GHz) | **8212 MHz** (`8.212` GHz) |
| EIRP | **14 dBW** | **28 dBW** |
| Bandwidth | **10 kHz** | **370 MHz** ⚠️ |
| Modulation / coding | FM voice (ARISS) | 8PSK, LDPC-7/8 |
| Min elevation | 10° | 5° |
| Source | [MDPI Aerospace 12(2) 105](https://www.mdpi.com/2226-4310/12/2/105) | [Wiley MMCE 6652786](https://onlinelibrary.wiley.com/doi/10.1155/mmce/6652786) |

SDGSAT-1's 28.2 dBW experimental figure is supporting metadata only — the link
budget uses 28 dBW.

### Ground stations

| Parameter | IAAI/KMITL | Miyun |
|---|---|---|
| Latitude | 13.7276519° N | 40.4° N |
| Longitude | 100.7768016° E | 116.8° E |
| Altitude | 7 m (terrain estimate) | 109 m (published) |
| **G/T** | **−17.07 dB/K** (VHF chain) | **35 dB/K** (X-band chain) |
| Polarization loss | 3.0 dB | 0.5 dB |
| Caveat | institution location, not the surveyed antenna position | rounded research-model coordinates |
| Source | [KMITL](https://www.kmitl.ac.th/faculty/international-academy-aviation-industry) | [CJSS Table 1](https://www.cjss.ac.cn/cn/article/doi/10.11728/cjss2025.06.2024-0083) |

**G/T belongs to the station and its receiving band, not to the satellite.**
Storing it on the satellite is a modelling error — it was one in v1 and was
moved in T2.

### ⚠️ The SDGSAT-1 bandwidth caveat — carry this everywhere

370 MHz is an **occupied-bandwidth proxy** for receiver noise bandwidth. It
assumes (i) 810 Mbps information rate per polarization channel and (ii) 0.20
roll-off. **Neither assumption is verified.**

Numerically: SNR scales as `−10·log10(B)`, so a **2× bandwidth error is a
systematic 3 dB bias on every SDGSAT-1 row** — in the training label, not just
the served number. Keep the value in exactly one place so correcting it is one
line plus a regeneration.

---

## 4. Physics — the feature/label machinery

`backend/app/physics.py` is the canonical module; `data_pipeline.py` and the
serving path both import it, and a test asserts they agree bit-for-bit. **Keep
that single-source property** — training/serving physics drift is a silent
killer.

```
fspl_db  = 20*log10(range_km) + 20*log10(freq_ghz) + 92.45
l_atm_db = rain_db + gas_db + ionospheric_db
snr_db   = eirp - fspl - l_atm + g_t + 228.6 - 10*log10(B) - pol_loss
```

### The ionospheric term (added in T2B — worth keeping)

This exists because of finding **F6**: `f107_flux`, `k_index` and `cloud_cover`
were written into the CSV and **never entered the label computation**. The model
was being asked to learn a relationship that did not exist by construction.
T2B gave F10.7 and Kp a causal path; `cloud_cover` never got one and was
dropped from the feature set (it remains in the CSV for auditability).

Implementation, `backend/app/physics.py:149`:

- **Faraday rotation**, ITU-R P.531-11 eq. (1):
  `theta = 2.36e-14 * B_av * N_T / f_GHz²`, `B_av` in tesla, `N_T` slant TEC in
  el/m². Thin-shell obliquity at a 350 km shell.
  [ITU-R P.531-11](https://www.itu.int/dms_pubrec/itu-r/rec/p/R-REC-P.531-11-201202-S!!PDF-E.pdf)
- **Polarization mismatch**: `-20*log10(|cos(theta)|)`, capped at 20 dB.
- **TEC from F10.7**: published tanh fit from Cafolla et al. (2025),
  [doi:10.1029/2025SW004745], with the four seasonal parameter sets averaged for
  a deterministic annual proxy.
- **Kp scintillation**: four step-wise allowances (`Kp <3, <5, <7, ≥7` →
  `0.0, 0.5, 1.5, 3.0` dB), never interpolated between the 3-hour bands.

Two configured values are **explicit engineering assumptions**, not measurements:
`ionosphere_vtec_scale: 0.2` and `ionosphere_effective_magnetic_field_t: 2e-6`.
The cited paper predicts daily *global maximum* TEC, not station-local VTEC.
Replace them with a local GNSS/ionosonde feed if you can get one.

**Result, and it is a genuine finding worth reporting:** ionospheric loss on the
ISS VHF link ranged **0.46 → 13.96 dB (σ = 2.69 dB)**, while SDGSAT-1's X-band
link stayed **below 0.045 dB**. A feature that dominates one satellite and is
negligible for the other is a real, reportable asymmetry.

The rain model is bounded below 1 GHz (`rain_model_min_freq_ghz`) so its
fractional frequency scaling cannot manufacture VHF absorption.

---

## 5. Findings — the traps, so you don't rebuild them

These were expensive to establish. Each is stated with its evidence.

| # | Finding |
|---|---|
| **F1** | The runtime never refreshed TLEs. `refresh_from_celestrak` had **zero callers** — no startup hook, no scheduler, no route. |
| **F2** | The built-in TLEs were **synthetic**, not merely stale: B\* and ṅ zero, mean anomaly literally `360.0000`. Every prediction was SGP4 propagation of invented elements with drag disabled. |
| **F3** | `WeatherService` was constructed and **never called**; the "weather" values were `Settings` constants. |
| **F4** | **Four of seven features were served out of distribution.** `f107_flux` was served at 135.0 against a training max of 116.7 — **+3.8σ, outside the training range entirely**. XGBoost extrapolates flat past its last split, so each contributed an identical constant to every row, and the SHAP receipt attributed that constant to physics. |
| **F5** | **The model lost to sorting by elevation.** −0.0176 nDCG (v1), −0.0018 (v2). |
| **F6** | **Three of seven features had no causal path to the label.** See §4. |
| **F7** | A roster change invalidates the dataset *and* the model, because the label is computed from the RF columns the roster defines. |

### The interval trap

A 24 h *fetch* interval against a 72 h *epoch* gate is not a 3× margin. Elements
fetched at hour 23 were already ~29 h past epoch, and nothing refreshed
proactively — the first user after the interval elapsed paid the provider
latency, and a provider outage at that moment left every response degraded until
someone happened to retry. Fixed in T9 with a lifespan-scheduled refresher at
6 h. **Put the refresh on a clock, not on the request path.**

### The provenance discipline — the part most worth copying

The standing rule that shaped the whole programme:

> Every number the product shows is either **(a)** fetched from a named provider
> with a retrieval time, or **(b)** sourced configuration with a citation.
> **No unlabelled constants.**
>
> (b) is not a lesser category. RF specs and station coordinates *cannot* be
> live, and pretending otherwise would be its own bug. The test is not "is it
> fetched", it is **"can a reader see where it came from"**.

Concretely, every prediction returned a block with `source`, `retrieved_at`,
`age_seconds`, `freshness` (`fresh`/`stale`/`expired`) and `degraded` for each
of TLE / weather / space weather, plus catalog citations and model version.
Freshness was computed server-side, never inferred in the browser.

If you keep one idea from this project, keep this one. It is what turns "our
model says 12 dB" into a defensible claim.

---

## 6. The v2 dataset

`backend/data/datasets/historical_multi_target_v2/historical_training_data.csv`
— take this file with you; regenerating it costs a Space-Track history pull and
several hours.

| | |
|---|---|
| Rows | 8,183 (60 s sampling) |
| Passes | 1,137 |
| Window | 2026-02-01 → 2026-08-20 |
| ISS @ KMITL | 2,510 rows / 418 passes |
| SDGSAT-1 @ Miyun | 5,673 rows / 719 passes |
| Split | chronological by pass start, 80/20 → 909 train / 228 test |

**35 columns**, grouped:

- *Identity* — `pass_id`, `timestamp`, `satellite_name`, `satellite_norad`, `station_id`
- *Configuration* — `station_lat/lon/elevation_m`, `freq_ghz`, `band`, `bandwidth_hz`, `eirp_dbw`, `g_t_dbk`
- *Provenance* — `tle_epoch`, `tle_age_hours`, `weather_source`, `space_weather_source`
- *Geometry* — `slant_range_km`, `elevation_deg`, `azimuth_deg`
- *Environment* — `rain_rate_mmh`, `humidity`, `cloud_cover`, `f107_flux`, `k_index`
- *Physics components* — `fspl_db`, `rain_attenuation_db`, `gas_attenuation_db`, `ionospheric_loss_db`, `l_atm_db`
- *Targets* — `snr_db_physics`, `scintillation_db`, `pointing_loss_db`, `station_offset_db`, **`snr_db`**

Label statistics:

| Satellite | n | mean | std | min | max |
|---|---:|---:|---:|---:|---:|
| ISS (ZARYA) | 2,510 | 42.39 | 5.22 | 28.57 | 55.08 |
| SDGSAT-1 | 5,673 | 31.24 | 3.71 | 19.47 | 42.54 |

The six-feature contract the old model used:
`slant_range_km, elevation_deg, rain_rate_mmh, humidity, f107_flux, k_index`.

**Split chronologically, by pass, never randomly by row.** Rows within a pass
are 60 s apart and almost perfectly autocorrelated; a random row split leaks the
answer and will hand you a beautiful, meaningless R².

### Dataset gate checks worth reimplementing

`backend/t7_gate_check.py` refuses to accept a dataset unless:

- ≥ 800 passes;
- the satellite/station pairs are exactly the expected set;
- `max(tle_age_hours) ≤ 72`;
- F10.7 σ exceeds the previous dataset's 8.4 SFU (i.e. the window is genuinely wider);
- **no `nominal_fallback` appears in `weather_source` or `space_weather_source`** — not one row;
- ISS ionospheric loss is present and non-constant;
- `l_atm_db == rain + gas + ionospheric` to floating-point tolerance.

A build that silently degrades to fallback values is worse than a build that
fails, because you find out months later in a SHAP plot.

---

## 7. What to take, what to leave

**Take:**

- §2 in full — the provider knowledge, especially the Space-Track login flow and
  the GFZ-vs-NOAA history split.
- The v2 CSV, and `config/dataset.yaml` as the single-source config pattern.
- `backend/app/physics.py` — the physics is correct, cited, and shared between
  training and serving.
- The gate-check idea (§6) and the provenance discipline (§5).
- The findings table. It is the story of the project.

**Leave:**

- The pairwise ranker and everything around it — you are replacing it.
- The seeded-noise label, unless you consciously choose the surrogate framing.
- The FastAPI serving layer, unless you need the product.

**Verify before trusting:**

- Open-Meteo archive lag and rate limits (never confirmed).
- Celestrak's minimum interval between requests for the same object (never confirmed).
- The SDGSAT-1 bandwidth assumption — it is a 3 dB systematic on 69% of your rows.

---

## 8. Where things live in the old repo

| What | Path |
|---|---|
| Research record (source of most of §2) | `docs/plans/00-RESEARCH.md` |
| Task programme and findings F1–F7 | `docs/plans/00-INDEX.md` |
| Dataset build | `backend/data_pipeline.py` |
| Physics | `backend/app/physics.py` |
| Space-Track client | `backend/app/ingest/spacetrack.py` |
| Celestrak client | `backend/app/ingest/celestrak.py` |
| Open-Meteo archive | `backend/app/ingest/environment.py` |
| Open-Meteo forecast | `backend/app/services/weather.py` |
| NOAA + GFZ space weather | `backend/app/services/space_weather.py`, `backend/app/ingest/catalog.py` |
| Mission config | `backend/config/dataset.yaml` |
| Dataset gates | `backend/t7_gate_check.py` |
| Scheduled refresh | `backend/app/services/refresher.py` |
| T7 / T8 results | `docs/T7-results.md`, `docs/T8-results.md` |
| Promotion + scheduling record | `docs/plans/T9-promote-v2-and-live-refresh.md` |

**Credentials:** `backend/.env` holds `SPACETRACK_USER` and
`SPACETRACK_PASSWORD`. It is gitignored and untracked. Copy the file by hand
into the new repo — never into a committed file, and never into `dataset.yaml`.
