# T9 — Promote the v2 ranker and put the live inputs on a schedule

> ## ✅ EXECUTED — 2026-08-28
>
> All five sections are done and on `main`:
> `731fd63` (T8 promotion), `033eecd` (frontend), `b8318ca` (scheduler).
>
> **Decision recorded: promote v2.** An earlier T8 pass had rejected promotion
> on the negative margin — see `backend/README.md` before that commit. That
> decision was reversed here because the v1 artefact cannot be loaded at all
> under the six-feature contract, so the real choice was v2 or no learned
> ranking indefinitely. The −0.0018 margin is published in the README and in
> `sat_xai_ranker.metadata.json` under `promoted.note`, not buried.
>
> Measured after the change, on a cold start with no manual refresh:
> `snr_source: pairwise_ranker`, `ranker_status: loaded`, and all three inputs
> `fresh / degraded: false` from their live providers. Backend 73 tests pass;
> frontend `next build` and `tsc --noEmit` clean.
>
> This file is kept as the record of why. The steps below are what was done.

**Requires:** T7 (done — the artefact exists). **Contains the T8 judgement in §1.**
**Estimate:** 1 h for §1–§3, 4 h for §4, 1 h for §5.

Written 2026-08-28. Every number below was measured, not assumed; the commands
that produced them are in each section.

---

## 0. Why this exists

The API is serving `snr_source: physics_fallback` and
`ranker_status: retraining_for_new_roster` on every prediction. The learned
ranking has been off since the roster changed. T7 retrained it and wrote
`sat_xai_ranker_v2.json`; nothing has pointed the runtime at that file.

Verified state of the two artefacts:

```bash
cd backend && python -c "
from app.services.ranker import PairwiseRanker
from app.services.catalog import CatalogService
from app.config import Settings
cat = CatalogService(Settings().catalog_config_path)
for p in ['sat_xai_ranker.json', 'sat_xai_ranker_v2.json']:
    try:
        r = PairwiseRanker.load(p)
        print(p, '-> loads, roster_matches =', r.roster_matches(cat))
    except Exception as e:
        print(p, '->', type(e).__name__, str(e)[:90])
"
```

| Artefact | Loads? | Roster matches catalog? |
|---|---|---|
| `sat_xai_ranker.json` (v1, on disk, currently configured) | **No** — `RankerConfigurationError`: 7 features including `cloud_cover`, contract wants 6 | n/a |
| `sat_xai_ranker_v2.json` (T7) | **Yes** | **Yes** — `{25544, 49387}` / `{kmitl, miyun}` |

**So the promotion is a configuration change, not a code change.** The guard in
`container.py:57-66` and `ranker.py:86-105` already does the right thing; it has
simply never been shown a matching artefact.

---

## 1. T8 — the judgement, with the evidence

Per `00-INDEX.md` §2.1 the ranker is retained, so the question is narrow:
**does v2 replace v1 as the served artefact?** This is a human decision. The
evidence is below; the recommendation is mine; the sign-off is yours.

### The numbers

From `sat_xai_ranker_v2.metadata.json` and `evaluation_report_v2.txt`:

| | v1 (served today) | v2 (T7) |
|---|---|---|
| training passes | 74 | **1137** (909 train / 228 test) |
| window | 6 days | 6 months (2026-02-01 → 2026-08-20) |
| roster | Sentinel-1A/ISS @ patiala/bengaluru | **ISS/SDGSAT-1 @ kmitl/miyun** |
| features | 7 (incl. `cloud_cover`) | **6** — matches the T2B contract |
| overall Δ vs elevation baseline | −0.0176 | **−0.0018** |
| worst satellite holdout | −0.0360 (Sentinel-1A) | **−0.0155** (SDGSAT-1) |
| Kendall tau (overall) | 0.740 | **0.830** |

### What that means, stated plainly

**v2 still does not beat sorting by elevation.** Δ is negative on every split.
It is ~10× closer than v1 and the ordering quality is materially better
(tau 0.74 → 0.83), but the honest sentence is "the learned ranker remains
slightly worse than a trivial geometric baseline on this label."

`00-INDEX.md` §2.1 and T8's own banner anticipated exactly this: a still-negative
Δ is the expected outcome given the current label, and it is the finding that
justifies the residual/label reframe. It does **not** reopen "retire the ranker".

### Recommendation: promote v2

Three reasons, and one condition.

1. **v1 cannot be served at all.** It fails its own feature contract. The choice
   is not "v1 or v2" — it is "v2 or no learned ranking indefinitely".
2. **v2 is honest about the roster it serves.** Every input is in distribution.
   v1's SHAP receipt on this roster would be fiction (F4).
3. **The gap is now within noise of the baseline**, on 15× more evidence.

**Condition — publish the number, do not bury it.** The elevation baseline must
stay visible next to the model's score wherever the score is shown. It already
is on `/validation` and `/model-info`; §5 keeps it that way. If you are not
willing to ship "our model is 0.0018 nDCG worse than sorting by elevation" on
the page, do not promote — fix the label first.

> **Decision: promote v2 — 2026-08-28.** Reverses the earlier T8 rejection
> recorded in `backend/README.md`. Rationale above; the margin is published
> rather than buried, per the condition.

Everything below assumes promote. If you choose otherwise, stop after §1 and
skip to §4 — the scheduling work is independent of the ranker.

---

## 2. Promote the artefact

The model and the dataset move **together**. `/simulate-test-pass` replays rows
from `settings.dataset_path`; leaving it on v1 would replay
bengaluru/Sentinel-1A passes against a kmitl/miyun model, which is a roster
mismatch inside the evidence view itself.

### Step 2.1 — archive v1, install v2 under the canonical name

Keep the canonical filename stable so deploys need no environment variable.

```bash
cd backend
mkdir -p archive/models
git mv sat_xai_ranker.json archive/models/sat_xai_ranker_v1.json
git mv sat_xai_ranker.metadata.json archive/models/sat_xai_ranker_v1.metadata.json
git mv sat_xai_ranker_v2.json sat_xai_ranker.json
git mv sat_xai_ranker_v2.metadata.json sat_xai_ranker.metadata.json
```

`PairwiseRanker.load` derives the metadata path from the model stem
(`ranker.py:38`), so both files must be renamed as a pair.

`metadata.model_path` still reads `sat_xai_ranker_v2.json`. It is descriptive
only — nothing loads it — but correct it to `sat_xai_ranker.json` so the
artefact does not describe a file that no longer exists.

### Step 2.2 — repoint the dataset default

`backend/app/config.py:21`:

```python
DEFAULT_DATASET_PATH = BACKEND_DIR / "data" / "datasets" / "historical_multi_target_v2" / "historical_training_data.csv"
```

Leave `DEFAULT_RANKER_PATH` (line 22) alone — step 2.1 made it correct.

### Step 2.3 — add the roster to the metadata

`roster_matches` currently infers the roster from the per-satellite and
per-station metric keys (`ranker.py:95-105`), which works but is incidental —
a future metrics change would silently break the guard. Add the explicit object
the code already prefers:

```json
"roster": { "satellites": ["25544", "49387"], "stations": ["kmitl", "miyun"] }
```

No code change; the branch at `ranker.py:96` already reads it.

### Verification

```bash
cd backend && python -c "
from app.services.container import build_services
from app.config import Settings
s = build_services(Settings())
print('ranker_status:', s.ranker_status, '| error:', s.ranker_error)
print('version:', s.ranker.version if s.ranker else None)
"
```

Expect `ranker_status: loaded`, `error: None`. Then, against a running server:

```bash
curl -s -X POST localhost:8000/simulate-pass -H 'content-type: application/json' \
  -d '{"satellite_name":"SDGSAT-1"}' | python -c "
import json,sys; d=json.load(sys.stdin)
print('snr_source:', d['snr_source'])
print('model:', d['provenance']['model'])
print('ranker_status:', d.get('ranker_status'))
"
```

Expect `snr_source: pairwise_ranker`, **no** `ranker_status` key in
`provenance.model` (`legacy.py:235` omits it once the ranker is loaded), and
`model.version` naming the artefact.

**Commit:** `T8: promote the v2 roster-matched ranker and its dataset`

---

## 3. Confirm the ranking path end to end

Promotion changes three response surfaces that were dormant. Check each — a
loaded ranker that produces a broken receipt is worse than a paused one.

| Surface | What to check |
|---|---|
| `/simulate-pass` → `best_time_instance` | gains `shap_receipt`; `rank_score` is now a model output, not a physics proxy |
| `/api/explain` | returns real contributions; the six feature names match `ranker.FEATURES` |
| `/simulate-test-pass` | stops returning `TRAINING_DATA_MISSING`; replays v2 pass ids (`25544_kmitl_1`, `49387_miyun_3`) |

```bash
cd backend && python -m pytest tests/test_ranker_serving.py \
  tests/test_historical_ranker_upgrade.py tests/test_provenance.py \
  tests/test_feature_contract.py -q
```

`test_feature_contract.py` was written failing-by-design in T0 and its docstring
says the v1 model "cannot be resumed until T7 retrains it". With v2 promoted and
`dataset_path` on v2, this test becomes meaningful for the first time — it now
compares served environmental values against the **v2** training distribution.
**If it fails, that is a real out-of-distribution finding, not a stale test.**
Read the sigma before touching anything.

**Commit:** `T8: verify the promoted ranker across the serving surfaces`

---

## 4. T9 — put the live inputs on a schedule

This is the "live stuff" half, and it is independent of the ranker.

### The problem, measured

A `/simulate-pass` against the running API returned:

```json
"tle": { "source": "cache", "freshness": "stale", "degraded": true,
         "age_seconds": 105121, "retrieved_at": "2026-08-27T11:37:28Z" }
```

That is a 29 h-old epoch, last fetched 21 h ago, and `source: cache` — meaning
the last fetch did not reach Celestrak. Weather and space weather were fresh.

Three things are wrong, and none is a bug in `TLEStore`:

1. **Nothing refreshes proactively.** `create_app` (`main.py:29`) has no
   lifespan or startup hook. `ensure_fresh` (`tle.py:389`) is called *per
   prediction* and only acts once the fetch is `tle_refresh_interval_hours`
   (24 h) old. So the first user after the interval elapses pays the fetch
   latency, and if Celestrak is down at that moment every response stays
   degraded until someone tries again.
2. **A 24 h fetch interval against a 72 h epoch gate is too slow.** Elements
   fetched at hour 23 are already ~29 h past epoch here. The margin before the
   `expired` gate (`tle_max_age_hours: 72`) trips is thinner than it looks.
3. **Nothing observes the failure.** `refresh_errors` is populated and never
   surfaced anywhere a human sees it.

### Step 4.1 — a refresh loop on the app lifespan

Add an `asynccontextmanager` lifespan to `create_app` in `backend/app/main.py`
and pass it to `FastAPI(lifespan=...)`. It owns one `asyncio.Task`:

- On startup, run one refresh immediately, then loop on
  `settings.tle_refresh_interval_hours`.
- Call the existing `services.tle_store.refresh_catalog()` — **do not write a
  new fetch path** (index rule: a third implementation is the worst available
  outcome). It already retains last-known-good on provider failure.
- Run it in a thread (`asyncio.to_thread`) — `refresh_catalog` is synchronous
  and does blocking HTTP; awaiting it directly would stall the event loop.
- Wrap the body in `try/except Exception` and log. **A refresh failure must
  never take down the app**, which is the same contract `ensure_fresh` honours.
- Cancel the task on shutdown and await its cancellation.

Also warm the environmental caches in the same tick — `weather.refresh(...)`
(`weather.py:298`) and `space_weather.current()` (`space_weather.py:188`) per
catalog station — so no user request is the first to populate them.

Guard it with a setting so tests and CI do not fetch:

```python
background_refresh_enabled: bool = True   # ORBIQT_BACKGROUND_REFRESH
```

Register it in the env map alongside the others (`config.py:179-201`) and set it
`False` in the test fixtures that build a real app.

### Step 4.2 — tighten the interval

`config.py:73` — `tle_refresh_interval_hours` default `24.0` → **`6.0`**.

Four fetches a day for two satellites is nothing to Celestrak, and it keeps the
served epoch age well inside the 72 h gate instead of grazing it. The field is
already `ORBIQT_TLE_REFRESH_INTERVAL_HOURS` for per-environment override.

### Step 4.3 — make refresh failure observable

`refresh_errors` exists on the store and reaches no one. Expose the last refresh
outcome on `GET /model-info` — or a small `GET /api/health/ingest` — as
`{ last_refresh_at, per_satellite: {norad: {source, ok, error}} }`. The
provenance block already tells a user their *current* answer is degraded; this
tells an operator *why*, which is a different question.

### Verification

```bash
# start the server, then immediately:
curl -s -X POST localhost:8000/simulate-pass -H 'content-type: application/json' \
  -d '{"satellite_name":"ISS (ZARYA)"}' \
  | python -c "import json,sys; print(json.load(sys.stdin)['provenance']['tle'])"
```

Expect `source: celestrak`, `degraded: false`, `freshness: fresh` on a cold
start **without any user having hit `/api/tle/refresh` first**. That is the whole
point of the change. Confirm the loop repeats by setting
`ORBIQT_TLE_REFRESH_INTERVAL_HOURS=0.02` and watching the log.

Then pull the network and restart: the app must still start, serve from cache,
and report `degraded: true` — not crash.

**Commit:** `T9: refresh TLE and environmental inputs on a schedule`

---

## 5. Frontend follow-through

Small, and mostly already done — the provenance contract was verified field-for-
field against live responses and passes. Two real gaps:

1. **`ValidationPageClient.tsx:98`** — placeholder is `e.g. 25544_bengaluru_1`.
   Bengaluru left the roster in T7. Change to **`e.g. 25544_kmitl_1`**, which
   exists in the v2 dataset.
2. **`ValidationPageClient.tsx:99`** — the alert renders the raw backend message,
   so a paused ranker shows a developer-facing feature-tuple string. Give
   `TRAINING_DATA_MISSING` the purposeful copy already used in the inference
   logs. After §2 this path stops firing, but it is the state the page shows
   whenever the ranker is paused, so it should read like the rest of the product.

Keep the elevation baseline visible next to the model score — it is the §1
condition, and `/validation` and `/model-info` already satisfy it.

**Commit:** `T9: correct the validation page roster copy and paused-ranker state`

---

## Do not

- Do not delete `sat_xai_ranker_v1.json`. §2.1 archives it; the metadata is the
  evidence base for the residual reframe.
- Do not write a new fetch path in the scheduler. Call `refresh_catalog()`.
- Do not let a refresh failure propagate out of the background task.
- Do not "fix" `test_feature_contract.py` if it fails after §2. Read it.
- Do not touch anything under `backend/app/services/cpss/`.
- Do not present the v2 nDCG without its elevation baseline beside it.

## What execution changed relative to this plan

- **`evaluation_report.txt` moved too.** The plan named only the artefact and
  metadata. The v1 report would otherwise have described a model no longer on
  disk, so it is archived as `archive/models/evaluation_report_v1.txt` and the
  v2 report takes the canonical name.
- **`app/ingest/catalog.py` defaults moved to v2** (lines 59 and 261). Not in
  the plan, but leaving the pipeline's fallback dataset name on v1 would have
  regenerated into the wrong directory if `dataset.yaml` ever lost its explicit
  value.
- **Three tests in `test_ranker_serving.py` were rewritten, not deleted.** They
  asserted the paused interim — one is literally named
  `test_checked_in_v1_ranker_is_paused_until_t7_retraining`. They now pin the
  promoted state, and a new test keeps the *archived* v1 artefact failing the
  contract so it cannot be re-promoted by accident.
- **A session `conftest.py` was added.** The lifespan scheduler would otherwise
  make every `TestClient` test hit live providers.
- **`InputRefresher` is its own module** (`app/services/refresher.py`) rather
  than a closure inside `create_app`, so the failure-isolation contract is
  testable without starting an app. Six tests cover it.
- **`background_weather_hours` was added.** §4.1 said "warm the environmental
  caches" without saying how much; the series call needs an explicit horizon.

## Observed, not fixed

- `provenance.freshness == "expired"` on weather or space weather still renders
  a full result with only a badge warning. T6 specified the result should not be
  shown. TLE is correctly gated at the API level by T3's 409, so the
  consequential case is covered; the other two are not.
- `metadata.model_path` in both artefacts is an absolute Windows path from the
  training machine.
