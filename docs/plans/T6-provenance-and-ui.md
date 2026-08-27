# T6 — Provenance in the response and a stale badge in the UI

**Requires:** T3, T4, T5. **Estimate:** 4 hours. **Needs research:** none.

## Goal

Every number the product shows becomes traceable to a source and a time. This is
the task that turns "we fixed the inputs" into something a reviewer can verify
without reading the code — which is most of its value for a capstone defence.

## Current state

`/live-orbit` returns two provenance crumbs (`tle_age_hours`,
`rain_atten_provenance` — `app/services/legacy.py:60-70`). `/simulate-pass`
returns **neither**, despite being the endpoint the whole analytics page is
built on. There is no way for the frontend to know whether it is showing live
data or a fallback.

---

## Step 1 — One provenance shape

Add `backend/app/api/schemas.py`:

```python
class SourceProvenance(BaseModel):
    source: str                  # "celestrak" | "open_meteo_forecast" | "noaa_swpc" | "nominal_fallback" | "cache"
    retrieved_at: datetime
    valid_until: datetime | None = None
    age_seconds: float | None = None
    freshness: Literal["fresh", "stale", "expired"]
    degraded: bool = False
    detail: str | None = None    # human-readable reason when degraded
```

Every service built in T3–T5 already returns a dict of roughly this shape.
Normalise them onto this model rather than letting each endpoint invent keys.

## Step 2 — Attach it to `/simulate-pass`

Add a top-level block to the `simulate_pass` return
(`app/services/legacy.py:167`):

```python
"provenance": {
    "tle": {...},
    "weather": {...},
    "space_weather": {...},
    "catalog": {"station_id": ..., "satellite": ..., "rf_source": "catalog"},
    "model": {"version": model_version, "source": rank_source},
    "overall_freshness": "fresh" | "stale" | "expired",
}
```

`overall_freshness` is the **worst** of the three. Compute it once, server-side;
do not make the client derive it.

`rank_source` already distinguishes `"pairwise_ranker"` from
`"physics_fallback"` (`app/services/legacy.py:158`) — that distinction is
currently computed and thrown away. Surface it: users deserve to know when the
model silently fell back to sorting by capacity.

Do the same for `/live-orbit`, replacing its two ad-hoc fields.

## Step 3 — Persist it

The `inference_logs` path (`app/api/inference.py`) records predictions. Store
the provenance block alongside each one. Without this, a later "why did it say
that?" is unanswerable — and that question is the entire premise of an XAI
project.

## Step 4 — Frontend

Types first, in `frontend/src/lib/api/types.ts` and the matching zod schema in
`frontend/src/lib/api/schemas.ts`. Match the backend model exactly; do not make
fields optional to dodge a type error.

Then a badge component. Place it where the user cannot miss it on the analytics
page — next to the pass summary, not in a footer.

| State | Treatment |
|---|---|
| `fresh` | quiet — source names on hover, nothing shouting |
| `stale` | visible warning with the age: "TLE 31 h old" |
| `expired` | the result is not shown; an error state explains why |
| `degraded: true` on any source | name the fallback: "Weather unavailable — nominal values used" |

Follow the existing component conventions in
`frontend/src/components/analytics/`. Do not add a UI library.

Also surface it in the SHAP receipt view. A feature attributed to
`f107_flux = 103.2` should carry its source next to it. A receipt that cannot
say where its inputs came from is not a receipt.

## Step 5 — Handle the 409

T3 returns HTTP 409 `TLE_EXPIRED`. The frontend's API client
(`frontend/src/lib/api/client.ts:94`) must render this as an actionable message
— "Element set for ISS is 4 days old; refresh required" with a retry that hits
`/api/tle/refresh` — not a generic failure toast.

---

## Verification

```bash
curl -s -X POST localhost:8000/simulate-pass -H 'content-type: application/json' \
  -d '{"satellite_name":"SDGSAT-1"}' \
  | python -c "import json,sys; print(json.dumps(json.load(sys.stdin)['provenance'], indent=2))"
```

Every one of `tle`, `weather`, `space_weather`, `catalog`, `model` present, each
with a real `retrieved_at`.

Two roster-specific items must also appear, both from T2:

- **`catalog.bandwidth_assumption`** for SDGSAT-1, carrying the 370 MHz
  caveat text verbatim. This is index rule 7 — an assumption-derived number must
  be labelled everywhere it surfaces, and this endpoint is where a reader sees
  it. Render it in the UI as a footnote on the SNR figure, not only in the JSON.
- **`model.ranker_status`** — absent once T7 has landed and the model matches
  the catalog roster. If T6 is being done before T7 for any reason, it reads
  `"retraining_for_new_roster"` with the
  SHAP receipt absent (index §2.1). The UI must state that the ranking is
  withheld and why — an empty panel with no explanation is the same failure mode
  as a fabricated number.

Also confirm `catalog.source` carries the citation URL for both the station and
the satellite. "Make every assumption live" means sourced config shows its
source; this is where that is checked.

Then verify the degraded path renders. Block `api.open-meteo.com`, reload the
analytics page, and confirm the badge says weather is on fallback. **Take a
screenshot — this is the single best figure for your report**: the same pass,
once live and once degraded, with the UI telling the truth in both cases.

Frontend type check and build:

```bash
cd frontend && npm run build
```

## Do not

- Do not let the badge be dismissible or hidden behind a tooltip when the state
  is `stale` or `expired`.
- Do not compute `overall_freshness` in the browser.
- Do not render the SDGSAT-1 SNR without its bandwidth caveat attached.
- Do not leave the ranking panel silently empty when `ranker_status` is set.

## Commit

```
T6: return source provenance from every prediction endpoint and surface it in the UI
```

## Observed, not fixed
