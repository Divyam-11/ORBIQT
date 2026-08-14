# Page 04 Plan: Payload Scheduling

Route: `/payloads`

Status: planning only

References:

- `design.md` — visual system and implementation rules.
- Frontend rebuild specification — authoritative data and behaviour contract.
- `plans/01-analytics.md` — shared pass result, payload definitions, and explanation foundation.
- `plans/02-live-tracker.md` — operational shell and mission-context foundation.
- `plans/03-simulator.md` — shared playback, pass chart, and cross-page continuity foundation.
- `backend/main.py` — current `POST /simulate-pass` payload-window calculation.

## 1. Why this page comes next

The implemented operational sequence now answers three questions:

- Analytics: **Which minute is strongest, and why did the model choose it?**
- Tracker: **Where is the satellite now, and when is the next contact?**
- Simulator: **How does the calculated pass evolve minute by minute?**

The next unanswered operator question is:

> Across telemetry, imagery, and SAR, what can fit into this pass, where do their best windows collide, and which transmission should I schedule?

`/payloads` is the correct fourth page because the backend already calculates one independently optimal window for each payload duration. No new network endpoint is needed. The page's work is to put those independent results on one honest shared time axis, expose their conflicts, and let the operator make an explicit choice.

This page must not look like another marketing hero or repeat the Analytics cards. Its primary object is a compact scheduling workspace: payload catalogue on the left, shared conflict timeline in the centre, and selected-window evidence and action on the right/below depending on width.

## 2. Product decisions fixed by this plan

1. The route is `/payloads`; the public landing page remains `/`.
2. The page reuses the exact shared `usePassAnalysis(config)` query and `POST /simulate-pass` response used by Analytics, Tracker, and Simulator.
3. Entering the page never automatically starts the expensive pass calculation. A matching cached result renders immediately; otherwise the operator explicitly runs it.
4. The backend returns three **independently optimal** windows. The UI must use that wording and must not imply the backend produced a conflict-free multi-payload schedule.
5. Only one transmission can occupy a minute. Overlap is therefore a scheduling conflict, not a visual decoration.
6. Window endpoints are inclusive: `end = start_minute_offset + duration_mins - 1`.
7. Raw `window_score` is a sum. It is valid within a payload duration but not a fair ranking across 1-, 3-, and 5-minute payloads.
8. Cross-payload comparison defaults to mean rank per minute. Raw window score remains available as secondary model evidence with a clear warning.
9. Payloads stay in the fixed operational order: Telemetry, Imagery dump, Full SAR. They are never reordered by raw score.
10. A user may choose one preferred window. This records a client-side scheduling choice; it does not alter backend data or claim the other payloads were rescheduled.
11. The first version will not fabricate alternative windows. Only the single best window returned for each duration is shown.
12. Unavailable windows remain visible with the actual pass duration and required duration.
13. UTC is primary. Local time may be shown secondarily and must always be labelled.
14. The page can deep-link a payload with `?payload=telemetry_1min|imagery_3min|sar_5min`.
15. The selected payload can be exported using the existing schedule-export derivation. Exporting is an operator action, not proof that a backend schedule was committed.
16. Mission configuration changes make the visible result stale until the matching cache is reused or a new calculation succeeds.

## 3. Scope

### Included

- New `/payloads` route and page metadata.
- Payload Scheduling entry in desktop and mobile operational navigation.
- Existing fixed navbar and `MissionContextBar`.
- Explicit run/recalculate action using the shared pass-analysis cache.
- Catalogue for telemetry, imagery dump, and full SAR with backend-fixed durations.
- Comparative window table with availability, UTC start/end, offsets, duration, mean rank, and raw score.
- Shared conflict timeline with one lane per payload.
- Pairwise overlap detection and readable conflict summaries.
- Selected-window evidence showing every constituent pass minute.
- Selected-window quality summary and consistency indicators.
- Explicit client-side preferred-window selection.
- Copy/download schedule export for the selected available window.
- Links back to Analytics and Simulator with payload continuity.
- Empty, loading, error, stale, partial-availability, and ready states.
- Responsive and keyboard-accessible behaviour.

### Excluded

- New backend endpoints.
- Automatic calculation on route entry.
- Alternative-window search or rescheduling after a conflict.
- Claiming that all three independently optimal windows can be scheduled together.
- Multi-pass campaign planning.
- Ground-station resource assignment across multiple stations.
- Uplink/downlink bandwidth allocation or transfer-size calculation not present in the response.
- Persistent server-side schedule commits.
- Dragging bars to invent unscored time windows.
- Raw-score leaderboards across different durations.
- A second Cesium globe; orbital context already belongs to Tracker and Simulator.
- SHAP duplication; detailed model explanation remains on Analytics.
- Synthetic satellite health, transfer progress, capacity, or completion probabilities.

## 4. Route and application-shell plan

### 4.1 Route map after Page 04

| Route | Status | Purpose |
| --- | --- | --- |
| `/` | Existing | Public landing page |
| `/tracker` | Existing | Live satellite and next contact |
| `/analytics` | Existing | Best minute, payload windows, and explanation |
| `/simulator` | Existing | Minute-by-minute pass playback |
| `/payloads` | New | Payload overlap and scheduling trade-offs |
| `/ai-logs` | Planned | Inference and explainability history |
| `/validation` | Planned | Historical model validation |

### 4.2 Navbar behaviour

- Add `Payloads` to the single shared operational navigation configuration.
- Map `/payloads` to the active navigation key rather than adding another pathname ternary.
- Preserve the mathematically centred desktop capsule and the current fixed-navbar height.
- Preserve all operational links in the mobile menu.
- The label should be `Payloads`, not `Scheduler`, so it matches the route and specification.
- Landing-page anchor links remain absolute when used from this route.
- Do not add a dead `AI Logs` or `Validation` link until those pages exist.

### 4.3 Mission context

- Render `MissionContextBar` immediately below the fixed navbar using the same reserved top spacing as the other operational pages.
- Show satellite, ground-station coordinates, frequency, current UTC context, and backend connection state.
- Reuse the established mission-configuration dialog/form for edits.
- Configuration editing remains separate from payload selection.
- A changed configuration invalidates the displayed scheduling workspace unless a matching query result already exists.
- Never keep showing the previous satellite's windows as if they belong to the new configuration.

## 5. Design direction from `design.md`

### 5.1 Visual hierarchy

This is a dense operational decision page. Use the operational-page scale established by Analytics and Simulator, not the landing-page hero scale.

Hierarchy:

1. Fixed global navbar.
2. Mission context bar.
3. Compact page heading and pass identity.
4. Payload catalogue and scheduling status.
5. Shared conflict timeline as the dominant visual.
6. Comparison table and selected-window evidence.
7. Export/cross-page actions and compact footer.

The heading should occupy only the space its content needs. Avoid the previous failure mode of a large heading followed by a mostly empty viewport.

Recommended heading content:

- Eyebrow: `PAYLOAD SCHEDULING`
- `h1`: `Resolve the pass conflict.`
- Supporting copy: `Compare each independently optimal downlink window, inspect overlap, and choose the transmission this pass should carry.`
- Right-side status cluster: pass ID, pass duration, result freshness, and calculated time.

### 5.2 Layout

Use `.site-shell` and the same equal left/right gutters as every global page.

Desktop, `>= 1180px`:

- Intro/status row: `minmax(0, 1fr) auto`.
- Payload catalogue: three equal compact cards.
- Main scheduling workspace: `minmax(0, 1.65fr) minmax(320px, 0.75fr)`.
- Left: shared timeline and comparison table.
- Right: selection summary and conflict/action panel.
- Minute evidence spans the full width below the main workspace.

Tablet, `768–1179px`:

- Intro/status wraps cleanly.
- Catalogue remains a three-column row only while labels fit without compression; otherwise use one horizontal, locally scrollable region with snap points.
- Workspace becomes one column: timeline, selection panel, comparison, evidence.

Mobile, `< 768px`:

- All major sections stack.
- Catalogue uses full-width cards.
- Comparison table becomes semantic stacked rows/cards; do not shrink text into illegibility.
- The timeline may scroll horizontally **inside its own framed viewport** with a sticky payload label column. The page itself must never scroll horizontally.
- Selected-window details remain readable at `320px`.

### 5.3 Color and surfaces

- Canvas: existing near-black site background.
- Primary surface: existing low-opacity glass/black surface and approved border.
- Orange: selected payload, best-window emphasis, active controls, and primary action.
- Green: available with no conflict against the currently preferred window.
- Amber: overlap/conflict or stale data.
- Muted grey: unavailable/inactive.
- Red: request or validation errors only; do not use red for a routine scheduling conflict.
- Use one restrained `BorderGlow` or spotlight treatment on the selected decision panel. Do not animate every card.
- Conflict bars require icons/text/patterns in addition to color.

### 5.4 Typography

- Poppins remains global.
- Page `h1`: operational scale, approximately `clamp(2rem, 4vw, 4.25rem)`, not the landing display maximum.
- Section `h2`: `clamp(1.35rem, 2vw, 2rem)`.
- Card titles: `1rem–1.15rem`, weight `650–700`.
- Body and table text: never below `0.9rem` on desktop or mobile.
- Labels/eyebrows may use `0.72–0.78rem` with controlled tracking.
- Numeric evidence uses tabular numerals.
- Use sentence case. Preserve payload acronyms such as SAR.

### 5.5 Motion

- Apply the standard `data-scroll-reveal` behaviour to section containers only.
- Reveal the scheduling timeline as one object; do not animate each minute separately on scroll.
- Timeline bars can transition opacity/border over `150–180ms` when selection changes.
- Conflict hatching may use a very slow background-position drift only when reduced motion is not requested.
- Hover raises catalogue cards by no more than `2px`.
- Never animate bar positions because their positions encode real time.
- Respect `prefers-reduced-motion`; selection, focus, and conflict state must remain fully understandable without motion.

## 6. Page information architecture

```text
Global Navbar
Mission Context Bar

Compact page heading                         Pass identity / freshness

Payload catalogue
  Telemetry 1 min | Imagery dump 3 min | Full SAR 5 min

Main scheduling workspace
  Left
    Shared time-axis conflict timeline
    Conflict explanation / timeline legend
    Comparative window table
  Right
    Preferred transmission panel
    Pairwise conflicts and implications
    Export / inspect actions

Selected-window minute evidence
  Quality summary
  Rank + SNR chart
  Constituent-minute table

Cross-page actions
Operational footer
```

## 7. Detailed page blocks

### 7.1 Compact heading and pass identity

The header establishes what is being scheduled without repeating a hero.

Left side:

- Eyebrow and `h1`.
- One concise sentence explaining independent optimum versus selected schedule.

Right status group after a result exists:

- Satellite name parsed from the response/config.
- Pass ID in a copyable monospace treatment.
- Pass start and end in UTC.
- Actual pass duration in scored minutes.
- `Cached result` or `Calculated just now` status.
- Backend latency as secondary technical metadata.

Before a result exists:

- Show `No schedule calculated for this mission configuration`.
- Primary action: `Calculate payload windows`.
- Secondary action: `Edit mission`.
- Do not render fake catalogue scores, grey chart lines, or placeholder conflicts.

### 7.2 Payload catalogue

Render three payload cards from the single `PAYLOADS` configuration, never from duplicated local strings.

Each card contains:

- Lucide icon with the established glass icon treatment.
- Payload label and short code.
- Fixed duration.
- Existing description.
- Availability state when a result exists.
- Window start UTC when available.
- Mean rank per minute as the primary comparison metric.
- Conflict count against the other available optimal windows.

Interactions:

- Clicking an available card selects it for inspection.
- A second explicit control inside the decision panel marks it as preferred; inspection and preference are separate states.
- Unavailable cards remain focusable/readable but cannot become preferred.
- Query parameter selection initializes inspection only. It does not silently confirm a schedule.
- Selected and preferred states must be visually distinct:
  - Selected: orange outline/label.
  - Preferred: filled orange badge `Preferred for this pass`.

### 7.3 Shared conflict timeline — primary visual

This is the page's main insight and must receive the most visual area.

#### Structure

- One common horizontal time axis derived from `pass_data`.
- One lane per payload in fixed order.
- Sticky lane label: payload name and duration.
- One positioned bar per available backend optimum.
- An unavailable lane remains visible with a dashed empty treatment and reason.
- Pass start/end UTC labels anchor the axis.
- Minute ticks use actual `minute_offset` values.
- The backend's `best_time_instance` appears as a thin labelled marker across all lanes.

#### Bar content

Each available bar displays, space permitting:

- Short code (`TEL`, `IMG`, `SAR`).
- Start–end offsets.
- Mean rank.

At small bar widths, show only the short code and expose full data in an accessible tooltip/detail panel.

#### Positioning

Bar position must be calculated from real offsets, not CSS grid indexes guessed from duration:

```text
laneStart = minimum pass_data.minute_offset
laneEnd   = maximum pass_data.minute_offset
span      = laneEnd - laneStart + 1

left%  = (windowStart - laneStart) / span * 100
width% = duration / span * 100
```

The implementation must account for the visible width of one minute so the final inclusive minute is represented. Unit tests should protect the geometry helper.

#### Conflict representation

- Overlapping portions receive an amber hatched overlay.
- Selecting one payload dims unrelated evidence only slightly; it never hides other windows.
- Preferred payload stays orange.
- Windows conflicting with the preferred payload show an amber border and `Conflicts` badge.
- Windows not conflicting with the preferred payload show a green `Clear` badge.
- If all available windows overlap, say so directly: `All independently optimal windows compete for the same contact time.`

#### Interaction

- Clicking/focusing a bar selects its payload and updates the detail panel.
- Arrow keys move between payload lanes when the timeline itself has focus.
- Enter/Space selects the focused bar.
- Hover/focus shows a compact tooltip with UTC start/end, duration, mean rank, and raw score.
- The timeline must not support dragging in Page 04 because no alternative-window scores exist.

#### Honest legend

Legend items:

- Orange: selected/preferred optimum.
- Amber hatch: time shared by more than one independent optimum.
- Green: available and clear relative to preferred choice.
- Dashed grey: unavailable for this pass duration.
- Vertical orange marker: strongest individual minute.

Include the sentence:

> These are independent best windows. Selecting one does not automatically move the others.

### 7.4 Conflict summary and scheduling decision

The right-side decision panel translates overlaps into operator language.

Before a preferred window is chosen:

- Heading: `Choose the pass priority`.
- Explain that inspecting a payload does not reserve it.
- Primary action for the inspected window: `Set as preferred`.
- Show total pairwise conflicts among available windows.

After a preferred window is chosen:

- Payload name, short code, fixed duration.
- UTC start and end.
- Mean rank per minute.
- Raw summed window score, labelled `Within-duration model score`.
- Count/list of other optimal windows that overlap it.
- Count/list of optimal windows that remain clear.
- Explicit status:
  - `Conflict-free among returned optima`, or
  - `Conflicts with Imagery dump and Full SAR`, etc.
- Secondary action `Change preference`.
- Primary action `Export preferred window`.

Important copy rule:

- Say `preferred`, `selected`, or `exported`.
- Do not say `committed`, `booked`, `reserved`, or `transmitted`, because no server-side scheduling operation exists.

### 7.5 Pairwise conflict list

Show each pair once:

- Telemetry ↔ Imagery dump.
- Telemetry ↔ Full SAR.
- Imagery dump ↔ Full SAR.

For an overlapping pair, show:

- Overlap start/end UTC.
- Inclusive overlap-minute count.
- Plain-language implication such as `Both request minute +04; they cannot both use their independent optimum.`

For a non-overlapping pair:

- Show `No overlap` and the gap in scored minutes if useful.

For an unavailable payload:

- Show `Not evaluated for conflict — pass is shorter than the required duration.`

This list is the text alternative for the visual timeline and remains available on every breakpoint.

### 7.6 Comparative window table

Desktop columns:

| Column | Meaning |
| --- | --- |
| Payload | Label and fixed duration |
| Availability | Available or pass-too-short reason |
| Start UTC | Backend `start_timestamp` |
| Offset | Backend `start_minute_offset` |
| End UTC | Timestamp of the final constituent pass minute |
| Duration | Backend `duration_mins` |
| Mean rank/min | Derived cross-duration comparison value |
| Window score | Raw backend sum, visibly secondary |
| Conflicts | Count and payload labels |

Rules:

- Default fixed payload order.
- Do not add a `Best` badge based on raw window score.
- Sorting, if implemented, may sort by start time, duration, or mean rank; raw-score sorting must be disabled or clearly scoped.
- Tooltip/help text beside `Window score` explains that longer windows accumulate more terms.
- Selecting a row selects the payload everywhere else.
- The full row must not be a nested interactive element if it contains buttons; use correct table/button semantics.

On mobile, transform each row into a labelled definition-card layout while preserving the same information and reading order.

### 7.7 Selected-window quality summary

The selected available window gets a compact evidence strip:

- Duration and constituent-minute count.
- Mean rank.
- Minimum and maximum rank.
- Rank spread (`max - min`) as a consistency indicator.
- Mean SNR in dB.
- Minimum elevation.
- Peak rain rate.

Do not invent labels such as `Excellent` or `Safe` without thresholds in the specification. Use factual descriptions:

- `Uniform window` only when a documented client threshold is introduced and tested.
- Until then, show the numeric spread and copy such as `Rank varies by 0.42 across this window.`

### 7.8 Constituent-minute chart

Use Recharts already installed in the project.

- X-axis: real minute offset.
- Left Y-axis: SNR in dB.
- Right Y-axis: rank score.
- Lines/points only for minutes inside the selected window.
- Elevation can appear in the tooltip rather than a third axis.
- Show a reference marker on the pass-wide best minute when it falls inside the selected window.
- Use correctly aligned series and a shared tooltip; no hand-drawn SVG connector lines.
- The chart is supporting evidence, not another pass-wide chart duplicated from Analytics/Simulator.
- If the selected payload is the 1-minute telemetry window, replace the nearly empty line chart with a single-minute evidence card.

### 7.9 Constituent-minute table

Columns:

- Position within window (`1 of 3`).
- Offset.
- UTC timestamp.
- Rank score.
- SNR dB.
- Elevation degrees.
- Slant range km.
- Rain rate mm/h.

Rules:

- Use the actual `pass_data` objects filtered by inclusive offsets.
- Highlight the pass-wide best minute only if it belongs to the selected window.
- Keep numeric precision consistent with existing formatters.
- Never show missing values as zero; use an em dash and log/schema error where appropriate.

### 7.10 Feasibility and partial availability

If a payload window contains the backend error `Pass too short for this payload size`:

- Keep its catalogue card and timeline lane visible.
- State required duration from `PAYLOADS`.
- State actual scored pass duration from `pass_data.length`.
- Example: `Full SAR requires 5 scored minutes; this pass contains 4.`
- Do not calculate a fake partial window or prorated score.

The page remains usable when only one or two windows are available:

- One available window: no pairwise conflict, still inspect and export it.
- Two available windows: show their single conflict relation.
- Zero available windows: show the pass-length explanation and actions to edit mission or recalculate; do not show scheduling controls.

### 7.11 Export and cross-page actions

For a preferred available window:

- `Copy schedule JSON` uses the existing `buildScheduleExport` structure.
- `Download schedule` saves the same honest JSON payload.
- Include `preferred_locally: true` or a similarly explicit client-only annotation only if the export schema is extended; do not imply backend persistence.

Cross-page links:

- `Explain this window` → `/analytics?payload=<key>`.
- `Replay this window` → `/simulator?payload=<key>`.
- `View live mission` → `/tracker`.

These actions preserve the selected payload query parameter and rely on the shared cache, preventing duplicate requests.

## 8. Conflict and comparison derivations

All calculations in this section are pure client-side derivations over validated backend data.

### 8.1 Normalized payload row

Define a display model separate from the API type:

```ts
type PayloadScheduleRow = {
  key: PayloadKey;
  label: string;
  shortLabel: string;
  requiredDuration: number;
  available: boolean;
  unavailableReason?: string;
  startOffset?: number;
  endOffset?: number;
  startTimestamp?: string;
  endTimestamp?: string;
  duration?: number;
  rawWindowScore?: number;
  meanRank?: number;
  minutes: PassMinute[];
};
```

Normalization consolidates availability checks so components never repeatedly narrow `PayloadWindow` unions.

### 8.2 Inclusive overlap

For available windows `a` and `b`:

```text
overlapStart = max(a.startOffset, b.startOffset)
overlapEnd   = min(a.endOffset, b.endOffset)
hasConflict  = overlapStart <= overlapEnd
overlapMins  = hasConflict ? overlapEnd - overlapStart + 1 : 0
```

Boundary examples:

- A ends at `+04`, B starts at `+04` → one-minute conflict.
- A ends at `+04`, B starts at `+05` → no conflict.
- Identical one-minute windows → one-minute conflict.

### 8.3 Gap

For non-overlapping available windows:

```text
gapMins = later.startOffset - earlier.endOffset - 1
```

The UI should call this `clear scored minutes between windows`, not elapsed wall-clock duration, because the pass is minute-sampled.

### 8.4 Mean and consistency

Reuse or extract existing analytics derivations:

```text
meanRank = sum(rank_score for constituent minutes) / duration
rankSpread = max(rank_score) - min(rank_score)
meanSnr = sum(snr_db) / duration
```

Do not compute mean rank from `window_score / duration` as the primary implementation if real filtered minutes are available; derive it from the actual constituent rows and use score/duration only as an optional integrity cross-check.

### 8.5 Raw-score honesty

The backend uses a rolling sum of `rank_score` to choose each duration's optimum. Therefore:

- Raw score is meaningful when comparing alternative windows of the **same duration**.
- This response exposes only the winning window per duration, so the page cannot perform that within-duration comparison.
- Raw score is retained for traceability.
- Mean rank is the cross-duration comparison aid.
- Neither value is a probability, confidence, percentage, throughput, or expected transfer success.

### 8.6 Preferred schedule state

State:

```ts
selectedPayload: PayloadKey | null;
preferredPayload: PayloadKey | null;
```

Rules:

- `selectedPayload` controls inspection.
- `preferredPayload` records an explicit local decision.
- Selecting another payload does not silently change preference.
- Recalculating for the same config preserves preference only if that payload remains available; otherwise clear it with a readable notice.
- Changing mission configuration clears both selection and preference until a matching result is restored.
- Page refresh may restore `selectedPayload` from the query string, but not `preferredPayload` unless a future explicit persistence design is added.

## 9. API, cache, and data plan

### 9.1 Endpoint

Reuse only:

```http
POST /simulate-pass
```

Request: existing validated `LinkBudgetConfig`.

Response fields used:

| Field | Use |
| --- | --- |
| `pass_id` | Pass identity |
| `latency_ms` | Technical result metadata |
| `best_time_instance` | Strongest-minute marker |
| `payload_windows` | All three independent optimum windows |
| `pass_data` | Axis, end timestamps, mean rank, conflicts, and minute evidence |
| `shap_receipt` | Not rendered here; retained in shared cache for Analytics |

### 9.2 Query key and fetch policy

Use the established key exactly:

```ts
["simulate-pass", missionConfigKey(config)]
```

Rules:

- `enabled: false` remains the default.
- Read a matching cached result immediately.
- `Calculate payload windows` calls the shared query's explicit `run()`.
- Do not build a second mutation or direct `fetch` in the page.
- Do not poll; payload windows are a calculation result, not live telemetry.
- Preserve the last successful matching result while a manual refresh is running.
- If refresh fails, keep the previous matching result visible with a non-destructive warning and retry action.

### 9.3 Result freshness and configuration identity

The page needs the same strict config-key handling as Simulator:

- `currentConfigKey`: key from current global mission configuration.
- `resultConfigKey`: key associated with the visible successful result.
- Visible result is current only when keys match.
- A mismatch renders a stale-state banner and disables export/preference confirmation.
- The user may restore a cached matching result or run a new calculation.

### 9.4 Data-integrity rules

- Parse all responses through the existing Zod schema.
- Sort a defensive copy of `pass_data` by `minute_offset`; do not mutate query cache data.
- Validate unique minute offsets before timeline layout.
- Clamp no backend values silently.
- If a returned window claims a duration different from its fixed payload definition, show a data-integrity error rather than disguising it.
- If constituent minutes are missing, mark the window incomplete and disable export.
- One malformed/unavailable payload must not crash the other lanes.

## 10. Async and resilience states

### 10.1 State model

| State | Condition | UI behaviour |
| --- | --- | --- |
| `empty` | No matching cache and no request | Compact run panel; no fake scheduling data |
| `loading-initial` | First explicit request | Skeleton preserving workspace shape; run action busy |
| `ready` | Valid matching result | Full workspace enabled |
| `refreshing` | Existing matching result plus manual rerun | Keep result visible; small refresh indicator |
| `partial` | Result valid, one or more windows unavailable | Full workspace with honest unavailable lanes |
| `stale` | Visible result belongs to different config | Warning; disable preference/export |
| `error-empty` | Request failed without result | Error panel with backend message and retry |
| `error-with-data` | Refresh failed with prior matching result | Preserve data; non-blocking warning |
| `integrity-error` | Response passes transport but cannot form valid window evidence | Isolate affected payload; explain issue |

### 10.2 Error copy

- Prefer the backend's validated error message.
- Say what remains usable.
- Provide `Retry calculation` and `Edit mission` actions.
- Do not display raw stack traces in the page.
- Backend connection state from the mission bar must not oscillate because this page does not poll.

### 10.3 Loading design

- Skeletons should mirror the three catalogue cards, three timeline lanes, and decision panel.
- Avoid full-page spinners.
- Disable duplicate run actions while a request is in flight.
- Announce request completion/failure through an `aria-live="polite"` region.

## 11. Frontend architecture

Recommended files:

```text
frontend/src/app/payloads/
  page.tsx
  payloads.css

frontend/src/components/payloads/
  PayloadsPageClient.tsx
  PayloadCatalogue.tsx
  ConflictTimeline.tsx
  ConflictSummary.tsx
  PayloadComparisonTable.tsx
  PreferredWindowPanel.tsx
  WindowQualitySummary.tsx
  WindowMinuteChart.tsx
  WindowMinuteTable.tsx
  PayloadsEmptyState.tsx

frontend/src/lib/payloads/
  types.ts
  derivations.ts
  export.ts                 # only if existing export cannot remain shared

frontend/src/lib/analytics/
  derivations.ts            # extract shared payload helpers rather than duplicate
```

Preferred ownership:

- `page.tsx`: route metadata and server shell only.
- `PayloadsPageClient`: cache/config/result orchestration and selected/preferred state.
- `derivations.ts`: normalization, overlap, pair generation, summary metrics, and timeline geometry.
- Presentational components receive normalized rows and callbacks; they do not call APIs.
- Existing `PAYLOADS`, `windowEndOffset`, `windowMinutes`, `meanWindowRank`, and `buildScheduleExport` should move to a neutral shared payload module if Analytics and Simulator can be updated without risky churn. If not, reuse them temporarily and extract in a focused follow-up.

### 11.1 Component data flow

```text
MissionContext
      |
      v
usePassAnalysis(config) ---- shared TanStack Query cache
      |
      v
normalizePayloadSchedule(result)
      |
      +--> catalogue rows
      +--> pairwise conflicts
      +--> timeline geometry
      +--> selected minute evidence
      |
selectedPayload + preferredPayload
      |
      +--> timeline state
      +--> decision panel
      +--> comparison selection
      +--> export / cross-page links
```

## 12. Dependencies

No new dependency is expected.

Reuse:

- TanStack Query for shared cached calculation state.
- Zod for runtime response validation.
- Recharts for the selected-window evidence chart.
- Lucide React for payload, time, conflict, export, info, and warning icons.
- Existing scroll-reveal and approved React Bits surface primitives already in the project.

Do not add:

- A Gantt library for three fixed lanes.
- Another global state library.
- A drag-and-drop library when dragging is intentionally excluded.
- A second charting library.

## 13. Implementation sequence

The order is deliberately design-first, then shared derivations, then backend/cache binding.

### Phase A — Design-system prototype

1. Add the route shell and metadata.
2. Add `Payloads` to the shared desktop/mobile navbar configuration.
3. Reuse navbar and mission-context top-spacing variables exactly; confirm no hero/ray shift on `/`.
4. Build the compact heading and pass-status cluster with typed local fixture data.
5. Build all three catalogue cards from `PAYLOADS`.
6. Build the three-lane shared timeline as a CSS/React smart-art component with real semantic buttons, not disconnected SVG lines.
7. Build the decision panel, comparison table, and selected-minute evidence shell.
8. Verify equal gutters, typography, density, and no empty lower viewport at `1440px`.
9. Verify mobile transformation at `320`, `375`, and `768px`.
10. Remove fixture-only code before backend/cache integration.

### Phase B — Pure scheduling derivations

1. Introduce normalized payload schedule types.
2. Reuse/extract fixed payload metadata and window helpers.
3. Implement inclusive start/end and constituent-minute filtering.
4. Implement mean rank, rank spread, mean SNR, minimum elevation, and peak rain.
5. Implement pairwise overlap and gap derivations.
6. Implement timeline percentage geometry.
7. Add exhaustive unit tests before binding UI.
8. Add development assertions for duration mismatch and missing constituent minutes.

### Phase C — Shared cache and backend connection

1. Bind the page to global mission configuration.
2. Bind `usePassAnalysis(config)` with the existing query key.
3. Render a matching cached response without a network request.
4. Wire the explicit calculate/recalculate action.
5. Add initial, refreshing, stale, and error states.
6. Bind real `payload_windows` and `pass_data` to the normalized display model.
7. Confirm navigation from Analytics or Simulator reuses cache with zero duplicate POSTs.

### Phase D — Selection, conflicts, and actions

1. Parse and validate the optional `payload` query parameter.
2. Synchronize selection across catalogue, timeline, table, and detail evidence.
3. Add explicit preferred-window action and conflict consequences.
4. Add schedule copy/download using the existing export derivation.
5. Add Analytics, Simulator, and Tracker continuity links.
6. Add clipboard/download success and error feedback.
7. Confirm no action claims server persistence.

### Phase E — Hardening

1. Test 0, 1, 2, and 3 available payload windows.
2. Test every overlap boundary and complete containment.
3. Test missing and non-contiguous pass-minute data.
4. Test stale configuration during selection/export.
5. Test keyboard navigation and screen-reader alternatives.
6. Test reduced motion.
7. Run lint, typecheck, unit/component tests, and production build.
8. Visually compare landing, Analytics, Tracker, and Simulator to ensure shared-shell changes caused no regressions.

## 14. Testing plan

### 14.1 Unit tests

- `windowEndOffset` uses inclusive duration.
- Constituent-minute selection includes both endpoints.
- Mean rank uses the correct filtered minutes.
- Rank spread, mean SNR, minimum elevation, and peak rain.
- One-minute window summary.
- Pairwise conflict when endpoints are equal.
- No conflict for adjacent non-shared offsets.
- Complete containment overlap.
- Identical windows overlap for their full duration.
- Gap calculation.
- Exactly three unique pairs for three available payloads.
- Unavailable payload omitted from conflict math but retained in normalized rows.
- End timestamp resolves from the final constituent minute.
- Timeline geometry at first offset, final offset, and full-pass duration.
- Fixed payload order independent of scores.
- Query parameter validation.
- Preferred payload clears when unavailable or configuration changes.
- Raw score never determines default preference.

### 14.2 Component tests

- Empty state exposes one explicit calculate action.
- Matching cache renders without POST.
- Calculate action calls the shared run method once.
- Catalogue selection updates timeline, table, and evidence.
- Selection does not automatically set preference.
- Preferred action updates conflict labels.
- Unavailable payload explains required versus actual duration.
- Raw-score warning is visible and associated with the column/header.
- Conflict list presents overlap in text, not color alone.
- One-minute telemetry selection renders the evidence card rather than a misleading line chart.
- Export disabled for stale, unavailable, or incomplete windows.
- Copy/download payload contains real UTC start/end and mean rank.
- Cross-page links preserve payload query.
- Refresh failure retains prior matching data.

### 14.3 Integration tests

- Analytics → Payloads reuses the matching cached response.
- Simulator → Payloads preserves the selected payload.
- Payloads → Analytics and Simulator do not trigger duplicate calculation.
- Mission change creates a new config identity and stale state.
- Restoring a previously used mission config restores its cached result.
- Backend pass-too-short error renders as partial availability, not a page failure.
- Malformed response is rejected by the existing schema and shown as an actionable error.

### 14.4 Visual checks

Verify at:

- `320 × 568`
- `375 × 812`
- `768 × 1024`
- `1024 × 768`
- `1440 × 900`
- `1920 × 1080`

Check:

- Equal left/right gutters.
- No navbar or mission-bar overlap.
- No page-level horizontal scroll.
- Timeline bar alignment at all widths.
- Sticky labels do not cover the first minute.
- Table/card transformation remains readable.
- No oversized hero heading or empty half-page.
- Tooltip stays inside viewport.
- Selected and preferred states are distinct.
- Conflict remains visible in reduced-motion mode.

### 14.5 Performance checks

- Derivations memoize by result identity and do not rerun on unrelated hover state.
- Timeline contains only three lanes and does not need canvas/WebGL.
- Recharts loads only on this route through normal route splitting.
- No timers, polling loops, or live subscriptions are created.
- No layout thrashing from reading and writing timeline geometry on pointer movement.

## 15. Accessibility requirements

- One `h1`; section headings follow a logical `h2`/`h3` hierarchy.
- Catalogue cards use buttons only when selectable; unavailable information remains readable.
- Timeline bars have names containing payload, start, end, duration, and conflict state.
- Provide the pairwise conflict list and comparison table as non-visual equivalents to the timeline.
- Do not encode available/conflict/preferred state by color alone.
- Use visible orange focus rings that meet contrast requirements.
- Minimum interactive target size is `44 × 44px`.
- Keyboard users can select a lane, set preference, export, and reach cross-page links.
- Table headers use correct scope.
- Tooltips also open on keyboard focus and are not the only source of information.
- Loading, success, export, and error messages use a polite live region.
- Raw-score explanatory text is programmatically associated with its header/control.
- UTC/local labels are explicit in accessible names.
- Reduced-motion users receive no scrolling hatch, lift, or reveal dependency.

## 16. Acceptance criteria

Page 04 is complete only when all of the following are true:

- `/payloads` exists and follows `design.md`.
- The route is present in desktop and mobile operational navigation.
- The fixed global navbar causes no landing-page or operational-page vertical shift.
- The page has a compact operational heading, equal gutters, and no excessive empty space.
- A matching `usePassAnalysis` result is reused without another POST.
- No calculation runs automatically on route entry.
- All three backend-defined payloads are always represented.
- Available windows use real backend offsets, timestamps, durations, and scores.
- Unavailable windows state required and actual pass duration.
- All available windows appear on one aligned shared time axis.
- Pairwise conflicts use inclusive endpoints and are available as readable text.
- The UI calls the backend windows independent optima and never claims automatic rescheduling.
- Mean rank per minute is the primary cross-duration comparison.
- Raw window score is visibly secondary and carries the sum/duration warning.
- Selection and preferred scheduling choice remain distinct.
- No alternative windows or transmission outcomes are fabricated.
- The selected-window evidence uses only real constituent `pass_data` minutes.
- Export is disabled for stale, unavailable, or incomplete data.
- Cross-page actions preserve payload context and shared cache continuity.
- Empty, loading, refreshing, partial, stale, and error states are truthful and usable.
- No page-level horizontal scroll exists at the required breakpoints.
- Keyboard, focus, screen-reader, and reduced-motion requirements pass.
- Lint, typecheck, tests, and production build pass.

## 17. Deliverables created by this page

Beyond the route itself, Page 04 should leave behind:

- Shared normalized payload schedule types.
- Tested inclusive overlap/gap derivations.
- A reusable three-lane operational timeline pattern.
- A truthful preferred-window/export interaction.
- A constituent-minute evidence chart/table pattern.
- Shared payload query-parameter continuity across Analytics, Simulator, and Payloads.
- Stronger stale-result and partial-availability handling reusable on later pages.

These reduce future work for `/ai-logs`, where past payload windows need to be summarized, and `/validation`, where model outputs must be compared without misleading score semantics.

## 18. Implementation handoff

When implementation begins:

1. Read `design.md`, this plan, and the shared pass-query/type files before editing.
2. Confirm the current landing and operational routes visually before touching shared shell/navigation CSS.
3. Build the Page 04 layout with a typed temporary fixture first.
4. Implement and test pure conflict derivations before connecting the cached result.
5. Connect only through `usePassAnalysis`; do not add direct API calls.
6. Remove the fixture and verify cache reuse across all four operational routes.
7. Finish responsive and accessibility checks before adding optional surface animation.
8. Do not begin `/ai-logs` until the Page 04 acceptance criteria pass.

The implementation should optimize for one clear operator outcome: the user can see that independently excellent payload windows may compete for the same minutes, inspect the evidence, and make an honest preferred choice without the interface pretending it solved a scheduling problem the backend has not solved.
