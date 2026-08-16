# Backend Remediation — Implementation Plans

Coding-side plans derived from [`BACKEND_APPROACH.md`](../BACKEND_APPROACH.md). Each plan is self-contained: file paths, signatures, deletions, tests, acceptance criteria.

| # | Plan | Fixes (BACKEND_APPROACH §) | Depends on |
|---|---|---|---|
| 01 | [Physics core](01-physics-core.md) | §1.2–1.7, §1.9 · Tier-2 items 10–18 | — |
| 02 | [Dataset & labels](02-dataset-and-labels.md) | §2.1, §1.8, §6.1, §6.4 · Tier-1 #1 · **+ operating point (new)** | 01 |
| 03 | [Training & evaluation](03-training-and-evaluation.md) | §2.3–2.6, §6.2, §6.5 · Tier-1 #2–4 · **+ objective change (new)** | 02 |
| 04 | [Scheduling & XAI](04-scheduling-and-xai.md) | §2.8–2.10, §6.3, §6.6 · Tier-1 #5 | 01, 03 |
| 05 | [API & serving](05-api-and-serving.md) | §3.1, §3.2 · Tier-1 #6–9, Tier-3 | 01 |

---

## Three decisions that are not in BACKEND_APPROACH.md

The audit is authoritative on what is *wrong*. These three go further and change what the system *is*. Each was added after the audit and has no counterpart section in it — flagged here so nobody looks for one.

**1. Operating point: move to Ka-band over a wet site.** ([Plan 02 §2](02-dataset-and-labels.md))
The audit measured the rain sparsity (86.8 % zero-rain rows, max 2.8 dB rain attenuation) and correctly diagnosed it as the reason the elevation baseline is unbeatable — but treated it as a property of the data rather than a choice. It is a choice: 12 GHz over semi-arid Patiala is close to worst-case for demonstrating weather-aware scheduling. Plan 01 already makes `freq_ghz` and `lat` genuinely honoured parameters; nothing ever decided to use them. Executing §6.1 flawlessly at the current operating point still yields an effect size of ~0.1 dB. Both operating points are generated so the dependence is characterised rather than hidden.

**2. Objective: regress SNR in dB, don't rank.** ([Plan 03 §5.1](03-training-and-evaluation.md))
The audit proposes `physics_snr_on_forecast_db` as a *feature* while keeping `rank:pairwise`. Passing it as `base_margin` with a regression objective instead puts the model output — and therefore its SHAP values — in dB. This is what lets the physics receipt and the SHAP receipt compose into a single explanation instead of two panels in incompatible units, and it is what makes Plan 04's window objectives operate on the model's own predictions. The ranker is retained as a measured comparison arm, not discarded.

**3. Quantile heads for risk-averse scheduling.** ([Plan 03 §5.3](03-training-and-evaluation.md), [Plan 04 §1](04-scheduling-and-xai.md))
If the reframing is about forecast uncertainty, a point estimate discards the most decision-relevant output. A p10 head answers "will the link close even if the forecast is wrong" — the question operators actually ask — and turns the p50/p10 spread into a visible per-window uncertainty measure. Not a fix; a capability the reframing makes available for free.

**Dependency note:** decision 1 must be made before Plan 02 generates anything, since regeneration is the expensive step. Decisions 2 and 3 are Plan 03 concerns but change Plan 04's contract, so read Plan 04 §2.1 before implementing either.

---

## Two discoveries that change the shape of the work

**1. `itur` (ITU-Rpy) is already in `backend/requirements.txt` line 8 — and imported nowhere.**

```bash
grep -rn "itur" backend/    # → only requirements.txt:8
```

Every hand-rolled approximation flagged in §1.3–1.6 (hardcoded `k=0.0188/α=1.15`, `5.0/sin(θ)` rain path, the RH-linear gas proxy) has a correct, validated implementation sitting in an already-declared dependency. Plan 01 is therefore mostly **deletion and delegation**, not new numerical code. Verified signatures:

- `itur.models.itu838.rain_specific_attenuation(R, f, el, tau)` → γ_R (dB/km) — frequency-, elevation- and polarization-correct
- `itur.models.itu676.gaseous_attenuation_slant_path(f, el, rho, P, T, V_t=None, h=None, mode='approx')`
- `itur.atmospheric_attenuation_slant_path(..., return_contributions=True)` → `(gas, cloud, rain, scintillation, total)` — this tuple **is** the physics receipt of §6.3

**2. Open-Meteo's previous-runs archive begins January 2024.**

Base URL `https://previous-runs-api.open-meteo.com/v1/forecast`, variables suffixed `_previous_dayN` for N ∈ 1..7. The §6.1 forecast-vs-observed reframing depends on this, so **the training window must move from 2023 to 2024-01-01 onward**. As of today that yields ~2.5 years — more data than the current set, not less. Lead times are quantized to whole days (1–7), which becomes the `forecast_lead_hours` feature at 24 h granularity.

---

## Execution order

```
01 physics-core ──┬── 02 dataset ── 03 training ──┐
                  │                                ├── 04 scheduling & XAI
                  └── 05 api-serving ──────────────┘
```

**Phase 1 — unblock everything.** Plan 01. Nothing else can be trusted until the link budget is correct, because 02 generates labels with it and 05 serves numbers from it.

**Phase 2 — parallel.** Plan 02 (dataset regeneration is long-running; start it early) and Plan 05 (independent, lowest-risk, immediately improves the frontend contract in [`PLAN.md`](../PLAN.md)).

**Phase 3 — the actual result.** Plan 03. This is where the project stops being tautological.

**Phase 4 — product surface.** Plan 04.

---

## Guardrails

**Do not delete the current model or dataset.** Move `sat_xai_ranker.json`, `historical_training_data.csv`, and `evaluation_report.txt` to `backend/legacy/` first. Plan 03 requires the old model to demonstrate the before/after regret comparison — it is evidence, not clutter.

**Every plan ends with numbers, not "done".** Each has an acceptance section with assertions that must pass. A plan whose acceptance criteria cannot be evaluated is not finished.

**Keep the honest-framing fallback live.** If Plan 02 proves infeasible on schedule, §6.7 of BACKEND_APPROACH is the exit: publish the elevation-only baseline beside every metric and reframe the contribution. Decide this at the Plan 02 → 03 boundary, not at the end.

**Environment first.** There is no virtualenv in the repo and the available interpreter has neither `pandas` nor `xgboost`. Before Plan 01:

```bash
python -m venv backend/.venv && backend/.venv/Scripts/python -m pip install -r backend/requirements.txt
```

Pin versions in `requirements.txt` while you are there — it is currently fully unpinned, so `itur`, `xgboost`, and `shap` all float.

---

## Cross-cutting conventions

Adopt these in Plan 01 so later plans inherit them:

- **Units in names.** `_db`, `_km`, `_ghz`, `_mmh`, `_k` (kelvin), `_deg`. Already partly followed; make it total.
- **Missing data is `None`, never a sentinel.** No `0.0` for below-horizon SNR (§1.9), no fabricated clear-sky on a weather lookup miss (§1.7).
- **UTC everywhere, explicitly.** Pass `&timezone=UTC` on every Open-Meteo call rather than relying on the GMT default.
- **One source of truth for the link budget.** `/live-orbit` and `/simulate-pass` must call the same function (§3.1). No second implementation.
- **Every ITU call is a delegation.** If you find yourself writing a coefficient literal, stop — it belongs in `itur`.
