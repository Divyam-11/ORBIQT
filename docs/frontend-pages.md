# ORBIQT frontend page guide

This document explains what each frontend route does, which backend contract it
uses, what state it owns, and what an operator can do on the page. It describes
the implementation currently in `frontend/src`, not a future product plan.

The frontend is a Next.js App Router application served on port `3000`. The
backend URL is supplied through `NEXT_PUBLIC_API_BASE_URL`, normally pointing at
the FastAPI service on port `8000`.

## Route map

| Route | Entry point | Main purpose | Backend interaction |
| --- | --- | --- | --- |
| `/` | `frontend/src/app/page.tsx` | Marketing and product overview | None; the displayed metrics and copy are presentation content |
| `/tracker` | `frontend/src/app/tracker/page.tsx` | Monitor one satellite live and calculate its next usable pass | Live SSE, fallback orbit polling, and optional pass simulation |
| `/analytics` | `frontend/src/app/analytics/page.tsx` | Analyze the next pass, payload windows, model score, and SHAP receipt | `POST /simulate-pass` |
| `/simulator` | `frontend/src/app/simulator/page.tsx` | Replay a completed pass minute by minute | `POST /simulate-pass` |
| `/payloads` | `frontend/src/app/payloads/page.tsx` | Compare payload windows and surface overlaps | `POST /simulate-pass` |
| `/ai-logs` | `frontend/src/app/ai-logs/page.tsx` | Audit stored inference decisions, explanations, events, and latency | Inference history and backfill endpoints, plus browser cache |
| `/validation` | `frontend/src/app/validation/page.tsx` | Compare a historical pass’s measured optimum with the model’s optimum | `GET /model-info`, `POST /simulate-test-pass` |
| `/cpss` | `frontend/src/app/cpss/page.tsx` | Run the channel-predictive semantic scheduler over a fleet | CPSS status request and CPSS SSE stream |

## Application shell and shared state

### Root layout

`frontend/src/app/layout.tsx` wraps every route with:

- `Providers`, which creates one TanStack Query client for the browser.
- `MissionConfigProvider`, which owns the shared link-budget configuration.
- `Navbar`, which provides route navigation, mobile navigation, Sign in, and
  Book a Demo links.
- `ScrollRevealObserver`, which activates the visual reveal effects used by the
  page sections.
- Global styling and the local Cesium widget assets.

The page title is `ORBIQT — Satellite Intelligence`. The operational pages are
client components because they need browser state, EventSource, localStorage,
charts, or Cesium/WebGL.

### Mission configuration

The shared configuration is defined in
`frontend/src/lib/mission/config.ts` and validated with the Zod schemas in
`frontend/src/lib/api/schemas.ts`.

The current default is:

| Field | Default |
| --- | ---: |
| Satellite | `SENTINEL-1A` |
| Ground-station latitude | `30.3398°` |
| Ground-station longitude | `76.3869°` |
| Station elevation | `250 m` |
| Downlink frequency | `12 GHz` |
| Satellite EIRP | `50 dBW` |
| Ground-station G/T | `15 dB/K` |

This is only the initial UI configuration. The operator can select another
satellite and edit the station/RF values through the Configure dialog. The
provider:

1. Starts with safe defaults during server rendering.
2. Restores a validated value from `localStorage` key
   `orbiqt:mission-config:v1` after hydration.
3. Persists every validated change back to localStorage.
4. Exposes a normalized `missionConfigKey`, used by React Query so results are
   associated with the exact satellite, station, and RF configuration that
   produced them.

Editing a form does not itself call the backend. A page decides when an
explicit Apply, Calculate, or Run action should use the new configuration.

### Mission context bar

`MissionContextBar` appears on Tracker, Analytics, Simulator, Payloads, and AI
Logs. It contains:

- A searchable satellite selector.
- Current station coordinates and frequency.
- A UTC clock updated every second.
- `BackendStatus`, which calls the cached `GET /satellites` query and displays
  Connecting, Offline, Degraded TLE data, or Engine connected.
- The Configure button, which opens the validated mission form.

The satellite selector also uses `GET /satellites`, caches the response for the
session, filters the list locally, and shows at most 100 matches at a time.
Validation and CPSS use their own context instead of this bar: validation is
historical-data driven, while CPSS is profile/fleet driven.

### API client and response safety

`frontend/src/lib/api/client.ts` is the shared JSON client. It:

- Rejects requests when `NEXT_PUBLIC_API_BASE_URL` is missing.
- Adds JSON headers and sends validated `LinkBudgetConfig` values.
- Converts network, HTTP, backend, malformed JSON, and schema failures into
  `ApiError` values.
- Validates successful responses with Zod before a page renders them.
- Creates an inference-history run around every `simulatePass` request, so a
  successful or failed analysis is auditable in AI Logs.

The main React Query keys are:

| Query key | Used for | Cache behavior |
| --- | --- | --- |
| `['satellites']` | Satellite selector and backend status | Effectively session-long |
| `['simulate-pass', missionConfigKey]` | Analytics, Simulator, Payloads, and Tracker pass results | 10-minute stale time, 30-minute garbage-collection time |
| `['simulate-test-pass', 'id', passId]` | Direct historical replay lookup | Infinite stale time for the replay |
| `['model-info']` | Published validation metrics | Infinite stale time |
| `['live-orbit', missionConfigKey]` | Latest live-orbit value | Updated by the SSE hook |

## Page-by-page behavior

## `/` — marketing landing page

Source: `frontend/src/app/page.tsx`

This route is the public product introduction. It does not call the backend or
consume live orbital data.

### Sections

- **Hero:** Presents ORBIQT’s positioning, a satellite/Earth visual, a visual
  “Real-time Prediction / Live” card, and an anchor link to the solutions.
- **Metrics strip:** Displays the current marketing copy of `99.6%`, `50K+`,
  `120+`, and `24/7`. These are hard-coded presentation values in the page;
  they are not fetched from `/model-info`.
- **Why ORBIQT:** Explains accurate predictions, actionable insights, and
  operational reliability.
- **Solutions:** Introduces the pass predictor, link-quality forecaster, and
  ground-station optimizer using an animated card stack.
- **How it works:** Shows the four conceptual steps: Ingest, Model, Predict,
  and Act.
- **Who we serve:** Rotates cards for satellite operators, ground stations,
  defense/government, research teams, and maritime/aviation users.
- **Call to action and footer:** Provides the demo CTA, product links, contact
  anchors, and placeholder resource/social links.

### Navigation behavior

The desktop navigation links to the operational routes. The mobile menu also
includes Home. On the landing page, the active section is updated with an
IntersectionObserver as the user scrolls through `home`, `why`, `solutions`,
and `insights`. Sign in, Careers, Blog, Documentation, API, Support, and Status
are currently presentation links; no authentication or resource pages are
implemented in this frontend.

## `/tracker` — live orbital tracker

Sources:

- `frontend/src/app/tracker/page.tsx`
- `frontend/src/components/tracker/TrackerPageClient.tsx`
- `frontend/src/hooks/useLiveOrbit.ts`

The Tracker is the live operational view for the currently selected satellite
and ground station.

### Startup and live connection

After the mission configuration has hydrated, `useLiveOrbit` opens:

```text
GET /live-orbit/stream?lat=...&lon=...&elevation_m=...&freq_ghz=...&eirp_dbw=...&g_t_dbk=...&satellite_name=...
```

The hook listens for:

- `orbit`: a sequence-numbered position and trajectory payload.
- `orbit-error`: a structured backend calculation error.

Updates with an older or duplicate sequence number are ignored. Each accepted
payload updates local state and the React Query live-orbit cache.

### Reconnect and degraded behavior

- A broken EventSource is closed and reopened with exponential backoff and
  jitter.
- After three reconnect attempts, the hook starts `POST /live-orbit` fallback
  polling.
- Fallback polling runs every 15 seconds while the stream is unavailable.
- A live fix becomes stale after 15 seconds without a new payload.
- The page distinguishes connecting, live, reconnecting, stale, and offline.
- Invalid event envelopes and backend errors are shown without discarding the
  last valid position when one exists.

### Spatial view

`OrbitGlobe` dynamically loads `CesiumOrbitGlobe` with server-side rendering
disabled. The Cesium scene uses local assets under `frontend/public/cesium` and
shows:

- The selected satellite’s current position.
- A 90-minute propagated trajectory.
- The configured ground station.
- The current line-of-sight/horizon state.
- A reset-camera control and basic drag/zoom guidance.

The camera is reset when the mission configuration or a fresh live satellite
fix changes the camera key.

### Readouts and actions

`LiveReadouts` displays elevation, slant range, altitude, last-update age, and
the sub-satellite latitude/longitude. It explicitly labels these as geometry
readouts: synthetic attenuation and live SNR are not shown in this panel.

`NextPassTimeline` is initially empty. Calculate next pass calls the shared
`POST /simulate-pass` flow. Once a result arrives, it shows:

- Pass start/end and duration above the 10° analysis mask.
- Pass ID and best predicted minute.
- Independent windows for telemetry (1 minute), imagery (3 minutes), and SAR
  (5 minutes).
- Unavailable windows and their reason when the pass is too short or the
  backend cannot construct them.

Clicking a payload window opens the matching Analytics view with
`?payload=telemetry_1min`, `?payload=imagery_3min`, or `?payload=sar_5min`.

The activity feed records local UI transitions such as configuration changes,
first live fix, satellite acquisition/loss of horizon, stream restoration,
pass calculation start/success, and errors. It is a UI event feed, not a second
backend event stream.

## `/analytics` — pass analytics and explainability

Sources:

- `frontend/src/app/analytics/page.tsx`
- `frontend/src/components/analytics/AnalyticsPageClient.tsx`
- `frontend/src/lib/analytics/derivations.ts`

Analytics is the main decision-explanation page. It calculates the next usable
pass and exposes both the physical context and the pairwise ranker’s decision.

### Run behavior

The page does not automatically call the backend on first load. Run analysis
uses the exact current mission configuration and fetches:

```text
POST /simulate-pass
```

The result is stored under the configuration-specific React Query key. If
another page already calculated the same configuration, Analytics reads the
cached result immediately. If the operator changes the mission configuration,
the previous result is marked stale until the new configuration is run.

### Result sections

1. **Pass metadata:** Satellite, pass ID, pass span, best minute, and backend
   latency.
2. **Capacity estimate:** Expected, conservative, and upside megabytes, plus
   the model version or physics-fallback label when supplied by the backend.
3. **Pass profile chart:** A minute-by-minute chart with two views:
   - Geometry + weather: elevation and rain rate.
   - Signal + rank: SNR and ordinal rank score.
4. **Payload windows:** Selects the independent best window for each fixed
   duration. Each card shows availability, start/end offsets, UTC, window score,
   and mean rank.
5. **SHAP receipt:** Sorts signed feature contributions by absolute influence,
   shows the seven feature values, and checks that base value plus contributions
   reconciles to the best-minute rank score within tolerance.
6. **Optional AI narrative:** Renders the backend’s plain-language explanation
   as Markdown when available. If generation fails or is quota-limited, the
   numeric SHAP receipt remains the source of truth.
7. **Operator handoff:** Copies or downloads a JSON schedule for the selected
   payload. The export contains the satellite, pass, station, RF configuration,
   timestamps, duration, window score, and mean rank.

The rank score is labelled as an unbounded ordinal model output. The page does
not present it as a probability and does not compare it numerically with the
live-orbit SNR estimate.

## `/simulator` — minute-by-minute pass replay

Sources:

- `frontend/src/app/simulator/page.tsx`
- `frontend/src/components/simulator/SimulatorPageClient.tsx`
- `frontend/src/hooks/usePassPlayback.ts`
- `frontend/src/lib/simulator/derivations.ts`

Simulator uses the same `POST /simulate-pass` result as Analytics, but turns the
returned `pass_data` array into an interactive replay.

### Configuration and stale-result handling

The mission form contains satellite, latitude, longitude, station altitude,
frequency, EIRP, and G/T. Editing fields only changes the draft. Apply and
simulate validates and stores the config, then runs the backend request.

The page retains the last successful result and its configuration key. If the
operator changes the configuration, the old pass is not silently presented as
current; it is labelled stale and the operator must simulate the new values.
The page also reads a `payload` query parameter so Analytics or Payloads can
open the replay with a particular window selected.

### Replay controls

`usePassPlayback` owns the playhead:

- Play, pause, restart, previous-minute, next-minute, and range-scrubber
  controls.
- Speeds of `0.5x`, `1x`, `2x`, and `4x`.
- Automatic completion at the final sampled minute.
- Pausing when the browser tab becomes hidden.
- Resetting to minute zero when a new pass result arrives.

The replay is client-side. Moving the playhead does not issue new model calls;
the backend ranked the complete pass before the page loaded it.

### Replay panels

- **Result identity:** Satellite, pass duration, best minute, and engine
  latency.
- **Pass profile chart:** SNR, ordinal rank, rain rate, best-minute marker, and
  selected-payload overlay. Clicking a chart point seeks the playhead.
- **Current minute:** UTC/local time, best-minute badge, payload-window
  position, SNR, rank score, rain rate, slant range, elevation, and ground
  track coordinates.
- **Cesium pass globe:** Full ground track, selected window track, station,
  model-best point, and current playhead point. The derivation splits tracks at
  the antimeridian to prevent Cesium from drawing a false line across the map.
- **Environment panel:** Cloud cover, humidity, planetary K-index, F10.7 solar
  flux, sub-satellite position, and station position. The page labels weather
  as forecast context and notes that current F10.7 is constant in the backend
  response and altitude is not returned by this endpoint.
- **Replay log:** Records minutes reached, the model-best minute, and completion
  of the selected payload window. These are derived playback events, not new
  backend requests.

The page links to Analytics for the full SHAP receipt and explanation.

## `/payloads` — payload-window scheduling

Sources:

- `frontend/src/app/payloads/page.tsx`
- `frontend/src/components/payloads/PayloadsPageClient.tsx`
- `frontend/src/lib/payloads/derivations.ts`

Payload Scheduling calls the same `POST /simulate-pass` endpoint but focuses on
the operational trade-off between fixed payload durations.

### Window model

The backend returns one independently optimal window for each payload:

| Payload | Required duration | Meaning |
| --- | ---: | --- |
| Telemetry (`TEL`) | 1 minute | Compact health and sensor packet |
| Imagery dump (`IMG`) | 3 minutes | Balanced image transfer window |
| Full SAR (`SAR`) | 5 minutes | Sustained synthetic-aperture radar downlink |

The frontend normalizes every result into a schedule row containing availability,
start/end offsets, timestamps, window score, mean rank, rank spread, mean SNR,
minimum elevation, peak rain, and the minutes inside the window.

### Conflict analysis

The page compares every pair of available windows. It marks overlap duration or
the gap between two windows, then presents:

- A catalogue of selectable payload cards.
- A pass timeline with each window positioned against the pass.
- A conflict summary for the selected/preferred payload.
- A conflict list and comparison table with availability, duration, mean rank,
  score, and conflict count.
- Window evidence for the selected row, including the best pass minute.

The preferred payload is page-local UI state. Selecting or preferring a window
does not reserve a ground-station contact and does not send a scheduling write
to the backend. The page intentionally exposes the independent optima and
their overlap rather than inventing a conflict-free reschedule.

### Handoff actions

The operator can:

- Copy schedule JSON.
- Download schedule JSON.
- Open the selected payload in Analytics.
- Replay the selected payload in Simulator.
- Return to the live Tracker.

The exported handoff is informational; a real transmission reservation is not
implemented here.

## `/ai-logs` — inference history and explainability audit

Sources:

- `frontend/src/app/ai-logs/page.tsx`
- `frontend/src/components/inference/InferenceLogsPageClient.tsx`
- `frontend/src/lib/inference/history.ts`
- `frontend/src/lib/inference/derivations.ts`

AI Logs is the audit workspace for completed `simulate-pass` calls. It does not
run a new inference when opened.

### History restoration

The page reads browser-local records from:

- `orbiqt:inference-history:v1`, limited to 80 records.
- `orbiqt:inference-events:v1`, limited to 320 events.

On startup, `migrateInferenceHistory()` attempts to merge the browser cache
with the server-backed endpoints:

```text
GET  /api/inference/history?limit=80
POST /api/inference/backfill
```

The server is treated as authoritative, while the local cache keeps the page
responsive if the backend is temporarily unavailable. Records are merged by
ID and sorted newest first.

### Page sections

- **Satellite filter:** Filters stored decisions by satellite without rerunning
  inference.
- **History list:** Shows run time, best minute, ordinal score, latency, number
  of available payload windows, and LLM narrative status.
- **Decision snapshot:** Shows pass ID, selected minute, rank score, latency,
  minutes scored, each payload window, and SHAP additivity status.
- **Configuration detail:** Shows the exact satellite, station, elevation,
  frequency, EIRP, and G/T used for that run.
- **SHAP detail:** Displays signed feature bars, base/effects/rank equation,
  and the stored Markdown narrative when one was received.
- **Cross-run influence:** Aggregates each feature’s mean absolute contribution,
  signed direction, positive/negative counts, and number of runs where it was
  dominant.
- **Latency trend:** Shows average, P95, fastest, and slowest client-observed
  backend latency over the filtered runs.
- **Inference event stream:** Shows request issued, pass found, minutes scored,
  best minute, windows computed, SHAP computed, narrative status, and failures.
  Events linked to a record can jump to its decision snapshot.

If there are no records, the page directs the operator to Analytics, Simulator,
or Payloads. Successful `simulate-pass` calls create the records; opening this
page alone does not.

## `/validation` — historical model validation

Sources:

- `frontend/src/app/validation/page.tsx`
- `frontend/src/components/validation/ValidationPageClient.tsx`
- `frontend/src/hooks/useHistoricalValidation.ts`
- `frontend/src/lib/validation/derivations.ts`
- `frontend/src/lib/validation/model-metrics.ts`

Validation compares a historical pass’s measured SNR optimum with the
pairwise-ranker’s predicted optimum. It is separate from the next-pass
operational analysis.

### Loading evidence

The page loads published model metadata once:

```text
GET /model-info
```

The operator can then either enter a pass ID or draw a random historical pass:

```text
POST /simulate-test-pass?pass_id=...
POST /simulate-test-pass
```

The frontend normalizes the response before rendering it. It rejects invalid
timestamps, duplicate timestamps, mixed pass IDs, missing measured optima, or
missing predicted optima. This prevents a malformed replay from being shown as
valid evidence.

### Result sections

- **Published evidence cards:** NDCG, Kendall tau, training/test pass counts,
  and the loaded model version. These metrics come from model metadata, not
  from the currently selected pass.
- **Verdict strip:** Pass ID, number of scored minutes, blind-test/training
  split, top-minute timing error, and SNR opportunity gap.
- **Historical replay chart:** Measured SNR and model rank use separate axes;
  actual and predicted optima are marked separately. Clicking the chart pins a
  row.
- **Pinned-minute panel:** Jump directly to the measured optimum or model
  optimum and inspect the selected row’s SNR, rank, elevation, and range.
- **Link-budget evidence:** Plots free-space path loss and atmospheric loss
  for the replay and shows the pinned values.
- **Feature reference:** Documents the seven ranker inputs: slant range,
  elevation, rain rate, humidity, cloud cover, F10.7 solar flux, and K-index.
  It also calls out `rain_rate_delta` and `elevation_vs_range` as computed
  runtime values that are not ranker inputs.
- **Minute evidence table:** Lists every chronological sample with timestamp,
  measured SNR, predicted rank, range, elevation, losses, and actual/predicted
  markers.

The selected pass ID is mirrored into `?pass_id=...` with
`history.replaceState`, so a replay can be refreshed or shared without making
the page automatically run a request on the server.

## `/cpss` — live CPSS fleet scheduling

Sources:

- `frontend/src/app/cpss/page.tsx`
- `frontend/src/components/cpss/CpssPageClient.tsx`
- `frontend/src/hooks/useCpssStream.ts`
- `frontend/src/lib/cpss/types.ts`

CPSS is the fleet-level scheduling workspace. It does not use the single-
satellite mission configuration bar; it uses a backend profile containing the
fleet and one or more ground stations.

### Status and stream lifecycle

On load, `useCpssStatus` requests:

```text
GET /api/cpss/status
```

The page displays policy/device state, gate temperature, elevation threshold,
TLE seeding state, lambda, step duration, ISL range, and the configured profile.

Start scheduling opens:

```text
GET /api/cpss/stream
```

Optional stream query parameters are `steps`, `interval`, and `profile_id`.
The stream reports:

1. `phase`: connecting, loading, or propagating, with human-readable progress.
2. `started`: the resolved profile and planned number of steps.
3. `frame`: each fleet decision step.
4. `report`: final run totals and satellite reports.
5. `failed`: a terminal error.

The hook validates every event with the CPSS Zod schemas, keeps the latest 240
frames for the activity view, and closes the EventSource on report, failure, or
unmount. Stop closes the stream and marks an active run complete locally.

### Live run view

While frames arrive, the page shows:

- **Live totals:** Value of Information delivered, VoI per Joule, priority
  capture, fleet health, battery, and transmission counts.
- **Constellation view:** Satellite positions, links, stations, timestamps,
  decision states, and the selected satellite.
- **Gate factorization:** Semantic, channel, and coordination gate readings
  for the selected satellite. If no satellite is selected, the page prefers an
  active transmitter, then the first satellite.
- **Gate activity:** Distribution/activation statistics from the current
  totals, not just a single gate mean.
- **Fleet table:** Per-satellite live state and final report values when
  available.

### Completion and reference material

When the `report` event arrives, the page shows total steps, real-geometry time,
total value, sensing events, VoI per Joule, priority capture, and minimum
battery. `PublishedResults` displays the checked-in comparison material from
`frontend/src/lib/cpss/published-results.json`; it is reference material rather
than a live run result.

The page links back to Simulator for a single-pass replay and Analytics for the
SHAP explanation of a pass-ranking decision.

## Cross-page workflows

### One mission configuration, several views

Tracker, Analytics, Simulator, Payloads, and AI Logs share the mission context
provider. A satellite or RF/station change is therefore visible across those
routes after navigation. The pass-producing pages use the same configuration-
keyed React Query cache, so an already calculated result can be reused.

### Payload handoff

Tracker can open a payload in Analytics. Analytics and Payloads can open the
same payload in Simulator. The payload key is carried through the URL query
string, while the pass result itself is found through the shared query cache or
recalculated when missing.

### Explainability handoff

Analytics renders the current SHAP receipt immediately with the pass result.
AI Logs stores the same numeric receipt and allows the operator to compare
feature influence and latency across multiple runs. The optional language-model
narrative is secondary in both pages; a failed narrative does not invalidate
the numeric receipt.

### Live versus simulated values

The Tracker’s live-orbit response is a current geometry/position feed. The
Analytics and Simulator responses are pass-analysis results with minute-level
weather, signal, rank, and payload-window fields. The UI labels these contexts
separately and explicitly warns that live-orbit SNR is not directly comparable
with pass-analysis SNR.

## What the frontend does not do

- It does not train or retrain the pairwise ranker.
- It does not calculate the authoritative physics or link budget; those values
  come from FastAPI responses.
- It does not reserve a transmission when a payload is preferred or exported.
- It does not authenticate the Sign in action yet.
- It does not turn the marketing metrics on `/` into live telemetry.
- It does not silently treat an old pass result as current after the mission
  configuration changes.

## Source map

| Concern | Primary files |
| --- | --- |
| Routes and metadata | `frontend/src/app/*/page.tsx` |
| Global shell | `frontend/src/app/layout.tsx`, `frontend/src/app/providers.tsx`, `frontend/src/components/Navbar.tsx` |
| Mission state | `frontend/src/lib/mission/MissionConfigProvider.tsx`, `frontend/src/lib/mission/config.ts` |
| API and schemas | `frontend/src/lib/api/client.ts`, `frontend/src/lib/api/schemas.ts`, `frontend/src/lib/api/types.ts` |
| Pass request/cache | `frontend/src/hooks/usePassAnalysis.ts` |
| Live orbit | `frontend/src/hooks/useLiveOrbit.ts`, `frontend/src/components/tracker/*` |
| Playback | `frontend/src/hooks/usePassPlayback.ts`, `frontend/src/components/simulator/*` |
| Payload scheduling | `frontend/src/lib/payloads/derivations.ts`, `frontend/src/components/payloads/*` |
| Inference audit | `frontend/src/lib/inference/history.ts`, `frontend/src/lib/inference/derivations.ts`, `frontend/src/components/inference/*` |
| Validation | `frontend/src/hooks/useHistoricalValidation.ts`, `frontend/src/lib/validation/*`, `frontend/src/components/validation/*` |
| CPSS | `frontend/src/hooks/useCpssStream.ts`, `frontend/src/lib/cpss/types.ts`, `frontend/src/components/cpss/*` |
