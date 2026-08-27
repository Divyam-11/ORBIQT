# T1 — Shared ingest layer (pure refactor)

**Blocks:** T2, T3, T4, T5. **Estimate:** 4 hours. **Needs research:** none.

## Goal

Move the working data-acquisition code out of `backend/data_pipeline.py` into
`backend/app/ingest/` so the runtime API can import it. **Behaviour must not
change.** This is a move, not a rewrite.

`data_pipeline.py` keeps working by importing from the new location.

---

## What moves where

Create three new modules alongside the existing `backend/app/ingest/tle.py`.

### `backend/app/ingest/http.py`

Move verbatim from `data_pipeline.py`:

- `DEFAULT_TIMEOUT_SECONDS` (module constant)
- `_http_get` (line ~441) → rename to `http_get` (public)
- `_json_payload` (line ~457) → rename to `json_payload`
- `_cache_json` (line ~586) → `cache_json`
- `_read_cached_json` (line ~591) → `read_cached_json`

Change the `User-Agent` from a hardcoded `"orbiqt-dataset-builder/2"` to a
module-level `USER_AGENT` constant so the runtime can set its own. Keep the
existing `TypeError` fallback for test doubles — it is deliberate.

### `backend/app/ingest/celestrak.py`

Move verbatim from `data_pipeline.py`:

- `TLEFetchError` (line ~59)
- `TLERecord` dataclass (line ~462)
- `_parse_tle_epoch`, `_parse_tle_text`, `_tle_epoch_token`, `_cached_tles`
- `fetch_tle` (line ~530) — the public entry point

### `backend/app/ingest/environment.py`

Move verbatim from `data_pipeline.py`:

- weather: `_weather_cache_file`, `_weather_frame`, `_load_weather`,
  `get_historical_weather`
- space weather: `_payload_items`, `_item_value`, `_parse_space_series`,
  `_space_weather_cache_file`, `_load_space_weather`,
  `fetch_historical_space_weather`
- the `SpaceWeatherConfig` dataclass it depends on

`_load_weather` takes a `StationConfig`. Import that from the config module
rather than duplicating it — see the next section.

### `backend/app/ingest/catalog.py`

Move the configuration loader and its dataclasses from `data_pipeline.py`:

- `load_dataset_config` (line ~261) and every `_as_*` / `_mapping` helper it uses
- `DatasetConfig`, `StationConfig`, `SatelliteConfig`, `PhysicsConfig`,
  `SpaceWeatherConfig`, `GenerationConfig` dataclasses
- `_safe_name`, `_resolve_path`, `_as_date`

This module becomes the single source of truth for stations, satellites, and RF
parameters. T2 builds on it.

---

## What `data_pipeline.py` becomes

Replace the moved code with imports at the top:

```python
from app.ingest.catalog import (
    DatasetConfig,
    PhysicsConfig,
    SatelliteConfig,
    SpaceWeatherConfig,
    StationConfig,
    load_dataset_config,
)
from app.ingest.celestrak import TLEFetchError, TLERecord, fetch_tle
from app.ingest.environment import (
    fetch_historical_space_weather,
    get_historical_weather,
)
```

Keep any private name that external code or tests reference as a module-level
alias, e.g. `_load_weather = environment._load_weather`, so nothing outside
breaks. Do not go hunting for callers to update — alias instead.

`data_pipeline.py` currently sits at `backend/` root and uses
`MODULE_DIR = Path(__file__).parent` for default cache paths. The moved modules
are one directory deeper, so **default cache paths will silently change** unless
you fix them. In `catalog.py`, define:

```python
BACKEND_DIR = Path(__file__).resolve().parents[2]  # backend/
```

and use that everywhere `MODULE_DIR` was used. Verify the resulting paths point
at `backend/data/tle_cache`, not `backend/app/data/tle_cache`.

---

## Verification — this is the important part

The dataset must regenerate **byte-identically**.

```bash
cd backend
cp data/datasets/historical_multi_target_v1/historical_training_data.csv /tmp/before.csv
python data_pipeline.py            # or whatever its documented entry point is
diff /tmp/before.csv data/datasets/historical_multi_target_v1/historical_training_data.csv
```

Expected: **no output from `diff`**.

The caches in `backend/data/tle_cache`, `weather_cache`, and
`space_weather_cache` are populated, so this run should be fully offline. If it
tries to hit the network, your cache paths are wrong — go back and fix
`BACKEND_DIR`.

Also confirm imports resolve from the app side:

```bash
cd backend && python -c "from app.ingest.celestrak import fetch_tle; from app.ingest.environment import get_historical_weather; from app.ingest.catalog import load_dataset_config; print('ok')"
```

And that the app still starts:

```bash
cd backend && python -c "from app.main import create_app; create_app(); print('app ok')"
```

And the existing suite:

```bash
cd backend && python -m pytest tests/ -q --ignore=tests/test_feature_contract.py
```

## Do not

- Do not "improve" any moved function. Not the error handling, not the type
  hints, not the caching strategy. Move it.
- Do not delete `data_pipeline.py`.
- Do not change `config/dataset.yaml`.
- If `diff` shows a difference, **revert and retry**. Do not regenerate the
  reference CSV to match.

## Commit

```
T1: extract ingest layer from data_pipeline into app.ingest (no behaviour change)
```

## Observed, not fixed
