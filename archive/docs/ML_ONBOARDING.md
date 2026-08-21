# OrbiQT machine learning & code — onboarding guide

Audience: an ML engineer joining the project. This covers the learning problem,
the data and artifact contracts, the training and serving code paths, the
explainability receipt, the evaluation protocol, and the defects and landmines
you need to know about before you change anything.

Companion documents: [PHYSICS_ONBOARDING.md](PHYSICS_ONBOARDING.md) for how the
features and labels are physically generated, [CODE_GUIDE.md](CODE_GUIDE.md) for
the general repo tour.

All commands assume you are in `backend/`.

---

## 1. The learning problem

**Given one satellite pass over one ground station, order its minutes from best
to worst downlink opportunity.**

This is learning-to-rank, not regression or classification. The distinction is
load-bearing throughout the codebase:

- A **query group** is one pass (`pass_id`). Scores are only meaningful *within*
  a group.
- The model output is an unbounded real-valued margin, not a probability, not a
  dB value, not a bitrate. `rank_score = 3.7` means nothing on its own; it means
  something only relative to the other minutes of the same pass.
- The objective is `rank:pairwise`, which optimises the ordering of pairs within
  a group and is invariant to any monotone shift applied to a whole group.

Anywhere you see rank scores compared across passes, that is a bug.

### Why ranking rather than "predict SNR"

Predicting `snr_db` directly would be a regression the physics already solves in
closed form. The deterministic link budget produces `snr_db_physics`; the label
`snr_db` is that plus seeded noise (see [physics doc §6](PHYSICS_ONBOARDING.md)).
Training a model to reproduce a formula it could be handed directly is circular.
Ranking sidesteps this: the model must learn the *ordering* structure, and the
per-pass constants (station offset, EIRP, G/T, frequency, bandwidth) cancel out
of a within-group comparison, so they cannot leak the answer.

Read §6 of the physics doc before interpreting any evaluation number. The short
version: after the constants cancel and the i.i.d. noise proves unlearnable, the
only learnable signal left in the label is geometry — which is why the model
loses to an elevation-only baseline on every slice (§7.3).

---

## 2. Code map

### Backend

| path | role |
|---|---|
| [`data_pipeline.py`](../backend/data_pipeline.py) | offline dataset generation → CSV + `manifest.json` |
| [`train_xgboost.py`](../backend/train_xgboost.py) | training, evaluation, artifact + metadata + report |
| [`evaluate_model.py`](../backend/evaluate_model.py) | re-score a saved artifact without retraining |
| [`app/services/ranker.py`](../backend/app/services/ranker.py) | **the artifact contract.** Load, validate, predict, TreeSHAP |
| [`app/services/legacy.py`](../backend/app/services/legacy.py) | online inference: builds the feature frame, ranks, assembles the response |
| [`app/services/container.py`](../backend/app/services/container.py) | DI container; loads the ranker once at startup, records load failure |
| [`app/api/legacy.py`](../backend/app/api/legacy.py) | HTTP routes including `/model-info` |
| [`app/config.py`](../backend/app/config.py) | serving constants and env-var overrides |
| [`tests/`](../backend/tests) | contract tests for the artifact and both serving paths |

`FEATURES` is defined once, in `app/services/ranker.py:15`, and imported by
`train_xgboost.py`. Training and serving cannot drift on the feature list
because there is only one list.

### Frontend

| path | role |
|---|---|
| [`src/lib/api/schemas.ts`](../frontend/src/lib/api/schemas.ts) | **zod runtime validation** — the trust boundary |
| [`src/lib/api/client.ts`](../frontend/src/lib/api/client.ts) | typed fetch wrapper, error normalisation |
| [`src/lib/api/types.ts`](../frontend/src/lib/api/types.ts) | TS types + `ApiError` |
| [`src/hooks/usePassAnalysis.ts`](../frontend/src/hooks/usePassAnalysis.ts) | react-query wrapper around `/simulate-pass` |
| [`src/hooks/useHistoricalValidation.ts`](../frontend/src/hooks/useHistoricalValidation.ts) | `/simulate-test-pass` replay |
| [`src/lib/inference/history.ts`](../frontend/src/lib/inference/history.ts) | inference log: localStorage cache + server backfill |
| [`src/components/validation/`](../frontend/src/components/validation) | model card, blind-test replay UI |

---

## 3. Data contract

### 3.1 Dataset schema

`backend/data/datasets/historical_multi_target_v1/historical_training_data.csv`,
34 columns defined by `DATASET_COLUMNS` in `data_pipeline.py`. Current shape:
**527 rows, 74 passes, 2 satellites × 2 stations.**

Column groups:

| group | columns | used as |
|---|---|---|
| identity | `pass_id`, `timestamp`, `satellite_name`, `satellite_norad`, `station_id` | grouping, splitting, slicing |
| station/RF config | `station_lat/lon/elevation_m`, `freq_ghz`, `band`, `bandwidth_hz`, `eirp_dbw`, `g_t_dbk` | **not features** — constant within a group |
| TLE provenance | `tle_epoch`, `tle_age_hours` | audit |
| geometry | `slant_range_km`, `elevation_deg`, `azimuth_deg` | **2 of 3 are features** (azimuth is not) |
| environment | `rain_rate_mmh`, `humidity`, `cloud_cover`, `weather_source` | **3 features + provenance** |
| space weather | `f107_flux`, `k_index`, `space_weather_source` | **2 features + provenance** |
| physics audit | `fspl_db`, `rain_attenuation_db`, `gas_attenuation_db`, `l_atm_db`, `snr_db_physics` | **never features** |
| noise terms | `scintillation_db`, `pointing_loss_db`, `station_offset_db` | audit of the label |
| label | `snr_db` | source of `relevance` |

**Always check `weather_source` and `space_weather_source` before trusting a
regenerated dataset.** If either reads `nominal_fallback`, the corresponding
features are constants and the run is not evidence of anything.

### 3.2 Feature contract

Seven columns, this exact order (`app/services/ranker.py:15`):

```
slant_range_km, elevation_deg, rain_rate_mmh, humidity,
cloud_cover, f107_flux, k_index
```

Order matters — `_matrix` selects positionally with `frame.loc[:, list(FEATURES)]`.

Deliberately excluded and why:

- `snr_db_physics` — the closed-form expression that generated the label. Would
  make evaluation circular.
- `snr_db` — the label itself.
- `fspl_db`, `l_atm_db`, `rain_attenuation_db`, `gas_attenuation_db` —
  deterministic functions of features already present; pure leakage of the
  label's structure.
- `bandwidth_hz`, `eirp_dbw`, `g_t_dbk`, `freq_ghz`, `station_id`,
  `satellite_norad` — constant within a group, so they carry zero within-group
  ranking signal by construction. `train_xgboost.py:82` computes a
  `station_code` categorical that is never used; it is dead code.
- `azimuth_deg` — no physical path into the link budget.
- `tle_age_hours` — would be a proxy for pass identity.

### 3.3 Label construction

`load_training_frame` in `train_xgboost.py`:

```python
frame["relevance"] = frame.groupby("pass_id", sort=False)["snr_db"].rank(method="dense").astype(int) - 1
```

Dense rank of the observed SNR within the pass, zero-based. Observed range in
the current dataset: **0 to 9**, because the largest group has 10 samples.

Two consequences to internalise:

1. Relevance is **ordinal and group-local**. Relevance 5 in a 10-minute pass and
   relevance 5 in a 6-minute pass mean different things. This is correct for a
   ranking objective and wrong for anything else.
2. Because relevance goes up to 9 and XGBoost's internal NDCG uses exponential
   gain (`ndcg_exp_gain: 1`, gain = `2^rel − 1`, so up to 511), the fit-time
   metric is dominated almost entirely by whether the top-1 item is correct.
   The *reported* metric uses sklearn, which uses **linear** gain. These are two
   different definitions of NDCG. See §7.4.

Rows are dropped where `pass_id`, `timestamp`, `snr_db`, or `elevation_deg` is
missing. Missing feature columns are backfilled with `0.0` for legacy datasets —
a silent path that will happily train a model on a column of zeros, so verify
your dataset actually has all seven.

---

## 4. Training pipeline

```bash
python train_xgboost.py --data data/datasets/historical_multi_target_v1/historical_training_data.csv
```

`train_ranker()` in sequence:

**1. Load and label** — `load_training_frame`. Adds `timestamp_dt`, `pass_start`
(the group's minimum timestamp), and `relevance`. Sorts by
`["pass_start", "pass_id", "timestamp_dt"]` and resets the index. That sort
order is the canonical ordering and is re-applied by `_ordered()` everywhere.

**2. Chronological split** — `chronological_split(frame, train_fraction=0.8)`.
Splits **whole passes** by pass start time; a pass is never cut across the
boundary. Current split: 59 train passes / 15 test passes, `train_end`
2026-08-14T12:21Z, `test_start` 2026-08-14T12:25Z.

This is the right protocol for a time-ordered problem — a random row split would
leak, since minutes of the same pass are nearly identical.

**3. Fit** — `fit_ranker(train, test, estimators=150, seed=42)`.

Groups are computed by `_group_sizes()`: `ordered.groupby("pass_id", sort=False).size()`.
XGBoost's group array is **positional** — it says "the first 7 rows are group 1,
the next 5 are group 2". It is therefore only valid if the frame is sorted
exactly as `_ordered()` sorts it. Every call site re-sorts before computing
groups. If you touch the sort, you silently corrupt group boundaries and the
model trains on nonsense pairs without erroring.

Current training groups: **59 groups, 421 rows, sizes 5–10, median 7.**

**4. Evaluate** — `evaluate_predictions` on the ordered test frame: pooled,
per-satellite, per-station.

**5. Leave-one-target-out** — `leave_one_target_out` refits a model per held-out
`satellite_norad` and per held-out `station_id`. These refits use *all* passes
for the remaining targets with no chronological constraint, so LOTO measures
cross-target generalisation, not temporal generalisation. Two different
protocols in one report — do not average them.

**6. Persist** — three files, all next to the model path:

```
sat_xai_ranker.json            # the booster
sat_xai_ranker.metadata.json   # the full training summary
evaluation_report.txt          # the human-readable report
```

The metadata filename is derived as `{model_path.stem}.metadata.json` and this
is load-bearing — see §6.

---

## 5. Model configuration

```python
xgb.XGBRanker(
    tree_method="hist",
    objective="rank:pairwise",
    learning_rate=0.05,
    max_depth=5,
    n_estimators=150,
    random_state=42,
    subsample=0.9,
    colsample_bytree=0.9,
    eval_metric="ndcg",
)
```

From the checked-in artifact header:

```
version           [3, 4, 0]          # xgboost 3.4.0
num_feature       7
num_trees         150
base_score        -0
objective         rank:pairwise
  lambdarank_pair_method        topk
  lambdarank_num_pair_per_sample 4294967295   (i.e. all pairs)
  ndcg_exp_gain                 1
  lambdarank_score_normalization 1
  lambdarank_unbiased           0
```

Things worth knowing:

- **`rank:pairwise` is not what it was.** Since XGBoost 2.0 it runs inside the
  LambdaRank framework with pair sampling and score normalisation. The
  `lambdarank_*` parameters above are defaults you never set explicitly, and
  their defaults have changed across major versions. Pin xgboost (§11.1).
- **No early stopping.** `eval_set`/`eval_group` are passed but
  `early_stopping_rounds` is not, and `verbose=False`, so the validation stream
  is computed and thrown away. All 150 trees are always used. This matters —
  see the landmine in §11.2.
- **Capacity vastly exceeds data.** 150 trees × depth 5 (up to 32 leaves each)
  fitted to 421 rows in 59 groups. Regularisation is limited to `subsample=0.9`
  and `colsample_bytree=0.9`; `reg_lambda`/`reg_alpha`/`min_child_weight` are at
  their defaults. If you are looking for the first thing to try, it is shrinking
  the model, not growing it.
- **Determinism** holds for a fixed dataset, seed, and xgboost version.
  `tree_method="hist"` is deterministic single-threaded and effectively so
  multi-threaded for this size.

### Learned importance

From the checked-in artifact, normalised to percent:

| feature | gain | weight | cover |
|---|---|---|---|
| `elevation_deg` | **35.96** | 29.59 | 28.40 |
| `slant_range_km` | 14.97 | 23.50 | 17.17 |
| `humidity` | 10.45 | 15.43 | 11.82 |
| `cloud_cover` | 10.34 | 16.52 | 12.24 |
| `rain_rate_mmh` | 10.19 | 8.90 | 12.17 |
| `f107_flux` | 9.79 | 3.34 | 10.12 |
| `k_index` | 8.30 | 2.73 | 8.09 |

Read the bottom five rows together: **~49% of total split gain sits on features
that are frozen constants at inference time** (§11.3). The model has learned
structure it will never be able to use online, and two of those features are
served values outside their training support.

---

## 6. The artifact contract

`PairwiseRanker.load(path)` in `app/services/ranker.py` refuses to serve a model
it cannot vouch for. In order:

1. `{path}` must exist → `FileNotFoundError`
2. `{stem}.metadata.json` must exist next to it → `FileNotFoundError`
3. metadata must be a JSON object → `RankerConfigurationError`
4. `metadata["features"]` must equal `FEATURES` exactly, as an ordered tuple
5. the booster must load → `RankerConfigurationError`
6. `booster.feature_names`, if present, must equal `FEATURES` exactly

Failure is **not** fatal to the process. `build_services` catches everything,
leaves `services.ranker = None`, and stores the message in
`services.ranker_error`. The app boots; `/model-info` reports
`status: "fallback"` with the reason; `/simulate-pass` degrades to physics
scoring; `/simulate-test-pass` returns HTTP 503.

This is a good design and you should preserve it. The rule it encodes: *a
missing or mismatched model is never silently presented as a learned result.*

At inference, `_matrix()` additionally rejects any frame with a missing feature
or a non-finite value, so NaN never reaches the booster.

**When you retrain, ship both files.** A new `.json` next to a stale
`.metadata.json` either fails the feature check or serves correct predictions
alongside wrong metrics on the model card.

---

## 7. Evaluation

### 7.1 Metrics

`_metric_for_rows` computes, per pass group with ≥2 rows:

- **NDCG** — `sklearn.metrics.ndcg_score(actual_relevance, predictions)`,
  full-length (no `k` cutoff), linear gain
- **Kendall's τ** — `scipy.stats.kendalltau`, only when both actual and
  predicted have >1 unique value
- **Elevation baseline NDCG** — identical NDCG using raw `elevation_deg` as the
  score

All three are averaged unweighted across groups, so a 5-minute pass counts the
same as a 10-minute one.

`ndcg_minus_elevation_baseline` is the headline number. It is the only one that
answers "is the model worth anything?"

### 7.2 The baseline is the point

Ranking minutes of a pass by elevation is free, needs no model, and is a strong
baseline because elevation is monotone with range and dominates the link budget.
Any model that does not beat it is not earning its inference cost. The report
text says so explicitly.

### 7.3 Current results — the model loses on every slice

| slice | model NDCG | elevation baseline | delta |
|---|---|---|---|
| overall chronological | 0.9613 | 0.9790 | **−0.0176** |
| sat 25544 (ISS) | 0.9739 | 0.9879 | −0.0140 |
| sat 39634 (Sentinel-1A) | 0.9470 | 0.9688 | −0.0218 |
| LOSO held out 25544 | 0.9683 | 0.9775 | −0.0093 |
| LOSO held out 39634 | 0.9353 | 0.9713 | **−0.0360** |
| held out bengaluru | 0.9595 | 0.9660 | −0.0066 |
| held out patiala | 0.9632 | 0.9808 | −0.0176 |

Seven slices, seven losses. This is not noise and it is not a tuning problem.
Per [physics doc §6](PHYSICS_ONBOARDING.md), the label is
`physics(geometry) + i.i.d. noise + per-pass constants`. The constants cancel
within a group, the noise is unlearnable, so essentially all remaining signal is
geometry — which elevation already expresses. The model's extra capacity buys it
nothing and its 150 trees fit noise.

**The productive direction is the label, not the model.** Give the ranker
something elevation cannot express: elevation-dependent scintillation variance,
temporally correlated fades, cloud attenuation via ITU-R P.840 so `cloud_cover`
becomes physical, an ionospheric term so `f107_flux`/`k_index` become physical.
Until then, hyperparameter search is theatre.

### 7.4 Metric definition mismatch

XGBoost's fit-time `eval_metric="ndcg"` uses **exponential** gain
(`ndcg_exp_gain: 1` → `2^rel − 1`, up to 511 for relevance 9). sklearn's
`ndcg_score` uses **linear** gain. The two numbers are not comparable. It is
currently harmless because the fit-time metric is discarded, but it becomes a
real trap the moment anyone enables early stopping and compares the stopping
metric with the report.

### 7.5 Re-scoring without retraining

```bash
python evaluate_model.py --data data/datasets/historical_multi_target_v1/historical_training_data.csv
```

Loads the saved booster, re-derives the same chronological split, recomputes
chronological metrics, and reuses the **stored** holdout results from metadata
rather than refitting. Feature names come from the booster when available,
falling back to `FEATURES`.

---

## 8. Serving path

`POST /simulate-pass` → `app/services/legacy.py::simulate_pass`.

**1. Find the next pass.** `_next_pass` walks Skyfield events over a 48-hour
horizon at the configured mask angle. No pass → `LookupError` → HTTP 404
`NO_PASS_FOUND`.

**2. Build the feature frame.** `fetch_live_api_pass` walks the pass minute by
minute, computes geometry and the link budget, and emits one row per minute with
all seven model features plus audit columns (`snr_db`, `fspl_db`, `l_atm_db`,
`cn0_dbhz`, `sat_lat`, `sat_lon`, `capacity_bytes`). Two engineered columns —
`rain_rate_delta` and `elevation_vs_range` — are computed and **never used by
the model**; they are display-only leftovers.

Environment values come from `_weather_values`, which returns the `Settings`
nominals and never consults the live `WeatherService`. See §11.3.

**3. Rank.** `_rank_live_pass`:

```python
physics_scores = dataframe["capacity_bytes"] / 1e6
if services.ranker is None:
    return physics_scores, "physics-fallback", "physics_fallback"
try:
    return services.ranker.predict(dataframe), services.ranker.version, "pairwise_ranker"
except Exception:
    return physics_scores, "physics-fallback", "physics_fallback"
```

The bare `except Exception` is a deliberate availability choice: a model failure
degrades the response instead of 500-ing, and the degradation is labelled
honestly in `snr_source`, `model_version`, and `data_provenance.ranking`. The
cost is that a genuine bug in `predict` is invisible in logs. If you are
debugging "why is it physics-fallback", temporarily re-raise here.

**4. Select and window.** `idxmax` on `rank_score` picks the best minute.
Payload windows use a rolling sum of `capacity_bytes` (physics, not the model)
over 1/3/5 minutes; `rolling(size).sum().idxmax()` returns the window *end*
index, and start is `end − size + 1`.

**5. Explain.** TreeSHAP for the single best row — §9.

**6. Respond.** Assembles `pass_data`, `best_time_instance`, `payload_windows`,
`shap_receipt`, `capacity_estimate`, `physics_receipt`, and `data_provenance`.

`POST /simulate-test-pass` is the offline replay: reads the dataset CSV, picks a
pass (random from the test split if unspecified), predicts, and flags both
`is_best_actual` (by `snr_db`) and `is_best_predicted`. `is_test_set` tells the
UI whether the replayed pass was genuinely held out — the validation page
renders "Blind test" vs "Training data · not independent evidence" from this
flag.

---

## 9. Explainability

`PairwiseRanker.contributions()` calls
`booster.predict(DMatrix, pred_contribs=True)` — exact **TreeSHAP**, not a
sampling approximation, not a surrogate. It returns `len(FEATURES) + 1` values;
the last is the bias/base value.

Additivity holds exactly. Verified on a test row:

```
base + Σ contributions = -1.261779
model.predict(row)     = -1.261779
```

Example receipt (real TreeSHAP):

```
slant_range_km   -0.1443
elevation_deg    -1.0291
rain_rate_mmh    -0.1218
humidity         -0.0564
cloud_cover      +0.1336
f107_flux        +0.0039
k_index          -0.0314
```

Units are the model's margin scale — the same arbitrary units as `rank_score`.
Contributions are comparable to each other and to the base value, and to nothing
else. They are **not** dB and not minutes.

Only the single best row gets a receipt, and only when `rank_source ==
"pairwise_ranker"`.

### The fallback receipt problem

When there is no ranker, or when `contributions()` raises,
`_fallback_contributions` produces a hand-written linear heuristic in the
identical response shape:

```
base_value: 51.9500
slant_range_km   -0.9000
elevation_deg    +1.7500
rain_rate_mmh    -0.0000
humidity         -0.0000
cloud_cover      -0.0000
f107_flux        +0.0000
k_index          +0.0000
sum(contribs):    0.8500
```

`base` is back-solved as `rank_score − Σ contributions`, so additivity is
satisfied trivially and ~98% of the "explanation" sits in the base value with
five contributions at exactly zero. The response carries no field distinguishing
this from real TreeSHAP, and the frontend logs both as "SHAP receipt computed ·
N signed feature contributions reconcile the decision." See §11.4.

---

## 10. API and frontend contract

### Response envelope

Errors are normalised by exception handlers in `app/main.py` to
`{"error": str, "code": str}`. `KeyError` → 404, `ValueError` → 400,
`HTTPException` with a dict detail → its own code.

### The zod boundary

`frontend/src/lib/api/schemas.ts` re-validates every response at runtime with
zod. `client.ts::request` then maps failures into a four-way `ApiError` kind:
`network` | `backend` | `http` | `invalid`. A backend field that changes type
surfaces as a clean "unexpected response" instead of a render crash.

**This means schema changes are two-sided.** Adding a required field to a
backend response without updating `schemas.ts` is fine (objects are
`.passthrough()`); *removing or renaming* one breaks the client at runtime even
though TypeScript compiles.

Relevant ML-facing schemas:

- `PassMinuteSchema` — requires all seven features plus `rank_score` and
  `is_best_predicted`
- `ShapReceiptSchema` — `base_value` + `additive_contributions[]`, each
  `{name, actual_value, contribution}`
- `ModelInfoSchema` — `model_version`, `status`, `features[]`, `metrics`,
  `split`
- `HistoricalPassRecordSchema` — replay rows, requires `predicted_rank`,
  `is_best_actual`, `is_best_predicted`

### `/model-info`

Returns the ranker's `info()`: version string
(`xgboost-pairwise:sat_xai_ranker.json`), status, artifact path, the feature
list with display names, flattened headline metrics, the split summary, and
**the entire training metadata blob** including every holdout result. The
validation page's model card renders from this.

### Inference history

`frontend/src/lib/inference/history.ts` writes an event log to localStorage
(80 records / 320 events) and mirrors it to `POST /api/inference/backfill`.
`migrateInferenceHistory()` merges server and local by id on first load. This is
a UI audit trail, not training data — nothing feeds back into the model.

---

## 11. Defects and landmines

Verified by execution, not hypothesised.

### 11.1 Zero version pins

`requirements.txt` is ten unpinned package names. The checked-in artifact was
produced by xgboost 3.4.0 and `rank:pairwise` semantics changed materially in
2.0. A fresh `pip install` on a different day can produce a different model from
identical data and seed, or fail to load the artifact. `pytest` is not listed at
all. The training version is not recorded in metadata.

Fix: pin exact versions, add `pytest`, and stamp `xgboost.__version__` plus a
dataset hash into the metadata at save time.

### 11.2 The test set is passed as the fit-time eval set

`train_ranker` calls `fit_ranker(train, test, ...)`, so the "blind" test passes
become `eval_set`/`eval_group`. Currently harmless — no `early_stopping_rounds`,
`verbose=False`, and the metric is discarded — but it is a loaded gun. The
moment anyone adds early stopping (the natural first response to the
overfitting in §5), the reported blind-test NDCG stops being blind and the model
card becomes false. Split a validation set out of *train* instead.

### 11.3 Five of seven features are frozen at inference

`legacy.py::_weather_values` returns `Settings` nominals unconditionally;
`WeatherService` is constructed in the container and called by nothing, so
`ORBIQT_LIVE_WEATHER` is a no-op.

| feature | served value | training range | in support? |
|---|---|---|---|
| `cloud_cover` | 0.0 | 0.93 – 100 | **no** |
| `f107_flux` | 135.0 | 94 – 116.7 | **no** |
| `humidity` | 50.0 | 49.1 – 98.6 | edge |
| `rain_rate_mmh` | 0.0 | 0 – 2.53 | edge |
| `k_index` | 2.0 | 1.25 – 2.21 | edge |

Two features are served outside their training support entirely, so every tree
split on them is extrapolation into a region with no training data. Combined
with §5's importance table — those five features carry ~49% of split gain —
roughly half the model is doing something arbitrary and constant on every live
request.

### 11.4 A heuristic receipt can be served as a SHAP receipt

In `simulate_pass`:

```python
if services.ranker is not None and rank_source == "pairwise_ranker":
    try:
        base, contributions = services.ranker.contributions(...)
    except Exception:
        base, contributions = _fallback_contributions(top)   # <-- provenance not updated
```

If `contributions()` raises while `predict()` succeeded, the response falls back
to the hand-written heuristic while `data_provenance.ranking` still says
`pairwise_ranker` and `model_version` still names the xgboost artifact. The UI
presents a fabricated explanation as a model-derived one. Everywhere else in
this codebase degradation is labelled honestly; this is the one hole.

Fix: add a `source` field to `shap_receipt` (`treeshap` | `heuristic`) and
render it.

### 11.5 Model capacity vastly exceeds the data

150 trees, depth 5, on 421 rows in 59 groups, with default `min_child_weight`,
`reg_lambda`, `reg_alpha`. The model can memorise the training passes several
times over. That it still loses to elevation says the label has little to
memorise — but any future comparison on this dataset size should treat a single
train/test split of 15 test passes as a very noisy estimate. Consider grouped
k-fold over passes and reporting a spread, not a point.

### 11.6 Unweighted metric averaging

`_metric_for_rows` averages NDCG across groups with no weighting by group size,
and silently skips groups with <2 rows and groups where `ndcg_score` raises.
`passes` in the output is the count of groups that actually contributed, which
can be lower than the split's `test_passes`. Compare those two before quoting a
number.

### 11.7 Dead code

- `train_xgboost.py:82` — `station_code` computed, never used as a feature.
  `_numeric_columns()` filters it out of a list it was never in.
- `legacy.py` — `rain_rate_delta`, `elevation_vs_range` computed per row, never
  consumed by the model.
- `linkbudget.py::capacity_from_profile` — the only implementation that applies
  all three throughput derates; nothing calls it.

---

## 12. Working on this safely

### Retrain end to end

```bash
python data_pipeline.py --config config/dataset.yaml
```

Check `manifest.json` first — rows, passes, per-target counts, TLE epochs and
sources, and the `weather_source` / `space_weather_source` distributions. Any
`nominal_fallback` invalidates the run as evidence.

```bash
python train_xgboost.py --data data/datasets/historical_multi_target_v1/historical_training_data.csv
python evaluate_model.py --data data/datasets/historical_multi_target_v1/historical_training_data.csv
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest tests -q
```

(`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` works around an installed `dash` plugin that
breaks collection; unrelated to this project.)

### Changing the feature list

1. Edit `FEATURES` in `app/services/ranker.py` — the single source of truth.
2. Retrain. The new metadata records the new list.
3. Ship `.json` and `.metadata.json` together, or `load()` will reject them.
4. Update `PassMinuteSchema` and `HistoricalPassRecordSchema` in
   `frontend/src/lib/api/schemas.ts`, and `FEATURE_META` in
   `frontend/src/lib/analytics/derivations.ts` for labels and units.
5. Confirm the new feature is not constant within a pass and is not a
   deterministic function of the label.
6. Confirm it is actually populated at *serving* time — §11.3 is what happens
   when it is not.

### Reviewer checklist for any model change

- Does `ndcg_minus_elevation_baseline` improve? If not, say so plainly in the
  PR; the report already prints it and the project convention is to report
  honestly rather than bury it.
- Is the split still by whole pass and chronological?
- Are group arrays computed on an `_ordered()` frame?
- Did the test set stay out of `eval_set`?
- Are both artifact files updated together?
- Do `tests/` pass, and does the contract test still cover the thing you changed?

### Empirical reference values

Diff against these to know whether something moved:

```
dataset            527 rows, 74 passes, 2 satellites × 2 stations
split              59 train / 15 test passes
train tensor       421 rows, 59 groups, sizes 5–10 (median 7)
relevance          0 – 9, dense rank within pass
artifact           xgboost 3.4.0, 150 trees, 7 features, base_score -0
overall NDCG       0.9613  (elevation baseline 0.9790, delta -0.0176)
Kendall tau        0.7403
top gain           elevation_deg 35.96%, slant_range_km 14.97%
frozen-feature gain ~49% combined
```

---

## 13. Glossary

| term | meaning here |
|---|---|
| **group / query** | one pass (`pass_id`); the unit within which scores compare |
| **relevance** | zero-based dense rank of `snr_db` within a pass, 0–9 |
| **rank score** | model margin output; meaningful only within a group |
| **NDCG** | normalised discounted cumulative gain; sklearn linear gain in reports, XGBoost exponential gain at fit time |
| **elevation baseline** | NDCG from ranking by raw `elevation_deg` — the bar to beat |
| **LOTO / LOSO** | leave-one-target-out; refit holding out one satellite or station |
| **TreeSHAP** | exact additive attribution via `pred_contribs=True` |
| **base value** | the bias term of a TreeSHAP receipt; `base + Σ contributions = prediction` |
| **physics fallback** | degraded ranking by `capacity_bytes` when the model is unavailable |
| **receipt** | a response block carrying the numbers behind a decision (`shap_receipt`, `physics_receipt`) |
| **provenance** | `data_provenance` — per-input source labels (`nominal_fallback`, `open_meteo`, `pairwise_ranker`, …) |
