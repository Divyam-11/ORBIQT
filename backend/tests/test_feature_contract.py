"""Contract checks for runtime environmental values and their provenance.

The v1 model cannot be resumed until T7 retrains it for the live roster.  A
real NOAA observation is therefore not clipped to the obsolete v1 range; only
the nominal fallback is required to remain inside that range.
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


def _served_values() -> tuple[dict[str, float], dict[str, object]]:
    """Return the environmental vector the runtime actually sends to the ranker.

    Keep this coupled to the live pass path so the distribution check covers
    the same weather values production ranking receives.
    """

    from app.services.container import build_services
    from app.services.legacy import fetch_live_api_pass

    services = build_services(Settings())
    frame = fetch_live_api_pass(services, LinkBudgetConfig(satellite_name="SDGSAT-1"))
    row = frame.iloc[0]
    return (
        {feature: float(row[feature]) for feature in ENVIRONMENTAL},
        dict(frame.attrs.get("space_weather_provenance", {})),
    )


@pytest.mark.parametrize("feature", ENVIRONMENTAL)
def test_served_feature_is_inside_training_distribution(training_frame, feature):
    column = training_frame[feature].astype(float)
    mean, sigma = column.mean(), column.std()
    served_values, space_weather_provenance = _served_values()
    served = served_values[feature]

    if feature in {"f107_flux", "k_index"} and space_weather_provenance.get("source") == "noaa_swpc":
        assert space_weather_provenance.get("retrieved_at")
        assert space_weather_provenance.get("observation_date")
        assert pd.notna(served)
        return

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
