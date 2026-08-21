# Page 03 Plan: Pass Playback Simulator

Route: `/simulator`

Status: planning only

References:

- `design.md` — visual system and implementation rules.
- Frontend rebuild specification — authoritative data and behaviour contract.
- `plans/01-analytics.md` — shared pass-analysis and mission-configuration foundation.
- `plans/02-live-tracker.md` — Cesium, operational shell, and activity-state foundation.
- `backend/main.py` — current `POST /simulate-pass` implementation.

## 1. Why this page comes next

Analytics now answers **when to transmit and why**, while Tracker answers **where the satellite is now**. The next page should make the already-computed pass understandable as a sequence:

> How do signal quality, model ranking, weather, and orbital position change minute-by-minute through this pass?

`/simulator` is the right third page because it does not require a new backend endpoint. It reuses the exact `POST /simulate-pass` result and query key already shared by Analytics and Tracker, then adds a client-side playhead over `pass_data`.

This page also proves that the same result can support three different operator workflows without duplicate requests:

- Analytics: compare the entire pass and explain the decision.
- Tracker: combine live position with the next scheduled pass.
- Simulator: replay the calculated pass one minute at a time.

The old simulator is a behavioural reference only. Its fabricated satellite-health telemetry, synthetic ionospheric delay, hardcoded status claims, duplicate live-orbit globe, and direct API calls must not return.

## 2. Product decisions fixed by this plan

1. The route is `/simulator`; the public landing page remains `/`.
2. The page reuses the shared `usePassAnalysis(config)` cache. It does not create a simulator-specific request or response type.
3. Entering the route never automatically calls the expensive endpoint. A matching cached result renders immediately; otherwise the user explicitly runs the pass analysis.
4. Playback is entirely client-side over `pass_data`. No request is made for each playback minute.
5. One real second represents one simulated minute at `1×` speed.
6. Playback provides play, pause, restart, previous, next, scrub, and speed controls.
7. The chart always shows the complete pass. A visible playhead connects the chart to the current-minute readouts.
8. SNR and rank score use separate axes because rank is ordinal and unbounded. Rain gets a separate aligned lane rather than sharing the SNR scale.
9. The selected payload window is highlighted using its real inclusive offsets.
10. The globe shows the pass **sub-satellite ground track**, not the current live orbit.
11. `pass_data` has latitude and longitude but no orbital altitude. The simulator must not invent altitude; the marker is explicitly presented as a ground-track position.
12. The page displays raw K-index and F10.7 flux. It does not display invented ionospheric delay, bus voltage, thermal state, or synthetic cloud values.
13. A playback log describes already-computed minute scores. It must not claim that a new model inference happens every second.
14. Changing mission configuration pauses and resets playback. The result for the previous configuration is never presented as current.
15. UTC is the primary operational time. Local time is secondary and always labelled.

## 3. Scope

### Included

- New `/simulator` route and metadata.
- Route-aware desktop and mobile navigation entry.
- Existing global mission context plus a reusable inline link-budget editor.
- Explicit `Run pass simulation` / `Recalculate` action.
- Matching-cache reuse from `/analytics` and `/tracker`.
- Deterministic playback engine with complete transport controls.
- Synchronized pass chart, rain lane, selected-window span, best-minute marker, and playhead.
- Current-minute geometry, signal, model, weather, and space-weather readouts.
- Cesium pass ground-track globe driven by the playhead.
- Truthful playback event list.
- Empty, loading, error, ready, playing, paused, complete, and stale-config states.
- Responsive, keyboard-accessible, and reduced-motion behaviour.

### Excluded

- A second live-orbit subscription or live-position globe.
- New backend endpoints or backend playback sessions.
- Multi-pass comparison or conflict resolution; that belongs to `/payloads`.
- Full historical inference browsing; that belongs to `/ai-logs`.
- Historical true-vs-predicted validation; that belongs to `/validation`.
- Raw SHAP explanation duplication; Analytics remains the detailed explanation page.
- Fabricated satellite health, voltage, thermal, ionospheric delay, or telemetry.
- Treating rank score as a probability, percentage, confidence, or physical unit.
- Pretending F10.7 varies during the pass when the backend currently returns a constant value.

## 4. Route and application-shell plan

### 4.1 Route map after Page 03

| Route | Status | Purpose |
| --- | --- | --- |
| `/` | Existing | Public landing page |
| `/tracker` | Existing | Live satellite and next contact |
| `/analytics` | Existing | Best minute, payload windows, and explanation |
| `/simulator` | New | Minute-by-minute pass playback |
| `/payloads` | Planned | Payload overlap and scheduling trade-offs |
| `/ai-logs` | Planned | Inference and explainability history |
| `/validation` | Planned | Historical model validation |

### 4.2 Navbar behaviour

- Add `Simulator` to the operational navigation configuration.
- Treat `/tracker`, `/analytics`, and `/simulator` as operational routes.
- Replace pathname-specific ternaries with a route-to-active-key map before adding the third route.
- Preserve the mathematically centered capsule and current desktop dimensions.
- Retain Simulator in the mobile menu; no operational page may disappear below `800px`.
- Landing-section links remain absolute (`/#solutions`, `/#why`, `/#insights`) from this route.

### 4.3 Mission context

- Render the existing `MissionContextBar` directly below the fixed navbar.
- It remains the compact always-visible summary of satellite, station, frequency, link budget, UTC time, and backend state.
- The simulator also exposes an inline editor because configuration is part of this workflow.
- Extract the form body from `MissionConfigDialog` into a shared `MissionConfigForm` so the dialog and simulator use identical validation and labels.
- Inputs edit a local draft. They do not change global configuration on every keystroke.
- `Apply and simulate` validates the full draft, commits it globally, and explicitly starts/reuses the matching pass query.
- `Apply only` is optional; if included, it commits the configuration and returns the page to the not-yet-run state.

## 5. Design direction from `design.md`

### 5.1 Visual hierarchy

This is an operational workspace, not a marketing page. Do not use the landing-page hero scale.

Hierarchy:

1. Fixed global navbar.
2. Compact mission context bar.
3. Small page heading with playback status and pass identity.
4. Main chart and transport as the dominant surface.
5. Current-minute readout as the second visual anchor.
6. Globe and environment details as supporting context.
7. Playback log and compact operational footer.

Use one `h1`, sized around `clamp(32px, 4vw, 52px)`, with a short one-line introduction. Avoid the oversized interior hero pattern that previously created large empty areas.

### 5.2 Layout

- Every primary region uses `.site-shell` for equal gutters.
- Desktop main workspace: `minmax(0, 8fr) minmax(290px, 4fr)`.
- Secondary workspace: globe `7fr`, atmospheric/orbital details `5fr`.
- Collapse to one column at `800px`.
- Reduce chart/readout gaps around `1100px` before collapsing.
- Do not enforce viewport-height sections. Content determines page height.
- Keep the chart at a useful `420–520px` desktop height and at least `340px` mobile height.
- Keep the globe around `420–520px` desktop and `340–420px` mobile.

### 5.3 Color and surfaces

- Canvas: `--paper` with the restrained existing star/radial atmosphere.
- Primary panels: `--paper-2`, standard border, `14px` radius.
- Orange: current playhead, selected payload, best-minute marker, and primary actions.
- Green: available/complete states only.
- Warm yellow: warning or degraded state only.
- SNR and rank require distinguishable chart encodings that remain readable without relying on color alone: solid vs dashed line, labels, and tooltip values.
- Use one `BorderGlow` at most, around the active playback/readout group if it improves focus.
- Do not use `TiltedCard`, `CardSwap`, or looping card motion in a data-reading workspace.

### 5.4 Typography

- Poppins only, weights `400–700`.
- Body copy is at least `15px` desktop and `14px` mobile.
- Current values use `22–32px` with clear adjacent units.
- Metadata uses `12–14px`; never shrink chart labels below readable size.
- Use sentence case for controls and headings.
- Keep `rank score` wording explicit and pair it with `Ordinal model output` helper text.

### 5.5 Motion

- Heading and status reveal once on entry.
- Main panels use restrained `data-scroll-reveal="up"` wrappers.
- The playhead moves with a `180–240ms` linear transition at normal playback speed.
- Globe marker movement is direct or lightly interpolated; the camera does not fly each minute.
- Selected payload and best-minute states use border/opacity transitions, not scale pulses.
- Playback itself is functional motion and remains available under reduced motion; decorative interpolation and chart entrance animation are disabled.
- Never attach generic reveal transforms directly to the Cesium viewer or Recharts positioned layers.

## 6. Page information architecture

```text
Global fixed navbar
Mission context bar

Compact page heading
  title + purpose
  cached/fresh/stale status + pass ID + result age

Configuration surface
  satellite + station + link budget draft
  Apply and simulate

No-result / loading / error state
or
Loaded playback workspace
  chart and selected payload control
  playback transport + scrubber
  current-minute readout

  pass ground-track globe
  atmosphere + space weather + orbital position

  truthful playback event list
  links to Analytics / Payload scheduling

Shared operational footer
```

## 7. Detailed page blocks

### 7.1 Compact heading and run identity

Heading:

- Eyebrow: `PASS SIMULATOR`.
- H1: `Replay the pass.`
- Supporting copy: one sentence explaining that one playback step equals one predicted pass minute.

Status cluster:

- No result: `Ready to calculate`.
- Loading: `Calculating pass`.
- Ready/paused: `Ready at minute 0` or `Paused at minute N`.
- Playing: `Playback active · 1×`.
- Complete: `Pass complete`.
- Error: `Simulation unavailable`.

Loaded metadata:

- `pass_id`.
- Satellite parsed from the response identity, with configured satellite as fallback.
- Pass start/end in UTC.
- Number of pass minutes.
- Backend `latency_ms`.
- Cache/result age using React Query `dataUpdatedAt`.

### 7.2 Link-budget configuration surface

Fields:

- Satellite selector using the shared exact-name typeahead.
- Latitude, `[-90, 90]`.
- Longitude, `[-180, 180]`.
- Station altitude, `>= 0 m`.
- Downlink frequency, `> 0 GHz`.
- Satellite EIRP, finite `dBW`.
- Ground-station G/T, finite `dB/K`.

Interaction rules:

- Keep committed configuration and draft configuration separate.
- Inline validation appears next to the relevant field and in an error summary.
- Enter may submit only when focus is inside the form and the draft is valid.
- Satellite selection must commit an exact backend-listed name.
- Applying a different config pauses playback, resets the playhead, and switches to the matching query key.
- Do not silently coerce invalid or empty numeric input to zero.
- The primary action is `Apply and simulate`; use `SpecularButton`.
- The surface may collapse to a summary on mobile after a result loads, but all fields remain reachable.

### 7.3 Playback transport

Controls, left to right:

- Restart.
- Previous minute.
- Play / Pause.
- Next minute.
- Speed selector: `0.5×`, `1×`, `2×`, `4×`.
- Current position label: `Minute 4 of 12`.
- Accessible range scrubber spanning `0` to `pass_data.length - 1`.

Playback rules:

- Initial index is `0`, paused.
- At `1×`, advance one index every `1000ms`.
- At `0.5×`, advance every `2000ms`; `2×` every `500ms`; `4×` every `250ms`.
- Step forward/back pauses playback and clamps to the valid range.
- Scrubbing pauses playback and moves directly to the selected index.
- Restart sets index `0`; it does not automatically start unless the user explicitly presses Play.
- Play at the final index restarts at `0` and begins playback.
- Reaching the final index sets state to complete and stops the timer.
- Route unmount, config change, result change, and page visibility loss clear the active timer.
- Never copy the full pass into a growing `playbackData` array. Derive current and prior minutes from the result plus `currentIndex`.

Keyboard behaviour:

- Space toggles play/pause only while the transport region is focused and not while editing an input.
- Left/Right arrows step when the scrubber or transport region owns focus.
- Home/End jump to first/last minute through native range-input behaviour.
- Every icon-only control has an `aria-label` and visible focus ring.

### 7.4 Synchronized pass chart

Use the installed Recharts dependency. Create two vertically aligned chart lanes sharing the same X domain and tooltip index.

#### Signal and model lane

- X: `timestamp`, labelled UTC.
- Left Y: `snr_db`, dB, solid line.
- Right Y: `rank_score`, ordinal model output, dashed line.
- Current playhead: orange vertical reference line.
- Best predicted minute: distinct marker from `is_best_predicted` and `best_time_instance.minute_offset`.
- Selected payload: translucent orange `ReferenceArea` from start offset through inclusive end offset.

#### Weather lane

- Same X domain and plot margins as the signal lane.
- Y: `rain_rate_mmh`, mm/h.
- Compact height; it must not share the SNR axis.
- The same playhead and selected-window area align exactly with the upper lane.

Tooltip for any minute:

- UTC and local time.
- Minute offset.
- SNR in dB.
- Rank score with ordinal label.
- Rain rate in mm/h.
- Slant range in km.
- Elevation in degrees.
- Best-minute state.

Interaction:

- Hover reads any minute without changing playback.
- Click/tap on a minute pauses and scrubs to it.
- Selecting a payload changes only the highlighted span; it does not restart playback.
- Query parameter `?payload=telemetry_1min|imagery_3min|sar_5min` may initialize the selection for continuity with Analytics.
- Unavailable windows remain visible but disabled with the backend reason.

### 7.5 Current-minute readout

The current record is always `result.pass_data[currentIndex]`.

Primary values:

- UTC timestamp and labelled local time.
- `snr_db` in dB.
- `rank_score` with `Ordinal model output` helper text.
- `elevation_deg` in degrees.
- `slant_range_km` in km.
- `rain_rate_mmh` in mm/h.

State emphasis:

- When `is_best_predicted` is true, show `Model-selected best minute` with orange accent and a Lucide `Sparkles` or `Target` icon.
- Do not call this a probability, confidence percentage, or guaranteed optimum.
- When the current minute is inside the selected payload window, show the payload label and its position inside the window, such as `Imagery minute 2 of 3`.

### 7.6 Atmospheric and space-weather panel

Show only response-backed fields:

- Cloud cover `%`.
- Humidity `%`.
- Planetary K-index `0–9`.
- F10.7 solar flux `sfu`.

Honesty labels:

- Weather: forecast input used by the pass model.
- K-index: one current planetary reading, typically constant across this pass.
- F10.7: fixed backend model input (`135 sfu` today), not a live varying series.

Do not show:

- Ionospheric delay.
- Fabricated scintillation unless a future design clearly labels it as a K-index-derived band.
- Synthetic cloud fallback.
- Satellite health, voltage, temperature, or hardware state.

### 7.7 Orbital position and pass globe

Current-minute position:

- `sat_lat`, formatted north/south.
- `sat_lon`, formatted east/west.
- Ground station latitude/longitude from the committed config.
- Elevation and range remain in the current-minute readout.

Globe scene:

- Reuse the existing Cesium/Resium dependency and local Natural Earth asset path.
- Render the complete pass ground track from all `sat_lat`/`sat_lon` records.
- Render the current playhead marker at the current sub-satellite point.
- Render the configured ground-station marker.
- Highlight the selected payload segment on the track when available.
- Highlight the best-minute point separately.
- Handle antimeridian crossings without drawing a false chord across the globe.
- Frame the complete pass once when a new result loads.
- Do not move the camera on each playback tick.
- Provide Reset view; user rotation/zoom remains under user control.

Altitude rule:

- `/simulate-pass` does not return satellite altitude.
- Render the path as a ground track on or just above the ellipsoid for visibility.
- Label it `Sub-satellite ground track`.
- Do not reuse live-orbit altitude or invent a constant orbital altitude.

Implementation direction:

- Extract common Viewer setup and imagery configuration from `CesiumOrbitGlobe` into a small shared Cesium scene utility or base component.
- Add a simulator-specific SSR-safe `PassPlaybackGlobe` boundary rather than forcing live-orbit response types into the tracker component.

### 7.8 Truthful playback log

The backend scores the whole pass before playback begins. The log therefore represents replay, not live inference.

Derived entries for minutes `0..currentIndex`:

- Timestamp.
- Minute offset.
- Rank score.
- SNR.
- Optional factual flags: entered selected payload, best minute reached, payload window completed.

Copy examples:

- `12:41 UTC · Replayed minute 3 · rank 1.82 · SNR 8.4 dB`.
- `12:43 UTC · Model-selected best minute reached`.
- `12:45 UTC · Imagery window completed`.

Rules:

- Do not append duplicate events when the user scrubs backward and forward.
- Derive the visible list from pass data and the current index.
- Announce only major state changes to screen readers; do not live-announce every tick.
- Session-level events such as simulation requested, result received, playback started, paused, completed, and failed can use the shared operational event shape.
- Generalize `TrackerEvent` / `ActivityFeed` naming before reuse; avoid simulator CSS depending on `.tracker-*` class names.

### 7.9 Cross-page actions and footer

Actions:

- `Explain this decision` → `/analytics` with the selected payload query parameter.
- `Compare payload windows` → `/payloads` only after that route exists; until then, omit it rather than ship a dead link.
- Copy current-minute values as a small structured text block.

Footer:

- Reuse the compact operational footer pattern.
- Do not add a marketing hero or large CTA below the workspace.

## 8. Playback state model

Keep network state and playback state separate.

### 8.1 Network/result state

| State | Meaning | UI |
| --- | --- | --- |
| Hydrating | Mission config not restored yet | Stable page shell and field skeleton |
| Idle | No matching cached result | Configuration + explicit run action |
| Loading | `/simulate-pass` is running | Keep controls disabled; progress copy and chart skeleton |
| Loaded | Valid matching result | Initialize playback at index 0 |
| Error | Network/backend/schema error | Exact message, recovery guidance, Retry |
| No upcoming pass | Backend could not find one | Honest empty state; suggest changing satellite/station |
| Stale config | Visible result belongs to previous draft/commit | Pause; label stale; do not present as current |

### 8.2 Playback state

| State | Meaning | Controls |
| --- | --- | --- |
| Ready | Loaded at index 0, not started | Play, step, scrub enabled |
| Playing | Timer advances index | Pause, scrub, speed enabled |
| Paused | User stopped mid-pass | Play, step, scrub enabled |
| Complete | Final index reached | Restart and Play enabled |

The chart, readouts, globe, and playback log all derive from the same `currentIndex`; they may never maintain separate playheads.

## 9. API, cache, and data plan

### 9.1 Endpoint

No new API client function is needed. Reuse:

```text
simulatePass(config, signal)
  POST /simulate-pass
  validated LinkBudgetConfig request
  validated SimulatePassResponse result
  HTTP-200 error-body detection
  typed ApiError
```

No component constructs the backend URL directly.

### 9.2 Query key and fetch policy

Canonical key:

```text
["simulate-pass", missionConfigKey(config)]
```

Rules:

- `usePassAnalysis` remains the only owner of this query.
- Read a matching cached result immediately on entry.
- Run only from explicit `Apply and simulate`, `Run simulation`, or `Retry` actions.
- Deduplicate an identical in-flight Analytics or Tracker request through React Query.
- Keep the existing bounded stale/cache times unless operational testing shows a reason to change them.
- A different config creates a different key and cannot reuse the old result as current.
- Abort obsolete requests on config change or unmount.
- Record `dataUpdatedAt` for result age; do not fabricate a run timestamp from pass timestamps.

### 9.3 Response fields used

| Response field | Simulator use |
| --- | --- |
| `pass_id` | Identity and response satellite context |
| `latency_ms` | Run metadata |
| `best_time_instance` | Best marker and metadata |
| `payload_windows` | Selection and chart span |
| `pass_data` | Playback source of truth |
| `shap_receipt` | Not rendered in detail; link to Analytics |

### 9.4 Data-integrity rules

- Validate at least one pass minute through the existing Zod schema.
- Clamp playhead indices after every result change.
- Use `rank_score`, never `predicted_rank`, for `/simulate-pass`.
- Derive window end as `start + duration - 1` inclusive.
- Treat all three payload windows independently; one unavailable payload does not break playback.
- Echo response/pass identity where possible instead of assuming the requested satellite was honoured.
- Never combine `/live-orbit` SNR with pass SNR.

## 10. Shared derivations and playback engine

### 10.1 Pure derivations

Add reusable functions:

- `clampPlaybackIndex(index, length)`.
- `playbackIntervalMs(speed)`.
- `minuteAtIndex(passData, index)`.
- `minutesThroughIndex(passData, index)`.
- `isMinuteInsideWindow(minuteOffset, window)`.
- `positionInsideWindow(minuteOffset, window)`.
- `windowTrackPoints(passData, window)`.
- `formatPlaybackPosition(index, length)`.
- `passTrackSegments(passData)` for antimeridian-safe geometry.
- `buildPlaybackEntries(result, currentIndex, selectedPayload)`.

Reuse existing:

- `PAYLOADS`.
- `windowEndOffset`.
- `windowMinutes`.
- `passBounds`.
- `parseResponseSatellite`.
- coordinate and numeric formatters where appropriate.

### 10.2 `usePassPlayback`

Create a focused client hook:

```text
usePassPlayback(passData)
  currentIndex
  currentMinute
  status
  speed
  play()
  pause()
  restart()
  step(delta)
  seek(index)
  setSpeed(speed)
```

Responsibilities:

- Own exactly one scheduled timeout.
- Clear it on every dependency change and unmount.
- Reset when result identity changes.
- Pause on document visibility loss.
- Expose deterministic state without owning API data, chart state, or mission config.
- Avoid stale closures with functional updates or stable refs.

## 11. Frontend architecture

Recommended structure:

```text
frontend/src/app/simulator/
  page.tsx
  simulator.css

frontend/src/components/simulator/
  SimulatorPageClient.tsx
  LinkBudgetEditor.tsx
  PlaybackTransport.tsx
  PassPlaybackChart.tsx
  CurrentMinuteCard.tsx
  EnvironmentPanel.tsx
  PassPlaybackGlobe.tsx
  CesiumPassPlaybackGlobe.tsx
  PlaybackLog.tsx

frontend/src/components/mission/
  MissionConfigForm.tsx
  MissionConfigDialog.tsx

frontend/src/components/shared/
  ActivityFeed.tsx
  OperationalFooter.tsx

frontend/src/hooks/
  usePassAnalysis.ts
  usePassPlayback.ts

frontend/src/lib/simulator/
  derivations.ts
  types.ts

frontend/src/lib/events/
  types.ts
  OperationalEventProvider.tsx   (only if the shared event refactor is completed here)
```

Responsibilities:

- `page.tsx`: server metadata and route composition only.
- `SimulatorPageClient`: coordinates config draft, pass query, payload selection, playback, and page states.
- `LinkBudgetEditor`: accessible form UI using the shared validation contract.
- `PlaybackTransport`: control semantics only.
- `PassPlaybackChart`: visualization and chart-to-seek interaction.
- `usePassPlayback`: timer and playhead state only.
- `PassPlaybackGlobe`: SSR-disabled boundary and fallback.
- `CesiumPassPlaybackGlobe`: Cesium entities and camera controls.
- `PlaybackLog`: derived display of already-computed minutes.
- `derivations.ts`: pure functions with unit tests.

## 12. Dependencies

No new dependency is expected.

Reuse:

- `@tanstack/react-query` for shared cached analysis.
- `recharts` for synchronized charts.
- `cesium` and `resium` for the pass globe.
- `zod` for existing typed API validation.
- `lucide-react` for controls and status icons.
- existing `SpecularButton`, `BorderGlow`, scroll reveal, and async-state patterns.

Do not add another chart library, globe library, playback library, or animation framework for this page.

## 13. Implementation sequence

The requested workflow remains: build the page from `design.md` first, then connect it to the existing backend/cache.

### Phase A — Design-system prototype

1. Create `/simulator` route, metadata, and isolated stylesheet.
2. Add Simulator to route-aware desktop/mobile navigation.
3. Reuse `MissionContextBar` and extract the operational footer if still duplicated.
4. Build the compact heading and result-status cluster.
5. Build the configuration surface using design tokens and truthful placeholder states.
6. Build the 8/4 chart-and-readout workspace.
7. Build playback transport and range-control layout.
8. Build secondary globe/environment layout with a stable globe shell.
9. Build the playback-log shell.
10. Verify spacing, type size, equal gutters, and responsive stacking against `design.md`.

Fixture rules:

- Typed fixture data may be used only during Phase A.
- It must be visibly labelled as preview data.
- It must never be reachable in a production runtime branch.
- It is removed when Phase C begins.

### Phase B — Playback foundation

1. Add simulator derivations and unit tests.
2. Implement `usePassPlayback` with one cancellable timer.
3. Bind fixture data to play, pause, restart, step, seek, and speed.
4. Synchronize chart playhead, current-minute card, and playback log.
5. Add keyboard controls and reduced-motion behaviour.
6. Test end-of-pass restart, clamping, and visibility pause.

### Phase C — Shared cache and backend connection

1. Reuse `usePassAnalysis(config)` without changing its query key.
2. Render matching cached results immediately.
3. Bind explicit simulation action to `pass.run()`.
4. Extract and reuse the mission config form with exact validation.
5. Bind every chart/readout field to real `pass_data`.
6. Bind payload selection and inclusive highlight spans.
7. Add exact backend/network/no-pass error states.
8. Remove every fixture runtime path.
9. Confirm Analytics and Tracker still reuse the same result without an extra request.

### Phase D — Globe and operational events

1. Extract reusable Cesium scene setup without changing Tracker behaviour.
2. Add the SSR-safe simulator globe boundary.
3. Render antimeridian-safe pass ground track, station, best point, selected payload segment, and playhead marker.
4. Frame once per result and preserve user camera control during playback.
5. Add WebGL/imagery fallbacks with numeric data still available.
6. Generalize the current tracker event types/styles only as far as needed for reusable operational events.
7. Add truthful request and playback events.

### Phase E — Hardening

1. Test direct route entry with no cache.
2. Test entry with a matching Analytics cache.
3. Test config changes before, during, and after a request.
4. Test short passes and independently unavailable payloads.
5. Test long names and pass IDs.
6. Test timer cleanup, background tab behaviour, and rapid speed changes.
7. Test antimeridian crossing and Cesium failure.
8. Verify accessibility and all required widths.
9. Run lint and production build without new warnings.

## 14. Testing plan

### Unit tests

- Playback interval for every supported speed.
- Index clamping for empty, first, middle, and final positions.
- Play at final index restarts correctly.
- Inclusive payload membership.
- Position within selected payload window.
- Current-minute lookup.
- Playback-log derivation without duplicates.
- Antimeridian track segmentation.
- Query key changes for every config field.
- `rank_score` remains distinct from historical `predicted_rank`.

### Component tests

- No matching cache renders the explicit-run state.
- Matching cache renders without a network request.
- Loading disables playback and config submission appropriately.
- Play advances exactly one index at `1×`.
- Pause cancels advancement.
- Step and scrub pause playback.
- Speed change updates cadence without skipping the current record.
- All chart/readout/globe consumers receive one shared index.
- Best-minute state appears only on the marked minute.
- Unavailable payload cannot be selected as active.
- F10.7 is labelled constant/model input.
- Invented health and ionospheric values are absent.
- Config change pauses and resets playback.
- Reduced motion keeps every value and control usable.

### Integration tests

- Analytics run → navigate to Simulator → cached pass loads at minute 0 without another POST.
- Tracker run → navigate to Simulator → same cache is reused.
- Direct Simulator entry → run → result → play to completion → restart.
- Backend HTTP 200 error body renders the exact error.
- Network failure renders a distinct connection error and Retry.
- No upcoming pass renders configuration guidance.
- Change config during an in-flight request aborts or isolates the old result.
- Selected payload query parameter initializes the correct window.
- Chart click seeks the readout, globe, and log together.
- Cesium bundle remains client-only.

### Visual checks

- `320`, `375`, `768`, `1024`, `1440`, and `1920px`.
- Equal left/right gutters.
- No navbar, typeahead, tooltip, transport, chart, or globe overlap.
- No horizontal page scrolling.
- Chart axes and legends remain readable at tablet width.
- Mobile transport wraps without shrinking controls below `44px`.
- Current-minute units remain attached to their values.
- Long satellite names and pass IDs truncate accessibly.
- Selected window, best minute, and playhead remain distinguishable without color alone.

### Performance checks

- No automatic `/simulate-pass` request on route mount.
- No duplicate request for a matching in-flight/cached config.
- Only one playback timer exists.
- Playback does not append an ever-growing duplicate data array.
- Chart and globe update only for playhead/result changes.
- Camera does not fly on each minute.
- Cesium listeners and timers are removed on unmount.

## 15. Accessibility requirements

- One H1: `Replay the pass.`
- Transport is grouped and labelled `Pass playback controls`.
- Play/Pause communicates its current action and pressed state.
- Range input has current minute, total minutes, and timestamp in its accessible value text.
- Icon-only buttons have labels and visible orange focus outlines.
- Playback state is available as text, not color alone.
- Chart has a concise text summary and current-minute table alternative.
- Globe has an accessible name and textual coordinate alternative.
- UTC and local times are explicitly labelled.
- Tick updates are not announced every second; only start, pause, complete, error, and best-minute events may use polite announcements.
- Reduced motion disables decorative interpolation and camera flight while keeping playback functional.

## 16. Acceptance criteria

Page 03 is complete when:

- `/simulator` is reachable and active in desktop/mobile navigation.
- The landing page, Analytics, and Tracker layouts remain unchanged.
- The page follows `design.md`, uses equal gutters, and avoids an oversized hero or empty viewport-height regions.
- Mission configuration shows every `LinkBudgetConfig` field and uses shared validation.
- Simulation runs only through the shared typed API client and `usePassAnalysis` query key.
- A matching Analytics/Tracker cache renders without another backend request.
- No expensive request fires automatically on mount or keystroke.
- Playback supports play, pause, restart, previous, next, scrub, and `0.5×/1×/2×/4×` speed.
- One index controls the chart playhead, readouts, globe marker, and log.
- SNR, rank score, and rain use honest separate scales/lanes.
- The selected payload span and best minute use real inclusive offsets.
- Current-minute values and units come directly from `pass_data`.
- Rank score is labelled ordinal and is never presented as confidence or probability.
- The globe shows an antimeridian-safe sub-satellite ground track without invented altitude.
- Camera frames once per result and remains under user control during playback.
- Weather and space-weather fields are truthful; fabricated satellite health and ionospheric values are absent.
- The playback log does not claim that a new inference runs each second.
- Loading, idle, error, no-pass, ready, playing, paused, complete, and stale-config states are distinct.
- The page works at all required widths without overlap or horizontal scrolling.
- Keyboard, focus, text alternatives, and reduced-motion behaviour work.
- Tests, lint, and production build pass without new warnings.

## 17. Deliverables created by this page

Reusable for later pages:

- Deterministic `usePassPlayback` hook.
- Synchronized chart/playhead pattern.
- Simulator-safe pass ground-track globe.
- Shared mission configuration form.
- Generic operational event naming/styles.
- Current-minute readout and environmental panels.
- Payload query-parameter continuity across operational routes.
- Antimeridian track segmentation helpers.

These directly reduce work for `/payloads`, `/ai-logs`, and `/validation`.

## 18. Implementation handoff

When implementation begins:

1. Complete Phase A and visually review the static simulator workspace against `design.md`.
2. Prove the playback engine with typed development fixtures in Phase B.
3. Connect the existing shared pass cache in Phase C and remove fixtures.
4. Add the pass-specific globe in Phase D without changing Tracker camera behaviour.
5. Do not begin `/payloads` until the Page 03 acceptance criteria pass.

No application code is changed by creating this plan.
