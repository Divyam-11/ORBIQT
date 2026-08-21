# Page 02 Plan: Live Satellite Tracker

Route: /tracker

Status: planning only

References:

- design.md — visual system, layout, motion, accessibility, and component rules.
- Frontend rebuild specification — authoritative data and behaviour contract.
- plans/01-analytics.md — shared API, mission configuration, caching, and UI foundations already created.
- backend/main.py — current /live-orbit and /simulate-pass runtime behaviour.

## 1. Why this page comes next

The specification places Live Tracker immediately after Pass Analytics. Analytics established the typed API client, mission configuration, satellite selector, backend status, pass-result cache, and truthful data-display patterns. Tracker adds the remaining core product capability: a live 3D spatial view.

The public landing page remains at /. The specification's former root Live Tracker therefore moves to /tracker.

This page answers:

> Where is the selected satellite now, can the configured ground station see it, and when is the next usable transmission window?

It also restores the 3D globe intentionally excluded from Page 01. The globe will appear here as the dominant live visualization and later be reused by /simulator for pass playback.

## 2. Product decisions fixed by this plan

- Route: /tracker.
- Globe stack: CesiumJS with Resium.
- Globe rendering: imagery-based Earth with a guaranteed no-token fallback.
- Photorealistic Google 3D tiles: optional later enhancement, never the default render path.
- Page heading: compact operational title, not a landing-page-sized hero statement.
- Live orbit polling: approximately every 5 seconds while the tracker is mounted and visible.
- Pass calculation: reuse a matching cached /simulate-pass result first; otherwise require an explicit Calculate next pass action.
- Camera movement: fly on first valid position and committed satellite change only.
- Data policy: omit synthetic rain attenuation and uncalibrated live SNR from the primary UI.
- Landing route: preserved pixel-for-pixel apart from the intentional navigation link.

## 3. Scope

### Included

- New /tracker route and route metadata.
- Tracker entry in the global navbar with an active route state.
- Reuse of MissionContextBar and the full persisted LinkBudgetConfig.
- Typed /live-orbit request and response schemas.
- Shared live-orbit query with five-second polling and cancellation.
- Client-only Cesium globe with:
  - current satellite position;
  - 90-minute forward trajectory;
  - configured ground-station marker;
  - line-of-sight segment when the satellite is above the horizon;
  - stable camera behaviour;
  - imagery and WebGL failure states.
- Live geometric readouts:
  - elevation angle;
  - horizon state;
  - slant range;
  - altitude;
  - sub-satellite latitude and longitude;
  - last update age.
- Next-pass timeline from a matching cached or explicitly requested /simulate-pass result.
- Three truthful payload windows with independent unavailable states.
- Deep-link from a payload window into /analytics with the selected payload.
- Real event feed based only on actual request and state transitions.
- Loading, empty, degraded, stale, reconnecting, error, and loaded states.
- Responsive, keyboard, reduced-motion, and no-WebGL behaviour.

### Excluded

- Pass playback controls; those belong to /simulator.
- Multi-pass or multi-satellite scheduling.
- Payload conflict resolution; that belongs to /payloads.
- Historical inference browsing; that belongs to /ai-logs.
- Model validation metrics and /simulate-test-pass.
- Fabricated satellite health, voltage, thermal, or synthetic operational messages.
- The backend's rain_atten value, because it is a geometry-derived placeholder.
- Comparison of live-orbit SNR with pass-analysis SNR.
- Mandatory Cesium ion, Google Maps, or another paid map token.
- Automatic camera recentering on every five-second response.

## 4. Route and application-shell plan

### 4.1 Route map after Page 02

| Route | State | Purpose |
| --- | --- | --- |
| / | Existing | Public landing page |
| /tracker | New | Live satellite position and upcoming contact |
| /analytics | Existing | Pass ranking, payload windows, and explanation |
| /simulator | Planned | Minute-by-minute pass playback |
| /payloads | Planned | Payload conflict scheduling |
| /ai-logs | Planned | Inference history |
| /validation | Planned | Historical model validation |

### 4.2 Navbar behaviour

- Refactor route-specific navbar branching into one typed navigation configuration.
- Show only implemented routes as operational links; do not add dead links.
- Add Tracker beside Analytics.
- Keep landing-section links absolute when rendered from operational routes.
- Preserve the mathematically centered desktop capsule and the complete mobile menu.
- Use aria-current="page" for /tracker.
- Keep the logo linked to /.

### 4.3 Mission context

Tracker consumes the same persisted configuration as Analytics:

- satellite_name;
- ground-station latitude and longitude;
- station elevation;
- frequency;
- EIRP;
- G/T.

MissionContextBar remains directly below the fixed navbar. Its dropdown must stay above the globe canvas and all tracker surfaces. Changing configuration:

1. commits only a valid satellite from the backend list;
2. changes the live-orbit query key;
3. cancels the previous poll;
4. resets the one-time camera lock;
5. marks any pass result from the previous configuration stale;
6. records a real configuration-change event.

## 5. Design direction from design.md

### 5.1 Visual hierarchy

This is an operational page, so it will not use an oversized marketing hero.

1. Fixed global navbar.
2. Mission context bar.
3. Compact page heading and live status.
4. Large globe surface as the dominant visual.
5. Readout rail beside the globe.
6. Next-pass timeline.
7. Real activity feed.
8. Shared operational footer.

Recommended desktop composition:

    [ Compact title + live status                                  ]
    [                                                            ]
    [                    3D GLOBE                 ][ LIVE READOUTS ]
    [                    8 columns                ][ 4 columns     ]
    [                                                            ]
    [ NEXT PASS TIMELINE                                          ]
    [ REAL ACTIVITY FEED                                          ]

### 5.2 Typography

- Eyebrow: LIVE TRACKER.
- H1: Track the live link.
- Desktop H1 target: clamp(32px, 3.6vw, 52px), weight 600.
- Supporting copy: 15–16px, maximum 65 characters per line.
- Readout values: 24–34px depending on importance.
- Meta labels: 11–13px with restrained tracking.
- Use sentence case and one orange period.
- Do not place large text over the globe.

### 5.3 Color and surfaces

- Page background: existing --paper canvas and sparse star texture.
- Globe shell: dark surface with a subtle one-pixel border.
- Orbit track: muted orange.
- Current satellite: bright orange with a restrained pulse.
- Ground station: off-white marker with orange inner point.
- Visible line of sight: semantic green.
- Below horizon: muted neutral, not red.
- Live connection: green only when a request has actually succeeded.
- Polling/reconnecting: amber/orange.
- Errors: restrained red with text and icon, never color alone.

### 5.4 Motion

- Globe rotates only from user input; no decorative auto-spin.
- Satellite marker moves smoothly between successful poll positions.
- One subtle marker pulse is allowed.
- Camera fly-to runs only on first fix and satellite change.
- Readout values crossfade or interpolate over 180–300ms.
- Timeline and feed use the existing scroll-reveal system.
- No continuous number rolling or high-amplitude card motion.
- Reduced-motion mode removes marker pulse, smooth camera flight, and value interpolation while retaining complete state.

### 5.5 Surface components

- Use a normal bordered surface for the globe because pointer movement belongs to Cesium.
- Do not wrap the globe in SpotlightCard or TiltedCard.
- Use SpotlightCard only for the readout group or pass-summary card.
- Use SpecularButton for Calculate next pass, Retry, and Open in Analytics.
- Use Lucide icons for all controls and status.
- Use BorderGlow once at most, around the active live-contact state.

## 6. Page information architecture

    Global fixed navbar
    Mission context bar

    Compact tracker heading
      page purpose
      live / reconnecting / offline status
      last successful update

    Tracker workspace
      3D globe
        Earth imagery
        satellite marker
        90-minute trajectory
        ground-station marker
        optional line of sight
        reset-view control
      live geometry rail
        horizon state
        elevation
        slant range
        altitude
        latitude / longitude
        provenance

    Next pass
      cached / stale / calculate state
      actual pass time axis
      telemetry window
      imagery window
      SAR window
      analytics deep-link

    Real activity feed
      live request events
      horizon transitions
      pass-analysis events
      errors

    Shared operational footer

## 7. Detailed page blocks

### 7.1 Compact tracker heading

Purpose: orient the user without competing with the globe.

Contents:

- Eyebrow: LIVE TRACKER.
- H1: Track the live link.
- One sentence: Follow the selected satellite, verify ground-station visibility, and calculate its next usable pass.
- Status cluster:
  - Live;
  - Updating;
  - Reconnecting;
  - Offline;
  - Degraded TLE data.
- Last successful response time and age.

Do not repeat the selected satellite name in a giant heading; it is already visible in MissionContextBar and on the readout rail.

### 7.2 Globe workspace

The globe is the page's primary visual and must remain useful without decorative overlays.

#### Scene contents

1. Earth ellipsoid and imagery.
2. Current satellite position:
   - longitude = current_position.lng;
   - latitude = current_position.lat;
   - height = current_position.alt × 1000 because the API returns kilometres and Cesium expects metres.
3. Forward trajectory:
   - 90 points;
   - trajectory index is the minute offset;
   - each point's altitude also converts from kilometres to metres.
4. Ground station:
   - longitude = config.lon;
   - latitude = config.lat;
   - height = config.elevation_m.
5. Line of sight:
   - render only when elevation_deg > 0;
   - connect the station and current satellite position;
   - label it Visible link, not active transmission.
6. Optional horizon ring:
   - defer unless it improves comprehension and can be calculated honestly.

#### Earth imagery strategy

Default:

- Cesium ellipsoid terrain.
- Locally available Natural Earth imagery or another no-token imagery fallback.
- Dark scene styling and restrained atmosphere.

Optional:

- Cesium ion imagery when NEXT_PUBLIC_CESIUM_ION_TOKEN is configured.
- A future user-enabled photoreal mode.

Failure rule:

- A token failure, imagery failure, or denied external request must never create a blank canvas.
- Fall back to the local imagery path and keep satellite geometry visible.

#### Camera behaviour

- First valid response: fly to a framing that shows Earth, satellite, track, and station.
- Satellite change: reset the first-fix flag and fly once.
- Poll update: update entities without moving the camera.
- Reset view button: user-triggered camera reframe.
- Never call camera.flyTo from the five-second render loop.

#### Globe controls

- Drag: rotate.
- Wheel / pinch: zoom.
- Reset view button with aria-label.
- Optional Follow satellite toggle, off by default after manual camera movement.
- Keyboard-accessible non-globe controls.
- A text alternative below the canvas exposes the current coordinates and visibility state.

### 7.3 Live geometry rail

Primary readout:

- Above horizon / Below horizon.
- Elevation angle in degrees.

Secondary readouts:

- Slant range in km.
- Altitude in km.
- Sub-satellite latitude in degrees north/south.
- Sub-satellite longitude in degrees east/west.
- Trajectory horizon: +89 minutes.
- Last updated time in UTC and age in seconds.

Data labels:

- Elevation and range: modelled orbital geometry.
- Position and altitude: TLE-derived estimate.
- Ground station: user configuration.

Explicit omissions:

- Do not show rain_atten.
- Do not call live-orbit snr_db calibrated SNR.
- If live snr_db is exposed later, label it Uncalibrated live link estimate and keep it separate from pass-analysis charts.

### 7.4 Next-pass timeline

Data source: matching /simulate-pass result from the shared query cache.

Idle behaviour:

- If a matching cached result exists, render it immediately.
- If no matching result exists, show Calculate next pass.
- If configuration changed after the result, show the old result as stale only when clearly labelled and offer Recalculate.
- Do not launch the expensive endpoint on input keystrokes or every live poll.

Timeline rules:

- Axis begins at the first pass_data timestamp.
- Axis ends at the last pass_data timestamp.
- Use UTC as the primary scale.
- Add local time as secondary text, never unlabeled.
- Place each payload window by actual start timestamp and inclusive duration.
- Show a now marker only if now falls inside the pass extent.
- Show best_time_instance as a separate best-minute marker.
- Do not scale against a hardcoded pass duration.

Window contents:

- payload label;
- duration;
- UTC start;
- local start;
- start offset;
- window score;
- availability or exact backend reason.

Window score copy:

- Score is the sum across that payload duration.
- Scores are not comparable across different durations.

Interaction:

- Clicking a valid window navigates to /analytics?payload=<payload-key>.
- Analytics reads the payload query parameter and selects the corresponding window when the matching pass is available.
- If the React Query cache is absent after a reload, Analytics displays its normal explicit-run state rather than fabricating the result.

### 7.5 Real activity feed

Only actual events may appear:

- live-orbit request connected;
- live-orbit request failed;
- connection restored;
- selected satellite changed;
- ground-station configuration changed;
- satellite crossed above the horizon;
- satellite crossed below the horizon;
- pass calculation started;
- pass found;
- pass calculation failed;
- best minute and windows received.

Noise controls:

- Do not append one event for every successful five-second poll.
- Deduplicate repeated identical errors.
- Record horizon events only on state transition.
- Cap the visible list and retain a session-scoped history for future /ai-logs reuse.

### 7.6 Footer

- Reuse or extract the operational footer from Analytics.
- Keep it compact.
- Do not add another marketing CTA block under the tracker.
- Footer follows real content and must not create artificial viewport-height whitespace.

## 8. Async and resilience states

### 8.1 Globe states

| State | UI |
| --- | --- |
| Booting | Globe skeleton with Loading orbital scene |
| Waiting for first fix | Earth visible, markers pending |
| Live | Full scene, green live status, update age |
| Polling | Keep previous good scene; show subtle updating state |
| Reconnecting | Keep last good position, mark it stale, retry |
| API error | Error panel over usable globe shell with Retry |
| Imagery error | Local imagery fallback |
| WebGL unavailable | Text/mapless fallback with live numeric readouts |
| Degraded TLE list | Warning from shared backend status |

### 8.2 Next-pass states

| State | UI |
| --- | --- |
| No cached result | Calculate next pass action |
| Loading | Timeline skeleton and progress copy |
| Loaded | Timeline, window details, analytics links |
| Partial | Available windows plus independent unavailable cards |
| Stale config | Existing result labelled stale; Recalculate |
| Backend error | Exact backend message and Retry |
| No upcoming pass | Honest empty state with configuration guidance |

The live globe and pass timeline fail independently. A slow /simulate-pass request must not freeze or hide current live position.

## 9. API and typed-data plan

### 9.1 New schemas

Add:

- LiveOrbitPositionSchema;
- OrbitTrajectoryPointSchema;
- LiveOrbitResponseSchema.

Validation requirements:

- latitude: finite number;
- longitude: finite number;
- altitude: finite number in km;
- elevation: finite number and may be negative;
- trajectory: array of finite points;
- do not require exactly 90 points at the schema boundary, but surface a degraded state if the length differs from 90.

### 9.2 API client

Add a single function:

    fetchLiveOrbit(config, signal)
      POST /live-orbit
      body = validated full LinkBudgetConfig
      response = LiveOrbitResponseSchema

It must reuse the existing:

- NEXT_PUBLIC_API_BASE_URL;
- JSON parsing;
- HTTP 200 error-body detection;
- typed ApiError;
- abort signal.

No component may construct the backend URL directly.

### 9.3 Query keys and polling

Live query key:

    ["live-orbit", missionConfigKey(config)]

Pass query key:

    ["simulate-pass", missionConfigKey(config)]

Live query policy:

- enabled only after persisted mission config hydrates;
- refetchInterval approximately 5000ms;
- refetchIntervalInBackground false;
- keep the previous successful response while refreshing;
- abort on route unmount or query-key change;
- use a short stale time, below the polling interval;
- exponential retry with a small cap;
- expose dataUpdatedAt for update age.

Pass query policy:

- read the exact key used by Analytics;
- do not invent a second tracker-specific pass cache;
- calculate only from explicit action when the matching cache is empty or stale;
- reuse an in-flight identical request rather than duplicate it.

### 9.4 Backend honesty gap

The current /live-orbit implementation silently falls back to the first cached satellite when the requested name is missing, but returns config.satellite_name rather than the resolved satellite's real name.

Frontend mitigation:

- only commit exact names from GET /satellites;
- display the response satellite field;
- never claim the backend honoured arbitrary raw text.

Recommended backend correction:

- return satellite.name for the resolved TLE;
- preferably return a proper 4xx error for an unknown satellite instead of silently falling back.

The page can ship without that backend correction because the typeahead enforces exact selection, but the limitation must remain documented.

## 10. Shared state and derived data

### 10.1 Shared pass-analysis hook

Extract the Analytics fetch/cache logic into a reusable hook:

    usePassAnalysis(config)
      result
      status
      error
      run()
      isStale
      runTimestamp

Analytics and Tracker must use the same query key and response type.

### 10.2 Tracker derivations

Pure helpers:

- kmToMetres;
- horizonState(elevation_deg);
- formatLatitude;
- formatLongitude;
- trajectoryToCesiumPositions;
- timelinePosition(timestamp, start, end);
- windowEndTimestamp;
- windowTimelineSpan;
- isNowInsidePass;
- updateAge;
- resolvedPayloadFromSearchParams.

All helpers receive real response data. No fallback function may generate synthetic coordinates or telemetry.

### 10.3 Event store

Introduce a session-scoped append-only store with:

- id;
- event timestamp;
- event type;
- severity;
- satellite;
- mission config key;
- pass_id when applicable;
- short factual message;
- structured metadata.

This is a reusable foundation for /ai-logs. Persisting full inference history to localStorage is deferred until that page unless the store can be added without blocking Tracker.

## 11. Frontend architecture

Recommended file structure:

    frontend/src/app/tracker/
      page.tsx
      tracker.css

    frontend/src/components/tracker/
      TrackerPageClient.tsx
      OrbitGlobe.tsx
      CesiumOrbitGlobe.tsx
      LiveGeometryRail.tsx
      NextPassTimeline.tsx
      TrackerStatus.tsx

    frontend/src/components/shared/
      ActivityFeed.tsx
      OperationalFooter.tsx

    frontend/src/hooks/
      useLiveOrbit.ts
      usePassAnalysis.ts

    frontend/src/lib/api/
      client.ts
      schemas.ts
      types.ts

    frontend/src/lib/tracker/
      derivations.ts
      globe.ts

    frontend/src/lib/events/
      EventStoreProvider.tsx
      types.ts

    frontend/scripts/
      copy-cesium-assets.mjs

Responsibilities:

- tracker/page.tsx is a server component for metadata and route composition.
- TrackerPageClient owns page interaction and coordinates independent queries.
- OrbitGlobe is the SSR-safe dynamic boundary.
- CesiumOrbitGlobe imports Cesium/Resium and owns scene entities.
- useLiveOrbit owns polling only.
- usePassAnalysis owns explicit pass calculation and shared cache access.
- derivations.ts contains unit conversion and timeline math.
- ActivityFeed consumes real events and contains no hardcoded operational claims.

## 12. Globe dependency and asset plan

### 12.1 Dependencies

Add:

- cesium;
- resium.

Do not add react-globe.gl, three-globe, React Three Fiber, or another competing globe stack.

### 12.2 Client-only loading

- Load Cesium only in a client component.
- Dynamically import the globe with SSR disabled.
- Show a stable shell while the bundle loads.
- Ensure cleanup removes listeners and entities during development Strict Mode remounts.

### 12.3 Cesium static assets

Cesium needs Assets, Widgets, Workers, and ThirdParty files available from a public base URL.

Plan:

1. Add a deterministic copy-cesium-assets script.
2. Copy required directories from node_modules/cesium/Build/Cesium to frontend/public/cesium.
3. Run the script for development and production builds.
4. Set CESIUM_BASE_URL to /cesium/ before Cesium initializes.
5. Import the Cesium widget CSS once.
6. Ignore generated copied assets in Git if the deployment pipeline reliably rebuilds them; otherwise document why they are vendored.

The implementation must choose one reproducible strategy and verify a clean install plus production build.

### 12.4 No-token fallback

- The first render cannot depend on a Cesium ion token.
- If a token is configured, use it only for an enhanced imagery provider.
- If no token is configured, render the local/default imagery.
- Never disable the base globe before an optional tileset has successfully loaded.

## 13. Implementation sequence

The order preserves the requested workflow: establish the page using design.md, then connect it to real backend data.

### Phase A — Design-system prototype

1. Create /tracker and metadata.
2. Add Tracker to route-aware navigation.
3. Reuse MissionContextBar and operational footer.
4. Build the compact heading and status cluster.
5. Build the 8/4 globe-and-readout layout with a static globe shell.
6. Build truthful placeholder states for geometry and timeline.
7. Build the timeline layout with development-only typed fixture data.
8. Build the real-event feed shell with no synthetic events.
9. Implement responsive stacking and reduced-motion styles.
10. Verify spacing and typography against design.md.

Fixture rules:

- development only;
- visibly labelled as preview data;
- never selected in a production runtime path;
- removed after backend binding.

### Phase B — Shared data refactor

1. Extract usePassAnalysis from Analytics without changing Analytics behaviour.
2. Make Analytics read the shared query cache on entry.
3. Add payload query-parameter selection.
4. Add live-orbit schemas and API client function.
5. Add useLiveOrbit with polling, cancellation, retry, and update age.
6. Add tracker derivation unit tests.
7. Add the real event-store foundation.

### Phase C — Globe foundation

1. Install Cesium and Resium.
2. Add the deterministic asset-copy strategy.
3. Add the SSR-safe globe boundary and loading shell.
4. Render local/no-token Earth imagery.
5. Bind fixture satellite, trajectory, and station entities.
6. Implement one-time camera framing and reset control.
7. Add imagery failure and WebGL failure fallbacks.
8. Verify antimeridian trajectory rendering.

### Phase D — Backend connection

1. Bind full LinkBudgetConfig to POST /live-orbit.
2. Start polling after config hydration.
3. Bind current position and 90-minute trajectory to Cesium.
4. Bind live geometry readouts and provenance labels.
5. Add ground station and conditional line of sight.
6. Connect the pass timeline to the shared cached /simulate-pass result.
7. Connect Calculate/Recalculate next pass actions.
8. Add analytics deep-links and selected payload handling.
9. Append only real request, horizon, and pass events.
10. Remove all production fixture paths.

### Phase E — Hardening

1. Test backend offline at first load.
2. Test loss of connection after a successful position.
3. Test degraded two-satellite fallback.
4. Test invalid/unknown satellite protection.
5. Test 90-point and malformed trajectory responses.
6. Test below-horizon and above-horizon transitions.
7. Test antimeridian crossing.
8. Test Cesium asset failure, imagery failure, and WebGL failure.
9. Test config changes during an in-flight poll and pass request.
10. Test cached, stale, unavailable, and failed payload windows.
11. Verify accessibility, responsive layout, lint, tests, and production build.

## 14. Testing plan

### Unit tests

- LiveOrbitResponse schema accepts negative elevation.
- Malformed coordinates and non-finite values fail validation.
- km-to-metres conversion.
- Latitude/longitude directional formatting.
- Horizon-state thresholds.
- Timeline percentage calculations.
- Inclusive payload window end.
- Now-marker inclusion.
- Query key changes with every config field.
- Horizon event emits only on transition.
- Duplicate error events are suppressed.

### Component tests

- Mission configuration change restarts live query.
- Last good position remains during a background refresh.
- Camera fly-to occurs once per satellite.
- Reset-view control is keyboard accessible.
- Line of sight appears only above the horizon.
- Synthetic rain attenuation is never rendered.
- Uncalibrated live SNR is not presented as pass SNR.
- No cache shows Calculate next pass.
- Matching cache renders without another request.
- Stale cache is labelled and does not masquerade as current.
- Payload click opens Analytics with the correct key.
- Event feed contains only triggered real events.

### Integration tests

- Tracker boot → live position → background poll.
- Poll error → stale position → retry → restored state.
- Config change aborts old request and starts new key.
- Explicit pass calculation deduplicates an identical Analytics request.
- Short pass renders independent unavailable payloads.
- Analytics deep-link restores selected payload from shared cache.
- Full reload without pass cache falls back to Analytics idle state.
- Cesium bundle loads only in the browser.

### Visual checks

- 320, 375, 768, 1024, 1440, and 1920px.
- No navbar, mission dropdown, globe, tooltip, or timeline overlap.
- Equal left and right gutters.
- No horizontal page scrolling.
- Globe maintains a useful minimum height.
- On mobile, readouts move below the globe and controls remain at least 44px.
- Satellite selector dropdown stays above the globe canvas.
- Long satellite names truncate accessibly.
- Below-horizon and reconnecting states remain legible without color.

### Performance checks

- No more than one active live-orbit poll per config.
- No duplicate /simulate-pass request for the same query key.
- Camera does not animate on poll refresh.
- Globe event listeners are removed on unmount.
- Page pauses background polling according to Query policy.
- Lighthouse or browser trace confirms the Cesium bundle is isolated to /tracker.

## 15. Accessibility requirements

- One H1: Track the live link.
- Globe canvas has an accessible name and concise text alternative.
- All Cesium-adjacent controls have visible focus states.
- Status uses icon and text, not color alone.
- Timeline windows are buttons or links with full timing labels.
- Screen readers receive UTC time explicitly.
- Live update announcements are throttled; do not announce every poll.
- Error recovery actions are keyboard accessible.
- Reduced-motion mode disables camera flight and marker pulse.
- WebGL failure does not remove access to numeric position and pass data.

## 16. Acceptance criteria

Page 02 is complete when:

- /tracker is reachable and the landing page remains at /.
- Tracker is available in desktop and mobile navigation without dead links.
- The page uses a compact operational heading and the globe is the visual focus.
- MissionContextBar shows the exact configuration used by both requests.
- /live-orbit is called through the shared typed API client.
- Only one five-second poll exists for the active config.
- The current satellite, 90-minute trajectory, and ground station render correctly.
- API altitude in kilometres is converted to Cesium metres.
- Antimeridian crossings do not draw a false line across the globe.
- Camera flies once on first fix/satellite change and stays under user control afterward.
- Elevation angle clearly states above or below horizon.
- Live rain_atten is absent.
- Live SNR is not compared with pass-analysis SNR.
- A no-token imagery path works and optional provider failure never produces a blank scene.
- Next-pass data reuses the Analytics query cache and is calculated only by explicit action when absent/stale.
- Timeline scale derives from actual pass timestamps.
- Payload windows show accurate availability, timing, duration, and score context.
- Valid windows deep-link to Analytics with the correct selected payload.
- Activity events correspond to real requests or state transitions.
- Loading, stale, reconnecting, offline, degraded, no-pass, and loaded states are distinct.
- The layout works at all required widths without overlap or horizontal scrolling.
- Keyboard, focus, text alternatives, and reduced motion work.
- Tests, lint, and production build pass without new warnings.

## 17. Deliverables created by this page

Reusable for later pages:

- Typed /live-orbit API contract.
- Shared live polling hook.
- Cesium/Resium client-only globe foundation.
- Reproducible Cesium asset pipeline.
- Satellite, trajectory, ground-station, and line-of-sight entities.
- Shared usePassAnalysis hook.
- Pass-result reuse across operational routes.
- Payload deep-link selection.
- Real event-store foundation.
- Shared ActivityFeed.
- Shared OperationalFooter.
- WebGL and imagery fallback patterns.

These directly reduce the work for /simulator and /ai-logs. The simulator will reuse the globe with a client-controlled playhead instead of live polling, while AI Logs will reuse the real event and inference history structures.

## 18. Implementation handoff

When implementation begins, follow this order:

1. Complete Phase A and visually review the tracker shell.
2. Complete Phase B without changing existing Analytics output.
3. Prove the no-token globe in Phase C before adding live data.
4. Connect real backend data in Phase D.
5. Do not start /simulator until every Page 02 acceptance criterion is met.

No code outside this plan is changed by creating this document.
