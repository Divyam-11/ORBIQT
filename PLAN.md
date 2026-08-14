# OrbiQT Sat-XAI — Frontend Rebuild Plan (Data & Behaviour Specification)

**Purpose of this document:** define *what data every page needs, where it comes from, what it means, and what the user must be able to do with it* — so a new frontend can be designed from scratch with full creative freedom while remaining functionally identical to `frontend2.0`.

**Scope rules for this document:**
- **No visual design decisions.** No colours, typography, spacing, layout grids, component libraries for styling, iconography, or "glassmorphic/HUD" aesthetics. The designer owns all of that.
- Where a chart type is named (e.g. "time series with two dependent axes"), it is a statement about the **data encoding requirement** (this data is continuous over time and has two incompatible units), not a mandate on how it should look.
- Every field, unit, and semantic below is taken from the actual backend (`backend/main.py`, `backend/data_pipeline.py`, `backend/train_xgboost.py`) and the existing `frontend2.0` source. Anything fabricated client-side today is explicitly flagged as such.

---

## 1. What the product is

An AI-driven satellite downlink scheduler. For a chosen satellite and a chosen ground station, the system:

1. Finds the next real orbital pass (elevation ≥ 10°) using live TLEs.
2. Builds a minute-by-minute physical model of that pass (geometry + weather + space weather → SNR).
3. Runs an XGBoost **Learning-to-Rank** model that scores every minute of the pass by relative transmission quality.
4. Picks the best contiguous windows for three payload sizes (1 / 3 / 5 minutes).
5. Explains the top-ranked minute with **SHAP** additive feature contributions, plus an optional LLM-written narrative.

The frontend's job: make the *ranking decision* and its *justification* legible, and put it in spatial (globe) and temporal (timeline) context.

**Core vocabulary the UI must use consistently:** pass, minute offset, rank score, payload window, SHAP contribution, base value, slant range, elevation angle, SNR, rain rate, K-index, F10.7 flux.

---

## 2. Backend API contract (authoritative)

Base URL: currently hardcoded as `http://localhost:8000` in five places. **The rebuild must route everything through a single API client module reading `NEXT_PUBLIC_API_BASE_URL`.**

### 2.0 Shared request body — `LinkBudgetConfig`

Every POST endpoint accepts the same body. All fields optional; server defaults shown.

| Field | Type | Default | Meaning |
|---|---|---|---|
| `lat` | float | `30.3398` | Ground station latitude (°) |
| `lon` | float | `76.3869` | Ground station longitude (°) |
| `elevation_m` | float | `250.0` | Ground station altitude above sea level (m) |
| `freq_ghz` | float | `12.0` | Downlink frequency (GHz, Ku-band default) |
| `eirp_dbw` | float | `50.0` | Satellite EIRP (dBW) — *not exposed in current UI* |
| `g_t_dbk` | float | `15.0` | Ground station G/T (dB/K) — *not exposed in current UI* |
| `satellite_name` | string | `"SENTINEL-1A"` | Must match a name from `/satellites` exactly (trimmed) |

Defaults correspond to a ground station at Patiala, India.

> **Gotcha:** if `satellite_name` doesn't match the TLE cache, the backend **silently falls back to an arbitrary satellite** (`next(iter(tle_cache.values()))`) rather than erroring. The UI must therefore always echo back `response.satellite` / the satellite embedded in `pass_id` rather than assuming the request was honoured.

> **Gotcha:** `eirp_dbw` and `g_t_dbk` materially change every SNR number returned but are not currently editable. The new frontend **should** expose them in the ground-station config (see §4.1), because they are already part of the contract.

---

### 2.1 `GET /satellites`

**Response:** `{ "satellites": string[] }`

- Populated at server startup from Celestrak's `active` TLE group — this is on the order of **10,000+ names**, not a short list.
- Fallback if TLE load failed: `["SENTINEL-1A", "ISS (ZARYA)"]` — a 2-element response is a signal the backend has no live TLE data, and the UI should surface that as a degraded state.

**Display requirement:** a searchable/typeahead selector. A plain dropdown is not viable at this cardinality. Filtering is currently client-side substring matching, case-insensitive, capped at 100 rendered items. Selection must be committable by click, by Enter (takes first match), and by blur (takes raw text).

---

### 2.2 `POST /live-orbit`

Real-time position + forward trajectory. Cheap; safe to poll.

**Response:**
```
{
  satellite: string,
  current_position: {
    lat: number,             // sub-satellite point latitude, °
    lng: number,             // sub-satellite point longitude, °
    alt: number,             // satellite altitude, KM (not metres)
    slant_range_km: number,  // GS → satellite distance, km
    elevation_deg: number,   // look angle from GS; NEGATIVE when below horizon
    snr_db: number,          // see warning below
    rain_atten: number       // see warning below
  },
  trajectory: [ { lat: number, lng: number, alt: number } ]   // exactly 90 entries
}
```

- `trajectory[i]` is the sub-satellite point at **now + i minutes**. There are no timestamps — the array index *is* the minute offset. Index 0 ≈ `current_position`.
- Trajectory crosses the ±180° antimeridian; any 2D map rendering must handle the longitude wrap (3D globe rendering does not have this problem).

> ⚠️ **`snr_db` from `/live-orbit` is NOT comparable to `snr_db` from `/simulate-pass`.** It uses a different formula that omits both the receiver bandwidth term (−10·log₁₀(36 MHz) ≈ −75.6 dB) and atmospheric attenuation. Live values run roughly **75 dB higher** than pass values. **Never plot these two on a shared axis or scale.** Either label the live one distinctly (e.g. "link margin, uncalibrated") or omit it.

> ⚠️ **`rain_atten` from `/live-orbit` is synthetic**, computed as `max(0, 15 − elevation_deg × 0.1)`. It is a geometry proxy, not weather. It should be dropped from the new design or labelled explicitly as a modelled estimate. Real rain attenuation only exists inside `/simulate-pass` (via `rain_rate_mmh` + the ITU-style attenuation model).

**Polling:** current implementation polls every 5 s. Keep that order of magnitude. Camera should fly to the satellite **once** on first fix or on satellite change — not on every poll.

---

### 2.3 `POST /simulate-pass` — the primary endpoint

Runs the whole pipeline: next-pass solve → live weather fetch → live K-index fetch → XGBoost ranking → sliding-window optimisation → SHAP → optional Gemini narrative.

**Cost:** this is expensive and slow (three external HTTP calls + model inference + an LLM call). It reports its own `latency_ms`. The frontend must treat it as a deliberate, cacheable operation — never fire it on keystroke, and dedupe identical `(satellite, config)` requests across pages.

**Response:**
```
{
  pass_id: string,            // "LIVE_{satellite_name}_{first timestamp}" — display-only identifier
  latency_ms: number,         // server-side compute time, rounded to 2dp
  best_time_instance: {
    minute_offset: number,    // index into pass_data of the single best-ranked minute
    timestamp: string,        // ISO 8601 with +00:00 offset (UTC)
    rank_score: number        // unbounded real; ordinal only, NOT a probability or percentage
  },
  payload_windows: {
    telemetry_1min: Window | { error: string },
    imagery_3min:   Window | { error: string },
    sar_5min:       Window | { error: string }
  },
  pass_data: PassMinute[],
  shap_receipt: ShapReceipt
}
```

**`Window`:**
| Field | Meaning |
|---|---|
| `start_minute_offset` | integer index of window start within the pass |
| `start_timestamp` | ISO 8601 UTC of window start |
| `duration_mins` | 1, 3, or 5 |
| `window_score` | **sum** of `rank_score` over the window — comparable only between windows of the same duration |

A window is `{ error: "Pass too short for this payload size" }` when the pass has fewer minutes than the payload needs. **All three windows must be independently renderable in an unavailable state.** Window end = `start_timestamp + (duration_mins − 1)` minutes (inclusive of the start minute).

**`PassMinute`** — one entry per minute of the pass, typically 5–20 entries:

| Field | Unit / range | Source | Notes |
|---|---|---|---|
| `timestamp` | ISO 8601 UTC | skyfield | Absolute time |
| `minute_offset` | int, 0-based | derived | Relative time; use for the compact axis |
| `slant_range_km` | km | orbital geometry | Minimised at peak elevation |
| `elevation_deg` | ° | orbital geometry | ≥ 10° across the whole pass by construction |
| `rain_rate_mmh` | mm/h | Open-Meteo forecast, interpolated to 1 min | `0.0` fallback if fetch fails |
| `humidity` | % | Open-Meteo | `50.0` fallback |
| `cloud_cover` | % | Open-Meteo | `0.0` fallback |
| `f107_flux` | sfu | **constant `135.0`** | Not actually fetched live — flat across the pass; do not present as varying |
| `k_index` | 0–9 | NOAA SWPC planetary K, live | Constant across a single pass (one reading) |
| `snr_db` | dB | physics model | The ground-truth target the ranker was trained against |
| `sat_lat`, `sat_lon` | ° | skyfield | Sub-satellite point at that minute — lets the pass be drawn on the globe |
| `rain_rate_delta` | mm/h | derived (`diff`) | First-order rain change; **not a model feature** |
| `elevation_vs_range` | °/km | derived | **Not a model feature** |
| `rank_score` | unbounded real | XGBoost | The model output. Ordinal. |
| `is_best_predicted` | bool | derived | Exactly one `true` per pass |

> **Note:** `pass_data` has **no `predicted_rank` field** — that name only exists on `/simulate-test-pass`. The current simulator page defensively reads `predicted_rank ?? rank_score`. The new frontend should read `rank_score` for this endpoint and keep the two names distinct.

**`ShapReceipt`:**
```
{
  base_value: number,                   // model's expected output before any feature effect
  additive_contributions: [ {
    name: string,                       // one of the 7 model features, snake_case
    actual_value: number,               // that feature's value at the best minute (2dp)
    contribution: number                // signed SHAP value, same units as rank_score
  } ],                                  // exactly 7 entries, in fixed FEATURES order
  llm_explanation?: string              // Markdown; ABSENT if no GEMINI_API_KEY configured
}
```

The seven model features, in the exact order returned:
`slant_range_km`, `elevation_deg`, `rain_rate_mmh`, `humidity`, `cloud_cover`, `f107_flux`, `k_index`.

**Additivity invariant:** `base_value + Σ contribution ≈ rank_score` of the best minute. This is the "receipt" property and is worth showing explicitly — it is the whole XAI argument.

`llm_explanation` is Markdown in a fixed structure the backend prompts for: `**Summary**`, `**Positive Factors**` (bullets), `**Negative Factors**` (bullets), `**Conclusion**`. It may instead contain the string `"Explanation generation failed: …"`. **It must be rendered as Markdown, must be treated as untrusted model output (no raw HTML), and must be optional** — the page has to be complete and useful without it.

---

### 2.4 `POST /simulate-test-pass` — currently unused by any page

Replays a **historical** pass from the training CSV, with both the true physical optimum and the model's prediction marked. This is the model-validation data source and the plan proposes a page for it (§5.6).

**Request:** `pass_id` is a **query parameter** (not a body field), optional, digits only. Omitted → a random pass is chosen.

**Response:**
```
{
  pass_id: number,
  is_test_set: boolean,      // true = pass was in the blind 20% holdout — a credibility signal, show it
  records: [ {
    pass_id, timestamp, slant_range_km, elevation_deg,
    rain_rate_mmh, humidity, cloud_cover, f107_flux, k_index,
    fspl_db,            // free-space path loss, dB — NOT present in /simulate-pass
    l_atm_db,           // atmospheric attenuation, dB — NOT present in /simulate-pass
    snr_db,             // ground truth
    predicted_rank,     // model score (this endpoint's name for rank_score)
    is_best_actual,     // the true SNR peak
    is_best_predicted   // the model's pick
  } ]
}
```

The single most persuasive visual in the whole product lives here: **`is_best_actual` vs `is_best_predicted` on the same pass** — how close did the model get to the true physical peak, on data it never saw?

---

### 2.5 Error handling — applies to every endpoint

> ⚠️ **The backend returns HTTP 200 with an `{ "error": "..." }` body on failure.** Checking `res.ok` is not sufficient. Every response must be checked for an `error` key before use.

Known error strings and what they mean to the user:
| Error | Cause | User-facing meaning |
|---|---|---|
| `"Model not loaded. Train the AI model first."` | `sat_xai_ranker.json` missing | Backend is not provisioned — no ranking is possible at all |
| `"Could not find an upcoming pass."` | No ≥10° pass in the next ~2 days | Legitimate result, not a bug — this satellite doesn't fly over this ground station soon. Suggest changing satellite or ground station. |
| `"Training data not found. Run data pipeline first."` | CSV missing | Validation page unavailable |
| `"Pass ID not found in dataset."` | Bad `pass_id` | Invalid selection |
| network failure | backend down | Distinct from all of the above |

**Every page needs four distinct states: loading, empty/not-yet-run, error (with the specific message), and loaded.** These are functional requirements, not decoration.

---

## 3. Data honesty audit — what must NOT be carried over as-is

`frontend2.0` displays several values that are fabricated in the browser. Reproducing them in a mission-operations UI would be misleading. Each needs a decision.

| Value | Where | What it actually is | Recommendation |
|---|---|---|---|
| Bus voltage `28.1 + sin(lat+lon)·0.25` | Simulator "Satellite Health" | Trigonometric noise from coordinates | **Remove**, or gate behind an explicit "demo telemetry" label. There is no health telemetry in this system. |
| Thermal `20.3 + cos(...)·2.8` | Simulator "Satellite Health" | Same | Same |
| "AI Inference Log" lines (`> Model X-Alpha active`, `> Cloud cover high`, …) | Home page | Hardcoded static strings | **Replace** with a real log built from actual inference events (§5.5) |
| Ionospheric delay `k_index × 1.5` ns | Simulator | Invented linear scaling, no physical basis | Remove, or show raw `k_index` instead |
| Scintillation `HIGH/MED/LOW` | Simulator | Thresholded `k_index` (>4 / >2) | Acceptable if labelled as a derived band from K-index |
| Cloud-cover fallback `sin(lat×10)` | Simulator | Fake when no playback data | Show "no data" instead |
| `rain_atten` from `/live-orbit` | Home page | Backend-side geometry proxy (§2.2) | Drop or relabel |
| Timeline offsets `20% + 4%/min` | Home page | Hardcoded pixel maths; breaks for passes longer than ~17 min | **Derive the scale from actual pass length** |
| SNR status bands `>10 OPTIMAL / >0 MARGINAL / else DEGRADED` | Home page | Applied to the *uncalibrated* live SNR (§2.2) | Recompute against `/simulate-pass` SNR, or drop |

**Guidance for the new design:** anything not returned by the backend should either be removed or carry a visible marker distinguishing modelled/synthetic values from measured/computed ones. That distinction is itself a design problem worth solving well — it's the same trust story SHAP is telling.

---

## 4. Cross-cutting application state

### 4.1 Global mission configuration (shared by every page)

Today only `satelliteName` is global (React context); the ground-station config is local to the Simulator page, so the Home and Analytics pages silently use hardcoded Patiala coordinates. **The new frontend must make the whole `LinkBudgetConfig` global**, editable from one place, and reflected everywhere.

State: `satellite_name`, `lat`, `lon`, `elevation_m`, `freq_ghz`, and (newly exposed) `eirp_dbw`, `g_t_dbk`.

Requirements:
- Persisted across navigation and page reloads (localStorage or URL state).
- Changing it invalidates every cached pass result and re-triggers live orbit polling.
- Numeric inputs need validation: lat ∈ [−90, 90], lon ∈ [−180, 180], `freq_ghz` > 0, `elevation_m` ≥ 0. The current implementation coerces bad input to `0` silently.
- The active configuration must be *visible* on pages that consume it, not just on the page that edits it — a user looking at a pass needs to know which ground station it's for.

### 4.2 Shared cached resources

| Resource | Fetch policy |
|---|---|
| `/satellites` | Fetch **once** per session, cache globally. Currently fetched 4× independently, and 3 of those results are never used. |
| `/live-orbit` | Poll ~5 s while a globe is mounted; one shared subscription, not one per component |
| `/simulate-pass` | On explicit user action or config change; cache keyed by full config; expose `latency_ms` and result age |
| Model metrics (NDCG 0.9969, Kendall τ 0.9802, 1143/914/229 passes) | **Static constants today** — see §7 |

### 4.3 Application shell

Persistent across all pages, needs to carry:
- Product identity and navigation between the pages in §5.
- Active satellite selector (the typeahead from §2.1) — it is the single most-used control.
- UTC clock (current implementation ticks every 150 ms, which is wasteful; 1 s is sufficient unless sub-second display is wanted).
- Backend connectivity / degraded-state indicator, driven by real fetch outcomes and by the 2-element `/satellites` fallback — not a hardcoded "NOMINAL".
- **Remove or implement** the current "EMERGENCY SHUTDOWN" and "EXECUTE MISSION" buttons — both are non-functional and imply capabilities the system does not have.

---

## 5. Pages

Six pages. Three exist, two are linked in navigation but were never built, one is new and unlocks an unused endpoint.

---

### 5.1 `/` — Live Tracker *(exists)*

**Question it answers:** where is my satellite right now, and when is its next usable window?

**Data sources:** `POST /live-orbit` (polled ~5 s) + `POST /simulate-pass` (once per satellite/config change, for the upcoming windows).

**Content blocks:**

1. **3D globe** — dominant element.
   - Satellite marker at `current_position.{lat, lng, alt}` (alt in km → metres for most 3D engines).
   - 90-minute forward ground track from `trajectory[]`.
   - Ground station marker at the configured `lat`/`lon` — **missing today, should be added**; the whole link budget is relative to it.
   - Optional: line-of-sight indicator between the two when `elevation_deg > 0`, and the upcoming pass segment highlighted using `sat_lat`/`sat_lon` from `pass_data`.
   - Camera flies to the satellite on first fix and on satellite change only.

2. **Live readouts** from `current_position`: slant range (km), elevation angle (°, with an above/below-horizon state — this is the single clearest "can we talk to it right now" signal and it isn't shown today), altitude (km), sub-satellite lat/lon.
   - Drop or relabel `snr_db` and `rain_atten` per §2.2/§3.

3. **Next-pass timeline** — the three `payload_windows` positioned on a time axis relative to now.
   - Axis must be derived from actual pass extent, not hardcoded.
   - "Now" marker; each window labelled with type, start offset, duration, and `window_score`.
   - Windows in `{error}` state shown as unavailable with the reason.
   - Loading state while `/simulate-pass` runs (it can take seconds).

4. **Inference activity feed** — real events only (see §5.5); shared component.

**Interactions:** change satellite (shell); pan/zoom/rotate globe; click a window → deep-link into Pass Analytics (§5.2) at that window.

---

### 5.2 `/analytics` — Pass Analytics & Scheduling *(exists as `/statistics`)*

**Question it answers:** for the next pass, which minute should I transmit in, and why?

**Data source:** `POST /simulate-pass`, triggered explicitly by the user.

**Content blocks:**

1. **Trigger + pass identity** — run control, `pass_id`, satellite, ground station in effect, `latency_ms`, result timestamp/age.

2. **Pass profile chart** — time series over `pass_data`, X = `minute_offset` (or `timestamp`).
   - `elevation_deg` (°) — the dominant geometric curve, rises and falls across the pass.
   - `rain_rate_mmh` (mm/h) — the interference signal; a second, unrelated unit, so it needs its own scale.
   - Best minute (`best_time_instance.minute_offset`) marked.
   - Selected payload window shaded as a span across `[start_minute_offset, start_minute_offset + duration_mins − 1]`.
   - Should also expose `snr_db` and `rank_score` — currently the physically meaningful target (SNR) is not plotted on this page at all, which is a real gap.

3. **Payload window cards — three of them** (telemetry 1 min, imagery 3 min, SAR 5 min).
   - Each: start offset, absolute start time (UTC and local), duration, `window_score`.
   - Selectable — selection drives the shaded span in the chart above.
   - Independent unavailable state per card.
   - `window_score` must be explained as a sum over the window (comparable within a payload type, not across).

4. **SHAP explanation of the best minute.**
   - Signed per-feature contributions from `additive_contributions` — a diverging magnitude comparison, sorted by |contribution| (currently unsorted, which buries the drivers).
   - Each feature must show **both** its `contribution` and its `actual_value` — "rain rate was 0.4 mm/h, which pushed the score +0.31" is the sentence the user needs.
   - Feature names must be humanised with units (`slant_range_km` → "Slant range (km)"). Today they're truncated at the first underscore, which renders `rain_rate_mmh` and `slant_range_km` as "RAIN" and "SLANT" — lossy and ambiguous.
   - **Show the additivity receipt**: `base_value` + Σ contributions = final `rank_score`. Currently `base_value` is returned and never displayed.

5. **LLM narrative** — Markdown render of `llm_explanation`, clearly attributed as AI-generated prose derived from the SHAP values above, and entirely omitted when absent.

6. **Run metadata** — `latency_ms`, best-minute rank score, optimal start time.

**Interactions:** run analysis; select payload window; hover any minute for full feature values; copy/export the schedule (start time + duration) — a plausible real operator action currently unsupported.

---

### 5.3 `/simulator` — Pass Playback *(exists)*

**Question it answers:** how do signal quality and model confidence evolve minute-by-minute through the pass?

**Data source:** `POST /simulate-pass` (same payload as §5.2 — must share the cache), replayed client-side.

**Playback model:** step through `pass_data` at 1 real second = 1 simulated minute. Needs play/pause, restart on completion, and — currently missing — scrub-to-minute, speed control, and step forward/back.

**Content blocks:**

1. **Ground-station / link-budget configuration** — the editor for §4.1's global config (lat, lon, elevation, frequency, and ideally EIRP and G/T). Re-running analysis is an explicit action.

2. **Main time series** over the full pass, X = `timestamp`:
   - `snr_db` — true modelled SNR (dB).
   - `rank_score` — model output, **unbounded and on a completely different scale from dB**; requires its own axis. Must be labelled as ordinal, not physical.
   - `rain_rate_mmh` — mm/h.
   - Selected payload window shaded as a span (`start_timestamp` → `start_timestamp + duration_mins − 1` min).
   - Playhead at the current playback minute — **missing today**: the chart shows the whole pass while the readouts show one minute, with nothing connecting them.
   - Tooltip at any minute: time, SNR, rank, rain, slant range.

3. **Current-minute readout** driven by the playhead: timestamp, `snr_db`, `rank_score`, `rain_rate_mmh`, `slant_range_km`, `elevation_deg`, and a distinct state when `is_best_predicted` is true.

4. **Atmospheric / space-weather panel** for the current minute: `cloud_cover` (%), `humidity` (%), `k_index` (0–9), `f107_flux` (sfu — note it is constant, §2.3). Drop the invented ionospheric-delay figure (§3).

5. **Orbital position** for the current minute: `sat_lat`, `sat_lon`.

6. **Globe** showing the pass ground track from `sat_lat`/`sat_lon`, with the marker following the playhead — a much better use of the globe here than the live-position duplicate currently rendered.

7. **Inference log** accumulating one entry per replayed minute (§5.5).

**Removed:** the "Satellite Health" panel (§3) unless real telemetry is added.

---

### 5.4 `/payloads` — Payload Scheduling *(linked in nav, page does not exist)*

**Question it answers:** across payload types, what can I actually fit into this pass, and what does it cost me?

**Data source:** `payload_windows` + `pass_data` from the cached `/simulate-pass` result. No new endpoint needed.

**Content:**

1. **Payload type definitions** — telemetry (1 min), imagery dump (3 min), full SAR (5 min). These durations are fixed by the backend; the UI should present them as a catalogue with what each represents.

2. **Comparative window table**: per payload type — start offset, absolute start time, duration, `window_score`, mean rank across the window (derivable from `pass_data`), availability.

3. **Overlap and conflict view** — the three optimal windows frequently overlap in time; only one transmission can occur at a time. Showing them on a shared time axis makes the scheduling trade-off visible. **This is the main thing the current UI never surfaces.**

4. **Per-window quality detail** — for a selected window, the constituent minutes with their `rank_score`, `snr_db`, and `elevation_deg`, so a user can see whether a window is uniformly good or carried by one strong minute.

5. **Feasibility annotation** — windows rejected for pass length, with the pass's actual duration stated.

**Note for the designer:** `window_score` is a *sum*, so a 5-minute window will almost always out-score a 1-minute one. Comparing raw scores across payload types is meaningless; a per-minute average must be offered alongside it, or the comparison must be visually scoped within payload type.

---

### 5.5 `/ai-logs` — Inference & Explainability History *(linked in nav, page does not exist)*

**Question it answers:** what has the model been asked, what did it decide, and how confident/consistent is it over time?

**Data source:** client-accumulated history of `/simulate-pass` responses. Requires **no backend change** but does require a client-side store (session-scoped is acceptable; localStorage is better).

**Per inference record, retain:** timestamp of the run, satellite, full ground-station config, `pass_id`, `latency_ms`, `best_time_instance`, all three `payload_windows`, the full `shap_receipt`, and whether an LLM explanation was produced.

**Content:**

1. **Inference history list** — reverse-chronological, filterable by satellite, each entry summarising decision + latency.
2. **Detail view** — the full SHAP receipt and narrative for any past run, reusing the §5.2 explanation component.
3. **Cross-run feature-influence summary** — how often and how strongly each of the seven features drives decisions across the session. This is genuinely new insight the product currently cannot offer.
4. **Latency trend** — `latency_ms` over runs; an operational health signal.
5. **Real-time event stream** — the shared feed used on §5.1 and §5.3. Events are real occurrences only: request issued, pass found/not found, N minutes scored, best minute selected with score, windows computed, SHAP computed, LLM explanation received/failed/skipped, errors with the backend's message.

---

### 5.6 `/validation` — Model Validation *(new; unlocks `/simulate-test-pass`)*

**Question it answers:** why should I trust this model?

**Data sources:** `POST /simulate-test-pass` (unused today) + the published evaluation metrics.

**Content:**

1. **Headline metrics** — NDCG 0.9969, Kendall τ 0.9802, over 1143 passes (914 train / 229 blind test). Each needs a plain-language gloss: NDCG = "did it put the genuinely best minutes at the top"; Kendall τ = "did it sort the entire pass correctly, not just the peak". (Sourcing: §7.)

2. **Historical pass replay** — for a fetched pass, plot `snr_db` (ground truth) against `predicted_rank` (model) over `timestamp`, with **`is_best_actual` and `is_best_predicted` both marked**. The gap between those two markers is the model's error, in minutes, made concrete.

3. **Blind-test badge** — `is_test_set` prominently displayed. A correct prediction on held-out data is a fundamentally different claim from one on training data.

4. **Loss decomposition** — this endpoint uniquely returns `fspl_db` and `l_atm_db`, letting the link budget be broken into free-space loss vs atmospheric loss. Not available anywhere else in the API.

5. **Pass selector** — random draw plus direct `pass_id` entry; show whether the requested pass was found.

6. **Feature reference** — the seven model inputs, their units, ranges, and role, plus the explicit statement that `rain_rate_delta` and `elevation_vs_range` are computed but **not** fed to the model.

---

## 6. Shared components (data-defined, presentation-free)

| Component | Input | Responsibility |
|---|---|---|
| Satellite selector | `/satellites` list, current selection | Typeahead over ~10k names; commit on click/Enter/blur |
| Ground-station config editor | global `LinkBudgetConfig` | Validated numeric entry; explicit apply |
| Globe view | position, ground track, GS location, optional highlighted segment | 3D spatial rendering; SSR-safe |
| Pass time-series chart | `pass_data` + series selection + optional window span + optional playhead | Multi-unit time series with independent scales |
| SHAP explanation | `shap_receipt` | Signed contributions, actual values, additivity receipt, optional Markdown narrative |
| Payload window card | one `Window` + payload metadata | Availability, timing, score, selection |
| Async state wrapper | request status | Loading / empty / error-with-message / loaded — used on every data surface |
| Event feed | inference event store | Append-only real event log |
| Value provenance marker | any displayed value | Distinguishes measured vs modelled vs synthetic (§3) |

---

## 7. Backend gaps the frontend should not paper over

Ordered by impact. All are optional for a frontend-only rebuild, but each removes a hardcoded value or an unnecessary round trip.

1. **Metrics endpoint.** NDCG/Kendall/split counts live in `backend/evaluation_report.txt` and would be hardcoded in the frontend. A `GET /model-info` returning metrics, feature list, training date, and model version would make §5.6 honest and self-updating.
2. **Paginated/searchable `/satellites`.** Shipping 10k+ strings on every page load to filter client-side is wasteful. A `?q=` query parameter fixes it.
3. **Consistent error contract.** HTTP 200 + `{error}` forces every caller to special-case (§2.5). Proper status codes would simplify all client code.
4. **`/simulate-pass` is monolithic.** Physics + ranking + SHAP + a Gemini call in one blocking request. Splitting the LLM narrative into a separate follow-up call would let the page render the decision immediately and stream the prose after.
5. **Unified SNR.** `/live-orbit` and `/simulate-pass` disagree by ~75 dB (§2.2). Until fixed, the frontend must keep them visibly separate.
6. **`f107_flux` is hardcoded** to 135.0 despite being a model feature and being presented as live space weather.
7. **Multi-pass forecast.** Only the *next* pass is available. A "next N passes" endpoint would enable genuine scheduling rather than single-window optimisation — the most valuable product extension available.

---

## 8. Technology recommendations

Recommended, not mandated — but the globe and the data layer have real constraints.

**Keep:**
- **Next.js (App Router) + TypeScript + React** — current stack, no reason to change.
- **CesiumJS + Resium** for the globe. Genuinely the right call here: real WGS84 geodesy, correct altitude handling, no antimeridian problems, and the Cesium assets are already vendored in `public/cesium`. Requirements: dynamic import with `ssr: false`, `window.CESIUM_BASE_URL = '/cesium'` set before Cesium loads, and `next.config.ts` configured to copy Cesium assets (the current config is empty, which is why assets were committed manually).
  - ⚠️ The current globe calls `createGooglePhotorealistic3DTileset()` and disables the base globe. That requires a Google Maps Platform key routed through Cesium ion, streams heavy 3D tiles, and **fails to a blank scene** when unavailable. For a satellite tracker at 700 km altitude, photorealistic city tiles add cost and load time for no analytical value. Recommend imagery-based rendering with photorealistic tiles as an opt-in, and always provide a working fallback.
  - Country borders currently load from a **third-party GitHub raw URL at runtime** — an uncontrolled external dependency on the render path. Vendor that GeoJSON locally.
  - `react-globe.gl` / `three-globe` (already in `package.json`, unused) is a lighter alternative if the photoreal/geodetic fidelity isn't needed. Don't ship both.
- **Recharts** is adequate. `visx` or `ECharts` are reasonable swaps if the timeline/playhead interactions get demanding — the pass charts need dual independent scales, reference spans, reference lines, and a synchronised playhead, which is the upper end of Recharts' comfort zone.
- **react-markdown** for `llm_explanation`, with raw HTML disabled.

**Add:**
- **TanStack Query** (or equivalent) — solves the caching, deduplication, polling, and loading/error-state requirements that are hand-rolled and inconsistent today. High value for this specific API shape.
- **Zod** — validate API responses at the boundary. The backend returns loosely-typed pandas-derived dicts, and the current code is full of `any` and optional-chaining defence.
- **A typed API client module** — one file, one base URL from env, one error-shape check, exported response types.
- **URL-encoded state** for satellite + config, so a specific analysis is shareable and reload-safe.

**Drop:**
- `@react-three/fiber`, `@react-three/drei`, `three`, `three-globe`, `react-globe.gl` — installed but unused alongside Cesium. Pick one globe stack.
- `lucide-react` if the new design system supplies its own icons.

---

## 9. Suggested build order

1. API client + Zod schemas + typed responses + error handling (§2). Everything else depends on this.
2. Global config store + satellite selector + app shell (§4).
3. `/analytics` (§5.2) — highest information density, exercises the entire `/simulate-pass` contract, and the SHAP component it produces is reused by two other pages.
4. `/` Live Tracker (§5.1) — introduces the globe and the live-orbit polling loop.
5. `/simulator` (§5.3) — reuses the §5.2 data with playback on top.
6. `/payloads` (§5.4) — pure derivation from already-cached data; no new integration.
7. `/ai-logs` (§5.5) — needs the inference history store, which by then has real events to record.
8. `/validation` (§5.6) — new endpoint integration; independent of the rest.

**Definition of done for each page:** all four async states handled (§2.5), no hardcoded backend URL, no fabricated data without a provenance marker (§3), units labelled on every numeric readout, and UTC vs local time made unambiguous everywhere (the backend speaks UTC exclusively).
