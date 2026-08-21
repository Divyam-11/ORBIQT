# Dataset Generation Upgrade Plan

**Goal.** Expand `backend/data_pipeline.py` from a single-satellite, single-station, fully-hardcoded synthetic generator into a configurable, multi-target dataset builder — switching the primary satellite from SENTINEL-1A to the ISS, and replacing hardcoded constants with a real configuration surface.

**Scope.** Backend dataset generation and the pairwise ranker that consumes it: `data_pipeline.py`, `train_xgboost.py`, `evaluate_model.py`. Not the `app/` service layer.

---

## 1. Context — why this change

The current generator produces one year of minute-sampled passes for a single satellite over a single ground station, with essentially every parameter baked into the source. Three concrete problems:

1. **The satellite is wrong for our data story.** We use SENTINEL-1A (NORAD 39634), for which we have no measured ground truth. The ISS (NORAD 25544) is the one satellite with abundant public observation data, so any future validation against real measurements has to be ISS-based.
2. **The TLE is synthetic.** `data_pipeline.py:65-66` hardcodes a hand-made two-line set — inclination `98.1800`, RAAN `40.0000`, argument of perigee `0.0000`, mean anomaly `360.0000`, and all-zero drag terms. Those round numbers are not a real element set; the orbit we're simulating doesn't correspond to any actual spacecraft.
3. **Nothing is configurable.** Dates, elevation mask, space weather, bandwidth, output path, and pass-length filter are all literals.

There is also a deeper issue this plan must address head-on — see §3.

---

## 2. Current hardcoded inventory

Every value below is a literal in `backend/data_pipeline.py`:

| Value | Location | Current | Problem |
|---|---|---|---|
| TLE line1/line2 | `:65-66` | Synthetic NORAD 39634 | Not a real orbit; never refreshed |
| Satellite name | `:17` | `SENTINEL-1A` | Should be ISS |
| Date range | `:71-72`, `:77-78` | `2023-01-01`…`2023-12-31` | Duplicated in two forms, must stay in sync |
| Elevation mask | `:79` | `10.0°` | Should match station config |
| F10.7 solar flux | `:117` | `135.0` | Constant → zero variance → useless feature |
| Kp index | `:118` | `2.0` | Constant → zero variance → useless feature |
| Bandwidth | `:19` | `36e6` Hz | Module-level global, not per-link |
| Rain height `L_e` | `:31` | `5.0` km | Should be latitude-dependent |
| Rain coefficients | `:25-26` | `k=0.0188`, `α=1.15` | Frequency-independent — wrong outside Ku |
| Gas coefficient | `:34` | `0.5` | Unattributed constant |
| Weather fallback | `:107`, `:109` | `0, 50, 0` | Silent — indistinguishable from real calm weather |
| Sample step | `:135` | 1 minute | Not configurable |
| Min pass length | `:138` | 5 samples | Not configurable |
| Output path | `:141` | `historical_training_data.csv` | Single fixed file, no versioning |
| Station lat/lon/alt | `:11-13` | Patiala | Single station only |
| Link budget | `:14-16` | 12 GHz, 50 dBW, 15 dB/K | See §3 |

---

## 3. The decision this plan forces: frequency band

**This is the most important item and needs an explicit call before implementation.**

The ISS does not transmit at 12 GHz. Its amateur downlinks are **145.80 MHz (VHF)** and **437.55 MHz (UHF)**. Simply swapping the TLE while leaving `freq_ghz=12.0` would produce a physically meaningless dataset — an ISS orbit with a Ku-band link budget attached to it.

Changing to VHF/UHF has a consequence worth understanding before choosing:

- Free-space path loss drops by roughly **38 dB** (`20·log₁₀(12/0.1458)`).
- **Rain attenuation at VHF is effectively zero.** The `k·R^α` term is calibrated for Ku band; at 145 MHz, rain has no meaningful effect on the link.
- Therefore `rain_rate_mmh`, `humidity`, and `cloud_cover` become **near-useless predictive features**, which undercuts the "weather-aware pass ranking" premise of the whole project.

Three options:

| Option | What it means | Trade-off |
|---|---|---|
| **A. ISS at real VHF (145.8 MHz)** | Physically honest ISS model | Weather features go dead; ranking story weakens |
| **B. Keep 12 GHz, switch orbit to ISS only** | Retains weather sensitivity | Physically fictional — an ISS-orbit Ku-band satellite |
| **C. Multi-satellite: real ISS at VHF *plus* a real Ku-band satellite** | Both a measurable target and a weather-sensitive one; band becomes a real feature | More work; needs per-satellite RF config |

**Recommendation: C.** It's the only option that makes `frequency` a genuine dataset dimension rather than a constant, keeps the weather narrative alive on the Ku target, and gives us a real ISS baseline we could eventually validate against public observations. It also naturally motivates the config refactor rather than bolting it on.

---

## 4. The degeneracy problem — the real reason the model scores 99%

`evaluation_report.txt` reports NDCG **0.9969** and Kendall τ **0.9802**. Those numbers are not evidence of a good model; they're evidence of a circular task.

The label is computed **from the features by a deterministic formula**:

```
snr_db = f(fspl(slant_range, freq), l_atm(elevation, rain, humidity), eirp, g_t)
relevance = dense_rank(snr_db) within pass          # train_xgboost.py:22
features  = [slant_range_km, elevation_deg, rain_rate_mmh, humidity, ...]
```

The ranker is handed the exact inputs to a closed-form function and asked to reproduce its ordering. Near-perfect NDCG is the expected result of a tautology, not a finding. **Expanding the dataset without breaking this circularity would just produce more rows of the same tautology.**

Fixes, in order of honesty:

1. **Add stochastic effects the features don't fully determine** — scintillation, pointing jitter, receiver noise variation, a per-pass station offset. This makes the label a *noisy* function of features, so ranking becomes a real inference problem with a non-trivial ceiling.
2. **Make space weather real and time-varying** (§5.3) so `f107_flux`/`k_index` carry actual signal instead of being constants.
3. **Longer term:** join real measured SNR from public observation networks and rank against that instead of the physics output.

Item 1 is mandatory for this plan. Without it, every other improvement is cosmetic.

---

## 5. Work plan

### 5.1 Configuration surface (do this first)

Create `backend/config/dataset.yaml` and a loader in `data_pipeline.py`:

```yaml
generation:
  start_date: "2023-01-01"
  end_date:   "2023-12-31"
  sample_step_seconds: 60
  min_pass_samples: 5
  output_dir: "data/datasets"
  seed: 1337

stations:
  - id: patiala
    lat: 30.3398
    lon: 76.3869
    elevation_m: 250.0
    min_elevation_deg: 10.0

satellites:
  - name: "ISS (ZARYA)"
    norad_id: 25544
    freq_ghz: 0.1458
    eirp_dbw: 10.0
    g_t_dbk: -5.0
    bandwidth_hz: 25000
  - name: "SENTINEL-1A"
    norad_id: 39634
    freq_ghz: 12.0
    eirp_dbw: 50.0
    g_t_dbk: 15.0
    bandwidth_hz: 36000000

physics:
  rain_k: 0.0188
  rain_alpha: 1.15
  gas_coefficient: 0.5
  noise:
    scintillation_db_std: 0.8
    pointing_loss_db_std: 0.4
    station_offset_db_std: 1.2
```

Every literal from §2 moves here. `LinkBudgetConfig` gains `bandwidth_hz` so `BANDWIDTH_HZ` (`:19`) stops being a module global.

### 5.2 Real TLE retrieval

Replace the hardcoded TLE (`:65-66`) with a Celestrak fetch, keyed on `norad_id`:

```
https://celestrak.org/NORAD/elements/gp.php?CATNR={norad_id}&FORMAT=TLE
```

Verified working — returns current ISS elements (inclination 51.6333°, mean motion 15.4945 rev/day, ≈420 km). Requirements:

- Cache to `backend/data/tle_cache/{norad_id}_{epoch}.tle` so builds are reproducible and offline-capable.
- Record TLE epoch in the manifest; emit `tle_age_hours` as a feature (propagation error grows with epoch age, so this is genuinely predictive).
- Fail loudly if a TLE can't be obtained — never silently fall back to a synthetic orbit.

> **Note on historical accuracy:** a *current* TLE propagated back across 2023 accumulates large error. For a 2023 date range, either pull historical TLEs from a space-track archive, or move the generation window to the recent past so the current elements are valid. Recommend the latter — simpler and more defensible.

### 5.3 Real space weather

Replace `f107 = 135.0` and `k_index = 2.0` (`:117-118`) with NOAA SWPC historical data:

- F10.7 solar flux: SWPC daily observed flux archive
- Kp index: SWPC planetary K-index archive

Join on date, cache locally alongside the weather cache, and fall back to the current constants **only with an explicit `space_weather_source: "nominal_fallback"` column** so degraded rows are identifiable — never silently.

### 5.4 Multi-satellite / multi-station generation

Restructure `generate_historical_dataset()` (`:63`) to loop over the config's satellite × station cross product, emitting a `satellite_norad`, `station_id`, `freq_ghz`, and `band` column per row. Pass IDs must be unique across the cross product — use `f"{norad_id}_{station_id}_{n}"` rather than a global counter (`:82`).

### 5.5 Break the label degeneracy

In the SNR computation (`:114`), add seeded stochastic terms from `physics.noise`:

```
snr_db = deterministic_snr
        + N(0, scintillation_db_std)
        + N(0, pointing_loss_db_std)
        + station_offset[station_id]          # fixed per station, drawn once
```

Keep the deterministic value in a separate `snr_db_physics` column so the residual (`snr_db − snr_db_physics`) is explicit and auditable. Seed everything from `generation.seed` for reproducibility.

### 5.6 Fix the split and metrics

In `train_xgboost.py`:

- `train_test_split(pass_ids, ..., random_state=42)` (`:26`) is a **random** split over passes spanning a full year — a model can train on December and test on January. Replace with a **chronological** split: sort passes by start time, take the first 80% as train.
- Add a per-satellite and per-station holdout to test generalization across targets, not just across time.
- Report metrics **per satellite** rather than pooled, so a strong Ku result can't mask a weak ISS one.
- Add a **baseline comparison**: NDCG of ranking by `elevation_deg` alone. If the trained ranker doesn't beat that simple baseline, say so plainly in the report.

### 5.7 Manifest and provenance

Every build writes `manifest.json` beside the CSV: config used, TLE epochs, date range, row/pass counts per satellite/station, weather and space-weather source (real vs fallback), seed, and a SHA-256 of the output. Version outputs as `data/datasets/<name>/` rather than overwriting a single `historical_training_data.csv`.

---

## 6. Verification

1. `python data_pipeline.py --config config/dataset.yaml` completes and writes a manifest.
2. Manifest shows a **real ISS TLE epoch** and non-zero pass counts for both satellites.
3. `f107_flux` and `k_index` have **non-zero variance** (previously constant) — confirm with `df.describe()`.
4. `snr_db != snr_db_physics` for essentially all rows (confirms noise injection is live).
5. ISS passes show the expected profile: shorter duration (~5–10 min) and higher max elevation than the 700 km sun-synchronous orbit, consistent with ~420 km.
6. Rain attenuation is **near zero for ISS rows** and materially non-zero for Ku rows — confirms the band model is behaving physically.
7. `python train_xgboost.py` reports per-satellite NDCG **and** the elevation-only baseline. Expect NDCG to drop well below 0.99 — that is the point, and it should be stated as a correction in the report, not treated as a regression.

---

## 7. Risks

| Risk | Mitigation |
|---|---|
| Current TLE propagated to 2023 is badly inaccurate | Move generation window to recent past (§5.2) |
| Weather features go dead on ISS/VHF | Keep a Ku satellite in the mix (§3, option C) |
| NDCG drops sharply and looks like a regression | Frame explicitly: the old number measured a tautology; document both in the report |
| Open-Meteo archive rate limits on multi-station fetch | Cache per station-date; batch requests |
| Existing `evaluation_report.txt` / `sat_xai_ranker.json` become stale | Regenerate both; treat old NDCG figures as void wherever they're surfaced |

---

## 8. Suggested order

1. Config surface + loader (§5.1) — unblocks everything else
2. Real TLE fetch + ISS switch (§5.2)
3. Noise injection to break degeneracy (§5.5) — highest value
4. Real space weather (§5.3)
5. Multi-satellite/station generation (§5.4)
6. Split + metrics fixes (§5.6)
7. Manifest (§5.7)

Steps 1–3 alone deliver most of the value and are independently shippable.
