# Codebase Cleanup: Consolidate on Pairwise Ranking

**Goal.** Remove the capacity-planning/commitment approach entirely and leave one coherent system: physics-driven pass simulation with a **trained pairwise ranker actually serving predictions**.

**Decisions taken** (confirmed):
1. Keep the layered `app/` package, prune it — do not collapse back to a monolith.
2. `/simulate-pass` must **load `sat_xai_ranker.json`** and compute `rank_score` from the model.
3. **Cut the SNR/SatNOGS stack entirely**, which unblocks deleting `app/ml/` wholesale.
4. Repoint `/simulate-test-pass` to the **new multi-target dataset** and use **real model predictions**.

---

## 1. Why

Two complete systems currently coexist. The capacity-planning stack (products → contacts → CP-SAT plan → hash-chained commitments → calibration) is fully built and fully unused by the chosen direction. Meanwhile the pairwise ranker — the thing we're keeping — is **written to disk by `train_xgboost.py` and loaded by nothing**: `grep` finds zero loaders across `app/`, and `main.py` literally declares `ranker = None`, `explainer = None`.

So today the product serves physics (`rank_score = capacity_bytes / 1e6`, `legacy.py:154`) while the model sits inert. This plan deletes one system and connects the other.

**Dependency check (verified):** `app/services/legacy.py` — which serves `/simulate-pass`, `/live-orbit`, `/simulate-test-pass` — only touches `services.settings` and `services.tle_store`. The capacity stack detaches cleanly with no shared runtime path.

---

## 2. Delete

### Backend — API routers
```
app/api/products.py       app/api/plans.py         app/api/commitments.py
app/api/calibration.py    app/api/contacts.py      app/api/snr.py
app/api/datasets.py       app/api/stream.py  (plan SSE only — see §4)
```

### Backend — services
```
app/services/planner.py       app/services/reliability.py    app/services/commitments.py
app/services/replay.py        app/services/calibration.py    app/services/explain.py
app/services/forecaster.py    app/services/contacts.py       app/services/repositories.py
app/services/baselines.py     app/services/narrate.py        app/services/dataset_jobs.py
```

### Backend — domain (capacity-only maths)
```
app/domain/value.py       app/domain/capacity.py      app/domain/confidence.py
```
`app/domain/models.py` **stays** — `legacy.py` imports `GeometrySample` from it. Strip the capacity dataclasses (`Product`, `Contact`, `Allocation`, `Plan`, `Commitment`, `CapacityForecast`), keep the geometry types.

### Backend — ML and ingest (entire trees)
```
app/ml/**            (12 modules — D1 segments, gates, splits, quantile residual, serving)
app/ingest/satnogs.py   app/ingest/artifacts.py
scripts/build_dataset.py   scripts/build_capacity.py   scripts/build_scenarios.py
```
`app/ingest/tle.py` **stays** — required by `tle_store`.

### Backend — tests tied to deleted code
```
tests/test_dataset_strategy.py   tests/test_end_to_end.py   tests/test_dataset_api_and_harvest.py
```
Keep `tests/test_historical_ranker_upgrade.py`. `tests/test_domain.py` needs pruning — it covers `urgency`/quantile/confidence maths that is being deleted.

### Frontend — pages, components, nav
```
src/app/{products,plan,commitments,calibration}/
src/components/{products,plan,commitments,calibration}/
src/components/snr/            (SnrBadge, MissionSnrPanel, SnrHistoryPanel)
```
- Remove those 4 entries from **both** `NAV_ITEMS` and `OPERATIONAL_NAV_ITEMS` in `Navbar.tsx` (11 tabs → 7).
- Remove the SNR panels from `AnalyticsPageClient.tsx`.
- Delete `src/app/operations.css` if only those pages use it.

### Frontend — client surface
From `src/lib/api/client.ts` delete: `fetchProducts`, `createProduct`, `updateProduct`, `deleteProduct`, `fetchCurrentPlan`, `fetchPlan`, `fetchPlanTimeline`, `solvePlan`, `fetchPlanExplanations`, `whyNot`, `whatIf`, `fetchCommitments`, `releaseCommitment`, `fetchCalibration`, `replayPass`, `sampleRealisation`, `buildPlanStreamUrl`, `fetchSnr`, `fetchSnrHistory`.

Delete the corresponding zod schemas in `schemas.ts` (`Product*`, `Plan*`, `Commitment*`, `Calibration*`, `Replay*`, `Contact*`, `Snr*`) and their types in `types.ts`.

### Stale artifacts
```
backend/gp.php                                   # stray Celestrak dump
backend/test_api.py                              # legacy root-level test
backend/data/*.db                                # 9 scratch DBs (check*.db, smoke*.db, routes.db, openapi.db)
backend/data/datasets/historical_multi_target_v1/evaluated_report.txt   # stale: predates its own CSV
```

---

## 3. Keep

| Area | Files |
|---|---|
| Dataset generation | `data_pipeline.py` (1179 lines, YAML-driven), `config/dataset.yaml` |
| Training / eval | `train_xgboost.py`, `evaluate_model.py`, `sat_xai_ranker.json` + `.metadata.json` |
| API | `app/api/legacy.py`, `app/api/inference.py`, `app/api/common.py`, `app/api/schemas.py` (pruned) |
| Services | `app/services/legacy.py`, `linkbudget.py`, `weather.py`, `container.py` (pruned) |
| Core | `app/config.py`, `app/db.py`, `app/utils.py`, `app/main.py`, `app/domain/models.py`, `app/ingest/tle.py` |
| Frontend pages | home, tracker, analytics, simulator, payloads, ai-logs, validation |

---

## 4. Rewire (the substantive work)

### 4.1 Serve the ranker in `/simulate-pass` — the core change

`app/services/legacy.py:154` currently does:
```python
dataframe["rank_score"] = dataframe["capacity_bytes"].astype(float) / 1e6
```

Replace with model inference:
1. Load `sat_xai_ranker.json` once at startup (in `container.py`, alongside `tle_store`); expose as `services.ranker`.
2. Score with the 7 training features — **must match `train_xgboost.py` exactly**:
   `['slant_range_km', 'elevation_deg', 'rain_rate_mmh', 'humidity', 'cloud_cover', 'f107_flux', 'k_index']`
3. `rank_score = ranker.predict(X)`; `best_time_instance` = argmax.
4. If the artifact is missing, fall back to physics **and set `snr_source`/`model_version` to say so** — never silently.

> **Feature-skew risk.** The dataset now carries 34 columns and stronger physics (frequency-scaled rain, real space weather). `legacy.py`'s live pass builder must produce `f107_flux`/`k_index` consistent with how `data_pipeline.py` writes them, or serving silently drifts from training. Assert the feature vector matches `sat_xai_ranker.metadata.json` at load time.

### 4.2 Fix `/simulate-test-pass` and the Validation page

Two defects at `app/services/legacy.py:221` and `:234`:
- It reads the **old root** `historical_training_data.csv` (12 columns, synthetic 2023, no `station_id`/`satellite_norad`).
- `predicted_rank = snr_db` — the prediction *is* the ground truth, so the page always shows a perfect match.

Fix both: read `data/datasets/<dataset_name>/historical_training_data.csv` (34 columns, real TLE/Open-Meteo/NOAA), and set `predicted_rank = ranker.predict(features)`. Then **delete the old root CSV** so there is exactly one file with that name.

Update `frontend/src/lib/validation/model-metrics.ts` — it hardcodes `ndcg: 0.9969, kendallTau: 0.9802` from the void `evaluation_report.txt`. Replace with the honest current figures, or better, serve them from `/model-info` and drop the hardcoding.

### 4.3 Trim the SSE surface

`app/api/stream.py` has three routes. Delete `/api/stream/plan` (capacity events). Keep `/live-orbit/stream` and `/api/stream/position` — the Tracker page uses them. Remove `domain_events` polling.

### 4.4 Prune the container and scheduler

`container.py` drops from 16 services to ~6: `settings, db, tle_store, weather, ranker, registry?`. `app/jobs/scheduler.py` loses its commitment-health and calibration jobs; keep only the optional TLE refresh (or delete the module and the `lifespan` hook).

### 4.5 Optional — re-add a job API for the *pairwise* pipeline

`/api/datasets/*` is being deleted because it drives the **capacity** pipeline (`scripts.build_dataset` → `app.ml.train_snr_residual`). If HTTP-triggered builds are still wanted, add a small router that shells `data_pipeline.py` and `train_xgboost.py` instead. **Defer** — not required for a coherent system.

---

## 5. Unify the duplicated physics

`data_pipeline.py` and `app/services/linkbudget.py` both define `calculate_fspl` / `calculate_atmospheric_attenuation` / `calculate_snr`. They have **already diverged**: the dataset version has frequency-scaled rain (`rain_reference_freq_ghz`, `gas_frequency_exponent`, latitude-dependent rain height); the serving version does not.

This means **training data and served predictions are computed by different physics** — a silent correctness bug that survives this cleanup unless fixed.

Make `data_pipeline.py`'s implementation canonical and have `app/services/linkbudget.py` import from it (or extract a shared `app/physics.py` both import). Verify by asserting identical SNR for the same inputs.

---

## 6. Order of work

1. **Frontend first** (safe, reversible): delete 4 pages + SNR components, trim `Navbar.tsx`, prune `client.ts`/`schemas.ts`/`types.ts`. Verify `tsc --noEmit` + `npm run build`.
2. **Backend routers**: remove deleted routers from `app/main.py`, delete the router files.
3. **Services/domain/ml/ingest deletion**, prune `container.py` and `models.py`.
4. **§4.1 wire the ranker** — the one genuinely new behaviour.
5. **§4.2 fix validation** + delete the old root CSV.
6. **§5 unify physics.**
7. **Tests**: delete obsolete, prune `test_domain.py`, add a ranker-serving test.

Steps 1–3 are pure deletion. Step 4 is where the product actually changes.

---

## 7. Verification

- `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q` passes.
- Backend boots; `/docs` lists only: `/satellites`, `/live-orbit`, `/live-orbit/stream`, `/simulate-pass`, `/simulate-test-pass`, `/model-info`, `/api/satellites/search`, `/api/tle/{norad}`, `/api/stations`, `/api/analyze`, `/api/explain`, `/api/explain-narrative`, `/api/inference/*`, `/api/stream/position`.
- `npx tsc --noEmit` clean; `npm run build` succeeds with 7 routes.
- **`/simulate-pass` returns a non-constant `rank_score`** across the pass, and `best_time_instance` is no longer always `minute_offset: 0`. *(Today every minute scores identically because the MODCOD ladder saturates — see `docs/PHYSICS_SPEC.md` §5. If rank stays flat after wiring the model, the ranker is being fed saturated features and the link-budget defaults need re-calibrating.)*
- `/simulate-test-pass` returns `is_best_predicted != is_best_actual` on at least some passes — proof the tautology is gone.
- Grep confirms zero references to deleted modules: `planner|commitments|calibration|forecaster|satnogs|app.ml`.

---

## 8. Risks

| Risk | Mitigation |
|---|---|
| Deleting `app/ml/` breaks `snr.py` | `snr.py` is deleted in the same pass — verified as the only consumer |
| Ranker features drift from training | Assert feature list against `sat_xai_ranker.metadata.json` at load (§4.1) |
| Flat `rank_score` persists after wiring | Expected if link budget saturates; re-calibrate EIRP/G-T (PHYSICS_SPEC §5) |
| Docs go stale | `docs/CODE_GUIDE.md` and `PHYSICS_SPEC.md` describe the capacity stack throughout — update in the same PR |
| Deletion is hard to undo | Do it on a branch; the capacity work stays recoverable in git history |

---

## 9. Open item

`app/api/inference.py` (AI Logs page) is approach-agnostic inference logging and is retained by default. Say if it should go too — that would also remove the `ai-logs` page, taking the nav to 6 tabs.
