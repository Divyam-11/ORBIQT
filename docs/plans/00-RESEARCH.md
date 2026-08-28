# Research checklist — answers and remaining homework

Updated 2026-08-27 with the mission-scope decisions. Items marked **ANSWERED**
are settled and the dependent tasks may proceed. Items marked **OPEN** still
block their task; the executing model is instructed to stop rather than guess.

**Status at a glance:**

| Item | Blocks | State |
|---|---|---|
| R1 — historical TLEs | T7 | **ANSWERED** — Space-Track `gp_history` verified |
| R2 — live TLEs | T3 | **ANSWERED** |
| R3 — weather | T4, T7 | **ANSWERED** (refresh interval open) |
| R4 — space weather | T5, T7 | **ANSWERED** — NOAA runtime plus GFZ history verified |
| R5 — mission and RF | T2 | **ANSWERED** |
| R6 — label and scope | T7, T8 | **ANSWERED** — ranker retained, T7 completed, v2 rejected for promotion; Option 1 label reframe selected |

---

## R0 — Mission scope (decided 2026-08-27)

These decisions frame everything below.

- **CPSS is part of the capstone deliverable, but untouched by this plan.**
  Nothing under `backend/app/services/cpss/` is modified by any task here. Those
  two statements are compatible and both matter: CPSS is a contribution you will
  write about, and this plan must not disturb it.
- **The backend is the single source of truth.** The frontend stops carrying
  its own copy of any mission constant.
- **The primary objective is: make every assumption live.** Every number the
  product shows must be either (a) fetched from a named provider with a
  retrieval time, or (b) sourced configuration with a citation. **No unlabelled
  constants.** Note that (b) is not a lesser category — RF specifications,
  station coordinates and the SDGSAT-1 bandwidth assumption *cannot* be live,
  and pretending otherwise would be its own bug. The test is not "is it
  fetched", it is "can a reader see where it came from".
- **Reliability and live-data integration come first.** Retraining and any
  change to training method come after.
- **Prediction window: 2 hours.** Pass search, weather fetch, and the UI horizon
  all use this figure.
- **Final roster: ISS (25544) and SDGSAT-1 (49387).** Hubble and Landsat 8 were
  considered and excluded. Sentinel-1A is dropped.

### Consequence that must not be lost

The roster change is **not** a parameter tweak. The v1 training set is
`SENTINEL-1A` and `ISS` at `patiala` and `bengaluru`; the new roster shares
**no station** with it and changes **every** RF column. Because the label
`snr_db` is computed from those columns, the v1 dataset and the model trained on
it describe a different mission.

**T7 is therefore mandatory, not a stretch goal.** See T7 for what is served in
the interval between T2 landing and T7 completing.

---

## R1 — Historical TLEs (blocks T7) — **ANSWERED**

**Credentials are in place.** `backend/.env` holds `SPACETRACK_USER` and
`SPACETRACK_PASSWORD`, matching the names recommended below. Verified
2026-08-27 that `backend/.env` is covered by `.gitignore:36` and is **not**
tracked by git. Keep it that way — never move these into `dataset.yaml` or any
committed file.


**The problem.** `fetch_tle` in `data_pipeline.py:530` fetches the *current*
Celestrak element set and then uses it to propagate across a past date range.
That is fine across 7 days. It is **not** fine across the multi-month window T7
now needs — you would be propagating one element set backwards for months,
reintroducing exactly the error F2 describes.

For a multi-month dataset you need **the element set that was current on each
day**, which Celestrak's live GP endpoint does not provide.

This item was already the hard one. It is now also unavoidable, because the
dataset must be regenerated from scratch regardless.

**What to find out:**

- [x] **Account registered; terms accepted for academic use.**
- [x] **Credentials supplied** as `SPACETRACK_USER` / `SPACETRACK_PASSWORD` in
      `backend/.env`, read by the existing `load_dotenv` call in
      `backend/app/config.py`. Confirmed gitignored and untracked.
- [x] **Confirm the `gp_history` query shape against the live API.** The
      working login and query used by T7 are:
      ```
      POST https://www.space-track.org/ajaxauth/login
        data: identity=$SPACETRACK_USER, password=$SPACETRACK_PASSWORD
      GET  https://www.space-track.org/basicspacedata/query/class/gp_history/
        NORAD_CAT_ID/25544/EPOCH/2026-01-29--2026-08-20/
        orderby/EPOCH%20asc/format/json
      ```
      Space-Track requires a **session cookie from a POST to
      `/ajaxauth/login`** before any query; a plain GET with basic auth will
      not work. T7 returned 732 ISS records and 858 SDGSAT-1 records for the
      padded six-month window, with source epochs through 2026-08-19.
- [x] **Record Space-Track's limits and retrieval policy.** The official
      documentation limits API queries to fewer than 30/minute and 300/hour;
      `GP_HISTORY` is a one-time-per-object history download and should be
      cached locally. T7 makes two object-history calls, caches the raw JSON,
      and never falls back to a current TLE when the historical fetch fails:
      <https://www.space-track.org/documentation>.
- [x] **Fallback decision: fail the build.** A missing element history or an
      epoch gap above the configured 72-hour age limit raises an error. A
      nearest cached epoch is never silently substituted.

**Alternative if Space-Track is a dead end:** shorten T7's window to ~3 weeks and
accept a much smaller dataset. Say so explicitly in T7 rather than silently
propagating one TLE for months. Note that a 3-week window over 2 sat-station
pairs yields roughly 110 passes — enough to serve a physically correct model,
not enough to claim a data-driven result.

---

## R2 — Celestrak live TLEs (blocks T3) — **ANSWERED**

- **Refresh interval: 24 hours.** Runtime re-fetches each roster satellite's
  element set once per day.
- **Warn threshold: 24 h from epoch. Hard-degrade: 72 h from epoch.**
  Justification for the report: a LEO element set accumulates along-track error
  from unmodelled drag at roughly 1–3 km/day; past 72 h the AOS uncertainty
  exceeds the length of the pass itself, so a confident pass time is no longer
  meaningful. Note these are ages **from the TLE epoch**, not from fetch time —
  a freshly fetched TLE can already be 36 h old at the epoch.
- **Provider failure policy:** serve from valid cached data and report its
  actual age and source. Never silently substitute.
- **Roster: 25544 (ISS), 49387 (SDGSAT-1).** `BUILTIN_TLES` is deleted.
- [ ] Confirm Celestrak's stated minimum interval between requests for the same
      object, and confirm 24 h clears it comfortably (it should).
      `ANSWER:`
- [ ] Decide the runtime `User-Agent`. The pipeline sends
      `orbiqt-dataset-builder/2`; suggest `orbiqt-runtime/1`.
      `ANSWER:`

---

## R3 — Weather (blocks T4, T7) — **ANSWERED**

Open-Meteo, no API key, free for non-commercial use. Two APIs, and which one is
correct depends on which side of the system you are on:

| | Used by | Endpoint | Data |
|---|---|---|---|
| Archive | `data_pipeline.py:641` | `archive-api.open-meteo.com/v1/archive` | ERA5 reanalysis, historical |
| Forecast | `weather.py:52` | `api.open-meteo.com/v1/forecast` | forecast, next N days |

**Decisions:**

- **Runtime uses the forecast API** for the selected station. A future pass has
  no reanalysis, so there is no alternative.
- **Training keeps the archive API.** The reanalysis-vs-forecast distribution
  gap is accepted and recorded honestly in `weather_source`, per option (a).
The **2-hour prediction window makes this defensible**: forecast skill at
T+2 h is close to analysis quality, which is not true at T+3 days. Say this
in the report rather than leaving the gap unremarked.

**T7 coverage check:** Open-Meteo archive returned complete minute grids for
both KMITL and Miyun from 2026-02-01 through 2026-08-20 (289,440 rows per
station, with no missing rain, humidity, or cloud values after interpolation).
- Variables stay aligned across both: `rain`, `relative_humidity_2m`,
  `cloud_cover`.

**Still open:**

- [ ] Weather refresh interval at runtime. The 24 h figure applies to TLEs
      only. Suggestion: 1 h, since the forecast product itself updates hourly
      and the prediction window is 2 h.
      `ANSWER:`
- [ ] Confirm the archive API's lag behind "now" (days). Sets T7's latest
      usable `end_date`.
      `ANSWER:`
- [ ] Confirm Open-Meteo's free-tier rate limit and that no key is needed.
      `ANSWER:`

---

## R4 — Space weather (blocks T5, T7) — **ANSWERED**

**Decision: F10.7 and Kp stay in the feature set, sourced from NOAA.**

The justification recorded in the earlier draft — "negligible at Ku-band, so
drop them" — **no longer applies and was never the real problem.** Two things
changed:

**(a) The roster now includes a VHF link.** At ISS's 145.800 MHz, ionospheric
Faraday rotation and scintillation are the *dominant* propagation effects, not
negligible ones. F10.7 and Kp are physically justified inputs for that link.
They remain genuinely negligible for SDGSAT-1's 8212 MHz X-band. A feature that
matters for one satellite and not the other is a real, reportable finding.

**(b) The features currently have no causal path to the label.** Verified in
`data_pipeline.py:1094` — the label is

```
physics_snr = calculate_snr(fspl, l_atm, link_config)
l_atm       = rain_loss + gas_loss   # f(lat, lon, freq, elevation, rain, humidity)
```

`f107_flux`, `k_index`, and `cloud_cover` are written into the CSV and **never
enter the computation**. `physics.py` has no ionospheric term at all. So the
model is being asked to learn a relationship that does not exist by
construction — which explains F5 more completely than the narrow F10.7 range
does.

**Therefore keeping the features requires T2B** (add the ionospheric term), not
just T5 (plumb the feed). Plumbing a live feed into a feature with no causal
path would be a more expensive version of the current bug.

**Answered for T2B — cited formula and explicit proxy:**

- [x] **Ionospheric loss formula.** ITU-R P.531-11 defines the Faraday
      rotation relationship `theta = 2.36e-14 * B_av * N_T / f_GHz²`, where
      `B_av` is the path-averaged magnetic-field component in tesla and `N_T`
      is slant TEC in electrons/m². The recommendation defines the
      ionospheric TEC integral and applies the model to satellite paths below
      3 GHz:
      <https://www.itu.int/dms_pubrec/itu-r/rec/p/R-REC-P.531-11-201202-S!!PDF-E.pdf>.
      The implementation uses the thin-shell obliquity factor at a configured
      350 km shell, then the receiver mismatch approximation
      `-20 log10(|cos(theta)|)`, capped at 20 dB. Kp is mapped to four
      step-wise scintillation allowances (Kp `<3`, `<5`, `<7`, `>=7`) and is
      never interpolated between its 3-hour bands; NOAA documents the
      geomagnetic dependence of ionospheric scintillation:
      <https://www.spaceweather.gov/phenomena/ionospheric-scintillation>.
      The F10.7-to-TEC shape follows the published tanh fit in Cafolla et al.,
      with the four published seasonal parameter sets averaged for a
      deterministic annual proxy:
      <https://doi.org/10.1029/2025SW004745>. The implementation's configured
      0.2 VTEC scale and 2 microtesla effective field are explicit engineering
      assumptions because the paper predicts daily global maximum TEC rather
      than station-local VTEC. They are recorded in `dataset.yaml` and can be
      replaced later by a local GNSS/ionosonde feed.

**Resolved for T5 — observed vs adjusted F10.7:**

- [x] **Use the NOAA SWPC `flux` field from `f107_cm_flux.json` as the
      canonical reported 2800 MHz observation.** The runtime and historical
      loader both consume that field; they do not substitute an adjusted,
      smoothed, or predicted solar-flux series. This keeps the value semantics
      identical between serving and training. The product itself distinguishes
      observed and predicted F10.7 values in its official documentation:
      <https://www.spaceweather.gov/products/solar-cycle-progression>.

The NOAA SWPC endpoints were checked for the T7 window and are not sufficient
as a long-history training source: the F10.7 endpoint returned only 35 dates
(34 usable F10.7 rows) from 2026-07-17 through 2026-08-20, while the Kp
endpoint did not cover the same interval completely. T7 therefore uses the
official GFZ combined history file:

- [x] `https://www-app3.gfz-potsdam.de/kp_index/Kp_ap_Ap_SN_F107_since_1932.txt`
      covers 2026-02-01 through 2026-08-20 with 1,608 three-hour records.
      Each row carries the observed daily F10.7 value and one native Kp band;
      F10.7 has σ≈23.73 SFU over the requested period before pass selection.
      GFZ identifies the file as the long-history Kp/F10.7 series and
      recommends observed F10.7 for ionospheric studies:
      <https://dataservices.gfz-potsdam.de/panmetaworks/showshort.php?id=escidoc%3A5216888>.
- [x] Kp is kept step-wise at its native three-hour cadence. The join selects
      the most recent timestamp at or before each sample; it never linearly
      interpolates Kp. A rare GFZ day marked with missing F10.7 is carried
      forward from the nearest real daily observation and labelled
      `gfz_kp_f107_carry_forward`, not replaced with the nominal mean.

---

## R5 — Mission and RF parameters (blocks T2) — **ANSWERED**

### Satellites

| Parameter | ISS | SDGSAT-1 |
|---|---|---|
| NORAD ID | 25544 | 49387 |
| Receiving station | IAAI/KMITL, Thailand | Miyun, China |
| Link | direct satellite → ground | direct satellite → ground |
| Mode | ARISS VHF FM voice | X-band science downlink |
| Modulation / coding | FM voice | 8PSK, rate-7/8 LDPC |
| Downlink frequency | **145.800 MHz** (`freq_ghz: 0.1458`) | **8212 MHz** (`freq_ghz: 8.212`) |
| EIRP | **14 dBW** | **28 dBW** |
| Bandwidth for modelling | **10 000 Hz** | **370 000 000 Hz** |
| Minimum elevation | **10°** | **5°** |
| Polarization loss | **3 dB** | **0.5 dB** |

Sources: [ISS station paper](https://www.mdpi.com/2226-4310/12/2/105),
[SDGSAT-1 system paper](https://onlinelibrary.wiley.com/doi/10.1155/mmce/6652786).

Use **28 dBW** as SDGSAT-1's baseline EIRP. Retain **28.2 dBW** as supporting
experimental-result metadata only — do not use it in the link budget.

**SDGSAT-1 bandwidth caveat — carry this label everywhere the number appears.**
370 MHz is an *occupied-bandwidth proxy* for receiver noise bandwidth. It
assumes (i) 810 Mbps is the information rate per polarization channel and
(ii) a 0.20 roll-off. **Neither assumption is verified.** SNR derived from it
must be labelled assumption-based in the API provenance and in the report.

Numerical consequence to state plainly: SNR scales as `−10·log10(B)`, so an
error of 2× in bandwidth is a **systematic 3 dB bias on every SDGSAT-1 row** —
in the training label, not just the served number. Keep the value in exactly one
place (`config/dataset.yaml`) so correcting it is a one-line change plus a
dataset regeneration.

### Ground stations

| Parameter | IAAI/KMITL | Miyun |
|---|---|---|
| Latitude | 13.7276519° N | 40.4° N |
| Longitude | 100.7768016° E | 116.8° E |
| Altitude | **7 m** (supplied terrain estimate) | **109 m** (published) |
| G/T | **−17.07 dB/K** | **35 dB/K** |
| Min elevation | 10° | 5° |
| Accuracy caveat | institution location, not the verified antenna position | rounded research-model coordinates |

Sources: [KMITL](https://www.kmitl.ac.th/faculty/international-academy-aviation-industry),
[Miyun Table 1](https://www.cjss.ac.cn/cn/article/doi/10.11728/cjss2025.06.2024-0083).

**G/T is a property of the station and its receiving band**, not a global reused
for every satellite. It moves from the satellite entry to the station entry in
`config/dataset.yaml` (T2 step 1).

### Standing rule

RF specifications and station coordinates are **sourced configuration**, not
live measurements. They carry citations, not freshness timestamps. Unknown or
unusable inputs must never silently produce an apparently valid prediction.

---

## R6 — Things to decide, not look up — **ANSWERED**

- [x] **What is the label?** **Deferred by decision.** The current SNR label —
      a deterministic physics formula plus seeded Gaussian noise — will be
      replaced by a differently framed SNR prediction in future work. Until that
      framing exists, **no retraining is attempted**, because retraining on the
      current label cannot fix F6: three features have no causal path to a
      target that is a closed-form function of the other four.

      **Revised 2026-08-27: the ranker is retained and T7 is required.** The
      residual reframe stays future work, but the ranker is not paused waiting
      for it. Keeping the ranker while changing the roster is only coherent if
      the ranker is retrained for the roster it will actually serve — a model
      trained on Sentinel-1A@Patiala cannot score ISS@KMITL or SDGSAT-1@Miyun.
      So **T7 moves ahead of T3–T6**, and T8 narrows from "retire or keep" to
      "measure and promote".

      **What T7 fixes and what it does not.** It fixes the distribution
      problems: F4 (features served out of range), F7 (dataset describes a
      retired mission), and — via T2B — F6 for F10.7 and Kp, which finally gain
      a causal path. It does **not** fix F5. With the current label the target
      stays a closed-form monotone function of geometry, so the elevation
      baseline stays strong. Expect that, record it, and let it be the evidence
      that motivates the residual reframe rather than a surprise at T8.

      **T8 decision (2026-08-28).** T7's v2 model scored nDCG 0.9756 against
      an elevation baseline of 0.9774 (Δ −0.0018), with negative ISS and
      SDGSAT-1 holdout deltas. The v2 artifact is therefore **not promoted**
      to the canonical serving path. The ranker and pipeline remain retained,
      and **Option 1 — reframe the label** is the selected next direction.
      See `docs/T8-results.md` for the before/after evidence.

- [x] **Scope of the capstone deliverable.** **CPSS is part of the project**,
      alongside the live pipeline and the XAI receipt. The ranker is retained,
      but its *accuracy* is still not the headline contribution — the pipeline
      and the explainability receipt are.

      This does **not** license editing CPSS. It remains untouched by every task
      in this plan (rule 6). "Part of the deliverable" and "out of scope for
      this plan's edits" are both true.

- [x] **Working priority: make every assumption live.** T0–T6 plus T2B is the
      active programme. Success is measured by the standing rule in R5: every
      number is either fetched with a retrieval time, or configured with a
      citation. Nothing is an unlabelled constant.

---

## Summary: what still needs fetching

| Need | Where | Key? | Blocks | State |
|---|---|---|---|---|
| Live TLEs | Celestrak GP endpoint | no | T3 | **ready** |
| Forecast weather | Open-Meteo forecast API | no | T4 | **ready** |
| F10.7 / Kp now | NOAA SWPC | no | T5 | **ready** |
| RF parameters | operator + published papers | n/a | T2 | **done** |
| Ionospheric model | ITU-R P.531 / Cafolla et al. TEC fit | n/a | T2B | **answered and implemented** |
| Historical TLEs | Space-Track `gp_history` | creds in `.env` | **T7 — now early** | **answered and cached** |
| Historical weather | Open-Meteo archive-api | no | **T7 — now early** | **coverage verified** |
| F10.7 / Kp history | GFZ combined observed history | no | **T7 — now early** | **coverage verified** |

The provider rows were unblocked, so T7 regenerated the current-roster dataset
and retrained its separate artifact. T8 then measured that artifact and recorded
the no-promotion/label-reframe decision.

**The bottom three rows are now on the critical path**, because T7 moved ahead
of T3–T6 (R6). Work them during T0–T2B rather than after: they are the only
remaining items that can stall the sequence, and all three are verification
tasks rather than open research. R1's credentials are already in `backend/.env`.
