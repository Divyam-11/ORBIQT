# Historical Dataset Generation and Ranker Upgrade

## Overview

This document describes the implementation of the historical satellite-pass
dataset and ranking upgrade on `feature/backend-dynamic-updates`.

The change replaces the previous single-satellite, single-station,
hardcoded generator with a configuration-driven multi-target pipeline. It also
removes the most important evaluation circularity: the ranker now learns from
the noisy observed SNR while the deterministic physics-only SNR is retained
separately for auditing.

The application service layer was not changed by this upgrade. The scope is
the historical dataset builder, its ranker, evaluation tooling, generated
artifacts, and verification coverage.

## Changed files

| File | Change |
| --- | --- |
| `backend/data_pipeline.py` | Rebuilt the historical generator, configuration loader, TLE retrieval/cache, weather joins, space-weather joins, multi-target pass generation, physics model, noise model, and manifest writer. |
| `backend/config/dataset.yaml` | Added the default dataset configuration. |
| `backend/train_xgboost.py` | Added pass-level chronological splitting, canonical feature handling, per-target metrics, leave-one-target-out holdouts, and the elevation-only baseline. |
| `backend/evaluate_model.py` | Reused the canonical split and report format when evaluating a saved model. |
| `backend/tests/test_historical_ranker_upgrade.py` | Added regression tests for configuration, frequency-aware attenuation, TLE caching, and chronological labels/splits. |
| `backend/requirements.txt` | Added `PyYAML` for configuration loading. |
| `backend/README.md` | Added build, training, evaluation, and provenance instructions. |
| `backend/evaluation_report.txt` | Regenerated with the new split and metric slices. |
| `backend/sat_xai_ranker.json` | Regenerated ranker artifact. |
| `backend/sat_xai_ranker.metadata.json` | Added training metadata, feature names, split details, and holdout results. |
| `.gitignore` | Ignored generated dataset and external-data cache directories. |

The original `docs/plan.md` was preserved. Generated datasets and caches are
reproducible build outputs and are intentionally not committed.

## End-to-end data flow

```text
dataset.yaml
    |
    v
load and validate configuration
    |
    +--> fetch/cache Celestrak TLEs for each satellite
    +--> fetch/cache Open-Meteo history for each station
    +--> fetch/cache NOAA SWPC F10.7 and planetary K-index data
    |
    v
discover satellite passes for every satellite/station pair
    |
    v
sample passes, calculate geometry and link-budget features
    |
    v
add seeded scintillation, pointing, and station effects
    |
    v
versioned CSV + manifest.json
    |
    +--> train_xgboost.py
    +--> evaluate_model.py
```

## Configuration surface

The default configuration is [backend/config/dataset.yaml](../backend/config/dataset.yaml).
Relative paths are resolved from the `backend/` directory.

### Generation

- Date window: `2026-08-09` through `2026-08-15`.
- One-minute samples: `sample_step_seconds: 60`.
- Minimum pass length: five samples.
- Dataset name: `historical_multi_target_v1`.
- Output root: `backend/data/datasets`.
- Random seed: `1337`.
- Separate cache directories for TLE, weather, and space weather.

The default window is deliberately recent. A live TLE is not a defensible
input for propagating a spacecraft back across an old year because orbital
propagation error grows with TLE age.

### Ground stations

| ID | Latitude | Longitude | Height | Minimum elevation |
| --- | ---: | ---: | ---: | ---: |
| `patiala` | 30.3398 | 76.3869 | 250 m | 10° |
| `bengaluru` | 12.9716 | 77.5946 | 900 m | 10° |

### Satellites and links

| Satellite | NORAD | Band | Frequency | EIRP | G/T | Bandwidth |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| ISS (ZARYA) | 25544 | VHF | 0.1458 GHz | 10 dBW | -5 dB/K | 25 kHz |
| SENTINEL-1A | 39634 | Ku | 12 GHz | 50 dBW | 15 dB/K | 36 MHz |

The generator evaluates the full satellite × station cross-product. Pass IDs
include the satellite, station, and pass number, for example
`25544_bengaluru_1`.

### Physics and noise

The YAML file controls rain coefficients, frequency scaling, gas attenuation,
rain-height behavior, and the following seeded noise terms:

- scintillation standard deviation: `0.8 dB`;
- pointing-loss standard deviation: `0.4 dB`;
- per-station offset standard deviation: `1.2 dB`.

The weather and space-weather fallback values are also configuration fields,
not hidden constants.

## External data and provenance

### TLEs

For each configured NORAD ID, the pipeline requests the current general
perturbations TLE from:

`https://celestrak.org/NORAD/elements/gp.php?CATNR={norad_id}&FORMAT=TLE`

TLEs are stored under `backend/data/tle_cache/`, with the NORAD ID and parsed
epoch in the filename. A successful online fetch is marked `celestrak` and a
subsequent reproducible/offline read is marked `cache`. The manifest records
the TLE epoch, source, and cache path for every satellite.

If a TLE cannot be fetched and no valid cache exists, the pipeline raises a
`TLEFetchError`; it does not silently create a synthetic orbit.

### Station weather

Historical rain rate, humidity, and cloud cover are loaded from Open-Meteo and
cached per station/date range under `backend/data/weather_cache/`. Every row
contains `weather_source`. The normal source is `open_meteo`; degraded rows
are explicitly marked `fallback` and use the configured fallback values.

### Space weather

The pipeline joins daily values from NOAA SWPC:

- F10.7 flux: `https://services.swpc.noaa.gov/json/f107_cm_flux.json`
- planetary K-index: `https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json`

The results are cached under `backend/data/space_weather_cache/`. Every row
contains `space_weather_source`, normally `noaa_swpc`; nominal values are
marked `nominal_fallback` when a feed cannot supply the requested date.

## Physics and label construction

The generator computes geometry with the configured TLE and station, then
calculates free-space path loss, rain attenuation, gas attenuation, and the
link SNR. Rain attenuation is frequency-aware:

- ISS/VHF rows have effectively zero rain attenuation;
- SENTINEL-1A/Ku rows retain material rain sensitivity.

The deterministic result is written to `snr_db_physics`. The final target used
for ranking is:

```text
snr_db = snr_db_physics
       + scintillation_db
       + pointing_loss_db
       + station_offset_db
```

Scintillation and pointing terms are sampled per row from the configured,
seeded random generator. The station offset is sampled once per station and
reused across its rows. This preserves a realistic shared station effect while
making the final label non-deterministic from the exposed geometry/features
alone.

The ranker intentionally excludes `snr_db_physics`. Including it would expose
the deterministic formula that created the label and recreate the original
circular evaluation problem.

## Dataset schema

The generated CSV contains the following groups of fields.

| Group | Fields |
| --- | --- |
| Identity | `pass_id`, `timestamp`, `satellite_name`, `satellite_norad`, `station_id` |
| Station/link configuration | `station_lat`, `station_lon`, `station_elevation_m`, `freq_ghz`, `band`, `bandwidth_hz`, `eirp_dbw`, `g_t_dbk` |
| Orbit provenance and geometry | `tle_epoch`, `tle_age_hours`, `slant_range_km`, `elevation_deg`, `azimuth_deg` |
| Weather | `rain_rate_mmh`, `humidity`, `cloud_cover`, `weather_source` |
| Space weather | `f107_flux`, `k_index`, `space_weather_source` |
| Deterministic link budget | `fspl_db`, `rain_attenuation_db`, `gas_attenuation_db`, `l_atm_db`, `snr_db_physics` |
| Stochastic target components | `scintillation_db`, `pointing_loss_db`, `station_offset_db`, `snr_db` |

During training, the loader additionally derives:

- `pass_start`, used to order complete passes;
- `station_code`, a deterministic numeric encoding of `station_id`;
- `relevance`, a dense rank of final `snr_db` within each pass.

The canonical model features are:

```text
slant_range_km, elevation_deg, rain_rate_mmh, humidity, cloud_cover,
f107_flux, k_index, tle_age_hours, freq_ghz, bandwidth_hz,
satellite_norad, station_lat, station_lon, station_elevation_m, station_code
```

## Versioned outputs and manifest

Running the default builder writes:

```text
backend/data/datasets/historical_multi_target_v1/
├── historical_training_data.csv
└── manifest.json
```

The manifest records the schema version, resolved configuration, cache paths,
seed, date range, row/pass counts by satellite, station, and target pair, TLE
epochs and sources, weather source counts, space-weather source counts, and a
SHA-256 hash of the CSV.

The verified default build produced:

| Slice | Rows | Passes |
| --- | ---: | ---: |
| All targets | 527 | 74 |
| ISS (NORAD 25544) | 211 | 35 |
| SENTINEL-1A (NORAD 39634) | 316 | 39 |
| Bengaluru | 239 | 33 |
| Patiala | 288 | 41 |

All 527 rows in the verified manifest used `open_meteo` and `noaa_swpc` data.
The output hash recorded for that build was:

```text
9a104d8fdff4327121ac1afa34ea1778f01f841cff30f6a259df5f02990e1407
```

The output and caches are ignored by Git. Re-run the builder to recreate them
from the committed configuration and available caches.

## Training and evaluation changes

### Chronological split

`train_xgboost.py` now sorts passes by their first timestamp and assigns the
first 80% of complete passes to training and the final 20% to the blind test
set. A pass is never split between train and test. The verified build contains
59 training passes and 15 test passes.

### Metrics

The report now includes:

- pooled chronological NDCG and Kendall tau;
- chronological metrics per satellite;
- chronological metrics per station;
- leave-one-satellite-out fits;
- leave-one-station-out fits;
- elevation-only NDCG for every comparable slice;
- the model-minus-baseline NDCG difference.

The evaluation script uses the same canonical split and feature names as the
training script. The saved metadata JSON preserves the split, features, and
holdout results alongside the model artifact.

### Verified evaluation

| Evaluation slice | Model NDCG | Elevation NDCG | Kendall tau |
| --- | ---: | ---: | ---: |
| Overall chronological test | 0.9631 | 0.9790 | 0.7369 |
| ISS chronological test | 0.9795 | 0.9879 | 0.8060 |
| SENTINEL-1A chronological test | 0.9444 | 0.9688 | 0.6580 |
| Hold out ISS | 0.9753 | 0.9775 | 0.8029 |
| Hold out SENTINEL-1A | 0.9413 | 0.9713 | 0.5926 |
| Hold out Bengaluru | 0.9579 | 0.9660 | 0.7093 |
| Hold out Patiala | 0.9566 | 0.9808 | 0.7171 |

The elevation-only baseline is reported as a baseline, not hidden. On this
build it beats the learned ranker overall. That is an honest result: the
upgrade makes the task less tautological and exposes where the current feature
set/model does not yet add value over elevation.

## Reproduction and verification

From `backend/`:

```powershell
python -m pip install -r requirements.txt
python data_pipeline.py --config config/dataset.yaml
python train_xgboost.py --data data/datasets/historical_multi_target_v1/historical_training_data.csv
python evaluate_model.py --data data/datasets/historical_multi_target_v1/historical_training_data.csv
```

Useful checks:

```powershell
python -m py_compile data_pipeline.py train_xgboost.py evaluate_model.py
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
python -m pytest -q
```

The verified implementation passed 20 tests. The pipeline, training,
evaluation, manifest hash validation, and deterministic regeneration checks
also succeeded. Running the generator twice with the same configuration and
cache state produces identical output hashes.

## Known limitations and next steps

1. The default date window is recent because the pipeline currently uses live
   Celestrak TLEs rather than a historical orbit archive.
2. The noisy target is a controlled synthetic realization, not measured SNR.
   Public observation joins remain the next step for validating the ranking
   model against ground truth.
3. The current model does not beat elevation on the verified overall test
   slice. Future work should investigate richer temporal/target features,
   measured residuals, and model calibration rather than removing the
   baseline from reports.
4. First-time builds require network access to retrieve uncached external
   data. Once caches exist, the TLE/weather/space-weather reads can be
   reproduced offline; any degraded rows remain labeled with their source.

