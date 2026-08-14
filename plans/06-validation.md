# Page 06 Plan: Model Validation

Route: `/validation`

Status: planning only

References:

- `design.md` — visual system, density, motion, responsive, and accessibility rules.
- Frontend rebuild specification — authoritative product and data contract.
- `backend/main.py` — current `POST /simulate-test-pass` implementation.
- `backend/evaluation_report.txt` — current published model-level metrics.
- `backend/historical_training_data.csv` — historical pass fields and present dataset ranges.
- Existing operational routes — shared navbar, mission context, API, schema, chart, and async-state patterns.

## 1. Why this page comes next

The current operational pages answer these questions:

- Tracker: **Where is the satellite now?**
- Analytics: **Which minute should I use, and why?**
- Simulator: **How does the calculated pass evolve?**
- Payloads: **Which payload window should I prioritize?**
- AI Logs: **What did the model calculate in previous runs?**

The remaining operator question is:

> Why should I trust the ranking model when the outcome matters?

`/validation` is therefore the sixth and final operational page in the supplied rebuild specification. It must compare model output with real historical outcomes, distinguish blind-test evidence from training evidence, expose the physical loss terms behind the pass, and explain the published evaluation metrics without turning them into marketing claims.

This page is not another live forecast or another Analytics view. Its primary object is a historical replay with two independently identifiable events:

- the minute with the highest measured historical SNR;
- the minute the ranking model placed first.

The interface succeeds when a user can see whether those moments agree, quantify the difference when they do not, and understand the scope of the evidence.

## 2. Remaining page count

The authoritative specification defines six operational product routes:

| Page | Route | Current status |
| --- | --- | --- |
| 01 | `/analytics` | Implemented |
| 02 | `/tracker` | Implemented |
| 03 | `/simulator` | Implemented |
| 04 | `/payloads` | Implemented |
| 05 | `/ai-logs` | Implemented |
| 06 | `/validation` | Remaining |

After Page 06 is implemented, **zero operational pages remain** in this rebuild specification.

The public landing page at `/` already exists and is not counted as one of these six operational pages. Future authentication, account, settings, admin, or campaign-planning routes would be new scope rather than unfinished pages from this specification.

## 3. Product decisions fixed by this plan

1. The route is `/validation` and uses the shared global navbar and operational page shell.
2. The page calls the currently unused `POST /simulate-test-pass` endpoint.
3. Historical replay is explicit: the page does not automatically draw another random pass every time it mounts or regains focus.
4. The default action requests a random pass from the backend's deterministic blind-test split.
5. A user may enter a numeric `pass_id` directly; the returned `is_test_set` value always determines whether it is labelled blind test or training data.
6. The UI never assumes a manually entered pass belongs to the blind test set.
7. The backend's measured `snr_db` selects the actual best minute.
8. The backend's `predicted_rank` selects the model's predicted best minute.
9. `predicted_rank` and `snr_db` have different units and scales. They must not be drawn as if they share one y-axis.
10. The primary comparison is the temporal error between the two best-minute markers, expressed in sampled minutes and elapsed time.
11. A zero-minute error means the model chose the same sampled minute as the historical optimum. It does not mean the entire pass ranking is perfect.
12. Published NDCG and Kendall tau are model-level blind-test metrics, not metrics computed from the currently displayed pass.
13. The published metrics are static frontend constants until a backend `/model-info` endpoint exists. Their source and limitations must be visible.
14. NDCG 0.9969 is explained as top-of-ranking quality; Kendall tau 0.9802 is explained as whole-order agreement.
15. The counts 1,143 total, 914 train, and 229 blind test describe the current historical dataset split.
16. `fspl_db` and `l_atm_db` are displayed as distinct link-loss components and never summed client-side into an invented end-to-end budget claim.
17. The seven model inputs are shown separately from the two computed-but-unused interaction fields.
18. The feature reference uses the ranges found in the current historical dataset and labels them `Observed in current dataset`, not universal physical limits.
19. No confidence percentage, probability of success, precision, recall, or accuracy is invented.
20. No mission configuration is required to replay historical data; the global mission bar must not imply that its satellite/config controls this endpoint.
21. Validation requests are not written into live inference history unless the history model gains an explicit `validation` run type. They are a different workflow from `/simulate-pass`.
22. No polling, SSE stream, interval, or background refetch is needed. A historical replay is an immutable user-triggered request.

## 4. Scope

### Included

- New `/validation` route and route metadata.
- `Validation` entry in desktop and mobile operational navigation.
- Compact trust-focused heading and model-evidence source note.
- Published blind-test metric cards with plain-language explanations.
- Random blind-test replay action.
- Direct numeric pass ID entry.
- Found/not-found feedback for a requested ID.
- Prominent `Blind test` or `Training data` badge from `is_test_set`.
- Actual-best versus predicted-best summary.
- Temporal error derivation and exact-match state.
- Historical pass chart using real timestamps, `snr_db`, and `predicted_rank`.
- Distinct markers for `is_best_actual` and `is_best_predicted`.
- Loss-decomposition chart/table using `fspl_db` and `l_atm_db`.
- Per-minute evidence table.
- Seven-input feature reference with units, observed ranges, and roles.
- Explicit unused-feature note for `rain_rate_delta` and `elevation_vs_range`.
- Empty, loading, refreshing, invalid-input, not-found, backend-offline, malformed-response, and ready states.
- Keyboard, reduced-motion, screen-reader, and responsive behavior.

### Excluded

- Retraining or tuning the model.
- Editing the train/test split.
- Uploading a new dataset.
- Running a full evaluation over all 229 blind-test passes in the browser.
- Recomputing NDCG or Kendall tau from one displayed pass.
- Presenting static evaluation metrics as live values.
- Claiming a manually entered training pass is independent validation.
- Mission scheduling, payload selection, live orbit tracking, or Cesium.
- SHAP analysis; that remains on Analytics and AI Logs.
- A new charting dependency; Recharts is already installed.
- A WebSocket or SSE connection for immutable historical rows.
- Exporting raw training data in the first implementation.
- Adding a `/model-info` backend endpoint in this page implementation.
- Fabricating model version, training date, dataset provenance, or confidence intervals that the backend does not provide.

## 5. Route and application-shell plan

### 5.1 Route map after Page 06

| Route | Purpose |
| --- | --- |
| `/` | Public landing page |
| `/tracker` | Live orbit and contact state |
| `/analytics` | Pass decision and explanation |
| `/simulator` | Minute-by-minute pass playback |
| `/payloads` | Payload-window scheduling |
| `/ai-logs` | Local inference and explainability history |
| `/validation` | Historical ground-truth comparison and model evidence |

### 5.2 Navbar behavior

- Add `Validation` to both shared operational navigation collections.
- Treat `/validation` as an operational route for active-state and absolute landing anchors.
- Replace the current pathname ternary chain with a pathname-to-key map while touching this area; Page 06 should not add another nested ternary.
- Preserve the mathematically centered navigation capsule and existing fixed height.
- Preserve every operational link in the mobile menu.
- At compressed desktop widths, switch to the mobile structure before links overlap.
- Do not reduce text below the design-system minimum to force one more link into the capsule.
- Use `aria-current="page"` for Validation when active.

### 5.3 Operational context bar

The historical validation endpoint is independent of the current satellite and ground-station configuration. Reusing the mission bar unchanged could falsely imply causality.

Preferred implementation:

- Keep the fixed global navbar.
- Below it, render a compact validation context strip using the same height, border, gutters, and visual grammar as `MissionContextBar`.
- Content: `Historical model evaluation`, model type `XGBoost ranker`, current dataset size, and backend status.
- Do not show `Edit mission` inside this route's context strip.
- If reusing `MissionContextBar` is structurally mandatory, add an explicit label: `Mission settings do not affect historical validation`, and visually de-emphasize the config values.

This avoids a silent product error while retaining shell consistency.

## 6. Design direction from `design.md`

### 6.1 Page character

The page should feel like an evidence workbench, not a promotional dashboard. Use compact hierarchy, strong labels, aligned numerics, restrained orange emphasis, and ample—but not empty—breathing room.

The dominant content should be the historical comparison chart. Metric cards support it; they do not become a giant hero row.

### 6.2 Visual hierarchy

1. Fixed global navbar.
2. Historical-validation context strip.
3. Compact heading, pass selector, and evidence-source note.
4. Current replay verdict.
5. Historical truth versus model ranking chart.
6. Published model-level metrics.
7. Loss decomposition.
8. Feature reference and minute evidence.
9. Compact operational footer.

Recommended heading:

- Eyebrow: `MODEL VALIDATION`
- `h1`: `Compare prediction with truth.`
- Supporting copy: `Replay a historical pass, compare the model's top-ranked minute with measured SNR, and inspect the evidence behind the result.`

Avoid the landing page's multi-line display size. The heading should not consume most of the first viewport.

### 6.3 Layout

Desktop, `>= 1180px`:

- Heading/selector: `minmax(0, 1fr) minmax(360px, 0.7fr)`.
- Verdict strip: four compact evidence cells.
- Main comparison: `minmax(0, 1.7fr) minmax(300px, 0.65fr)`.
- Left: dual-axis historical chart.
- Right: selected pass, split badge, best-minute comparison, and legend.
- Published metrics: three equal cards or one wide evidence band.
- Loss decomposition: chart and explanation in a `1.4fr / 0.6fr` grid.
- Feature reference and minute table use the full page width.

Tablet, `768–1179px`:

- Heading and selector stack or use a balanced two-column layout only while both remain readable.
- Chart spans full width.
- Replay summary moves below the chart.
- Published metrics use a two-column wrap, with dataset split spanning the second row.
- Loss chart and explanation stack.

Mobile, `< 768px`:

- All sections stack.
- Pass ID input and both actions remain at least `44px` tall.
- Published metrics become full-width cards.
- Chart uses a locally scrollable plot viewport only if necessary; the page must never horizontally scroll.
- Per-minute table becomes labelled evidence cards or a locally scrollable semantic table with a visible affordance.
- The first viewport contains the heading, selector, and either the empty-state explanation or current replay verdict—never a large blank region.

### 6.4 Surfaces and color

- Canvas: existing near-black operational background.
- Surfaces: approved black/glass layers and borders from `design.md`.
- Orange: predicted model choice, primary action, active selection, focus.
- Cyan or cool blue: measured historical SNR/actual best marker, because it must be perceptually distinct from the orange model series while remaining compatible with the dark-orange brand.
- Green: exact top-minute agreement and blind-test badge.
- Amber: non-zero timing error, training-data caution, stale static metric source.
- Red: request/schema failure only.
- Grey: secondary grid, inactive reference, and computed-but-unused features.
- Never communicate split type or match quality by color alone.

### 6.5 Typography

- Poppins remains global.
- Page `h1`: `clamp(2rem, 4vw, 4rem)`.
- Section headings: `clamp(1.25rem, 2vw, 1.9rem)`.
- Primary evidence numbers: `clamp(1.7rem, 3vw, 3rem)` with tabular numerals.
- Card labels and body copy: at least `0.92rem`.
- Chart labels: at least `0.78rem`; never reduce them merely to fit more ticks.
- Mathematical labels retain correct symbols: `NDCG`, `Kendall τ`, `dB`, `km`, `%`, `mm/h`.
- Use sentence case and concise definitions.

### 6.6 Motion

- Use the established section-level scroll reveal, not character animations.
- Chart series may draw once over `450–650ms` after a successful user-triggered request.
- Best-minute markers fade/scale in after their corresponding line, without bouncing.
- Verdict values may count/fade only on the initial result transition; do not loop.
- Hover lift is limited to `2px` on interactive metric/reference cards.
- No continuous glowing, pulsing, ray, or auto-scrolling decoration.
- Do not animate marker positions; their position encodes real time.
- Honor `prefers-reduced-motion` by rendering the final chart and states immediately.

## 7. Page information architecture

```text
Global Navbar
Historical Validation Context Strip

Compact heading                         Historical pass selector
Evidence source / static metric note    Random blind-test | direct pass ID

Replay verdict
  Pass ID | split | top-minute error | agreement state

Primary validation workspace
  Historical truth vs model ranking chart
  Replay summary and exact marker values

Published blind-test evidence
  NDCG | Kendall tau | dataset split

Physical loss decomposition
  FSPL and atmospheric loss over time
  Selected-minute loss details

Model feature reference
  Seven used inputs
  Two computed but unused interactions

Per-minute evidence table
Operational footer / source notes
```

## 8. Detailed page blocks

### 8.1 Compact heading and evidence source

Left side:

- Eyebrow, `h1`, and one supporting sentence.
- Source label: `Historical dataset · 1,143 passes · minute-sampled`.
- Notice: `Published evaluation metrics are read from the current repository report; they are not served live by the API.`

Right side:

- Historical pass selector card.
- Keep this within the natural heading height; it must not create a large empty hero.

### 8.2 Historical pass selector

Controls:

- Numeric pass ID input.
- Primary action: `Replay pass` when a valid ID is entered.
- Secondary action: `Draw random blind-test pass`.
- Small helper: `Current dataset IDs are numeric. A random draw comes from the backend's fixed blind-test split.`

Behavior:

- Empty input plus `Replay pass` is invalid; focus the field and show concise inline feedback.
- Accept only positive base-10 integers.
- Do not coerce `12.5`, `1e3`, negative values, whitespace-only strings, or mixed text.
- Pressing Enter submits the direct ID.
- Random action clears the input's error but may keep its draft value.
- Disable duplicate submissions while the same request is pending.
- Changing the draft field does not erase the last successful replay.
- The browser URL may update to `?pass_id=<id>` after success for shareability.
- A URL pass ID may be loaded only through an explicit initial request decision defined during implementation. Preferred: show it as a prefilled draft and require `Replay pass`, avoiding an expensive or surprising mount request.

Endpoint calls:

```http
POST /simulate-test-pass
POST /simulate-test-pass?pass_id=123
```

The current FastAPI function defines `pass_id` as a query parameter, not a JSON body. The client must match this exactly.

### 8.3 Replay verdict strip

After a valid result, show four aligned cells:

1. `Pass` — returned `pass_id`.
2. `Evidence split` — `Blind test` or `Training data` from `is_test_set`.
3. `Top-minute error` — absolute sampled-minute difference and elapsed duration.
4. `Top choice` — `Exact match` or `Different minute`.

Rules:

- `Blind test` uses green plus a check icon and the text `Held out from training`.
- `Training data` uses amber plus an info icon and the text `Seen during model fitting; not independent evidence`.
- An exact match is an important result but not proof of perfect whole-pass ordering.
- A non-zero error is not labelled failure without a product threshold supplied by the backend/specification.
- If timestamps are irregular, show both sampled-index difference and real elapsed-time difference.
- If best markers are missing or duplicated, render an integrity error instead of selecting an arbitrary row.

### 8.4 Best-minute comparison panel

This compact panel accompanies the main chart.

Actual best:

- Label: `Measured optimum`.
- Timestamp in UTC.
- Historical `snr_db`.
- Sample index within the displayed pass.
- Cool-blue marker/icon.

Predicted best:

- Label: `Model's top rank`.
- Timestamp in UTC.
- `predicted_rank` score.
- Historical SNR at that same predicted minute.
- Orange marker/icon.

Comparison:

- Direction: model selected earlier, later, or the same minute.
- Sample difference.
- Elapsed-time difference.
- SNR opportunity gap:

```text
actualBestSnr - snrAtPredictedBest
```

Label this `Measured SNR below pass optimum`, not `model error in dB`, because the ranking score itself is not measured in dB.

### 8.5 Primary historical comparison chart

The chart uses the full ordered `records` array.

#### Series

- `snr_db`: measured historical truth, cool-blue solid line, left y-axis labelled `Measured SNR (dB)`.
- `predicted_rank`: model ranking score, orange solid line, right y-axis labelled `Model rank score`.
- Actual-best marker from `is_best_actual`.
- Predicted-best marker from `is_best_predicted`.

#### Axis rules

- X-axis is timestamp, displayed in UTC.
- Preserve chronological order after defensive sorting.
- Use separate y-axes because rank score and SNR are not commensurate.
- Avoid normalized overlays in the first version; dual axes retain actual values.
- Grid lines are subtle and horizontal.
- Do not truncate the domain in a way that exaggerates small changes without showing the numeric domain.

#### Interaction

- Hover/focus tooltip shows timestamp, measured SNR, model rank, elevation, range, rain, FSPL, atmospheric loss, and marker status.
- Keyboard-accessible previous/next sample controls update a persistent selected-minute detail; the tooltip must not be the only way to inspect values.
- Clicking a point pins it in the side panel until another point is selected.
- Best-marker buttons jump the pinned selection to actual or predicted optimum.
- Legend lets users visually de-emphasize a series but never hides marker labels without an accessible state update.

#### Honest explanatory copy

Place below the plot:

> The two lines use separate scales. Measured SNR identifies the historical optimum; model rank represents the ordering produced by the ranker.

### 8.6 Published model-level metrics

Render three evidence cards:

#### NDCG

- Value: `0.9969`.
- Scope: `Average on 229 unseen passes`.
- Plain-language gloss: `Did the model put the genuinely strongest minutes near the top?`
- Technical expansion available via tooltip/disclosure: `Normalized Discounted Cumulative Gain; 1.0 is ideal.`

#### Kendall tau

- Value: `0.9802`.
- Scope: `Average on 229 unseen passes`.
- Plain-language gloss: `Did the model sort the full pass in nearly the same order as measured quality?`
- Technical expansion: `Rank-order agreement; 1.0 is perfect agreement.`

#### Dataset split

- Total: `1,143 passes`.
- Training: `914 (80%)`.
- Blind test: `229 (20%)`.
- Show a proportional bar with text labels, not color alone.

Source treatment:

- Badge: `Published repository evaluation`.
- Source file: `backend/evaluation_report.txt`.
- Warning icon/help text: `Static until the backend exposes model metadata.`
- Do not animate these figures as if they were changing live.
- Do not call either rank metric `accuracy`.

### 8.7 Physical loss decomposition

This section uses fields unique to the historical endpoint.

Chart:

- `fspl_db`: free-space path loss.
- `l_atm_db`: modeled atmospheric loss.
- Shared timestamp x-axis.
- Separate or carefully labelled y-axes because FSPL is roughly 171–182 dB in the present dataset while atmospheric loss is roughly 0.08–13.55 dB.
- Prefer two vertically aligned small-multiple charts over a misleading stacked-area plot.
- A shared selected-time cursor keeps both physical terms aligned.

Selected-minute evidence:

- Range and elevation.
- FSPL.
- Atmospheric loss.
- Rain rate, humidity, and cloud cover.
- Measured SNR.
- Whether the minute is actual best, predicted best, both, or neither.

Copy:

- `Free-space loss grows primarily with distance and frequency.`
- `Atmospheric loss reflects modeled weather/atmospheric attenuation in this historical row.`
- Do not claim the two values alone form the complete link budget.

### 8.8 Feature reference

Show the seven inputs in the backend's exact `FEATURES` order:

| Feature | UI label | Unit | Current observed range | Role |
| --- | --- | --- | --- | --- |
| `slant_range_km` | Slant range | km | 699.47–2,565.24 | Geometry/distance between station and spacecraft |
| `elevation_deg` | Elevation | degrees | 5.00–88.84 | Look angle above the horizon |
| `rain_rate_mmh` | Rain rate | mm/h | 0.00–10.40 | Weather attenuation condition |
| `humidity` | Relative humidity | % | 12.00–100.00 | Atmospheric moisture condition |
| `cloud_cover` | Cloud cover | % | 0.00–100.00 | Atmospheric/cloud condition |
| `f107_flux` | F10.7 solar flux | sfu | 135.00 in current dataset | Solar activity proxy |
| `k_index` | K-index | index | 2.00 in current dataset | Geomagnetic activity proxy |

Each card/row includes:

- Human-readable label.
- Backend field name.
- Value at the currently pinned minute.
- Unit.
- Observed dataset range.
- One-sentence role.

Dataset-range rules:

- Label the ranges `Observed in repository dataset`.
- Do not imply fixed model validation constraints.
- The constant current ranges for `f107_flux` and `k_index` must remain visible; do not widen them to look more interesting.
- Prefer moving these values to a typed metadata module with source comments rather than scattering literals through components.

Computed but not model inputs:

- `rain_rate_delta` — change in rain rate between adjacent runtime samples.
- `elevation_vs_range` — elevation divided by slant range.

These receive a separate muted panel:

> Computed for runtime inspection, but not included in the ranker's seven-feature input matrix.

Do not place them in the seven-input grid.

### 8.9 Per-minute evidence table

Desktop columns:

| Column | Source |
| --- | --- |
| Time UTC | `timestamp` |
| Measured SNR | `snr_db` |
| Model rank | `predicted_rank` |
| Range | `slant_range_km` |
| Elevation | `elevation_deg` |
| Rain | `rain_rate_mmh` |
| FSPL | `fspl_db` |
| Atmospheric loss | `l_atm_db` |
| Marker | actual / predicted / both / neither |

Rules:

- Default sort is chronological.
- Optional sort must never alter chart chronology.
- The actual and predicted rows receive clear badges.
- If both flags are true, show one `Actual + predicted` badge rather than overlapping labels.
- Selecting a row pins the same minute in both chart sections.
- Numeric formatting is consistent and preserves enough precision to compare adjacent samples.
- Pagination is unnecessary for current pass sizes unless measured data proves otherwise; prefer a locally scrollable table with a sticky header and virtualize only if needed.
- On mobile, use a compact card/list representation or a locally scrollable semantic table.

### 8.10 Empty state

Before a request:

- Show a compact illustration made with CSS/data primitives, not a decorative random image.
- Explain the two available paths: random blind-test draw or direct pass lookup.
- Keep published model metrics visible because they do not depend on a selected replay.
- Do not render a fake chart or placeholder pass values.

### 8.11 Footer/source notes

Include:

- Historical endpoint source.
- Metric report source.
- `All times UTC`.
- `Displayed feature ranges are observed in the current repository dataset.`
- Link to Analytics for a current mission calculation.
- Link to AI Logs for previous live inference receipts.

## 9. API contract and runtime validation

### 9.1 Endpoint

```http
POST /simulate-test-pass
POST /simulate-test-pass?pass_id=<positive integer>
```

There is no JSON request body.

Current response:

```ts
type HistoricalPassRecord = {
  pass_id: number;
  timestamp: string;
  slant_range_km: number;
  elevation_deg: number;
  rain_rate_mmh: number;
  humidity: number;
  cloud_cover: number;
  f107_flux: number;
  k_index: number;
  fspl_db: number;
  l_atm_db: number;
  snr_db: number;
  predicted_rank: number;
  is_best_actual: boolean;
  is_best_predicted: boolean;
};

type SimulateTestPassResponse = {
  pass_id: number;
  is_test_set: boolean;
  records: HistoricalPassRecord[];
};
```

Backend errors currently arrive as HTTP-200 JSON objects such as:

```json
{ "error": "Pass ID not found in dataset." }
```

The shared request helper already checks `ErrorResponseSchema` before `response.ok`, so the new client should reuse it rather than calling `fetch` directly.

### 9.2 Types and schemas

Add to `frontend/src/lib/api/types.ts`:

- `HistoricalPassRecord`.
- `SimulateTestPassResponse`.

Add to `frontend/src/lib/api/schemas.ts`:

- `HistoricalPassRecordSchema` with finite numeric fields.
- `SimulateTestPassResponseSchema`.
- `records` must contain at least one row.
- `pass_id` must be a positive integer.

Schema parsing validates shape. Pure derivations validate cross-row integrity:

- all record pass IDs match the response pass ID;
- timestamps parse and are unique;
- exactly one actual-best marker;
- exactly one predicted-best marker when a model is loaded;
- required numeric values are finite;
- chronological sorting does not silently drop rows.

The current backend returns all-zero `predicted_rank` when the ranker is unavailable, then no predicted-best marker. Treat this as `Model unavailable for this replay`, not as a valid zero-score prediction.

### 9.3 API client

Add a shared function:

```ts
simulateTestPass(passId?: number, signal?: AbortSignal): Promise<SimulateTestPassResponse>
```

Behavior:

- Validate the optional ID before URL construction.
- Build the query with `URLSearchParams`.
- Call `request()` using `POST` and no body.
- Parse through `SimulateTestPassResponseSchema`.
- Do not call `beginInferenceRun`; historical validation is not the same record type as a live pass inference.
- Preserve `AbortSignal` support.

### 9.4 Query and cache policy

Use TanStack Query with explicit execution.

Recommended query identity:

```ts
["simulate-test-pass", requestedPassId ?? "random", requestNonce]
```

However, a random request cannot safely reuse a permanent `"random"` cache key when the user asks for another draw. Preferred orchestration:

- Direct pass lookup: query key `['simulate-test-pass', 'id', passId]`; cache by ID.
- Random draw: mutation or imperative query fetch; after success, seed/update the direct ID cache using the returned pass ID.
- Keep last successful result visible during another draw.
- Disable `refetchOnWindowFocus`, `refetchOnReconnect`, and polling.
- Use a long `staleTime` because historical records are immutable for the running backend dataset.
- Cancel superseded direct-ID requests.
- Never let a slower prior request overwrite the newest user selection.

### 9.5 Static metrics module

Create a typed module such as:

```text
frontend/src/lib/validation/model-metrics.ts
```

It contains:

- NDCG `0.9969`.
- Kendall tau `0.9802`.
- Total passes `1143`.
- Training passes `914`.
- Blind-test passes `229`.
- Source label/path.
- Plain-language glosses.

Add a code comment that these constants must be replaced when `/model-info` exists. Keep them out of component JSX to make the gap obvious and testable.

## 10. Pure derivations

Create `frontend/src/lib/validation/derivations.ts`.

### 10.1 Chronological normalization

- Parse timestamps once.
- Sort a defensive copy ascending.
- Preserve the raw record for traceability.
- Generate stable sample indices after sorting.
- Reject duplicate or invalid timestamps with a readable integrity error.

### 10.2 Marker extraction

```text
actualBest = exactly one record where is_best_actual
predictedBest = exactly one record where is_best_predicted
```

Do not replace missing markers with `max()` in the frontend. The point of the page is to validate the endpoint's explicit result; silently repairing it would hide backend defects.

### 10.3 Timing difference

```text
sampleDelta = predictedIndex - actualIndex
absoluteSampleDelta = abs(sampleDelta)
elapsedMs = predictedTimestamp - actualTimestamp
absoluteElapsedMs = abs(elapsedMs)
direction = earlier | exact | later
```

Use `sampled minutes` when converting index difference only if every adjacent timestamp interval is exactly one minute. Otherwise show `samples` plus the real elapsed duration.

### 10.4 SNR opportunity gap

```text
snrGapDb = actualBest.snr_db - predictedBest.snr_db
```

- Values near floating-point zero display as `0.00 dB` using formatting only; do not mutate data.
- A negative result indicates inconsistent backend flags and should trigger an integrity warning because actual best should be the maximum SNR.

### 10.5 Split message

```text
is_test_set === true
  => held-out evidence
  => training-set replay, not independent validation
```

No inference from pass ID ranges is allowed.

### 10.6 Selected-minute view model

Normalize one pinned row into formatted values shared by:

- primary chart tooltip/detail;
- loss section;
- feature cards;
- evidence table selection.

This prevents inconsistent rounding and selected-time state across sections.

## 11. State model

Recommended state:

```ts
type ValidationRequest =
  | { kind: "random" }
  | { kind: "pass-id"; passId: number };

type ValidationViewState = {
  draftPassId: string;
  activeRequest: ValidationRequest | null;
  displayedPassId: number | null;
  selectedTimestamp: string | null;
};
```

Async states:

| State | Condition | UI behavior |
| --- | --- | --- |
| `empty` | No successful replay and no request | Selector + explanation; published metrics remain visible |
| `loading-initial` | First request pending | Preserve chart footprint with compact skeleton |
| `ready-blind` | Valid result and `is_test_set` | Full workspace with blind-test badge |
| `ready-training` | Valid result and not test set | Full workspace with training-data caution |
| `refreshing` | New request pending with prior result | Keep prior result visible and mark selector busy |
| `invalid-input` | Draft is not a positive integer | Inline input error; no request |
| `not-found` | Backend returns pass-not-found error | Keep prior result if present; show requested ID |
| `model-unavailable` | No predicted-best marker/all zero predictions | Historical truth visible; model comparison unavailable |
| `error-empty` | Request fails with no prior result | Actionable error and retry |
| `error-with-data` | Request fails with prior result | Preserve evidence; non-destructive warning |
| `integrity-error` | Response shape/cross-row invariants fail | Explain what is invalid; do not show a false verdict |

Selection rules:

- Default pinned minute after success is predicted best, so the user immediately sees the consequence of the model choice.
- `Actual best` and `Predicted best` controls change the pinned minute.
- A new successful replay resets pinned selection to its predicted best.
- Draft changes do not alter the displayed pass.
- URL updates occur only after success, not on every keystroke.

## 12. Frontend architecture

Recommended files:

```text
frontend/src/app/validation/
  page.tsx
  validation.css

frontend/src/components/validation/
  ValidationPageClient.tsx
  ValidationContextBar.tsx
  HistoricalPassSelector.tsx
  ReplayVerdict.tsx
  HistoricalComparisonChart.tsx
  BestMinuteComparison.tsx
  PublishedMetrics.tsx
  LossDecompositionChart.tsx
  FeatureReference.tsx
  MinuteEvidenceTable.tsx
  ValidationEmptyState.tsx

frontend/src/hooks/
  useHistoricalValidation.ts

frontend/src/lib/validation/
  types.ts
  derivations.ts
  formatters.ts
  model-metrics.ts
```

Ownership:

- `page.tsx`: route metadata and server shell.
- `ValidationPageClient`: request orchestration, displayed result, pinned minute, and URL continuity.
- `useHistoricalValidation`: direct-ID cache plus random-draw action; no visual state.
- `derivations.ts`: sorting, invariants, marker extraction, temporal error, and SNR gap.
- `formatters.ts`: UTC, duration, feature units, and numeric precision.
- `model-metrics.ts`: static published constants and source metadata.
- Presentational components receive normalized models and callbacks; they do not fetch.

Data flow:

```text
Selector action
     |
     v
useHistoricalValidation ---- POST /simulate-test-pass
     |
     v
Zod response schema
     |
     v
normalizeHistoricalReplay
     |
     +--> replay verdict
     +--> dual-axis chart
     +--> best-minute comparison
     +--> loss decomposition
     +--> feature reference
     +--> evidence table
              ^
              |
       selectedTimestamp
```

## 13. Dependencies

No new dependency is required.

Reuse:

- TanStack Query for explicit request/cache state.
- Zod for runtime contracts.
- Recharts for line charts, axes, markers, tooltips, and responsive containers.
- Lucide React for history, test, check, warning, shuffle, search, and information icons.
- Existing `AsyncState`, scroll reveal, card, button, and global shell patterns.

Do not add:

- Another chart library.
- GSAP for chart semantics.
- Cesium/Resium on this route.
- A global store for one page's replay selection.
- A streaming library.

## 14. Implementation sequence

### Phase A — Design-system prototype

1. Read `design.md`, this plan, the shared navbar, and operational CSS before editing.
2. Add the route shell and metadata.
3. Add Validation to desktop/mobile operational navigation using a route map.
4. Build the historical context strip with existing shell dimensions.
5. Build compact heading and selector using a typed temporary fixture.
6. Build the verdict strip and split badges.
7. Build the primary chart layout and comparison panel with realistic pass-length fixture rows.
8. Build published metrics and source disclosure.
9. Build loss small multiples, feature reference, and evidence-table shell.
10. Verify density/equal gutters at `1440×900` before connecting data.
11. Verify the first viewport has no oversized heading or empty lower half.

### Phase B — API types and client

1. Add historical response types.
2. Add strict Zod schemas.
3. Add `simulateTestPass()` to the shared client.
4. Confirm query-parameter encoding and no JSON body.
5. Confirm backend HTTP-200 error objects still become typed `ApiError`s.
6. Add mock client tests for random, found ID, missing ID, malformed response, and aborted request.

### Phase C — Pure validation model

1. Add static metric/source module.
2. Implement chronological normalization.
3. Implement marker invariants.
4. Implement sample/time error and direction.
5. Implement SNR opportunity gap.
6. Implement selected-minute view model and formatters.
7. Add unit tests before binding components.

### Phase D — Request and UI integration

1. Implement `useHistoricalValidation` with no automatic request.
2. Wire direct ID validation and submission.
3. Wire random blind-test draw.
4. Preserve prior evidence during refresh and errors.
5. Seed direct-ID cache after a random result.
6. Bind real replay data to all sections.
7. Synchronize pinned minute across charts, features, and table.
8. Update the successful pass ID in the URL.
9. Remove all fixture code.

### Phase E — Trust and honesty review

1. Confirm the current replay never displays the published metrics as per-pass calculations.
2. Confirm training-pass replay has an unavoidable caution.
3. Confirm rank and SNR use separate axes.
4. Confirm exact match is scoped to the top minute.
5. Confirm no invented model version, probability, or confidence appears.
6. Confirm current dataset ranges are labelled as observed ranges.
7. Confirm the two interaction fields are explicitly outside the seven model inputs.

### Phase F — Hardening

1. Test smallest/longest passes in the repository dataset.
2. Test exact marker agreement and non-zero earlier/later cases.
3. Test random draw and repeated random draws.
4. Test direct training and blind-test IDs.
5. Test missing model behavior.
6. Test keyboard chart inspection and mobile evidence table.
7. Test reduced motion.
8. Run lint, typecheck, unit/component tests, and production build.
9. Visually verify all existing routes for shared-nav regressions.

## 15. Testing plan

### 15.1 Unit tests

- Positive integer pass-ID parser accepts `1` and rejects decimals, negative values, exponent notation, and text.
- Records sort chronologically without mutating the API result.
- Duplicate timestamps trigger an integrity error.
- Exactly one actual-best marker is required.
- Exactly one predicted-best marker is required for a valid model result.
- Exact-match sample/time delta is zero.
- Earlier and later directions use the correct sign.
- Irregular timestamps display both sample delta and elapsed duration.
- SNR opportunity gap uses actual-best SNR minus predicted-minute SNR.
- A negative SNR gap raises an integrity warning.
- Blind/training copy is derived only from `is_test_set`.
- Selected-minute formatting is consistent across chart, feature, and table models.
- Static metric split sums to total and percentages match 80/20.

### 15.2 API tests

- Random request calls `/simulate-test-pass` with no pass query.
- Direct request URL-encodes `pass_id`.
- No JSON body is sent.
- Valid response parses.
- Empty records reject.
- Non-finite numeric values reject.
- `{error: ...}` becomes a backend `ApiError` even on HTTP 200.
- Abort signal cancels a superseded request.

### 15.3 Component tests

- Empty state does not request automatically.
- Random action issues exactly one request.
- Valid direct ID submits with Enter.
- Invalid ID never calls the API.
- Loading state disables duplicate same-request actions.
- Prior result remains visible during another request.
- Not-found preserves the prior result and identifies the failed ID.
- Blind-test badge includes held-out wording.
- Training badge includes non-independent wording.
- Actual/predicted controls pin the correct row.
- Chart exposes separate axis labels.
- Chart tooltip content is also available via pinned detail.
- Exact match does not claim full-ranking perfection.
- Published metrics show source and static-status note.
- Feature reference contains exactly seven used inputs.
- Computed-but-unused panel contains exactly the two named fields.
- Table selection synchronizes both chart sections.

### 15.4 Integration tests

- Successful random draw displays a returned blind-test pass and seeds direct cache by ID.
- Replaying the same direct ID uses cache without an unnecessary POST while fresh.
- Repeated random draw can return a new pass and does not reuse a stale `random` cache result.
- Direct lookup of a training pass shows a training warning.
- Backend offline state is stable; no yellow/green polling flicker occurs.
- Navigation to and from other operational pages preserves global navbar behavior.
- Landing page position and hero remain pixel-stable after navbar changes.

### 15.5 Visual checks

Verify at:

- `320 × 568`
- `375 × 812`
- `768 × 1024`
- `1024 × 768`
- `1440 × 900`
- `1920 × 1080`

Check:

- Equal left/right gutters.
- No fixed-navbar overlap.
- No page-level horizontal scroll.
- No oversized hero heading or empty first viewport.
- Selector actions do not wrap into overlap.
- Actual and predicted markers remain distinguishable.
- Dual-axis labels do not collide.
- Loss small multiples share x alignment.
- Tooltip stays inside the plot viewport.
- Metric cards remain readable without looking promotional.
- Feature grid values and units do not clip.
- Mobile minute evidence remains legible.

### 15.6 Performance checks

- No polling, SSE, or timers are created.
- Chart models memoize by response identity and selected timestamp.
- Raw records are normalized once per response.
- Pointer movement does not repeatedly sort or recompute the full replay.
- Recharts loads only with the route chunk.
- Random/direct requests are cancellable and cannot race into stale display state.

## 16. Accessibility requirements

- Exactly one `h1`; section heading hierarchy remains logical.
- Input has a visible label, helper, error association, and appropriate numeric input mode.
- All actions meet the `44 × 44px` minimum target.
- Split, match, and error states use icon/text in addition to color.
- Chart has a concise accessible description and a complete table alternative.
- Pinned-minute controls allow keyboard inspection without hover.
- Actual/predicted marker buttons have descriptive accessible names including UTC time.
- Legend toggles use pressed-state semantics when interactive.
- Table headers use correct scopes and selected row uses `aria-current` or an equivalent announced state.
- Request completion, not-found, and errors use `aria-live="polite"`.
- Focus moves to the replay summary after a successful explicit request only when this does not disrupt normal keyboard flow.
- Focus remains in the selector after invalid input.
- Visible orange focus rings meet contrast requirements.
- Reduced-motion mode removes chart drawing and reveal dependency.
- Metric definitions are accessible without relying only on hover tooltips.

## 17. Acceptance criteria

Page 06 is complete only when all of the following are true:

- `/validation` exists and follows `design.md`.
- Validation appears in desktop and mobile operational navigation.
- Shared navbar changes do not shift or regress the landing page.
- The page uses a compact operational heading and equal gutters.
- No request runs automatically on route entry.
- Random action calls the backend's blind-test draw.
- Direct pass entry calls the endpoint with a query parameter, not a request body.
- Requested-not-found state is truthful and actionable.
- The response is parsed through a strict runtime schema.
- Cross-row marker and timestamp integrity is validated.
- Blind-test versus training status comes only from `is_test_set` and is prominent.
- The actual optimum comes from `is_best_actual` / historical SNR.
- The model optimum comes from `is_best_predicted` / predicted rank.
- Actual and model series use separate labelled scales.
- Exact match is scoped to the top minute and not called perfect ranking.
- Non-zero error shows sample and elapsed-time differences without arbitrary pass/fail labeling.
- NDCG, Kendall tau, and split metrics match `backend/evaluation_report.txt`.
- Published metrics are labelled static/model-level and include plain-language glosses.
- Loss decomposition uses real `fspl_db` and `l_atm_db` values.
- Feature reference contains the backend's exact seven input features.
- `rain_rate_delta` and `elevation_vs_range` are explicitly identified as computed but unused by the ranker.
- Observed ranges are not presented as universal limits.
- No confidence, probability, model version, or provenance is fabricated.
- Empty, loading, refreshing, not-found, model-unavailable, error, and integrity states are usable.
- No polling or connection-status flicker is introduced.
- The page remains keyboard accessible and has a non-visual chart alternative.
- No page-level horizontal scroll exists at required breakpoints.
- Lint, typecheck, tests, and production build pass.

## 18. Backend gap recorded for follow-up

The page can be implemented against the current backend, but one important limitation must remain visible:

`backend/evaluation_report.txt` is the only source for model-level metrics. The frontend must hardcode them until the backend provides something like:

```http
GET /model-info
```

Recommended future response:

```ts
type ModelInfo = {
  model_name: string;
  model_version: string;
  trained_at: string;
  features: string[];
  dataset: {
    total_passes: number;
    training_passes: number;
    blind_test_passes: number;
  };
  metrics: {
    average_ndcg: number;
    average_kendall_tau: number;
    evaluated_split: "blind-test";
  };
};
```

Do not silently add this endpoint as part of Page 06 unless its response provenance and versioning are agreed. The first implementation should isolate static constants so replacing them later is low-risk.

## 19. Implementation handoff

When implementation begins:

1. Read `design.md`, this plan, `backend/main.py`, and `backend/evaluation_report.txt` before editing.
2. Capture current landing and operational route screenshots before shared navbar changes.
3. Build the layout with a typed fixture and confirm density/responsiveness first.
4. Add API types, schema, and client before connecting components.
5. Implement and test pure marker/error derivations before showing a verdict.
6. Connect the user-triggered random and direct-ID flows.
7. Remove the fixture and verify every visible value originates from the endpoint or the explicitly sourced static metrics module.
8. Perform the trust/honesty review before visual polish.
9. Finish keyboard, reduced-motion, responsive, lint, test, and production-build checks.

The implementation should optimize for one clear outcome: a user can replay a real historical pass, see exactly where measured quality peaked, see what minute the model ranked first, understand any difference, and distinguish per-pass evidence from published blind-test performance.
