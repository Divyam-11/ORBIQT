# Plan 05 — API & Serving

**Fixes:** BACKEND_APPROACH §3.1 (11 correctness issues), §3.2 (performance) · Tier-1 #6–9, Tier-3 #21–24, #28–30.

**Depends on:** Plan 01 only. **Runs in parallel with Plan 02** — independent, lowest-risk, and immediately improves the frontend contract.

---

## 1. Error contract — the highest-leverage fix

Currently **every failure returns HTTP 200** with `{"error": "..."}`, so `res.ok` is useless and every client must special-case (`PLAN.md` §2.5 documents the workaround this forces on the frontend).

```python
class OrbiQTError(HTTPException): ...

class ModelNotLoadedError(OrbiQTError):   # 503 — sat_xai_ranker.json missing
class NoPassFoundError(OrbiQTError):      # 404 — legitimate: no >=10deg pass in window
class SatelliteNotFoundError(OrbiQTError):# 404 — REPLACES the silent fallback
class UpstreamDataError(OrbiQTError):     # 502 — Open-Meteo / NOAA / Celestrak down
class TrainingDataMissingError(OrbiQTError): # 503
```

Uniform body: `{"error": {"code": "NO_PASS_FOUND", "message": "...", "detail": {...}}}`.

**`NoPassFoundError` is a 404 with meaning, not a bug** — it means this satellite genuinely does not fly over this ground station soon. Include the searched window in `detail` so the UI can say so.

### The silent-fallback bug (§3.1)

```python
# main.py:111-112 and 160-161
satellite = tle_cache.get(config.satellite_name.strip())
if not satellite and len(tle_cache) > 0:
    satellite = next(iter(tle_cache.values()))   # ARBITRARY satellite, no warning
```

An unknown or misspelled name returns confident results **for the wrong spacecraft**. Raise `SatelliteNotFoundError` with near-match suggestions. Also guard the `satellite is None` path — `/live-orbit` has no try/except at all and will 500 on an empty TLE cache.

---

## 2. Unify the link budget

`/live-orbit` (`main.py:125-129`) computes its own physics:

```python
snr_db = config.eirp_dbw + config.g_t_dbk - fspl + 228.6      # this is C/N0, not C/N
rain_atten = max(0, 15 - (alt.degrees * 0.1))                  # fabricated
```

Two separate defects:

- **`snr_db` is C/N₀ in dB-Hz**, missing `−10log₁₀(B)` (≈ −75.6 dB) *and* all atmospheric attenuation. It runs ~75 dB above `/simulate-pass`'s `snr_db` under the same field name.
- **`rain_atten` is fiction** — a linear function of elevation that reports 6 dB of "rain attenuation" at zenith in clear sky.

**Fix:** delete both; call `link_budget.link_budget()` (Plan 01). If a bandwidth-independent figure is genuinely wanted, name it `cn0_dbhz` and return it *alongside* `snr_db`, never instead.

Add `elevation_deg` as a first-class field with an explicit `is_visible` boolean — currently the frontend must infer visibility from a sign (`PLAN.md` §5.1 flags this as the clearest "can we talk to it right now" signal, and it is absent).

---

## 3. Performance

### 3.1 Vectorize Skyfield (§3.2)

`fetch_live_api_pass` (`main.py:190-231`) loops per minute with **two** independent propagations each. Same fix as Plan 02 §4.1 — build a time array, propagate once. 10–100×.

### 3.2 Cache `/simulate-pass`

Expensive and fully deterministic given `(config, minute-truncated now)`:

```python
@lru_cache(maxsize=128)
def _simulate_pass_cached(config_key: str, minute_bucket: int) -> PassResult: ...
```

The frontend calls this from three pages (`PLAN.md` §4.2); without caching each navigation re-runs the full pipeline.

### 3.3 Refresh TLEs

Loaded once at startup (`main.py:44-52`), **never refreshed**. TLE accuracy decays within days; a long-running server serves increasingly wrong positions with no signal. Add a background task refreshing every 6–12 h, and expose `tle_age_hours` in responses.

### 3.4 Move the LLM off the request path

Split `llm_explanation` out of `/simulate-pass` into `POST /explain-narrative` (Plan 04 §4). A blocking Gemini call inside an endpoint that self-reports `latency_ms` is the single largest contributor to that number.

### 3.5 Load `/simulate-test-pass` data once

`main.py:357-367` re-reads the full CSV **and re-runs `train_test_split`** on every request. Load at startup into a module-level frame; take the split from `backend/splits.py` (Plan 03) rather than duplicating `random_state=42` logic.

### 3.6 Thread safety

`shap.TreeExplainer` is module-global (`main.py:73`) and sync `def` endpoints run in a threadpool, so concurrent requests share it. Guard with a lock or build per-request; benchmark before choosing.

---

## 4. Endpoints

### New: `GET /model-info`

Removes the hardcoded metrics the frontend would otherwise carry (`PLAN.md` §7.1). Serves `evaluation_report.json` from Plan 03:

```json
{
  "model_version": "...", "trained_at": "...", "best_iteration": 412,
  "features": [{"name": "...", "display_name": "...", "unit": "..."}],
  "metrics": {
    "regret_db": {"mean": 0.31, "p95": 1.2, "max": 3.4},
    "top1_hit_rate": 0.78,
    "baselines": {"elevation_only": {...}, "physics_on_forecast": {...}, "oracle": {...}}
  },
  "split": {"method": "chronological", "train": ..., "val": ..., "test": ...},
  "data_window": {"start": "2024-01-01", "end": "..."}
}
```

**Serve the baselines.** A metric without its baseline is what produced the current report.

### Changed: `GET /satellites`

Add `?q=` and `?limit=`. Currently ships the entire ~10k-name catalogue so the client can substring-filter (`PLAN.md` §2.1). Keep the full list available for backwards compatibility during frontend migration.

Also: the 2-element `["SENTINEL-1A", "ISS (ZARYA)"]` fallback silently signals a failed TLE load. Return an explicit `"degraded": true` flag instead of making the client infer it from a length check.

### Changed: `POST /simulate-pass`

- Remove `llm_explanation` (moved to `/explain-narrative`)
- Add `physics_receipt`, `schedule`, `contrastive_contributions` (Plan 04)
- Add `tle_age_hours`, `data_provenance` (which weather source, forecast vs observed, lead time)
- Keep `pass_data` field names stable where possible to limit frontend churn

### Config hygiene

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,   # NOT ["*"] with credentials — invalid per spec
    allow_credentials=True,
    ...
)
```

`allow_origins=["*"]` with `allow_credentials=True` (`main.py:59-65`) is rejected by browsers. Read origins from env.

Add Pydantic bounds to `LinkBudgetConfig` — see Plan 01 §1.1. `main.py:167`'s `ts.utc(now.year, now.month, now.day + 2)` relies on Skyfield's out-of-range date normalization; use `timedelta` so it does not read as a bug.

---

## 5. Provenance flags

BACKEND_APPROACH §3 and `PLAN.md` §3 catalogue values the current stack presents as telemetry that are actually synthetic. With `rain_atten` deleted (§2) and `f107_flux`/`k_index` demoted (Plan 01 §4), the backend should mark what remains:

```json
{ "value": 12.4, "unit": "dB", "provenance": "computed" }
```

`measured` | `forecast` | `computed` | `modelled`. This lets the frontend implement `PLAN.md` §6's provenance marker without guessing, and it is what stops fabricated values from reappearing.

---

## 6. Tests — `backend/tests/test_api.py`

`backend/test_api.py` is currently 7 lines. Replace:

```python
def test_unknown_satellite_returns_404_not_arbitrary_result():
    """The §3.1 silent-fallback bug — the most dangerous behaviour in the API."""
    r = client.post("/live-orbit", json={"satellite_name": "NOT-A-REAL-SAT"})
    assert r.status_code == 404

def test_errors_use_real_status_codes():
    assert client.post("/simulate-pass", json={...}).status_code != 200  # when failing

def test_live_orbit_and_simulate_pass_snr_agree():
    """The ~75 dB discrepancy (§2). Same geometry and weather -> within 0.5 dB."""

def test_no_fabricated_rain_atten():
    assert "rain_atten" not in client.post("/live-orbit", json={}).json()["current_position"]

def test_invalid_lat_rejected():
    assert client.post("/live-orbit", json={"lat": 999}).status_code == 422

def test_empty_tle_cache_does_not_500():
def test_below_horizon_snr_is_null_not_zero():   # §1.9
```

---

## 7. Sequencing

Ordered so the frontend can migrate incrementally:

1. §1 error contract + satellite fallback — behavioural, no schema change
2. §2 link-budget unification — removes fabricated fields (**breaking**; coordinate with `PLAN.md` §5.1)
3. §4 `GET /model-info` + `/satellites?q=` — purely additive
4. §3 performance — invisible to clients
5. §4 `/simulate-pass` schema changes + `/explain-narrative` (**breaking**; needs Plan 04)
6. §5 provenance flags — additive

Steps 1–4 ship without Plan 02 or 03. Only step 5 requires the new model.

---

## Acceptance

- [ ] No endpoint returns HTTP 200 with an `error` body
- [ ] Unknown satellite → 404 with suggestions, never an arbitrary spacecraft
- [ ] `/live-orbit` and `/simulate-pass` SNR agree within 0.5 dB on identical inputs
- [ ] `rain_atten` gone; `cn0_dbhz` distinctly named if retained
- [ ] `elevation_deg` + `is_visible` on `/live-orbit`
- [ ] `GET /model-info` serves metrics **with baselines**
- [ ] `/satellites?q=` works; degraded state explicit
- [ ] Skyfield vectorized; `/simulate-pass` cached; TLEs auto-refresh
- [ ] LLM off the critical path
- [ ] CORS valid; all config fields bounded
- [ ] No 500 on empty TLE cache
- [ ] `PLAN.md` §2 updated to the new contract
