# Page 01 Plan: Pass Analytics and Scheduling

Route: `/analytics`

Status: planning only

References:

- `design.md` — visual system and implementation rules.
- Frontend rebuild specification — authoritative data and behaviour contract.
- `backend/main.py` — current runtime API implementation.

## 1. Why this page comes first

The current `/` route remains the completed public landing page. The first new functional route will be `/analytics`.

Analytics is the best first operational page because it exercises the complete `POST /simulate-pass` response and creates reusable foundations for `/simulator`, `/payloads`, `/ai-logs`, and the future Live Tracker.

This page answers one question:

> For the next pass, which minute should I transmit in, which payload window should I use, and why did the model choose it?

## 2. Scope

### Included

- New `/analytics` route.
- Route-aware navigation entry for Analytics without changing the existing landing-page composition.
- Global mission configuration needed by the request.
- Searchable satellite selector backed by `GET /satellites`.
- Explicit “Run analysis” action backed by `POST /simulate-pass`.
- Pass profile chart with truthful, separated units.
- Three selectable payload window cards.
- SHAP contribution explanation and additivity receipt.
- Optional safe Markdown narrative.
- Result metadata, UTC/local times, copy/export actions, and result age.
- Loading, empty, error, loaded, and degraded-backend states.
- Responsive and accessible behaviour.

### Excluded from this page

- 3D globe and live-orbit polling.
- Pass playback controls.
- Multi-pass scheduling.
- Historical inference list.
- Model-validation endpoint.
- Invented satellite health, bus voltage, thermal, synthetic inference messages, or other values not returned by the backend.

## 3. Route and shell decision

The product now has two contexts:

1. Public marketing: `/`, using the completed landing page.
2. Mission application: `/analytics` and future operational pages.

For the first implementation:

- Keep the existing fixed `Navbar` in `frontend/src/app/layout.tsx`.
- Add an Analytics route entry without moving or visually shifting the landing hero.
- Use a reusable `MissionContextBar` directly below the fixed navbar on operational pages.
- The context bar contains the selected satellite, ground-station summary, backend state, UTC clock, and configuration action.
- Extract the context bar so it can become part of the persistent application shell as more operational routes are added.

Future route map:

| Route | Purpose |
| --- | --- |
| `/` | Public landing page |
| `/tracker` | Live Tracker from specification §5.1 |
| `/analytics` | Pass analytics and scheduling |
| `/simulator` | Pass playback |
| `/payloads` | Payload conflict scheduling |
| `/ai-logs` | Inference and explainability history |
| `/validation` | Historical model validation |

## 4. Design direction from `design.md`

### Visual language

- Use the existing `--paper`, `--paper-2`, `--ink`, `--muted`, `--line`, `--accent`, and `--green` tokens.
- Use Poppins weights 400–700.
- Use `.site-shell` so left and right gutters match the landing page.
- Keep the fixed navbar offset controlled by the existing shell variables.
- Use the star texture and restrained radial atmosphere from `.orbiqt-page`.
- Avoid a second large hero illustration; this is a data-focused page.
- Use orange for action, selection, best-minute markers, and positive SHAP contribution.
- Use green only for genuine connected/live/available states.
- Use Lucide icons only.

### Motion

- Page heading enters from the left; run panel enters from the right.
- Results sections reveal upward with `80–120ms` stagger.
- Chart lines animate once when a new result is committed, not continuously.
- Selected window card receives a restrained border/glow transition.
- Tooltips and filters use `150–220ms` transitions.
- No looping motion inside charts or numeric readouts.
- Respect `prefers-reduced-motion` and keep the entire page usable without animation.
- Put reveal attributes on wrappers around charts and positioned elements to avoid transform collisions.

### Surface hierarchy

1. Page canvas: `--paper`.
2. Mission context bar: dark glass capsule.
3. Primary analysis panels: `--paper-2` with subtle border and shadow.
4. Selected payload: orange-tinted border and low-opacity orange surface.
5. Status and metadata chips: compact pills, not separate attention-heavy cards.

## 5. Page information architecture

```text
Global fixed navbar
Mission context bar

Page introduction + run analysis panel

Empty/loading/error state
or
Loaded result:
  Pass identity and run metadata strip
  Pass profile chart + chart controls
  Three payload window cards
  SHAP decision receipt
  Optional AI narrative
  Copy/export schedule actions

Shared operational footer
```

## 6. Detailed page blocks

### 6.1 Mission context bar

Purpose: make the active request configuration visible before and after a run.

Desktop contents:

- Searchable satellite selector.
- Ground station: latitude, longitude, and elevation.
- RF link: frequency, EIRP, and G/T.
- UTC clock, updating once per second.
- Backend status: connecting, connected, degraded TLE fallback, or offline.
- “Edit configuration” action.

Mobile behaviour:

- Satellite selector remains visible.
- Configuration summary becomes a compact button or expandable panel.
- UTC clock and backend state remain visible as compact labels.
- No horizontal scrolling.

### 6.2 Page introduction and run control

Eyebrow: `PASS ANALYTICS`

Heading:

> Find the strongest moment to transmit.

Supporting copy:

> Model the next pass, compare payload windows, and inspect the factors behind the model’s decision.

Right-side run panel:

- Current satellite.
- Ground-station coordinates.
- Frequency and link budget summary.
- Primary orange `SpecularButton`: “Run analysis”.
- Secondary “Edit configuration” action.
- If a cached result exists for the exact configuration, show “View cached result” and its age.

The run action is explicit. It must never fire while the user is typing configuration values.

### 6.3 Empty state

Shown before the first run.

- Explain that the backend will solve the next ≥10° pass, score every minute, compute payload windows, and generate the SHAP receipt.
- Show the active configuration.
- Primary action: “Run analysis”.
- Do not show fake chart data in the product state.
- Static fixture data is allowed only during development and Storybook-like component work.

### 6.4 Loading state

The request may include weather, space-weather, model, SHAP, and optional LLM work.

Loading UI:

- Preserve page geometry to avoid layout shift.
- Show structured skeletons for metadata, chart, payload cards, and SHAP panel.
- Status copy may describe known frontend request stages only: “Submitting configuration” and “Waiting for analysis”.
- Do not fabricate backend progress percentages or claim that individual backend steps have completed.
- Disable duplicate run actions for the same configuration.
- Allow navigation away without losing the in-flight query cache.

### 6.5 Error state

The API wrapper must detect both transport failures and HTTP 200 bodies containing `{ error }`.

Map errors as follows:

| Backend condition | User presentation | Recovery |
| --- | --- | --- |
| Network failure | “The analytics engine is offline.” | Retry and verify API URL |
| Model not loaded | “The ranking model is not available on this backend.” | No misleading retry loop; show provisioning guidance |
| No upcoming pass | “No pass above 10° was found in the next two days.” | Change satellite or ground station |
| Unknown backend error | Display the safe backend message | Retry |
| Invalid response | “The backend returned an unexpected response.” | Retry and retain diagnostics in development |

An error never replaces the active mission configuration. Users must be able to change the configuration and try again.

### 6.6 Pass identity and metadata strip

Shown after a successful run.

Fields:

- Satellite echoed from the response/pass identifier, not assumed from the request.
- Ground station in effect.
- `pass_id` as a display-only identifier.
- Pass start and end from the first/last `pass_data.timestamp`.
- Pass duration in minutes.
- Backend `latency_ms`.
- Best minute offset and UTC timestamp.
- Best rank score, labelled “ordinal model score”, never percentage or probability.
- Result age and generated-at time.

Use a metric-strip treatment based on the landing metric component, with restrained `ShinyText` only if it remains legible. Metadata labels must stay static.

### 6.7 Pass profile chart

Use Recharts for the first implementation. It supports responsive containers, dual axes, reference spans, reference lines, and custom tooltips without introducing another rendering system.

Do not display four incompatible series on one pair of axes. Use a segmented view control:

#### Geometry and weather view

- X axis: `minute_offset`; tooltip also shows absolute UTC and local timestamps.
- Left Y axis: `elevation_deg` in degrees.
- Right Y axis: `rain_rate_mmh` in mm/h.

#### Signal and model view

- X axis: `minute_offset`.
- Left Y axis: `snr_db` in dB.
- Right Y axis: `rank_score`, explicitly labelled ordinal/unbounded.

Persistent chart annotations:

- Best minute: orange reference line and point.
- Selected payload window: translucent reference span from start offset through inclusive end offset.
- Optional hover crosshair.
- Pass start/end labels.

Tooltip fields:

- Minute offset.
- UTC time and local time.
- Elevation angle.
- Slant range.
- SNR.
- Rank score.
- Rain rate.
- Humidity.
- Cloud cover.
- K-index.
- F10.7 flux, labelled constant for this pass.

Chart honesty rules:

- Never combine live-orbit SNR with simulate-pass SNR.
- Rank score is ordinal, not confidence or probability.
- F10.7 and K-index may be constant across the pass; do not imply variation when the series is flat.
- Axes and tooltip values always show units.

### 6.8 Payload window cards

Render exactly three cards:

| Payload | Backend key | Duration |
| --- | --- | --- |
| Telemetry | `telemetry_1min` | 1 minute |
| Imagery dump | `imagery_3min` | 3 minutes |
| Full SAR | `sar_5min` | 5 minutes |

Each available card shows:

- Payload name and duration.
- Start minute offset.
- Start time in UTC and local time.
- Inclusive end time.
- `window_score`.
- Mean rank score derived from constituent `pass_data` minutes.
- A short tooltip explaining that window score is the sum within that duration and should not be compared across payload types.

Interaction:

- One card is selected at a time.
- Selecting a card updates the chart reference span.
- Default selection is telemetry if available, otherwise the first available window.
- Keyboard selection uses native button/radio semantics.

Unavailable card:

- Retains its position in the three-card grid.
- Shows “Unavailable for this pass”.
- Displays the backend reason and actual pass length.
- Cannot be selected.

### 6.9 SHAP decision receipt

The SHAP section is the core trust surface.

Left panel: diverging contribution chart.

- Sort the seven entries by descending absolute contribution.
- Positive contribution extends right in orange.
- Negative contribution extends left in muted neutral styling.
- Include `+` or `−` signs and direction labels so meaning does not depend on color.
- Display full human-readable feature names.

Right panel: contribution detail table.

| Backend field | Label | Unit |
| --- | --- | --- |
| `slant_range_km` | Slant range | km |
| `elevation_deg` | Elevation angle | ° |
| `rain_rate_mmh` | Rain rate | mm/h |
| `humidity` | Humidity | % |
| `cloud_cover` | Cloud cover | % |
| `f107_flux` | F10.7 solar flux | sfu |
| `k_index` | Planetary K-index | 0–9 |

Every row shows:

- Actual value and unit.
- Signed contribution.
- “Raised score” or “Lowered score”.

Additivity receipt:

```text
base value + sum of seven contributions ≈ final best-minute rank score
```

Display all three numeric terms and the residual caused by rounding. If the residual is unexpectedly large, show a non-blocking integrity warning rather than hiding it.

### 6.10 Optional AI narrative

- Render only when `llm_explanation` exists and is not a failure string.
- Use `react-markdown` with raw HTML disabled.
- Clearly label it “AI-generated explanation based on the SHAP receipt”.
- Keep the numeric SHAP receipt primary; the narrative is supplementary.
- If absent, omit the section entirely.
- If generation failed, show a small narrative-unavailable note without marking the analysis itself as failed.

### 6.11 Schedule actions

Provide two operator actions:

1. Copy selected schedule.
2. Download selected schedule as JSON.

Copied/exported fields:

- Satellite returned by the analysis.
- Ground-station configuration.
- Pass identifier.
- Payload type.
- Start UTC timestamp.
- Start local timestamp.
- Duration.
- Inclusive end UTC timestamp.
- Window score and mean rank score with their definitions.
- Result generation time.

No “Execute mission” control will be shown because the backend does not support execution.

## 7. Frontend architecture

Proposed files:

```text
frontend/src/
  app/
    analytics/
      page.tsx
      analytics.css
    providers.tsx
  components/
    mission/
      MissionContextBar.tsx
      MissionConfigDialog.tsx
      SatelliteSelector.tsx
      BackendStatus.tsx
    analytics/
      AnalyticsPageClient.tsx
      AnalysisRunPanel.tsx
      AnalysisState.tsx
      PassMetadataStrip.tsx
      PassProfileChart.tsx
      PayloadWindowCard.tsx
      PayloadWindowGrid.tsx
      ShapReceipt.tsx
      ShapContributionChart.tsx
      AiNarrative.tsx
      ScheduleActions.tsx
    shared/
      AsyncState.tsx
      StatusChip.tsx
      ValueWithUnit.tsx
      ProvenanceMarker.tsx
  lib/
    api/
      client.ts
      schemas.ts
      types.ts
      queries.ts
    mission/
      config.ts
      MissionConfigProvider.tsx
    analytics/
      derivations.ts
      formatters.ts
      fixtures.ts
```

Component ownership:

- `page.tsx` remains a server component and supplies metadata/page shell.
- `AnalyticsPageClient` owns run and selection interaction.
- Query/provider/config components are client components.
- Charts are dynamically loaded if needed to keep SSR stable.
- Pure derivations and formatters stay outside React components and receive unit tests.

## 8. Dependencies

Add only what this page and later pages will reuse:

- `@tanstack/react-query` for cache, deduplication, explicit fetching, and request state.
- `zod` for request and response validation.
- `recharts` for the pass profile and SHAP contribution charts.
- `react-markdown` for the optional narrative.

Do not add a second icon system. Continue using `lucide-react`.

## 9. Typed API boundary

### Environment

Create `frontend/.env.example`:

```env
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
```

All requests go through one client. Components never concatenate backend URLs.

### Request schema

```ts
type LinkBudgetConfig = {
  lat: number;
  lon: number;
  elevation_m: number;
  freq_ghz: number;
  eirp_dbw: number;
  g_t_dbk: number;
  satellite_name: string;
};
```

Validation:

- Latitude: −90 to 90.
- Longitude: −180 to 180.
- Elevation: ≥ 0 metres.
- Frequency: > 0 GHz.
- Satellite: non-empty exact selected value.
- EIRP and G/T: finite numbers; initially use safe UI ranges but do not silently clamp persisted data.

### Response validation

Define Zod schemas for:

- `SatellitesResponse`.
- `Window` and `WindowError` union.
- `PassMinute`.
- `BestTimeInstance`.
- `ShapContribution`.
- `ShapReceipt` with optional `llm_explanation`.
- `SimulatePassResponse`.
- Shared `{ error: string }` body.

The client sequence is:

1. Fetch URL from `NEXT_PUBLIC_API_BASE_URL`.
2. Parse JSON safely.
3. Check for `{ error }` even when HTTP status is 200.
4. Check the actual HTTP status.
5. Validate the success body with Zod.
6. Throw a typed application error on failure.

### Query keys and fetch policy

```text
["satellites"]
["simulate-pass", normalizedFullConfig]
```

- Satellites: fetch once per session, long stale time.
- Analysis: run only on explicit action.
- Identical configurations reuse the same cached promise/result.
- Configuration edits do not destroy the last result until a new run succeeds; label the old result “configuration changed” and prevent accidental export under the new config.
- Expose run timestamp and result age separately from backend `latency_ms`.

## 10. Global mission configuration

Initial values mirror backend defaults:

```ts
{
  lat: 30.3398,
  lon: 76.3869,
  elevation_m: 250,
  freq_ghz: 12,
  eirp_dbw: 50,
  g_t_dbk: 15,
  satellite_name: "SENTINEL-1A"
}
```

Use a React context/reducer rather than adding a separate state library for this first page.

State behaviour:

- Load valid persisted configuration from localStorage after hydration.
- Keep an editable draft separate from the applied configuration.
- Validate on blur and on apply.
- Apply only when every field is valid.
- Persist the applied configuration.
- The run records a snapshot of the applied configuration.
- Changing applied config invalidates the “current” label but does not erase cached results.

Satellite selector:

- Fetch the full list once.
- Case-insensitive substring filter.
- Render at most 100 results.
- Commit by click.
- Enter commits the first visible match.
- Escape closes the list.
- Blur commits only an exact known satellite; do not send arbitrary text because the backend silently falls back.
- If only two fallback satellites are returned, show a degraded TLE state.

## 11. Derived data

Implement pure helper functions for:

- Pass duration and bounds.
- Available payload windows.
- Inclusive window end offset/time.
- Constituent minutes for a selected window.
- Mean rank score for a selected window.
- Default selected window.
- UTC and local formatting.
- Human-readable SHAP labels and units.
- Sorted SHAP contributions.
- Contribution sum and additivity residual.
- Satellite echoed from `pass_id` as a fallback until the backend returns a dedicated response field.
- Schedule export payload.

Do not derive or display fake telemetry.

## 12. Implementation sequence

The order intentionally prototypes the page with `design.md` first, then connects the real backend.

### Phase A — Visual page prototype

1. Create `/analytics` and its page metadata.
2. Add the ORBIQT page canvas and equal `.site-shell` gutters.
3. Build the mission context bar with static development data.
4. Build the introduction and run panel using `SpecularButton`.
5. Build empty, loading, error, and loaded page compositions using typed fixtures.
6. Build chart shell and segmented series control.
7. Build payload card selection and reference span interaction.
8. Build SHAP receipt, contribution chart, equation, and narrative surface.
9. Add responsive layouts and reduced-motion states.
10. Visually verify against `design.md` at all target widths.

No fixture values may be presented as live data. Fixture mode stays development-only.

### Phase B — Shared data foundation

1. Install React Query, Zod, Recharts, and React Markdown.
2. Add the global Query provider.
3. Add `NEXT_PUBLIC_API_BASE_URL` environment handling.
4. Define request/response schemas and typed API errors.
5. Implement global mission configuration and persistence.
6. Implement the cached satellite query and typeahead.
7. Add backend/degraded status based on real outcomes.

### Phase C — Backend connection

1. Connect “Run analysis” to `POST /simulate-pass`.
2. Validate HTTP 200 error bodies before success parsing.
3. Bind response data to metadata, chart, payload cards, and SHAP receipt.
4. Add optional Markdown narrative.
5. Add cache-by-full-config and duplicate-request prevention.
6. Record run timestamp, result age, and request configuration snapshot.
7. Add copy and JSON export from the selected real window.
8. Remove all runtime fixture paths from the production page.

### Phase D — Hardening

1. Test every known backend error.
2. Test short passes where one or more payloads are unavailable.
3. Test missing LLM explanation and failure-string explanation.
4. Test constant/zero rain and flat K-index/F10.7 data.
5. Test negative and mixed SHAP contributions.
6. Test large or negative rank scores without clipping.
7. Test cached, stale-configuration, retry, and offline states.
8. Run accessibility, responsive, lint, type, and production-build checks.

## 13. Testing plan

### Unit tests

- Config validation boundaries.
- Error-body detection on HTTP 200.
- Window inclusive end calculation.
- Window mean score calculation.
- Default payload selection.
- SHAP sort order and contribution sum.
- Additivity residual.
- UTC/local formatting around date boundaries.
- Schedule export content.

### Component tests

- Satellite selector keyboard behaviour.
- Mission config draft/apply separation.
- Independent unavailable payload cards.
- Selected card updates chart span.
- Narrative omitted when absent.
- Failure-string narrative does not fail the full page.
- Copy action uses selected payload and response configuration snapshot.

### Integration tests

- Empty → loading → loaded.
- Empty → loading → backend error.
- Identical run requests dedupe.
- Config change marks existing result stale.
- Cached result restores without another expensive request.
- Degraded satellite fallback is visible.

### Visual checks

- `320`, `375`, `768`, `1024`, `1440`, and `1920px`.
- No navbar, chart, tooltip, or payload-card overlap.
- Equal left and right gutters.
- No horizontal page scroll.
- Chart remains readable with 5-minute and 20-minute passes.
- Long satellite and pass names wrap or truncate accessibly.

## 14. Acceptance criteria

The page is complete when:

- `/analytics` is reachable without altering the landing page geometry.
- Every numeric value has a label and unit where applicable.
- The user always sees which satellite and ground-station configuration produced the result.
- Analysis runs only on explicit action.
- No backend URL is hardcoded outside environment configuration.
- HTTP 200 `{ error }` bodies are handled as failures.
- Loading, empty, error, loaded, degraded, and stale-configuration states are distinct.
- The chart separates incompatible units and clearly marks the best minute and selected payload window.
- All three payload windows render independently, including unavailable states.
- Window score is never presented as comparable across durations.
- SHAP shows actual values, signed contributions, and the additivity receipt.
- The optional LLM narrative is safe, attributed, and nonessential.
- Copy/export uses the response’s actual run configuration and selected window.
- No fabricated telemetry or fake inference activity appears.
- Keyboard, focus, reduced-motion, and mobile behaviours work.
- Lint, tests, and production build pass without new warnings.

## 15. Deliverables created by this page

Reusable for later work:

- Typed API client and shared error contract.
- Zod schemas for `/satellites` and `/simulate-pass`.
- React Query provider and cache strategy.
- Global mission configuration provider.
- Satellite selector and backend status.
- Async state wrapper.
- Pass profile chart.
- Payload window card/grid.
- SHAP receipt and optional narrative.
- Provenance/value-with-unit patterns.
- Schedule export helper.

These reduce the work required for `/simulator`, `/payloads`, `/ai-logs`, and `/tracker` rather than creating page-specific duplicates.
