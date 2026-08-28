# T8 — Decision gate: is the ranker worth serving?

> ## ⚠️ SCOPE CHANGED — this is now "measure and promote", not "retire or keep"
>
> **The ranker is being retained** (index §2.1), so the retire/keep question is
> already answered. What remains is narrower and still necessary:
>
> 1. **Measure** the T7 model honestly against its own elevation baseline.
> 2. **Promote or reject the artefact** — does the new model replace
>    `sat_xai_ranker.json`, or does v1 stay while you investigate?
> 3. **Write down what the number means**, because it is the evidence base for
>    the residual reframe that comes next.
>
> A still-negative Δ does **not** reopen "retire the ranker". It is the expected
> outcome given the current label (see T7's banner) and it is precisely the
> finding that justifies the residual work. Record it; do not bury it.

**Requires:** T7. **Estimate:** 2 hours. **This is a judgement task, not a
coding task.** Do not delegate it to a model.

## Decision recorded — 2026-08-28

**Outcome: reject promotion of `sat_xai_ranker_v2.json` for the current label.**
The chronological test result is nDCG **0.9756** versus an elevation baseline of
**0.9774**, for Δ **−0.0018**. The result is close to the baseline and much
better than v1's Δ of −0.0176, but it is not evidence that the learned ranker
adds ranking value for the current "best minute in a pass" target. The ISS and
SDGSAT-1 holdouts are also negative (−0.0042 and −0.0155).

**Selected direction: Option 1 — change the label.** The ranker and the
provenance/XAI pipeline remain part of the product, but the v2 artifact is kept
as an evaluation artifact and is not copied over `sat_xai_ranker.json`. The
next modelling task should define a target where geometry alone does not settle
the ordering, such as pass-level scheduling or achievable bytes under weather
uncertainty. The full before/after evidence and serving consequence are in
[`docs/T8-results.md`](../T8-results.md).

The existing canonical v1 artifact also remains unchanged. Because it does not
match the current catalog/feature contract, the runtime guard must continue to
keep it out of service rather than present it as a valid ISS + SDGSAT-1 model.

## The fact that forces this decision

From `backend/sat_xai_ranker.metadata.json`, the model as trained today:

| split | nDCG | elevation baseline | Δ |
|---|---|---|---|
| overall (15 test passes) | 0.9613 | 0.9790 | **−0.0176** |
| Sentinel-1A holdout | 0.9353 | 0.9713 | **−0.0360** |
| ISS holdout | 0.9683 | 0.9775 | **−0.0093** |
| Patiala | 0.9454 | 0.9724 | **−0.0270** |
| Bengaluru | 0.9931 | 0.9921 | +0.0010 |

**A gradient-boosted ranker over seven features loses to `sort by elevation` on
four of five splits.** One line of code beats the model.

There were two competing explanations, and T0–T7 were designed to separate them:

- **(a) the inputs were broken** — four of seven features constant and
  out-of-distribution (F4), the geometry itself computed from fabricated
  elements (F2). Under this explanation the model never had a chance.
- **(b) the label is degenerate** — "best minute in a pass" is dominated by
  elevation because SNR is dominated by slant range and atmospheric path length,
  both monotone in elevation. Under this explanation no amount of data helps.

**A third explanation was found during the 2026-08-27 review, and it partly
settles the question without waiting for T7.**

- **(c) three of the seven features cannot influence the label at all** (F6).
  The target is `calculate_snr(fspl, l_atm, …)` where `l_atm` is a function of
  `lat, lon, freq, elevation, rain, humidity` only. `cloud_cover`, `f107_flux`
  and `k_index` are written to the CSV and never enter the computation, and
  `physics.py` has no ionospheric term. Three features were **structurally
  noise**, not merely out of distribution.

That reframes the table above. A ranker with three informative features and
three noise features, on a label that is a closed-form monotone function of the
informative ones, losing to `sort by elevation` is not a surprising result —
it is close to the expected one.

Consequences already acted on:

- **T2B** adds the ionospheric term so F10.7 and Kp have a causal path, and
  removes `cloud_cover`, which has no mechanism at either frequency.
- **R6** defers the label, accepting that (b) is real and that the SNR target
  needs reframing before any retrain is meaningful.

What T8 had to judge was whether the **current** v2 label supports a model that
beats its own elevation baseline. It does not. The result is evidence for the
reframed-label direction above; it does not justify promoting v2 or reopening
the decision to edit CPSS.

---

## Read the number

One number decides it: **v2's `nDCG − elevation_baseline` on the chronological
test split.**

### If Δ is now clearly positive

Explanation (a) was right. The inputs were the bottleneck and fixing them
recovered real signal.

- Promote the v2 artefact to `sat_xai_ranker.json`.
- Write up the before/after as your central result. "Fixing the data pipeline
  moved the model from −0.018 to +X versus baseline" is a genuinely good
  capstone finding, and the failing-test-to-passing-test arc from T0 to T5 is
  the evidence.
- Proceed to the deferred work: payload duration config, homepage metrics.

### If Δ is still ≈ 0 or negative

Explanation (b) was right, and this is **not a failure** — it is a result, and a
more interesting one than a marginal accuracy win. Do not hide it.

Choose one:

**Option 1 — change the label.** Ranking minutes within a pass is nearly
solved by geometry. Ranking is genuinely hard where geometry does *not* decide,
for example:
- rank *passes* (not minutes) across a multi-day horizon for a given payload
- rank station assignment for the same pass under differing local weather
- predict achievable *bytes* under weather uncertainty, not the best instant

Option 1 is a real research direction and the pipeline you built in T0–T6
supports it directly. It is the strongest path if you have time.

**Option 2 — retire the ranker, keep the pipeline.** Serve the physics, keep
the SHAP receipt over the *physics* decomposition (FSPL, rain, gas, pointing),
and make the honest claim: a validated, provenance-tracked link-budget and pass
predictor with an auditable explanation layer, plus the negative result that ML
ranking adds nothing over elevation for this label. The `physics_fallback` path
already exists in `app/services/legacy.py:158`; making it the primary is a small
change.

**Option 3 — keep the model but change the claim.** Ship it as a calibrated
scorer rather than a ranker, and report the baseline comparison prominently.
Weakest option. Only take it if the deliverable's framing depends on an ML
component being present.

---

## What to write down, either way

A one-page result in `docs/` covering:

1. What the system computed before this plan (fabricated TLEs, four constant
   features, no provenance) and what it computes now.
2. The measured distribution skew — the F4 table. It is your best evidence that
   "the model is bad" and "the data was broken" are different claims.
3. The baseline comparison, before and after.
4. The decision taken here, and why.

A negative result that is measured, explained, and honestly reported is worth
more than an unvalidated positive one — and given T0–T6 you will have the
receipts to prove every claim in it.

---

## After this task

Only now do the deferred items become worth doing:

- **Payload durations** (`frontend/src/lib/analytics/derivations.ts:4`) — the
  hardcoded 1/3/5-minute telemetry/imagery/SAR windows move into mission
  config. Cannot change a prediction; purely a realism improvement.
- **Homepage statistics** (`frontend/src/app/page.tsx:185`) — connect to real
  analytics. Cosmetic.
- **Telemetry archive as an independent validation source** — worth doing only
  if T8 chose Option 1, as a way to validate the new label.

## Commit

```
T8: record the baseline decision and the resulting direction
```
