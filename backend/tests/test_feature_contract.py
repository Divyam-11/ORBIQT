"""The runtime must not query the ranker outside its training distribution.

Written during T0 and expected to FAIL until T4/T5 wire real environmental
inputs into the runtime. Do not weaken the tolerances to make it pass; the
point is that the current runtime cannot satisfy this contract.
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
    """Return the environmental vector the runtime actually sends to the ranker.

    Keep this coupled to the live pass path so the distribution check covers
    the same weather values production ranking receives.
    """

    from app.services.container import build_services
    from app.services.legacy import fetch_live_api_pass

    services = build_services(Settings())
    frame = fetch_live_api_pass(services, LinkBudgetConfig(satellite_name="SDGSAT-1"))
    row = frame.iloc[0]
    return {feature: float(row[feature]) for feature in ENVIRONMENTAL}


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
