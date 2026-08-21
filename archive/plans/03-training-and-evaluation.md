# Plan 03 — Training & Evaluation

**Fixes:** BACKEND_APPROACH §2.3 (early-stopping leakage), §2.4 (random split), §2.5 (relevance encoding), §2.6 (metrics not decision-relevant), §2.7 (group fragility), §6.2 (baselines), §6.5 (protocol) · Tier-1 #2–4.

**Depends on:** Plan 02.

**Purpose:** produce a result that survives an examiner who spends four lines computing the elevation baseline.

---

## 1. Splitting — `backend/splits.py`

Three-way, **chronological**, grouped by `pass_id`.

```python
def chronological_split(df, val_frac=0.15, test_frac=0.15) -> tuple[Index, Index, Index]:
    """Split by pass START TIME, not randomly (§2.4).

    All leads of a pass go to the SAME fold (Plan 02 §6) — otherwise the lead-7 row
    of a pass in train leaks the answer for its lead-1 row in test.

    Returns (train_idx, val_idx, test_idx) with train < val < test in time.
    """
```

Two independent bugs are being fixed here:

- **§2.3 leakage.** `train_xgboost.py:41-54` passes `eval_set=[(X_test, y_test)]` with `early_stopping_rounds=10`, then `evaluate_model.py` reports metrics on that same split as *"Blind Test Set"* / *"Tested strictly on Unseen Data"*. It selected the stopping iteration. **Early stopping now uses `val` only; `test` is touched exactly once, at the end.**
- **§2.4 temporal leakage.** A random split over a year interleaves train and test passes hours apart, sharing interpolated weather.

```python
def assert_group_alignment(df, groups):
    """§2.7 — currently correct only by accident of sort order.
    Silently produces garbage if anyone reorders or resets the index."""
    assert groups.sum() == len(df)
    assert df.groupby(["pass_id", "forecast_lead_days"], sort=False).ngroup().is_monotonic_increasing
```

---

## 2. Relevance encoding

**Needed only for the ranker comparison arm (§5.2).** The primary model (§5.1) regresses SNR in dB directly and needs no relevance label at all — the graded scale below exists so the two arms can be compared fairly, and so NDCG/τ remain computable as secondary metrics.

Replace the 0..N−1 dense rank (§2.5), which scales gains with pass length and makes NDCG hypersensitive to the top position and nearly indifferent below it:

```python
def graded_relevance(group_snr: Series, n_grades: int = 5) -> Series:
    """Standard LTR practice: a small fixed 0-4 scale, computed from the SNR SPREAD
    within the group rather than its rank order.

    Ties get equal relevance — correct, since two minutes 0.01 dB apart are
    operationally identical and the old dense rank forced a spurious ordering.
    """
    lo, hi = group_snr.min(), group_snr.max()
    if hi - lo < 1e-9:
        return Series(0, index=group_snr.index)
    return ((group_snr - lo) / (hi - lo) * (n_grades - 1)).round().astype(int)
```

---

## 3. Baselines — `backend/baselines.py`

**Non-negotiable.** Their absence is what let NDCG 0.9969 look like a result. Every metric table reports all four.

```python
def baseline_random(group)            -> int:  # floor
def baseline_elevation(group)         -> int:  # argmax(elevation_deg) — currently UNBEATEN
def baseline_physics_forecast(group)  -> int:  # argmax(physics_snr_on_forecast_db) — THE BAR
def oracle_physics_observed(group)    -> int:  # argmax(snr_observed_db) — regret 0 by construction
```

**The model must beat `baseline_physics_forecast` to justify existing.** That is the whole test. Baseline 1 establishes that the problem is non-trivial; the oracle bounds how much is achievable — if the gap between baseline 2 and the oracle is 0.2 dB, then no model can win more than 0.2 dB and the honest conclusion is that the ML is unnecessary.

---

## 4. Metrics — `backend/metrics.py`

Primary metric is **regret in dB**, always evaluated against observed SNR (§2.6):

```python
def scheduling_regret_db(group, chosen_idx) -> float:
    """How much signal quality did following this schedule cost?

        regret = snr_observed[argmax(snr_observed)] - snr_observed[chosen_idx]

    Always >= 0. Zero means the true optimum was selected.
    This is the number an operator can act on; NDCG is not.
    """

def top1_hit_rate(groups, chooser)   -> float
def window_regret_db(group, chosen_start, duration) -> float   # per payload size, Plan 04
```

Report `mean`, `p95`, `max` for each. Keep NDCG and Kendall τ as **secondary** columns for continuity with the current report — but never as the headline.

### Required output table

Emitted once per operating-point arm (Plan 02 §2):

```
OPERATING POINT: <A: 26 GHz / Kourou>  |  <B: 12 GHz / Patiala>

                             | regret dB          | top-1  | tau
                             | mean   p95   max   |        |
-----------------------------|--------------------|--------|------
random                       |  ...               |  ...   | ...
elevation-only               |  ...               |  ...   | 0.9971*
physics-on-forecast          |  ...               |  ...   | ...   <- THE BAR
-----------------------------|--------------------|--------|------
XGBRanker  (pairwise)        |  ...               |  ...   | ...
XGBRegressor residual, p50   |  ...               |  ...   | ...
XGBRegressor residual, p10   |  ...               |  ...   | ...   <- risk-averse
legacy model (2023)          |  ...               |  ...   | 0.9802
-----------------------------|--------------------|--------|------
oracle (physics-observed)    |  0.000 0.000 0.000 |  1.000 | 1.000

* measured on the legacy 2023 dataset; recompute on the new one
```

The p10 row is expected to be **worse on mean regret and better on p95/max** than p50. That trade is the point, not a defect — read the p95 column, not the mean, when judging it.

### Stratification (§6.5.5)

86.8 % of the legacy rows had **exactly zero rain**. Aggregate metrics are dominated by cases where nothing interesting happens. Report the table three times:

1. All passes
2. **Clear-sky passes** (max rain < 0.1 mm/h) — expect every method to tie near zero regret
3. **Rainy passes** (max rain ≥ 0.5 mm/h) — **the entire value proposition lives here**

If the model only wins on stratum 3, that is still a real and publishable result — say so precisely rather than hiding it in an average.

### Lead-time breakdown

Regret by `forecast_lead_days` (1..7). The expected story — model advantage grows with lead, because forecast uncertainty grows — is the mechanism of the whole reframing. If advantage is flat in lead, the model is not learning what the design claims.

---

## 5. Training — rewrite `backend/train_xgboost.py`

### 5.1 Predict the residual in dB, not a rank

**Primary model: regression on the physics residual, with the analytic prediction as `base_margin`.**

Plan 02 §4 already produces `physics_snr_on_forecast_db` and proposes feeding it in as a *feature*. Feeding it as `base_margin` instead is strictly better: it becomes the model's starting point rather than one input among many, and the boosted trees learn only the correction.

```python
target   = df["snr_observed_db"]                    # dB, cardinal
prior    = df["physics_snr_on_forecast_db"]         # dB, the analytic prediction

model = xgb.XGBRegressor(
    objective="reg:squarederror",
    tree_method="hist",
    learning_rate=0.05, max_depth=5, n_estimators=2000,
    early_stopping_rounds=50,
)
model.fit(
    X_train, target_train, base_margin=prior_train,
    eval_set=[(X_val, target_val)], base_margin_eval_set=[prior_val],   # VAL, never test (§2.3)
)

# Inference: prediction is already prior + correction, in dB.
predicted_snr_db = model.predict(X, base_margin=prior)
```

Four things fall out of this that the ranking objective cannot give you:

1. **SHAP contributions land in dB.** This is the big one. Under `rank:pairwise` the SHAP values are in arbitrary rank-score units, so Plan 04 ends up serving two receipts in two incompatible unit systems — an exact physics decomposition in dB (§2 of that plan) beside a SHAP decomposition in score-units, with no way to relate them. Under this objective, `base_value + Σφᵢ` is a quantity in dB and the two receipts **compose**. "Forecast rain uncertainty cost 0.4 dB" is a sentence an operator can act on; "rain contributed +0.31 rank score" is not.
2. **The output is cardinal**, so Plan 04's `min_margin` window objective operates on the model's own predictions rather than on physics-only SNR.
3. **The model's job is explicitly the well-posed part** — "where does physics-on-forecast go wrong" — which is exactly the §6.1 reframing stated as a learning objective.
4. **Baseline 2 becomes the zero-model.** `baseline_physics_forecast` is what you get by setting every correction to zero, so "does the model beat physics-on-forecast" becomes a direct question about whether the learned residual is non-trivial, not a comparison across two different scoring systems.

> **Ranking is still how the decision is made** — minutes are ranked by predicted SNR. What changes is that the model predicts a physical quantity and ranking is derived from it, which is how most production scheduling systems actually work. The Learning-to-Rank framing in `PROJECT_READTHROUGH.md` survives; it moves from the loss function to the decision layer. Say this explicitly in the report rather than quietly dropping the LTR language.

### 5.2 Keep the ranker as a comparison arm

```python
ranker = xgb.XGBRanker(
    objective="rank:pairwise",
    tree_method="hist",
    learning_rate=0.1, max_depth=5, n_estimators=1000,
    early_stopping_rounds=50,
)
ranker.fit(X_train, y_relevance_train, group=groups_train,
           eval_set=[(X_val, y_relevance_val)], eval_group=[groups_val])
```

Report it in the §4 table alongside the regressor. If pairwise ranking wins on regret, that is a real finding and you should take it — but it must be *measured*, not assumed, and the current plan assumed it. Also try `rank:ndcg`; under the new label distribution pairwise is no longer obviously right.

### 5.3 Quantile heads — risk-averse scheduling

Once the reframing is about forecast *uncertainty*, a point estimate is leaving the most useful part on the table. Train two additional heads:

```python
for alpha in (0.1, 0.5):
    q = xgb.XGBRegressor(objective="reg:quantileerror", quantile_alpha=alpha, ...)
    q.fit(X_train, target_train, base_margin=prior_train, ...)
```

The α=0.1 head predicts the **10th-percentile SNR** — "how bad could this minute plausibly be?" Scheduling on that instead of the median is risk-averse scheduling, and it answers the question an operator actually asks: *will this link close even if the forecast is wrong?*

This composes directly with Plan 04's `min_margin` objective: apply the feasibility threshold to the p10 prediction rather than the median, and a window is only feasible if it clears the margin **even in the unfavourable case**. Report both policies in the §4 table:

| Policy | Selection rule |
|---|---|
| Risk-neutral | maximize median predicted SNR |
| Risk-averse | maximize p10 predicted SNR |

The expected result — risk-averse loses slightly on mean regret and wins substantially on p95/max regret — is the entire argument for uncertainty-aware scheduling, and it is measurable with the metrics already in §4. If the two policies are indistinguishable, the forecast uncertainty is not materially affecting decisions, which is itself worth reporting.

### 5.4 Also

- `n_estimators` 150 → 1000–2000 with real early stopping; 150 with `early_stopping_rounds=10` on the test set was doing neither job properly.
- Save `best_iteration`, the full config, the objective, and **which arm and operating point (Plan 02 §2) produced it** to `backend/models/{version}/metadata.json` — Plan 05's `GET /model-info` serves this, removing the hardcoded metrics from the frontend.
- Train every arm on **both** operating-point datasets (Plan 02 §2). The full grid is small: {regressor, ranker} × {risk-neutral, risk-averse} × {Ka-wet, Ku-dry}.

---

## 6. Evaluation — rewrite `backend/evaluate_model.py`

Currently it recomputes the split with `random_state=42` and reports on data that drove early stopping. Rewrite to:

1. Load `test` only, via `splits.chronological_split`.
2. Evaluate all four baselines + the model + the legacy model from `backend/legacy/`.
3. Emit the §4 table, stratified three ways, plus the lead-time breakdown.
4. Write `evaluation_report.txt` **and** `evaluation_report.json` (the latter feeds `GET /model-info`).
5. Assert `test` was never used in training — fail the run if `best_iteration` was selected on it.

**Include the legacy model in the table.** "Regret improved from X dB to Y dB after correcting the label leakage" is the strongest sentence available, and it requires keeping `backend/legacy/sat_xai_ranker.json` (Plan 02 §8).

### Report copy to fix

The current `evaluation_report.txt` states *"Tested strictly on Unseen Data"* and *"Blind Test Set"* — both false under §2.3. And the interpretation line claims NDCG shows the model ranked top minutes *"without confusing them with high-interference weather minutes"*, when 86.8 % of rows had zero rain and the elevation heuristic scored higher. Rewrite both.

---

## 7. Honest-outcome protocol

Three possible results. All are publishable; only one is currently being claimed.

| Outcome | Meaning | What to write |
|---|---|---|
| Beats physics-on-forecast at Ka/wet, ties at Ku/dry | **The expected result.** The reframing worked, and the operating-point dependence is characterised | Lead with regret reduction at Ka/wet, stratified, with the lead-time curve — and present the Ku/dry tie as a *scope finding*, not a failure: the system's value is conditional on the propagation regime |
| Beats physics-on-forecast at both | Stronger than expected | Same, plus note that the advantage survives even where rain is scarce |
| Ties physics-on-forecast at both | Forecast error is unlearnable at these leads | "Analytic scheduling on forecast data is near-optimal; ML adds nothing at 1–7 day leads" — a genuine negative result about a real question |
| Model loses | Overfitting, or features lack signal | Report it, diagnose it, and ship the physics scheduler |

Report the two operating points **side by side in the same table**, never one without the other. Showing only Arm A invites exactly the question the control exists to answer.

Write the interpretation for all three **before** looking at the test set. Deciding the story after seeing the number is how the current report came to claim a blind test that was not blind.

---

## Acceptance

- [ ] `test` split touched exactly once, after `best_iteration` is fixed
- [ ] Split is chronological; all leads of a pass in the same fold
- [ ] `assert_group_alignment` runs on every fold
- [ ] All four baselines implemented and in every table
- [ ] Primary model regresses SNR in dB with physics as `base_margin` (§5.1)
- [ ] Model predictions are in dB and SHAP on them is in dB (verified in Plan 04)
- [ ] Ranker arm trained and reported alongside, not assumed inferior or superior (§5.2)
- [ ] p10 quantile head trained; risk-neutral vs risk-averse policies both reported (§5.3)
- [ ] Every arm evaluated on both operating points (Plan 02 §2)
- [ ] Primary metric is dB regret; NDCG/τ demoted to secondary
- [ ] Tables stratified clear / rainy / all, plus lead-time breakdown
- [ ] Legacy model evaluated alongside for before/after
- [ ] `evaluation_report.json` emitted for `GET /model-info`
- [ ] No claim of "blind" or "unseen" that the protocol does not support
