# Plan 04 — Scheduling & Explainability

**Fixes:** BACKEND_APPROACH §2.8 (window objective category error), §2.9 (SHAP under-used), §2.10 (LLM prompt), §6.3 (physics receipt), §6.6 (window selection) · Tier-1 #5, Tier-3 #25–27.

**Depends on:** Plan 01 (receipt), Plan 03 (a model worth explaining).

---

## 1. Window selection — `backend/scheduling.py`

### The bug

```python
# main.py:266 — sums an ordinal
rolling = df['rank_score'].rolling(window=size).sum()
best_end_idx = rolling.idxmax()
```

`rank_score` from `rank:pairwise` is an **arbitrary monotone score with no cardinal meaning**. Summing it assumes cardinality it does not have: two models producing identical minute *orderings* but different score *scales* select different windows. And a 5-minute window almost always out-sums a 1-minute one, so cross-payload comparison is meaningless.

**Secondary:** `rolling.idxmax()` returns an index *label*. It equals the position only because `df` is a fresh `RangeIndex` — silently wrong after any filter or reindex. Use `.to_numpy().argmax()`.

### The replacement

Optimize over **predicted SNR in dB**, which is cardinal, physical, and already available:

```python
@dataclass(frozen=True)
class WindowCandidate:
    start_minute_offset: int
    start_timestamp: str
    duration_mins: int
    min_snr_db: float          # the binding constraint
    mean_snr_db: float
    capacity_mbits: float      # integrated Shannon
    feasible: bool             # min_snr_db >= required_margin_db
    infeasible_reason: str | None

def select_window(pass_df, duration_mins, required_margin_db,
                  objective="min_margin") -> WindowCandidate | None:
    """objective:
      "min_margin" (DEFAULT) — maximize min(SNR) across the window.
          The link must close for the ENTIRE duration; one bad minute drops the
          payload regardless of how good the other four are. Right for fixed-size
          payloads, which is what telemetry/imagery/SAR are.

      "capacity" — maximize sum(B * log2(1 + 10**(snr_db/10))) for ACM modems.

      "mean_margin" — maximize mean(SNR), subject to every minute clearing the
          threshold. Closest to current behaviour; offer for comparison only.
    """
```

A window failing `required_margin_db` at **any** minute is infeasible — return it with `feasible=False` and a reason rather than silently returning the least-bad option.

### Which SNR to optimize over — risk policy

Plan 03 §5.3 trains a p10 quantile head alongside the median. That gives `select_window` a risk policy, which matters more here than anywhere else in the system:

```python
def select_window(pass_df, duration_mins, required_margin_db,
                  objective="min_margin", risk="averse") -> WindowCandidate | None:
    """risk:
      "averse"  (DEFAULT) — evaluate min_margin and feasibility against the p10
          prediction. A window is feasible only if the link closes even when the
          forecast turns out unfavourably. This is the operationally correct default:
          a missed downlink costs a full orbit, an over-conservative one costs margin.

      "neutral" — evaluate against the p50 prediction. Higher nominal throughput,
          more schedule failures under forecast error.
    """
```

Populate `WindowCandidate` with **both** `min_snr_db_p50` and `min_snr_db_p10` regardless of policy, so the UI can show the spread between them. That spread *is* the forecast uncertainty made visible at the point of decision — the clearest possible expression of what the §6.1 reframing bought, and it belongs on the payload window card.

### Conflict resolution (currently absent)

The three windows are optimized independently and routinely overlap, but there is one transmitter. The API currently returns a schedule that **cannot be executed**.

```python
def resolve_schedule(candidates: dict[str, list[WindowCandidate]],
                     priorities: dict[str, float]) -> Schedule:
    """Exhaustive search over non-overlapping assignments.

    A pass is 5-20 minutes and there are 3 payloads, so the candidate space is a
    few hundred combinations — brute force is instant and exact. No heuristic needed.

    Returns the max-utility executable schedule PLUS the per-payload independent
    optima, so the UI can show the cost of contention.
    """
```

Return both: `optimal_independent` (what each payload could get alone) and `scheduled` (what it actually gets). The difference is contention cost — genuinely useful information the product does not currently surface.

---

## 2. The physics receipt — `backend/explain.py`

From Plan 01, the link budget is already an **exact additive decomposition in dB**:

```
SNR = EIRP − FSPL − L_gas − L_cloud − L_rain − L_scint + G/T_eff + 228.6 − 10log₁₀(B)
```

Every term is a true contribution, not an estimate. This is **better XAI than SHAP** — SHAP approximates attribution for a model that approximates physics; this *is* the physics.

```python
def physics_receipt(link_result, config) -> list[ReceiptTerm]:
    """Exact dB decomposition. Terms sum to snr_db with zero residual.
    Assert it: abs(sum(terms) - snr_db) < 1e-9.
    """
```

Serve this **always** — it needs no model, cannot fail, and works even when the ranker is unavailable. `main.py:245` currently returns a hard error when the model is missing; with the physics receipt the product still functions.

### 2.1 The two receipts must share a unit system

Plan 03 §5.1 changes the primary model to regress SNR in dB with the physics prediction as `base_margin`. That is what makes this section and §3 **compose** rather than sit awkwardly side by side:

```
physics receipt (exact)          SNR_forecast = EIRP − FSPL − L_gas − L_cloud − L_rain … [dB]
SHAP receipt   (learned)         correction   = base_value + Σφᵢ                        [dB]
                                 ─────────────────────────────────────────────────────
final predicted SNR              SNR_forecast + correction                              [dB]
```

One quantity, one unit, two stages: *here is what the physics says, and here is how much the model adjusted it because the forecast is not trustworthy in this situation.* Assert the composition end to end:

```python
assert abs((physics_snr_db + base_value + sum(phi)) - predicted_snr_db) < 1e-4
```

Under the old `rank:pairwise` objective this section produced dB and §3 produced arbitrary score-units, and nothing could be said about how they related. **If Plan 03 §5.1 is not adopted, this subsection does not apply** — keep the two receipts visually separate in the UI and never imply they combine.

---

## 3. SHAP — three upgrades

### 3.1 Assert and return additivity

`base_value` is computed (`main.py:285`) and never displayed. The invariant `base_value + Σφᵢ = rank_score` is the entire "receipt" claim and is never checked:

```python
assert abs(base_value + sum(contributions) - predicted_score) < 1e-4
```

Note the mixed access path: scoring uses `ranker.get_booster().predict(DMatrix)` while the explainer wraps `ranker`. Consistent today; assert it stays so.

### 3.2 Contrastive explanation

"Why minute 7?" is really "why minute 7 **rather than** minute 6?" The difference of SHAP vectors between the winner and runner-up is far more informative than the winner's absolute vector:

```python
def contrastive_shap(explainer, X, best_idx, runner_up_idx) -> list[ContrastiveTerm]:
    """delta_phi = phi[best] - phi[runner_up], per feature.

    Yields "minute 7 beat minute 6 mainly because forecast rain was 0.8 mm/h lower
    (+0.31) despite 2.1 degrees less elevation (-0.12)" — an operator-legible sentence.
    Absolute SHAP cannot produce it.
    """
```

Return both absolute and contrastive; the UI leads with contrastive.

### 3.3 Feature naming

`main.py` returns raw `snake_case`; the frontend truncates at the first underscore (`PLAN.md` §5.2), rendering `rain_rate_mmh` and `slant_range_km` as "RAIN" and "SLANT". Serve a display name and unit per feature from the backend so both stay consistent:

```python
FEATURE_META = {
    "elevation_deg":               ("Elevation angle", "deg"),
    "slant_range_km":              ("Slant range", "km"),
    "fc_rain_rate_mmh":            ("Forecast rain rate", "mm/h"),
    "physics_snr_on_forecast_db":  ("Analytic SNR (forecast)", "dB"),
    "forecast_lead_days":          ("Forecast lead", "days"),
    ...
}
```

**Note:** the two features that would always have shown exactly zero contribution (`f107_flux`, `k_index`) are removed in Plan 01 §4, and `cloud_cover` gains a real causal path via the P.840 term — so every bar in the SHAP panel is now truthful. That was the §1.6 finding: the explainability layer, the product's central trust claim, was producing confident false attributions.

---

## 4. LLM narrative — `backend/narrative.py`

### Problems with the current prompt (`main.py:302-323`)

It receives only `base_value` and the contribution list — **no units, no feature meanings, no indication of what "rank score" is**. It is asked to explain a dimensionless quantity in a domain it has no context for, and will produce fluent confident prose regardless.

### Rewrite

Pass:
- Feature display names **with units** (§3.3)
- The **actual SNR in dB** and the physics receipt — concrete physical quantities, not just abstract scores
- The **contrastive** comparison (§3.2) — the real question
- The **forecast lead time** and that inputs are forecasts, not observations
- An explicit instruction to state uncertainty and to avoid asserting causation for small contributions

Add a **guard**: if the top contribution magnitude is below a threshold, the correct output is "the minutes were near-equivalent; selection is low-confidence" — not a fabricated rationale. The model should not be prompted to explain a coin flip.

### Move off the critical path

Currently blocking inside `/simulate-pass` (§3.2), adding seconds to a request that self-reports `latency_ms`. Plan 05 §4 splits it into `POST /explain-narrative` taking a `pass_id`, so the decision renders immediately.

---

## 5. Tests — `backend/tests/test_scheduling.py`

```python
def test_window_rejects_single_bad_minute():
    """min_margin must reject a window whose 3rd minute drops below threshold,
    even when its mean is excellent. This is the behaviour sum-of-rank could not express."""

def test_window_selection_invariant_to_score_scale():
    """The §2.8 regression test: multiply all rank scores by 10 -> IDENTICAL window.
    Fails under the old rolling-sum implementation."""

def test_schedule_has_no_overlap():
    for a, b in combinations(schedule.assignments, 2):
        assert a.end <= b.start or b.end <= a.start

def test_physics_receipt_sums_exactly():
    assert abs(sum(t.value_db for t in receipt) - link_result.snr_db) < 1e-9

def test_shap_additivity():
    assert abs(base_value + sum(contribs) - predicted) < 1e-4

def test_receipts_compose_in_db():
    """§2.1 — physics receipt and SHAP receipt are the same quantity in the same unit.
    Fails by construction under a rank:pairwise model, which is the point:
    this test is what enforces the Plan 03 §5.1 objective choice."""
    assert abs((physics_snr_db + base_value + sum(phi)) - predicted_snr_db) < 1e-4

def test_risk_averse_never_exceeds_risk_neutral_margin():
    """p10 min-margin <= p50 min-margin for the same window, always."""
    assert candidate.min_snr_db_p10 <= candidate.min_snr_db_p50 + 1e-9

def test_idxmax_not_position_coupled():
    """Pass a df with a non-RangeIndex; window selection must still be correct."""
```

---

## Frontend contract changes

These are **breaking** relative to what [`PLAN.md`](../PLAN.md) §2.3 documents. Update it alongside:

| Change | Frontend impact |
|---|---|
| `payload_windows[*]` gains `min_snr_db_p50`, `min_snr_db_p10`, `capacity_mbits`, `feasible`, `infeasible_reason` | `PLAN.md` §5.4 — real comparability across payload types; the "window_score is a sum" caveat disappears; p50/p10 spread visualises forecast uncertainty per window |
| New `schedule` object with conflict resolution | `PLAN.md` §5.4 conflict view now backed by data |
| New `physics_receipt` on every response | New explanation surface; works without the model |
| **`rank_score` → `predicted_snr_db`** (dB, cardinal) | `PLAN.md` §2.3 — the "ordinal only, not a probability" caveat disappears; SNR and model output share one axis instead of needing two |
| **SHAP contributions now in dB** and composable with the physics receipt | `PLAN.md` §5.2 — one combined receipt instead of two unrelated panels |
| `risk` policy (`averse`/`neutral`) selectable per request | New control; default `averse` |
| `shap_receipt.contrastive_contributions` added | `PLAN.md` §5.2 leads with this |
| Feature display names + units served | Removes the frontend's lossy `split('_')[0]` |
| `llm_explanation` moves to `POST /explain-narrative` | `PLAN.md` §5.2 renders the decision first, prose after |

The `rank_score` → `predicted_snr_db` rename is the largest single frontend change in this plan: `PLAN.md` currently warns in four places that the model output is ordinal and must not share an axis with `snr_db`. Under Plan 03 §5.1 that warning is obsolete and those charts simplify considerably.

---

## Acceptance

- [ ] No `rolling(...).sum()` over any ranker score anywhere
- [ ] Window selection provably invariant to monotone rescaling of model scores
- [ ] Infeasible windows returned with a reason, never silently least-bad
- [ ] `resolve_schedule` returns non-overlapping assignments plus independent optima
- [ ] Physics receipt sums to SNR within 1e-9 and is served even with no model loaded
- [ ] SHAP additivity asserted per request
- [ ] Physics receipt and SHAP receipt compose in dB, asserted end to end (§2.1)
- [ ] Window selection defaults to risk-averse (p10); both p50 and p10 margins returned
- [ ] Contrastive SHAP returned alongside absolute
- [ ] LLM prompt carries units, physical values, and the contrastive frame
- [ ] Low-confidence guard prevents fabricated rationales
- [ ] `PLAN.md` updated for the contract changes above
