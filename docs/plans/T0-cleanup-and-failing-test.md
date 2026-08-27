# T0 — Cleanup and the failing test

**Blocks:** everything. **Estimate:** 2 hours. **Needs research:** none.

## Goal

Remove dead artefacts that will mislead you, then write one test that encodes
the entire problem. That test fails at the end of T0 **by design** and is the
completion signal for T5.

---

## Step 1 — Delete dead artefacts

These are compiled modules whose sources no longer exist. They will confuse
`grep`, confuse imports, and confuse you.

```bash
find backend -name "__pycache__" -type d -exec rm -rf {} +
```

Then delete the empty package (it contains nothing but the `__pycache__` you
just removed):

```bash
rm -rf backend/app/ml
```

Verify nothing imported it:

```bash
grep -rn "app.ml\|from .ml\|from ..ml" backend --include=*.py
```

Expected output: **nothing**. If anything appears, stop and report it.

Add to `.gitignore` if not already present:

```
__pycache__/
*.pyc
.pytest_cache/
```

## Step 2 — Note what was lost

Three test modules existed and were deleted, leaving only `.pyc`:
`test_end_to_end`, `test_dataset_strategy`, `test_dataset_api_and_harvest`.
They are gone; do not try to recover them. Record in the commit message that
test coverage for the ingest path is being rebuilt from zero.

Surviving tests, which must keep passing:

```bash
cd backend && python -m pytest tests/ -q
```

Record the result here before you change anything:

```
BASELINE:

- `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest tests/ -q`: **28 passed in
  24.09s**.
- The prescribed command without that environment variable could not reach
  test collection because a globally installed `dash` pytest plugin imports
  the unavailable `flask` package (`ModuleNotFoundError: No module named
  'flask'`).
```

## Step 3 — Write the feature-contract test

Create `backend/tests/test_feature_contract.py`.

The test asserts that the environmental features the runtime serves fall inside
the distribution the ranker was trained on. It reads the training CSV for the
bounds so it cannot drift out of sync with a retrain.

```python
"""The runtime must not query the ranker outside its training distribution.

Written during T0 and expected to FAIL until T4/T5 wire real environmental
inputs into the runtime. Do not weaken the tolerances to make it pass; the
point of the test is that it currently cannot.
"""

from __future__ import annotations

import pandas as pd
import pytest

from app.config import LinkBudgetConfig, Settings
from app.services.ranker import FEATURES

ENVIRONMENTAL = ("rain_rate_mmh", "humidity", "cloud_cover", "f107_flux", "k_index")
TOLERANCE_SIGMA = 2.0


@pytest.fixture(scope="module")
def training_frame() -> pd.DataFrame:
    settings = Settings()
    frame = pd.read_csv(settings.dataset_path)
    if frame.empty:
        pytest.skip("training dataset is empty")
    return frame


def _served_values() -> dict[str, float]:
    """The environmental vector the runtime actually sends to the ranker.

    T4/T5 must replace this with a call into the real runtime path so the test
    tracks production rather than restating a constant.
    """
    from app.services.legacy import _weather_values
    from app.services.container import build_services

    services = build_services(Settings())
    return _weather_values(services)


@pytest.mark.parametrize("feature", ENVIRONMENTAL)
def test_served_feature_is_inside_training_distribution(training_frame, feature):
    column = training_frame[feature].astype(float)
    mean, sigma = column.mean(), column.std()
    served = _served_values()[feature]

    assert column.min() <= served <= column.max(), (
        f"{feature}: runtime serves {served}, outside the training range "
        f"[{column.min():.3f}, {column.max():.3f}]. XGBoost extrapolates flat "
        f"past its last split, so this feature contributes a constant to every "
        f"prediction."
    )
    if sigma > 0:
        deviation = abs(served - mean) / sigma
        assert deviation <= TOLERANCE_SIGMA, (
            f"{feature}: runtime serves {served}, {deviation:.2f}σ from the "
            f"training mean {mean:.3f} (σ={sigma:.3f})."
        )


def test_feature_contract_is_the_expected_seven():
    assert FEATURES == (
        "slant_range_km",
        "elevation_deg",
        "rain_rate_mmh",
        "humidity",
        "cloud_cover",
        "f107_flux",
        "k_index",
    )
```

## Step 4 — Confirm it fails for the right reasons

```bash
cd backend && python -m pytest tests/test_feature_contract.py -q
```

**Expected: 3 of 5 parametrised cases fail.** Specifically:

| Feature | Expected failure |
|---|---|
| `f107_flux` | range assertion — serves 135.0, training max 116.7 |
| `humidity` | sigma assertion — serves 50.0, ~2.3σ low |
| `cloud_cover` | sigma assertion — serves 0.0, ~2.0σ low |
| `rain_rate_mmh` | passes or marginally fails (0.0 is inside range) |
| `k_index` | passes (2.0 is inside [1.x, 2.21]) |

If the failures do not match this table, **stop**: the dataset or the config has
changed since the plan was written and the rest of the plan needs revisiting.
Report the actual output.

## What this test means after T2 — read before T4

This test compares served values against the **v1 training distribution**, which
was measured at Patiala and Bengaluru. From T2 onward the runtime serves KMITL
(Thailand) and Miyun (China).

**Miyun is a dry continental site; Patiala's 81.6% mean humidity is monsoon
India.** So once T4 lands, this test can fail *because the runtime is correct* —
live Miyun humidity legitimately sits outside the Indian training distribution.
That is a true finding (the model is being asked to score a climate it never
saw), not a wiring bug, and the test must not be "fixed" by clamping the served
value back toward the old mean.

Resolution when it happens:

- Keep the assertion. Rename the failure message to say **distribution
  mismatch between v1's stations and the current roster**, and point at F7.
- This is one of the concrete reasons the ranker is paused at runtime
  (index §2.1). The test failing here is evidence *for* that decision.
- The test becomes a true pass/fail contract again only once T7 regenerates the
  dataset at the current stations.

Two further changes land later and are expected:

- **T2B removes `cloud_cover`** from `FEATURES` and from `ENVIRONMENTAL`, so the
  parametrised list drops to four and
  `test_feature_contract_is_the_expected_seven` becomes `..._expected_six`.
- **T4/T5 replace `_served_values()`** with a call into the real runtime path,
  as its docstring already says.

## Verification

- `rm -rf backend/app/ml` done, no imports broken
- `pytest tests/` (excluding the new file) passes at the baseline recorded above
- `pytest tests/test_feature_contract.py` fails with the four expected failures

## Commit

```
T0: remove dead ml package and pycache, add failing feature-contract test
```

## Observed, not fixed

- Generated `__pycache__` directories under `backend/app/services/cpss/` were
  intentionally left untouched because CPSS is explicitly final and out of
  scope. All other backend caches were removed.
