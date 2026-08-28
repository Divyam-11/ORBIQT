# T7 — Regenerate the dataset and retrain

> ## ⚠️ REQUIRED — and moved up, ahead of T3–T6
>
> **The ranker is being retained** (index §2.1). The roster changed in T2, so a
> model trained on Sentinel-1A@Patiala can no longer be served. **This task is
> what keeps the ranker alive**, and until it lands the ranker is paused with
> `ranker_status: "retraining_for_new_roster"`.
>
> **What this task does NOT do:** reframe the label. The residual formulation is
> future work. This retrain uses the *current* SNR label, on a dataset that
> finally describes the real mission and whose F10.7/Kp have a causal path
> (T2B). That is a real improvement over v1 and does not depend on the reframe.
>
> **Known limitation to carry into the report, not to fix here:** with the
> current label the target remains a closed-form monotone function of geometry,
> so the elevation baseline stays strong. Expect the retrain to fix the
> *distribution* problems (F4, F7) without necessarily beating the baseline
> (F5). T8 measures which happened. Do not treat a still-negative Δ as a failure
> of this task — it is the evidence that motivates the residual reframe.

**Requires:** T1, T2, T2B, and research R1 + R3 + R4.
**Estimate:** 1–2 days (mostly waiting on fetches).

## Goal

Two separate problems, and the second is new:

**(1) The v1 set is too small to support any model.**

| | value |
|---|---|
| rows | 527 |
| passes | 74 (59 train / 15 test) |
| window | 2026-08-09 → 2026-08-15 (**7 days**) |
| F10.7 spread | **8.4 sfu σ over the whole set** |

**(2) The v1 set describes a mission that no longer exists (F7).** It is
`SENTINEL-1A` and `ISS` at `patiala`/`bengaluru`. The roster is now `ISS`@KMITL
and `SDGSAT-1`@Miyun — no shared station, and every RF column changed. Since
the label is computed from those columns, this is not a stale dataset. It is a
dataset for a different problem.

So this task is **regeneration**, not widening. There is nothing to widen.

---

## Step 0 — The row target is not reachable as stated

The stated goal of ~30 000 training samples does not survive contact with the
new roster's arithmetic. From v1's own numbers:

```
527 rows / 74 passes            = 7.1 rows per pass at 60 s sampling
74 passes / 7 days / 4 pairs    = 2.6 passes per sat-station pair per day
```

The new roster has **2** sat-station pairs, not 4 — each satellite has exactly
one receiving station. Allowing for SDGSAT-1's 5° horizon giving longer passes,
call it ~8 rows per pass:

```
2 pairs × 2.6 passes/day × 8 rows ≈ 42 rows/day
30 000 rows / 42                  ≈ 715 days ≈ 2 years of wall-clock window
```

Options, with the honest cost of each:

| Option | Gets to 30 000 in | Cost |
|---|---|---|
| Sample at 10 s instead of 60 s | ~4 months | Adjacent samples are near-duplicates. Inflates the count without adding independent information — and makes "30 000 samples" a misleading number to report. |
| Cross the pairs (both sats at both stations) | ~1 year | Mission-fictional: Miyun does not receive ARISS VHF, KMITL does not receive X-band. Would have to be labelled synthetic geometry. |
| Add satellites/stations | varies | Needs fresh R5 research per addition, with citations. |
| **Drop the row target; target passes** | n/a | **Recommended.** |

**Recommendation: replace the 30 000-row target with a pass-count target of
≥800 passes at 60 s sampling** (~6 months, ~6 400 rows). Rows within a pass are
strongly autocorrelated, so pass count is the honest measure of sample size.
800 passes is 11× the current count and is defensible; 30 000 rows obtained by
oversampling the same 74-pass geometry would not be.

`DECISION:`

---

## Step 1 — Resolve the historical-TLE blocker (R1)

`fetch_tle` returns the **current** element set and the pipeline then propagates
it across the whole requested window. Across 7 days that is acceptable. Across
3–6 months it is the same class of error as F2 — you would be recreating the bug
this plan exists to fix.

**You cannot widen the window without per-epoch historical TLEs.** R1 covers
getting them from Space-Track. **Credentials are already in `backend/.env`**
(`SPACETRACK_USER`, `SPACETRACK_PASSWORD`) — what remains is verifying the
`gp_history` query shape and the login flow, which R1 records. Note that
Space-Track needs a session cookie from `POST /ajaxauth/login`; basic auth on
the query URL will not work.

Implement in `app/ingest/celestrak.py` (or a new
`app/ingest/spacetrack.py` — keep the two providers separate):

```python
def fetch_tle_history(
    norad_id: int, start: date, end: date, *, cache_dir: Path
) -> list[TLERecord]:
    """Every element set published for this object in the window, epoch-ordered."""
```

Then in the pipeline's pass-generation loop, select **the element set with the
latest epoch at or before each sample time**, not a single global TLE. Record
the actual `tle_epoch` and `tle_age_hours` per row — those columns already exist
in the CSV schema and are currently near-constant, which is itself a symptom.

Add an assertion: `tle_age_hours` must never exceed the R2 limit for any row. If
it does, the window has a gap and the build should fail loudly.

**If R1 came back negative** (no Space-Track access), set the window to ~3 weeks
maximum, document why in `config/dataset.yaml` as a comment, and continue. Do
not propagate one TLE across months and call the result historical.

## Step 2 — Check the environmental feeds actually cover the window (R4)

Before generating anything, confirm the F10.7 and Kp endpoints return data for
the **whole** requested range. R4 exists because there is good reason to suspect
they only hold a recent window — which would explain the 8 sfu spread.

Quick check:

```bash
cd backend && python -c "
from app.ingest.environment import fetch_historical_space_weather
import datetime as dt
f = fetch_historical_space_weather('2026-03-01', '2026-08-20')
print(f.shape)
print(f.index.min(), f.index.max())
print(f['f107_flux'].describe())
"
```

If the returned range is much shorter than requested, **stop and finish R4**.
Generating a dataset where 80% of rows carry a fallback F10.7 is worse than the
current state, because it hides the gap in volume.

Same check for Open-Meteo archive coverage and its lag (R3).

## Step 3 — Widen the config

In `backend/config/dataset.yaml`:

```yaml
generation:
  start_date: "2026-02-01"     # per R1/R3/R4 coverage — adjust to what you can actually source
  end_date: "2026-08-20"
  dataset_name: "historical_multi_target_v2"   # NEW NAME — do not overwrite v1
  sample_step_seconds: 60      # keep at 60 — see step 0 on why 10 s is not an improvement
```

The station and satellite blocks are already correct if T2 landed — do not
re-edit them here.

**Keep v1 on disk.** You need it for the report's before/after narrative. Note
that it is **not** a performance baseline any more: v1 and v2 describe different
missions, so their nDCG figures are not comparable. Say that explicitly rather
than putting the two numbers in one column and inviting the comparison.

Consider adding satellites and stations — but only ones with RF parameters
verified and cited per R5. More orbital regimes (a sun-synchronous, a
high-inclination, a low-inclination) teaches the model more than more days of
the same two, and it is also the only option in step 0 that raises the pass
count without either faking the mission or oversampling.

## Step 4 — Generate and inspect before training

```bash
cd backend && python data_pipeline.py
```

Then, before training anything:

```bash
python -c "
import pandas as pd
d = pd.read_csv('data/datasets/historical_multi_target_v2/historical_training_data.csv')
print('rows', len(d), 'passes', d.pass_id.nunique())
print(d[['rain_rate_mmh','humidity','cloud_cover','f107_flux','k_index','tle_age_hours']].describe().T)
print(d.weather_source.value_counts())
print(d.space_weather_source.value_counts())
"
```

**Gate — do not train unless all of these hold:**

- `f107_flux` σ is meaningfully larger than the v1 value of 8.4
- `weather_source` is dominated by `open_meteo`, not `nominal_fallback`
- `space_weather_source` is dominated by a real source
- `tle_age_hours` max is below the R2 limit of 72 h
- **pass count ≥ 800** (step 0), counted per `pass_id`, not row count
- **`ionospheric_loss_db` is non-zero and varies for ISS rows** — if it is
  constant or absent, T2B did not reach the pipeline and F10.7/Kp are still
  causally dead. Training on that reproduces the original defect.

If a gate fails, fix the cause. Do not train on it and hope.

## Step 5 — Retrain

Use the existing training entry point (whatever produced
`sat_xai_ranker.metadata.json`; find it before changing anything). Keep the
chronological-by-pass split — it is the right choice and already implemented.

Train to a **new** artefact path. Do not overwrite `sat_xai_ranker.json` until
the decision gate has read the numbers. T8 has now rejected v2 promotion for
the current label, so the canonical artifact remains unchanged.

## Step 6 — Compare honestly

Produce a table **for v2 alone**, with the v1 figures shown separately as
history rather than as a baseline column:

| metric | v2 | v2 elevation baseline |
|---|---|---|
| nDCG | 0.9756 | 0.9774 |
| **nDCG − baseline** | **−0.0018** | — |
| Kendall τ | 0.8297 | — |
| ISS holdout Δ | −0.0042 | — |
| SDGSAT-1 holdout Δ | −0.0155 | — |

The row that matters is **nDCG − baseline**. Everything else is decoration.

For reference, v1 scored nDCG 0.9613 against a 0.9790 elevation baseline
(Δ = −0.0176), Kendall τ 0.7403. **Do not present that as a before/after
comparison** — v1 is a different mission with a different label, and putting the
two Δ values side by side would imply a like-for-like improvement that does not
exist. State the v1 numbers as context and say why they are not comparable.

## Do not

- Do not delete or overwrite the v1 dataset, model, or metadata.
- Do not tune hyperparameters before the data question is settled. A better
  fitted model on a 7-day window is still a model that has seen one week.
- Do not evaluate on anything but the chronological split.
- Do not change the label formulation here. The residual reframe is future work;
  this task retrains on the current SNR label for the correct roster. Changing
  both the mission and the label at once would leave you unable to attribute any
  difference in the result to either.
- Do not overwrite `sat_xai_ranker.json` based on the v2 result. T8 has read the
  numbers and rejected promotion; keep the new artefact separate until a
  re-framed-label model passes its own decision gate.

## Commit

```
T7: regenerate the dataset for the ISS + SDGSAT-1 roster with per-epoch historical TLEs, retrain
```

## Observed, not fixed

T7 completed on 2026-08-27 with 8,183 rows across 1,137 passes in the
six-month v2 window. The chronological test split scored nDCG 0.9756 against
an elevation baseline of 0.9774 (Δ −0.0018) and Kendall τ 0.8297. This is a
valid v2 result, not a v1 comparison. T8 subsequently rejected promotion of the
separate artifact and selected the label-reframe direction. The detailed evidence
is in
[`docs/T7-results.md`](../T7-results.md).
