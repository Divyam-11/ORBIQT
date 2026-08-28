# Non-CPSS Pipeline Reliability Plan

Created 2026-08-26. Revised 2026-08-27 for the ISS + SDGSAT-1 mission scope.
Supersedes `PLAN.md`, `BACKEND_APPROACH.md`, `design.md`,
`PROJECT_READTHROUGH.md` (now in `archive/plans-2026-08-26/`) and everything in
`archive/plans/`. If any archived document disagrees with this one, this one wins.

---

## 1. Read this before touching anything

### The problem in one paragraph

The runtime API (`backend/app/`) computes every orbit, pass, SNR and capacity
number from **fabricated constants**, while a second, correct ingestion pipeline
(`backend/data_pipeline.py`) sits next to it fetching real data. The two never
talk. The result is a product that looks live and is not.

### Mission scope (decided 2026-08-27, see `00-RESEARCH.md` R0)

- **Primary objective: make every assumption live.** Every number the product
  shows is either fetched from a named provider with a retrieval time, or is
  sourced configuration with a citation. **No unlabelled constants.** Sourced
  config is not a lesser category — RF specs and station coordinates cannot be
  live, and the test is "can a reader see where it came from", not "is it fetched".
- **CPSS is part of the capstone deliverable but untouched by this plan.**
  Nothing under `backend/app/services/cpss/` is modified by any task here.
- **Backend is the single source of truth.** The frontend keeps no mission constants.
- **Prediction window: 2 hours.**
- **Roster: ISS (25544) at IAAI/KMITL, SDGSAT-1 (49387) at Miyun.**
  Sentinel-1A, Hubble and Landsat 8 are out.
- **The ranker is retained and stays in the product.** The residual/label
  reframe is future work.
- **Therefore T7 is required and moves up**, ahead of T3–T6. A model trained on
  Sentinel-1A@Patiala cannot be served on an ISS@KMITL + SDGSAT-1@Miyun roster;
  keeping the ranker means retraining it for the roster it will actually serve.
  See §2.1.

### The verified facts this plan is built on

| # | Fact | Evidence |
|---|---|---|
| F1 | The runtime never refreshes TLEs. `refresh_from_celestrak` has **zero callers** — no startup hook, no scheduler, no route. | `backend/app/ingest/tle.py:155`; `grep -rn "refresh_from_celestrak" backend/` returns only the definition |
| F2 | `BUILTIN_TLES` are **synthetic**, not merely stale: B\* and ṅ are zero, mean anomaly is literally `360.0000`, epochs are 2023-245 and 2024-001. Every pass prediction is SGP4 propagation of invented elements across ~2–3 years with drag disabled. | `backend/app/ingest/tle.py:18-36` |
| F3 | `WeatherService` is constructed but **never called**. `_weather_values` returns `Settings` constants, and `live_weather_enabled` defaults `False` anyway. | `backend/app/services/container.py:32`, `backend/app/services/legacy.py:28-36`, `backend/app/config.py:65` |
| F4 | **Four of the ranker's seven features are served out of distribution.** Measured, training CSV vs. runtime nominals. | table below |
| F5 | **The trained model loses to sorting by elevation.** `ndcg_minus_elevation_baseline = -0.0176` overall; −0.036 on the Sentinel-1A holdout; negative on 3 of 4 holdout splits. | `backend/sat_xai_ranker.metadata.json` |
| F6 | **Three of the seven features cannot influence the label at all.** The target is `calculate_snr(fspl, l_atm, …)` where `l_atm = f(lat, lon, freq, elevation, rain, humidity)`. `cloud_cover`, `f107_flux` and `k_index` are written to the CSV and never enter the computation; `physics.py` has no ionospheric term. The model is asked to learn a relationship that does not exist by construction. | `backend/data_pipeline.py:1085-1094`, `backend/app/physics.py:39-67`, `backend/app/services/ranker.py:15-23` |
| F7 | **The new roster invalidates the v1 dataset and the model trained on it.** v1 is `SENTINEL-1A`/`ISS` at `patiala`/`bengaluru`; the new roster shares no station and changes every RF column, and the label is computed from those columns. | `backend/config/dataset.yaml` vs. `00-RESEARCH.md` R5 |

### F4 in detail — the numbers that justify this whole plan

Training data: `backend/data/datasets/historical_multi_target_v1/historical_training_data.csv`
(527 rows, 74 passes, 2026-08-09 → 2026-08-15, 2 satellites, 2 stations).

| Feature | Train mean ± σ | Train max | Served at runtime | Skew |
|---|---|---|---|---|
| `humidity` | 81.6 ± 13.9 | 98.6 | 50.0 | −2.3σ |
| `cloud_cover` | 68.9 ± 34.2 | 100.0 | 0.0 | −2.0σ |
| `rain_rate_mmh` | 0.17 ± 0.39 | 2.53 | 0.0 | −0.4σ |
| `f107_flux` | 103.2 ± 8.4 | **116.7** | **135.0** | **+3.8σ — outside the training range entirely** |
| `k_index` | 1.76 ± 0.27 | 2.21 | 2.0 | +0.9σ |

XGBoost extrapolates flat past its last split, so all four contribute an
identical constant to every minute of every pass. The model is a 3-feature
geometry model at inference time, and the SHAP receipt attributes that constant
to physics. `_fallback_contributions` even hardcodes `f107_flux` and `k_index`
contributions to `0.0` (`backend/app/services/legacy.py:146-147`).

**F6 sharpens this.** `f107_flux` being 3.8σ out of range is bad. `f107_flux`
having no causal path to the target is worse, because widening the training
window cannot fix it. That is why **T2B exists** and why it now blocks T5.

### F7 in detail — what the roster change costs

| | v1 dataset | new roster |
|---|---|---|
| stations | patiala, bengaluru | IAAI/KMITL, Miyun |
| satellites | ISS, SENTINEL-1A | ISS, SDGSAT-1 |
| ISS EIRP / BW / G/T | 10 dBW / 25 kHz / −5.0 | 14 dBW / 10 kHz / −17.07 |
| other sat | 12 GHz / 50 dBW / 36 MHz | 8.212 GHz / 28 dBW / 370 MHz |
| sat-station pairs | 4 | **2** |

Every one of those columns is an input to the label. So T7 is no longer the
optional final step — **it is required before the ranker can be served at all
on the new roster.** See §2.1 for what happens in the meantime.

### The thing nobody noticed

**`backend/data_pipeline.py` already implements the entire "reliability
foundation".** It has:

- real Celestrak fetch with on-disk cache and fatal-on-failure (`fetch_tle`, `TLEFetchError`)
- cached Open-Meteo archive (`_load_weather`, `get_historical_weather`)
- cached NOAA runtime space weather plus GFZ long-history F10.7/Kp for training
  (`_load_space_weather`, `fetch_long_historical_space_weather`)
- full validation of stations / satellites / physics (`load_dataset_config`)
- provenance columns: `tle_epoch`, `tle_age_hours`, `weather_source`, `space_weather_source`

The caches exist on disk right now (`backend/data/tle_cache/39634_20260815T225356Z.tle`,
`backend/data/weather_cache/patiala_2026-08-09_2026-08-15.json`, etc.).

**Therefore: do not build a new foundation. Extract the existing one and make
the runtime consume it.** Writing a third implementation is the single worst
outcome available and this plan exists partly to prevent it.

---

## 2. Task order

Tasks are strictly ordered. Each has its own file with exact edits and a
verification command. **Do not start a task until the previous one's
verification passes.**

| Task | File | Blocks | Est. |
|---|---|---|---|
| T0 | [Cleanup + the failing test](T0-cleanup-and-failing-test.md) | everything | 2 h |
| T1 | [Shared ingest layer (pure refactor)](T1-shared-ingest-layer.md) | T2–T5 | 4 h |
| T2 | [Station + RF catalog as one source](T2-station-and-rf-catalog.md) | T2B, T4, T5 | 5 h |
| T2B | [Frequency-honest attenuation + ionospheric term](T2B-frequency-and-ionosphere.md) | T5, T7 | 5 h |
| T7 | [Regenerate the dataset + retrain](T7-widen-dataset-and-retrain.md) | **completed; v2 retained as an evaluation artifact** | 1–2 days |
| T8 | [Measure the retrained model](T8-decision-gate.md) | **completed — v2 not promoted; Option 1 label reframe chosen** | 2 h |
| T3 | [Real TLEs at runtime + age gate](T3-runtime-tle.md) | — | 4 h |
| T4 | [Runtime weather](T4-runtime-weather.md) | needs T2 | 3 h |
| T5 | [Runtime space weather](T5-runtime-space-weather.md) | needs T2, T2B | 3 h |
| T6 | [Provenance in the API response + UI badge](T6-provenance-and-ui.md) | needs T3–T5, T7 | 4 h |

**T7 moved up from last to fourth.** It is no longer a stretch goal: it is the
task that lets the ranker keep existing. Everything above it is a prerequisite
for generating a dataset that describes the real mission; everything below it is
runtime plumbing that can proceed once the model matches the roster.

**Deliberately deferred:** payload duration configuration, homepage/demo
statistics, and the residual/label reframe. None of them change a prediction.

### 2.1 The ranker is retained — which makes T7 mandatory and early

**Decision: keep the ranker.** The residual/label reframe is future work.

That decision has one unavoidable consequence, and it drives the whole task
order. Once T2 lands, the API serves ISS@KMITL and SDGSAT-1@Miyun link budgets.
The model on disk is trained on `SENTINEL-1A`/`ISS` at `patiala`/`bengaluru`.
**Every one of its inputs is then out of distribution at once** — different
stations, different climates, different frequencies, different G/T, different
bandwidths. There is no configuration flag that repairs this.

So "keep the ranker" and "change the roster" can only both be true if the ranker
is **retrained for the new roster**. T7 stops being a stretch goal and becomes
the task that keeps the ranker alive.

| Option | Verdict |
|---|---|
| **Retrain for the new roster (T7), moved ahead of T3–T6** | **Chosen.** The only option consistent with keeping the ranker. |
| Serve the v1 model on the new roster | Rejected — every feature out of distribution; the SHAP receipt would be fiction. |
| Withhold the ranker indefinitely | Rejected — the ranker is being retained. |

**Interim state, T2 → T7.** Between the roster swap and the retrain there is a
window where no valid model exists. During it, `RankerService` compares the
roster in `sat_xai_ranker.metadata.json` against `catalog.satellites()` and on
mismatch serves `None` with
`ranker_status: "retraining_for_new_roster"`. This is **temporary and
self-clearing** — when T7 writes a model whose metadata matches the catalog, the
check passes and the ranker returns with no further code change. Keep the check
afterwards; it is the guard that stops this class of mismatch recurring.

**The physics path is unaffected throughout.** Link budget, pass geometry,
weather and space weather all flow during the interim; only the learned ranking
pauses.

### 2.2 What T7 needs that is already available

T7's former blocker was R1 (historical TLEs). **`SPACETRACK_USER` and
`SPACETRACK_PASSWORD` are already in `backend/.env`**, verified gitignored and
untracked. The `gp_history` query shape and `POST /ajaxauth/login` session flow
are now verified and cached by the T7 builder.

Two viable windows, and the choice sets the dataset's worth:

| Window | Needs Space-Track? | Yield (2 sat-station pairs) |
|---|---|---|
| ~3 weeks | No — propagate current TLEs, as v1 did | ~110 passes, ~880 rows |
| ~6 months | **Yes** — per-epoch element sets | 1,137 passes, 8,183 rows |

**The 6-month window was selected.** It clears T7's ≥800-pass gate; the
3-week fallback does not, and would leave the retrained model as thin as the
one whose weakness (F5) started this plan.

### Why this order differs from the earlier draft

- **T2B is new.** F6 showed that F10.7, Kp, and cloud cover have no causal path
  to the label. With ISS's 145.8 MHz link in the roster, ionospheric effects are
  physically real and belong in the model. Plumbing a live feed (T5) into a
  feature the physics ignores would be a more expensive version of the bug we
  are fixing, so T2B blocks T5.
- **Station catalog and RF config sit above weather.** `LinkBudgetConfig`
  carries no `station_id`, but `WeatherService.snapshot_for` requires
  `station["id"]` for its cache key and DB write. Runtime weather is
  *unbuildable* until the catalog exists.
- **RF config is a bigger numeric error than weather.** `LinkBudgetConfig`
  defaults 12 GHz / 50 dBW / 15 dB/K for *every* satellite. Select ISS in the UI
  and you compute a Ku-band link for a 145.8 MHz VHF spacecraft: **~38 dB of
  FSPL error**, which dwarfs any rain attenuation term.
- **T7 moved from optional to required** — see F7.

---

## 3. Rules for whoever (or whatever) executes these tasks

1. **Never invent a data source.** If a task needs an API and the answer is not
   in `docs/plans/00-RESEARCH.md`, stop and ask. Do not guess a URL.
2. **Never widen a task.** If you notice an adjacent problem, write it at the
   bottom of the task file under `## Observed, not fixed` and move on.
3. **Never delete a file that is not named in the task.**
4. **One task = one commit.** Commit message: `T<n>: <task title>`.
5. **`data_pipeline.py` must keep producing byte-identical output** through T1.
   The verification command for T1 checks this. If it fails, revert; do not
   "fix" the dataset to match. (T2 and T2B deliberately change that output —
   the byte-identical rule applies to T1 only.)
6. **Do not touch anything under `backend/app/services/cpss/`.** CPSS is out of
   scope for this entire plan.
7. **Every assumption-derived number carries its label to the API surface.**
   SDGSAT-1's 370 MHz bandwidth is the current example: it must appear in
   provenance as assumption-based, not as a measured value.
8. If a verification command fails and you cannot fix it in two attempts, stop
   and report the exact output. Do not disable the check.

---

## 4. Definition of done for the whole plan

The plan is done when **every number the product shows can be traced to a
provider or a citation**. Concretely:

- `pytest backend/tests/test_feature_contract.py` passes (written in T0, failing
  by design until T5 lands).
- `/simulate-pass` returns `tle`, `weather`, and `space_weather` provenance
  blocks, each with `source`, `retrieved_at`, and an age.
- No satellite is served with another satellite's RF parameters.
- No feature reaches the ranker that has no causal path to the label (F6) —
  T2B gives F10.7 and Kp one, or they are removed.
- A TLE older than 72 h from epoch produces a visible degraded state, not a
  silent number.
- SDGSAT-1's assumption-based bandwidth is labelled everywhere it surfaces.
- `ranker_status` is explicit whenever the learned ranking is paused (§2.1).
  T8 rejected v2 promotion, so the current runtime must not serve the
  roster-mismatched v1 artifact; the next roster-matching model must clear this
  guard honestly.
- **`grep` for the nominal constants returns only fallback paths.** No
  `nominal_*` value reaches a response without `degraded: true` beside it.

T7/T8's definition of done is complete and recorded in
[`docs/T8-results.md`](../T8-results.md). The label reframe is intentionally
deferred to the next research task.
