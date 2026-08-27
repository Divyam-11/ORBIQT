# OrbiQT Sat-XAI — Backend Validation & Updated Approach

**What this is:** a mathematical and methodological audit of `backend/` (`data_pipeline.py`, `train_xgboost.py`, `evaluate_model.py`, `main.py`), followed by a revised approach that keeps the product intact while making its central claim defensible.

**Method:** every formula was checked against its standard reference form, and every quantitative claim below was measured against the actual shipped dataset (`historical_training_data.csv`, 10,106 rows / 1,143 passes). Reproduction commands are included.

---

## 0. Executive summary

**What is correct:** the link-budget algebra (FSPL, C/N₀ → C/N) is right. The train/test split is correctly grouped by pass, so there is no within-pass leakage. The relevance-label direction is right. SHAP is applied validly. The orbital mechanics use a real library correctly.

**What is fatal:** the training label is a *closed-form deterministic function of four of the seven input features*. The model is being asked to approximate an equation to which it has been given every input. Verified numerically — recomputing `snr_db` from the stored features reproduces the stored label with **maximum error 0.0** across the dataset.

The consequence, measured:

| Ranker | Mean Kendall τ | Top-1 hit rate | Mean SNR regret |
|---|---|---|---|
| **`sort by elevation_deg`** (one line, no ML, no training) | **0.9971** | **99.56 %** | **0.0000 dB** (max 0.0039 dB) |
| XGBoost `rank:pairwise` (150 trees, 7 features, SHAP) | 0.9802 (reported) | not reported | not reported |

**A one-line heuristic outperforms the trained model on the project's own headline metric.** The reported NDCG of 0.9969 does not measure orbital scheduling skill — it measures whether gradient boosting can approximate a smooth monotonic function, which it can, slightly imperfectly.

Worse, at inference time `main.py` **already computes `snr_db` for every minute** (`main.py:227`) before handing the features to XGBoost. `argmax(rank_score)` is a lossy approximation of `argmax(snr_db)`, a value already sitting in the same DataFrame.

**This is fixable without abandoning the project.** §6 sets out a reframing where the ML has a genuine, irreducible job to do, the physics stays, SHAP stays, and the results become publishable rather than tautological. §7 keeps every physics correction independently useful regardless of which reframing is chosen.

---

## 1. Physics validation

### 1.1 Free-space path loss — ✅ CORRECT

```python
# data_pipeline.py:21
20 * np.log10(slant_range_km) + 20 * np.log10(freq_ghz) + 92.45
```
Standard form: `FSPL_dB = 20log₁₀(d_km) + 20log₁₀(f_GHz) + 92.45`. Correct.

```python
# main.py:127
20 * math.log10(distance.m) + 20 * math.log10(freq_hz) - 147.55
```
Standard form in SI: `20log₁₀(d_m) + 20log₁₀(f_Hz) + 20log₁₀(4π/c)`, and `20log₁₀(4π/c) = −147.55`. Also correct, and algebraically identical to the first. No issue.

### 1.2 Link equation — ✅ CORRECT (but incomplete)

```python
# data_pipeline.py:38
return config.eirp_dbw - fspl - l_atm + config.g_t_dbk - k_boltzmann_db - bandwidth_db
```
With `k_boltzmann_db = -228.6`, this expands to `EIRP − FSPL − L_atm + G/T + 228.6 − 10log₁₀(B)`, i.e. `C/N = C/N₀ − 10log₁₀(B)`. Dimensionally and structurally correct.

**Sanity check** at 700 km, 12 GHz, clear sky: FSPL = 170.9 dB → SNR ≈ 46.8 dB. Plausible for a strong Ku-band downlink, on the optimistic side.

**Missing terms** (each a real omission, in rough order of importance):

1. **Rain-induced noise-temperature rise.** `G/T` is treated as constant, but rain both attenuates the carrier *and* raises antenna noise temperature: `T_sky = T_m(1 − 10^(−A/10))` with `T_m ≈ 275 K`. For a downlink this roughly **doubles the effective dB impact of rain**. This is the single most consequential omission, and it matters precisely for the rain-avoidance behaviour the product claims to deliver.
2. Pointing/tracking loss (typically 0.5–1 dB).
3. Polarization mismatch loss.
4. Implementation/demodulator loss (1–2 dB).
5. Scintillation fade margin.

### 1.3 Rain attenuation — ⚠️ THREE DEFECTS

```python
# data_pipeline.py:24
def calculate_atmospheric_attenuation(lat, lon, freq_ghz, elevation_angle, rain_rate, humidity):
    k = 0.0188
    alpha = 1.15
    gamma_r = k * (rain_rate ** alpha)
    L_e = 5.0 / np.sin(np.radians(elevation_angle))
```

**(a) `k` and `α` are hardcoded, but `freq_ghz` is a user-tunable API parameter.**
Per ITU-R P.838-3, `k` and `α` are strong functions of frequency and polarization. `α = 1.15` is a reasonable circular-polarization value *at 12 GHz*; `k = 0.0188` is roughly 20–25 % low even there. But the failure mode is structural: a user setting `freq_ghz = 30.0` gets a correctly-updated FSPL and a rain attenuation still frozen at the 12 GHz coefficient — where `k` should be roughly an order of magnitude larger. **The frequency parameter is silently half-honoured.**
→ *Implementation note: pull the actual P.838-3 coefficient table and interpolate in log-frequency; do not trust coefficient values quoted from memory, including the approximations in this paragraph.*

**(b) `lat` and `lon` are accepted and never used.**
Effective rain height is latitude-dependent (ITU-R P.839: 0 °C isotherm height ranges from ~5 km equatorial to ~2 km at 60°). The hardcoded `5.0` km happens to be near-correct for Patiala at 30.3°N, which is why the error is invisible in the shipped dataset — and why it will surface the moment anyone changes the ground station. The unused parameters make the function *look* site-aware when it is not.

**(c) No path-length reduction factor.**
`L_e = 5.0 / sin(θ)` at the 10° pass threshold gives a **28.8 km rain path**. Rain cells are not 28 km across. ITU-R P.618 applies horizontal (`r₀.₀₁`) and vertical (`v₀.₀₁`) reduction factors precisely to correct this; without them, low-elevation rain fade is substantially overestimated.

**(d) Semantic mismatch on the rain-rate input.** `γ_R = kR^α` is defined for `R₀.₀₁`, the point rain rate exceeded 0.01 % of the time. The code feeds it a **linearly-interpolated hourly-mean** precipitation rate. Rain is highly intermittent; hourly means understate instantaneous peaks by a large factor. See §1.6.

### 1.4 Gaseous attenuation — ⚠️ INCORRECT MAGNITUDE

```python
L_gas = 0.5 * (humidity / 100.0) / np.sin(np.radians(elevation_angle))
```

Surface relative humidity is used as a linear proxy for gaseous absorption. Two problems:

- Gaseous attenuation depends on **integrated water-vapour density (g/m³) along the slant path** and on oxygen absorption, not on surface RH. RH at 2 m is only loosely coupled to column water vapour.
- The magnitude is wrong. At 12 GHz, zenith gaseous attenuation is roughly **0.05–0.1 dB** (oxygen ≈ 0.035 dB, water vapour ≈ 0.02–0.05 dB). This formula gives 0.25 dB at zenith at 50 % RH — roughly **5× too high**.

ITU-R P.676 gives the correct treatment. In absolute terms this is a small error, but `L_gas` is the *second-largest source of within-pass variation* after FSPL (measured: median within-pass `L_atm` swing = 1.76 dB, p95 = 3.93 dB), so it disproportionately shapes the ranking.

### 1.5 Ionospheric / space-weather features — ⚠️ PHYSICALLY UNJUSTIFIED AT THIS BAND

`f107_flux` and `k_index` are model features but **appear nowhere in the SNR physics**. They cannot influence the label. That is not merely redundant — it is physically appropriate, because ionospheric scintillation and Faraday rotation scale as roughly **1/f²** and are negligible at 12 GHz. They matter at L/S-band (1–2 GHz), not Ku.

So the feature set is internally inconsistent: it carries space-weather inputs for a band where space weather does not matter, while omitting the rain-noise coupling that does.

Additionally, in the shipped training data both are **literally constant**:

```
f107_flux distinct values: 1  → [135.0]
k_index   distinct values: 1  → [2.0]
```

`f107_flux = 135.0` is hardcoded in both `data_pipeline.py:117` and `main.py:95`, despite the latter's comment claiming *"Replace Mock Synthetic Space Weather with Live Ingestion"* — only `k_index` is actually fetched, and only at inference.

**Consequence for the XAI panel:** XGBoost cannot split on a constant feature (no split gain), so `f107_flux` and `k_index` will have **identically zero SHAP contribution on every request, forever**. The explainability UI will permanently display two features contributing exactly nothing. At inference, live `k_index` may be 5.0 — a value outside anything in training — and will still have zero effect. This is visible train/serve skew.

### 1.6 `cloud_cover` — ⚠️ ACTIVELY MISLEADING

`cloud_cover` varies genuinely (3,165 distinct values) but has **no causal path to the label** — it appears in no physics equation. Unlike the constant features, XGBoost *can* and likely does split on it, fitting noise.

This means the SHAP panel will attribute scheduling decisions to a feature that provably cannot affect signal quality. **The explainability layer — the project's central trust claim — will produce confident, specific, and false explanations.** Of all the findings here, this is the one that most directly undermines the stated goal of "bridging the gap between Blackbox AI and mission-critical space operations."

(Cloud liquid water *does* cause measurable attenuation at Ku-band — roughly 0.1–0.5 dB — so the fix is to add a cloud attenuation term per ITU-R P.840, giving the feature a real causal path, rather than to delete it.)

### 1.7 Weather data acquisition — ⚠️ WRONG VARIABLE

```python
# data_pipeline.py:44 and main.py:78
&hourly=rain,relative_humidity_2m,cloud_cover
```

Open-Meteo separates `rain` (large-scale liquid precipitation) from `showers` (convective). **Convective showers are the dominant cause of the intense, short-duration rain rates that produce deep Ku-band fades.** Requesting `rain` alone systematically excludes exactly the events the scheduler exists to avoid. Use `precipitation` (total) or `rain + showers`.

Measured impact on the shipped dataset: **86.8 % of rows have exactly zero rain**, max 10.4 mm/h, mean 0.13 mm/h. The dataset is almost entirely clear-sky. At the maximum observed rain rate the attenuation is ≈ 2.8 dB, against a median within-pass FSPL swing of 5.82 dB — **rain never dominates the ranking in this dataset**, which is the proximate reason the elevation-only baseline is near-perfect.

Two further issues:
- **Timezone is implicit.** Neither call passes `&timezone=UTC`; the code relies on Open-Meteo's GMT default matching the naive-UTC `.loc[]` lookup. It works, but it is undeclared coupling. Pass it explicitly.
- **Silent corruption on lookup failure.** `except KeyError: rain, hum, cloud = 0.0, 50.0, 0.0` substitutes fabricated clear-sky values into *training labels*. Missing data should propagate as missing, not as fake fair weather.

### 1.8 Orbital propagation — ⚠️ THE "HISTORICAL" ORBIT IS SYNTHETIC

```python
# data_pipeline.py:65
line1 = '1 39634U 14016A   23245.50000000  .00000000  00000-0  00000-0 0  9997'
line2 = '2 39634  98.1800  40.0000 0001000   0.0000 360.0000 14.59000000500005'
```

NORAD ID 39634 and inclination 98.18° are genuinely Sentinel-1A. But the B* drag term is **exactly zero**, the mean motion is **exactly 14.59**, eccentricity **0.0001000**, argument of perigee **0.0000**, mean anomaly **360.0000**. Real TLEs are never this round. **This is a hand-edited idealized element set, not a historical Sentinel-1A TLE.**

Two consequences:

1. **A single TLE is propagated across a full calendar year** (2023-01-01 → 2023-12-31), from an epoch at day 245 (Sep 2). SGP4 along-track error grows on the order of ~1 km/day; at ±4 months from epoch the error is hundreds of kilometres, meaning **pass times in the training set are wrong by minutes**. The dataset does not describe passes that actually occurred.
2. The "one year of historical Sentinel-1A passes" framing in `PROJECT_READTHROUGH.md` should read "one year of simulated passes for an idealized sun-synchronous orbit." The physics of the simulation is self-consistent; the provenance claim is not.

**Fix:** pull archival TLEs (Space-Track) and select the element set nearest in epoch to each pass, or state the idealization explicitly.

### 1.9 Below-horizon handling — ⚠️ INCONSISTENT BETWEEN TRAIN AND SERVE

```python
# data_pipeline.py:111 — record appended ONLY when alt.degrees > 0
if distance.km > 0 and alt.degrees > 0:
    records.append({...})
```
```python
# main.py:210 — record appended ALWAYS; SNR forced to 0.0
if distance.km > 0 and alt.degrees > 0:
    snr = calculate_snr(fspl, l_atm, config)
else:
    snr = 0.0
records.append({...})   # unconditional
```

Training never contains a below-horizon row; inference can produce them. `snr = 0.0` is also not physically meaningful — the correct value is undefined/−∞, and 0.0 happens to sort last only by coincidence of the ~30–47 dB in-pass range.

**Related:** both loops start at `pass_start.replace(second=0, microsecond=0)` — rounding *down*, up to 59 s before the 10° crossing. Measured: **1,143 rows (11.3 %) have elevation < 10°**, minimum 5.00°, i.e. exactly one out-of-spec row at the start of every single pass. Round up, or clip.

---

## 2. Machine-learning methodology validation

### 2.1 The label is a closed-form function of the features — ❌ CRITICAL

`snr_db` is computed as `calculate_snr(calculate_fspl(slant_range_km, freq), calculate_atmospheric_attenuation(·, ·, freq, elevation_deg, rain_rate_mmh, humidity))`, with `freq`, `eirp_dbw`, `g_t_dbk` constant during training.

Therefore `snr_db = g(slant_range_km, elevation_deg, rain_rate_mmh, humidity)` — **exactly, with no noise term**, and all four arguments are in the feature set.

Verified against the shipped data:

```bash
python -c "
import csv, math
rows=list(csv.DictReader(open('backend/historical_training_data.csv')))
f=lambda r,k: float(r[k])
def fspl(d,fg): return 20*math.log10(d)+20*math.log10(fg)+92.45
def latm(el,rr,hum):
    el = el if el>0 else 0.1
    return 0.0188*(rr**1.15)*(5.0/math.sin(math.radians(el))) + 0.5*(hum/100.0)/math.sin(math.radians(el))
def snr(F,L): return 50.0-F-L+15.0+228.6-10*math.log10(36e6)
print('max error:', max(abs(snr(fspl(f(r,'slant_range_km'),12.0),
      latm(f(r,'elevation_deg'),f(r,'rain_rate_mmh'),f(r,'humidity'))) - f(r,'snr_db')) for r in rows[:2000]))
"
# → max error: 0.0
```

There is no generalization gap to close, no signal to extract, and no uncertainty to reduce. The learning problem is degenerate. `relevance` (a within-pass dense rank of `snr_db`) is therefore also a deterministic function of the same four features.

### 2.2 A no-ML baseline beats the model — ❌ CRITICAL

Because FSPL dominates (median within-pass swing **5.82 dB** vs **1.76 dB** for all atmospheric effects combined) and both terms are monotone in elevation angle, SNR is very nearly a monotone function of `elevation_deg` alone.

Measured over all 1,143 passes, ranking purely by elevation angle:

| Metric | Elevation-only baseline | XGBoost (reported) |
|---|---|---|
| Mean Kendall τ | **0.9971** | 0.9802 |
| Median Kendall τ | **1.0000** (exact) | — |
| 5th-percentile τ | **1.0000** | — |
| Passes with τ < 0.99 | 27 / 1143 (2.4 %) | — |
| Top-1 exact hit rate | **99.56 %** | — |
| Mean SNR regret | **0.0000 dB** | — |
| Worst-case SNR regret | **0.0039 dB** | — |
| Mean τ on rainy passes (n=59) | 0.9895 | — |

Kendall τ is rank-invariant, so τ(elevation, snr) and τ(relevance, predicted_rank) are directly comparable. *Caveat: the baseline is computed over all 1,143 passes while 0.9802 is on the 229-pass test split; given the median baseline τ is exactly 1.0 with a 5th percentile of 1.0, the ordering of the comparison is not in doubt, but it is not a strict like-for-like run.*

The practical reading: **the worst mistake the trivial baseline ever makes costs 0.0039 dB.** No scheduling system can act on that. There is no headroom for a model to capture.

### 2.3 Early stopping on the test set — ❌ LEAKAGE

```python
# train_xgboost.py:41-54
model = xgb.XGBRanker(..., early_stopping_rounds=10)
model.fit(X_train, y_train, group=groups_train,
          eval_set=[(X_test, y_test)], eval_group=[groups_test])
```

The test set selects the stopping iteration, then `evaluate_model.py` reproduces the identical split (`random_state=42`) and reports metrics on it as *"Tested strictly on Unseen Data"* / *"Blind Test Set"*. It is not blind — it participated in model selection. Requires a three-way train/validation/test split.

### 2.4 Random split over a time series — ⚠️ TEMPORAL LEAKAGE

`train_test_split(pass_ids, test_size=0.2, random_state=42)` interleaves train and test passes throughout 2023. With ~3 passes/day and weather interpolated from hourly values, a test pass frequently shares its source weather observations with training passes hours away. Use a **chronological split** (e.g. Jan–Sep train, Oct–Dec test). Given §2.1 this changes nothing about the outcome, but it is required for the methodology to be defensible.

### 2.5 Relevance encoding inflates NDCG — ⚠️

```python
df['relevance'] = df.groupby('pass_id')['snr_db'].rank(method='dense').astype(int) - 1
```

Direction is correct (higher SNR → higher relevance). But relevance runs 0..N−1, so gains scale with pass length (measured: 5–11 minutes, median 9). `sklearn.metrics.ndcg_score` uses **linear gains with logarithmic discount**, which makes the metric overwhelmingly sensitive to the top one or two positions and nearly indifferent to everything below. Combined with a task where the top position is almost always trivially identifiable, NDCG ≈ 0.997 is close to the metric's floor for any non-adversarial ranker, not evidence of skill.

Conventional LTR practice uses a small graded scale (0–4). More importantly, see §2.6.

### 2.6 The metrics are not decision-relevant — ⚠️

NDCG and Kendall τ answer *"did we sort correctly?"* The operator's question is *"how much signal quality did we lose by following this schedule?"* — which is answerable directly, in dB, and is far more compelling:

- **Scheduling regret (dB)** = `SNR[argmax(true)] − SNR[argmax(predicted)]`, mean / p95 / max.
- **Top-1 hit rate** = fraction of passes where the selected minute is the true optimum.
- **Window regret (dB)** = the same, for each of the 1/3/5-minute payload windows.
- **Always reported against baselines**: random, elevation-only, and physics-exact. A metric without a baseline is not a result.

"Our scheduler loses 0.03 dB on average versus the theoretical optimum, against 1.4 dB for the operational heuristic" is a real claim. "NDCG 0.9969" is not.

### 2.7 Group-array ordering — ⚠️ CORRECT BUT FRAGILE

```python
groups_train = train_df.groupby('pass_id').size().values
```
XGBoost requires `group` to align positionally with the row order. This works only because `df` was sorted by `['pass_id','timestamp']` before the boolean-mask split (masking preserves order) and `groupby().size()` returns pass-id-sorted counts. Correct today; silently produces garbage the moment anyone reorders, shuffles, or resets the index. Add an assertion: `assert groups.sum() == len(X)` and verify monotonic `pass_id`.

### 2.8 Window selection sums an ordinal score — ❌ CATEGORY ERROR

```python
# main.py:266
rolling = df['rank_score'].rolling(window=size).sum()
best_end_idx = rolling.idxmax()
```

`rank_score` from `rank:pairwise` is an **arbitrary monotone score with no cardinal meaning** — differences between values are not proportional to any physical quantity. Summing it assumes cardinality it does not possess. Three windows with the same ordering of minutes but different score *scales* would select differently.

The correct objectives for a contiguous transmission window, in order of operational relevance:

1. **Maximize the minimum SNR in the window** — the link must close for the *entire* duration; a window with one bad minute drops packets regardless of how good the other four are. This is almost always the right objective for a fixed-size payload.
2. **Maximize integrated Shannon capacity** — `Σ B·log₂(1 + 10^(SNR/10))` — if the modem uses adaptive coding and modulation.
3. **Maximize mean margin above a required threshold**, with windows failing the threshold at any minute excluded entirely.

All three are computable directly from `snr_db`, which is already in the DataFrame.

**Secondary bug:** `rolling.idxmax()` returns an index *label*. It coincides with position only because `df` is a fresh `RangeIndex`. Use `.to_numpy().argmax()` or an explicit `reset_index(drop=True)`.

**Missing behaviour:** the three windows are optimized independently and routinely overlap in time, but only one transmission can occur at once. There is no conflict resolution — the API presents a schedule that cannot be executed.

### 2.9 SHAP — ✅ VALID, BUT UNDER-USED AND MISAPPLIED

`shap.TreeExplainer` on an `XGBRanker` is correct usage; SHAP values are in raw-score space and the additivity property `base_value + Σφᵢ = raw_prediction` holds.

Three improvements:

1. **Assert additivity and return it.** `base_value` is computed and returned but never displayed, and additivity is never checked. Note also that scoring uses `ranker.get_booster().predict(DMatrix)` while the explainer wraps `ranker` — consistent today, but worth asserting.
2. **Explain contrastively.** "Why minute 7?" is really "why minute 7 *rather than* minute 6?" The **difference** of SHAP vectors between the chosen minute and the runner-up is far more informative than the absolute vector of the winner, and it is what an operator actually needs.
3. **Two features will always contribute exactly zero, and one will contribute noise** (§1.5, §1.6). Until the feature set is fixed, the explanations are partly decorative and partly false.

### 2.10 The LLM narrative layer — ⚠️

The Gemini prompt (`main.py:302-323`) receives only `base_value` and the contribution list, with **no units, no feature descriptions, and no indication of what "rank score" means**. It is asked to explain a dimensionless quantity in a domain it has no context for. It will produce fluent, well-formatted, confidently-worded text regardless — including for the zero-contribution and spurious features.

If retained: pass units and physical meaning for each feature, pass the contrastive comparison, pass the actual SNR in dB, and instruct it to state uncertainty. Move it off the critical request path (§3.2) and label it clearly as generated prose in the UI.

---

## 3. Engineering & API validation

### 3.1 Correctness / robustness

| Issue | Location | Severity |
|---|---|---|
| `/live-orbit` reports **C/N₀ (dB-Hz) labelled as `snr_db`** — omits `−10log₁₀(B)` (≈ −75.6 dB) *and* all atmospheric attenuation. Differs from `/simulate-pass` `snr_db` by ~75 dB. | `main.py:128` | **High** — two incompatible quantities share a field name |
| `rain_atten = max(0, 15 − elevation×0.1)` is fabricated; returns 6 dB of "rain attenuation" at zenith in clear sky | `main.py:129` | **High** — fictional data presented as telemetry |
| `satellite` may be `None` when the TLE cache is empty → `AttributeError` → unhandled 500; `/live-orbit` has no try/except at all | `main.py:111-117` | **High** |
| Unknown `satellite_name` **silently falls back to an arbitrary satellite** instead of erroring | `main.py:112, 161` | **High** — returns confident results for the wrong spacecraft |
| Errors returned as **HTTP 200 with `{"error": ...}`** | throughout | **High** — every client must special-case; `res.ok` is useless |
| `allow_origins=["*"]` with `allow_credentials=True` — invalid per the CORS spec; browsers reject the combination | `main.py:59-65` | Medium |
| No bounds on `lat`/`lon`/`freq_ghz`; Pydantic `Field(ge=, le=)` unused | `main.py:30-37` | Medium |
| TLE cache loaded once at startup, **never refreshed**; TLEs decay in accuracy within days | `main.py:44-52` | Medium |
| `shap.TreeExplainer` is module-global; sync `def` endpoints run in a threadpool → concurrent SHAP calls on shared state | `main.py:73` | Medium |
| `/simulate-test-pass` re-reads the full CSV and re-runs `train_test_split` on **every request** | `main.py:357-367` | Low |
| `t1 = ts.utc(now.year, now.month, now.day + 2)` — relies on Skyfield's out-of-range date normalization | `main.py:167` | Low — works, but reads as a bug |
| `/satellites` returns the entire ~10 k-name catalogue with no search parameter | `main.py:349` | Low |

### 3.2 Performance

**Skyfield is called scalar-per-minute.** Both `fetch_live_api_pass` and `generate_historical_dataset` loop minute by minute, and each iteration performs *two* independent propagations (`(satellite - ground_station).at(t)` and `satellite.at(t).subpoint()`). Skyfield is vectorized over time arrays — building a single `ts.utc(y, m, d, h, minute_array)` and propagating once is typically **10–100× faster**. This is the dominant cost in `data_pipeline.py` (a full-year minute-resolution loop) and a significant one in `/simulate-pass`.

**`/simulate-pass` is monolithic and uncached.** One request performs: a 2-day event search, an Open-Meteo HTTP call, a NOAA HTTP call, XGBoost inference, SHAP, and a **blocking Gemini generation**. It self-reports `latency_ms`. The LLM call alone is typically seconds. Split the narrative into a separate follow-up endpoint so the decision renders immediately, and cache results keyed on the full config.

---

## 4. What is genuinely good and should be preserved

Stated plainly, because the findings above are heavy and the foundations are not bad:

- The **link-budget algebra is correct**, and modelling SNR from first principles rather than guessing is the right instinct.
- **Grouping the split by `pass_id`** is exactly right and is the mistake most people make in ranking problems.
- **Using a real orbital propagator** (Skyfield/SGP4) with real TLE sources rather than a toy circular-orbit approximation at inference time.
- **Ranking rather than regressing** noisy SNR is sound reasoning, correctly argued in `PROJECT_READTHROUGH.md`.
- **Sliding contiguous windows sized to real payload types** is a genuinely good product idea — it maps to how downlink scheduling actually works.
- **Committing to explainability as a first-class output**, not an afterthought.
- The **API shape** (config in, pass + windows + explanation out) is clean and well-factored.

The problem is not the engineering. It is that the label was derived from the features, which turned a real problem into a tautology. That is a design error, and it is correctable.

---

## 5. Findings by severity

**Critical — invalidates the central result**
1. Label is a closed-form deterministic function of 4 of 7 features (§2.1)
2. A one-line elevation heuristic outperforms the trained model (§2.2)
3. `argmax(rank_score)` approximates an `snr_db` already computed in the same function (§0)
4. Early stopping on the reported test set (§2.3)
5. Window selection sums an ordinal, non-cardinal score (§2.8)

**High — wrong numbers or fabricated data reaching users**
6. `/live-orbit` `snr_db` is C/N₀, ~75 dB offset from the pass SNR (§3.1)
7. `/live-orbit` `rain_atten` is fabricated (§3.1)
8. Rain `k`, `α` frozen at 12 GHz while frequency is user-tunable (§1.3a)
9. `cloud_cover` produces spurious SHAP explanations (§1.6)
10. `f107_flux`, `k_index` constant → permanently zero SHAP contribution (§1.5)
11. Silent fallback to an arbitrary satellite on name mismatch (§3.1)
12. Errors returned as HTTP 200 (§3.1)
13. "Historical Sentinel-1A" data is a synthetic TLE propagated ±4 months (§1.8)

**Medium — physics accuracy and methodology**
14. No rain-induced noise-temperature rise (§1.2)
15. Gaseous attenuation ~5× overestimated, wrong physical basis (§1.4)
16. No ITU path-length reduction factor (§1.3c)
17. `rain` requested without `showers` — excludes convective events (§1.7)
18. Random rather than chronological split (§2.4)
19. Metrics not decision-relevant; no baselines reported (§2.6)
20. Train/serve skew on below-horizon rows (§1.9)
21. Silent clear-sky substitution on weather lookup failure (§1.7)

**Low — hygiene**
22. Scalar Skyfield loops (§3.2) · 23. No TLE refresh · 24. CORS misconfiguration · 25. Missing input bounds · 26. `idxmax()` label/position coupling · 27. Fragile group-array ordering · 28. No caching · 29. Blocking LLM call · 30. First row of every pass below the 10° threshold

---

## 6. Updated approach — making the ML necessary

The fix is not to add features or tune hyperparameters. It is to **change what is being predicted**, so that the answer is not already contained in the inputs.

### 6.1 The reframing: rank under forecast uncertainty

**The observation that unlocks this:** scheduling decisions are not made during the pass. They are made *hours ahead*, using a **forecast**. At decision time the true weather is unknown. That gap — between forecast and outcome — is real, irreducible, and exactly what machine learning is for.

| | Current (degenerate) | Proposed (well-posed) |
|---|---|---|
| Features | Weather at time *t* | **Forecast** for time *t*, issued at *t − L*, plus lead time *L*, plus geometry (known exactly) |
| Label | SNR computed from those same values | SNR computed from **observed/reanalysis** weather at *t* |
| Relationship | Closed-form, exact | Stochastic — forecast error is irreducible |
| Can a heuristic solve it? | Yes, trivially | No — it requires learning conditional forecast bias and uncertainty |
| Is SHAP meaningful? | Partly decorative | Yes — features genuinely trade off |

The model's job becomes: *given that the forecast says 2 mm/h at minute 7 with 6 hours' lead, and given the geometry, which minute will actually turn out best?* It must learn where forecasts are unreliable, how error grows with lead time, and when to prefer a geometrically-worse minute because the forecast at the geometrically-better one is untrustworthy.

**Data feasibility — this is buildable from the sources already in use.** Open-Meteo provides a historical-forecast archive (past forecast runs) alongside the ERA5 reanalysis archive already used. Pairing "what was forecast at lead L" with "what actually happened" is a supported query pattern against the same API. No new vendor, no new credentials.

**The headline result this produces:** *"Under 6-hour-lead forecasts, our ranker loses 0.31 dB against the theoretical optimum, versus 0.94 dB for the elevation heuristic and 0.67 dB for forecast-naive physics — a 67 % reduction in scheduling regret."* That is a defensible, quantified, baseline-relative claim.

### 6.2 The mandatory baseline ladder

Every result must be reported against all four, on the same test passes:

| # | Baseline | Purpose |
|---|---|---|
| 0 | Random minute | Floor |
| 1 | `sort by elevation_deg` | The trivial heuristic — **currently unbeaten** |
| 2 | Physics-exact on forecast inputs | What you get with no ML at all, just the link budget |
| 3 | Physics-exact on *observed* inputs | The oracle ceiling — regret 0 by construction |

The model must beat #2 to justify existing. #3 bounds how much is achievable. Reporting #1 and #2 is non-negotiable — their absence is what allowed the current result to look strong.

### 6.3 Keep the physics as a first-class explanation

An additional payoff worth taking regardless of §6.1: **the link budget is already an exact additive decomposition in dB.**

```
SNR = EIRP − FSPL − L_rain − L_gas − L_cloud + G/T + 228.6 − 10log₁₀(B)
```

Every term is a true, exact contribution — not an estimated one. This is a **better explanation than SHAP**, because SHAP *approximates* attribution for a model that *approximates* physics, while this is the physics itself. Present both:

- **Physics receipt** — where the dB went. Exact, always correct, instantly computable.
- **SHAP receipt** — why the model deviated from what forecast-naive physics would have chosen. Meaningful *only* under §6.1, where such deviation is possible.

This makes the XAI story stronger, not weaker: the operator sees the deterministic budget *and* the model's uncertainty-driven adjustment on top of it.

### 6.4 Corrected feature set

| Feature | Status | Rationale |
|---|---|---|
| `elevation_deg` | keep | Dominant driver; known exactly (geometry is not forecast) |
| `slant_range_km` | keep | Correlated with elevation but carries orbit-shape information |
| `forecast_rain_rate_mmh` | **new** | From `precipitation` or `rain + showers` (§1.7) |
| `forecast_lead_hours` | **new** | The uncertainty axis — the single most important new feature |
| `forecast_spread` / ensemble variance | **new, if available** | Direct uncertainty signal |
| `forecast_humidity`, `forecast_cloud_cover` | keep | Only once cloud attenuation has a real causal path (§1.6) |
| `physics_snr_on_forecast_db` | **new** | Feed the analytic prediction in as a feature; the model then learns the *residual*, which is the well-posed part of the problem |
| `f107_flux` | **drop at Ku** | Constant, physically irrelevant above ~3 GHz (§1.5) |
| `k_index` | **drop at Ku** | Same; reinstate if the system is extended to L/S-band |
| `rain_rate_delta`, `elevation_vs_range` | promote or drop | Computed in `main.py:238-239` but never fed to the model — currently dead code |

### 6.5 Corrected evaluation protocol

1. **Chronological split**: train Jan–Aug, validate Sep–Oct, test Nov–Dec. Three-way — early stopping uses validation, never test (§2.3).
2. **Primary metric: scheduling regret in dB** — mean, p95, max — for the single best minute and for each payload window (§2.6).
3. **Secondary: top-1 hit rate**, and NDCG/Kendall τ retained only as supplementary.
4. **Report all four baselines** (§6.2) in every table.
5. **Stratify by rain**: report separately on clear-sky and rainy passes. With 86.8 % of rows at zero rain, aggregate metrics are dominated by cases where nothing interesting happens — the rainy subset is where the entire value proposition lives.
6. **Report the ceiling**: the regret of physics-exact-on-observed. If the achievable gain is 0.2 dB, say so.

### 6.6 Corrected window selection

Replace `rolling(window).sum()` over `rank_score` with an explicit, physically-motivated objective over predicted SNR:

```
score(window) = min(SNR_predicted[t] for t in window)          # link must close throughout
    subject to  min(SNR) ≥ required_margin_db                   # else window is infeasible
```

with integrated Shannon capacity `Σ B·log₂(1 + 10^(SNR/10))` as the alternative for ACM-capable modems. Then add **conflict resolution**: the three payload windows compete for one transmitter, so return either a non-overlapping schedule or an explicit statement of the conflict (§2.8).

### 6.7 If the reframing is out of scope

If timeline forbids rebuilding the dataset, the minimum honest position is:

1. **State the determinism explicitly** in the README and report: the label is a closed-form function of the features; the task is function approximation, not prediction.
2. **Report the elevation-only baseline** alongside every model metric. Hiding it is the difference between an honest limitation and a misleading result.
3. **Reframe the contribution** as *"a fast, explainable surrogate for a physics-based scheduler, with a SHAP interface for operator trust"* — and acknowledge that the physics is cheap enough that the surrogate is not needed for speed.
4. **Ship the physics ranker as the default** and the XGBoost ranker as a comparison. The product still works; the claim becomes true.

This costs one paragraph of framing and gains the entire credibility of the result. An examiner who computes the elevation baseline — which takes four lines — will find it either way.

---

## 7. Prioritized change list

Every physics and engineering fix below is worth doing **independently of** whether §6.1 is adopted.

### Tier 1 — do first
1. Rebuild the label/feature relationship per §6.1, or adopt §6.7 in full.
2. Three-way split; early stopping on validation only (§2.3).
3. Add the elevation-only and physics-exact baselines to `evaluate_model.py` (§6.2).
4. Switch the primary metric to dB regret (§6.5).
5. Replace window-score summation with min-margin over predicted SNR (§6.6).
6. Unify SNR: one `calculate_snr` used by both `/live-orbit` and `/simulate-pass`, or rename the live field to `cn0_dbhz` (§3.1).
7. Delete the fabricated `rain_atten` from `/live-orbit` (§3.1).
8. Raise real HTTP status codes; stop returning `{"error"}` with 200 (§3.1).
9. Error — don't silently substitute — on unknown `satellite_name` (§3.1).

### Tier 2 — physics accuracy
10. ITU-R P.838-3 frequency- and polarization-dependent `k`, `α` (§1.3a).
11. ITU-R P.839 latitude-dependent rain height; use the `lat` already being passed (§1.3b).
12. ITU-R P.618 path-length reduction factors (§1.3c).
13. Rain-induced `T_sky` rise degrading `G/T` (§1.2) — highest physics value per line of code.
14. ITU-R P.676 gaseous attenuation replacing the RH proxy (§1.4).
15. ITU-R P.840 cloud attenuation, giving `cloud_cover` a causal path (§1.6).
16. Request `precipitation` or `rain + showers` (§1.7).
17. Drop `f107_flux`/`k_index` at Ku, or make the band conditional (§1.5).
18. Below-horizon → `None`, not `0.0`; align train and serve; round pass start up (§1.9).
19. Archival TLEs at nearest epoch, or document the idealization (§1.8).
20. Explicit `&timezone=UTC`; fail loudly on weather lookup miss (§1.7).

### Tier 3 — engineering
21. Vectorize Skyfield over time arrays (§3.2) — 10–100× on the pipeline.
22. Split the LLM narrative into a separate endpoint (§3.2).
23. Cache `/simulate-pass` on the full config; refresh TLEs every 6–12 h.
24. Fix CORS; add Pydantic bounds; guard the empty-TLE-cache path.
25. Contrastive SHAP (best vs runner-up) + additivity assertion + return the receipt (§2.9).
26. Enrich the LLM prompt with units and physical meaning (§2.10).
27. `argmax` on values, not `idxmax` on labels; assert group-array alignment (§2.7, §2.8).
28. Load `/simulate-test-pass` data once at startup (§3.1).
29. `GET /model-info` serving metrics, feature list, and model version (removes hardcoded metrics from the frontend — see `PLAN.md` §7).
30. `?q=` search parameter on `/satellites` (§3.1).

---

## 8. Reproducing the measurements

All quantitative claims above were produced with the Python standard library against the shipped `backend/historical_training_data.csv` (10,106 rows, 1,143 passes, pass length 5–11 minutes, median 9):

- **Label determinism** (§2.1): recompute `snr_db` from `slant_range_km`, `elevation_deg`, `rain_rate_mmh`, `humidity` → max error **0.0**. Script inlined in §2.1.
- **Elevation baseline** (§2.2): per-pass Kendall τ between `elevation_deg` and `snr_db`; top-1 agreement; dB regret.
- **Term dominance** (§1.7): median within-pass swing, `fspl_db` = 5.82 dB vs `l_atm_db` = 1.76 dB (p95 3.93 dB).
- **Feature degeneracy** (§1.5): `f107_flux` and `k_index` each have exactly 1 distinct value; `cloud_cover` has 3,165.
- **Rain sparsity** (§1.7): 86.8 % of rows at exactly 0 mm/h; max 10.4 mm/h; mean 0.13 mm/h.
- **Threshold violation** (§1.9): 1,143 rows (11.3 %) below 10° elevation, minimum 5.00° — exactly one per pass.

The XGBoost model's own regret and top-1 figures are **not** reported here because `xgboost`/`pandas` are not installed in the available interpreter and no virtualenv is present in the repo. Producing them is the first task of the corrected `evaluate_model.py` (§6.2), and the comparison in §2.2 uses the model's own published Kendall τ of 0.9802 from `evaluation_report.txt`.
