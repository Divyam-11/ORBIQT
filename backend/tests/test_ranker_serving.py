from __future__ import annotations

from pathlib import Path

import pytest

try:
    import data_pipeline as pipeline
except ModuleNotFoundError:  # pragma: no cover - supports repository-root pytest runs
    from backend import data_pipeline as pipeline

from app.config import DEFAULT_CATALOG_PATH, DEFAULT_DATASET_PATH, DEFAULT_RANKER_PATH, LinkBudgetConfig, Settings
from app.services.catalog import CatalogService, resolve_link_budget
from app.services.container import build_services
from app.services.legacy import simulate_pass, simulate_test_pass
from app.services.linkbudget import calculate_atmospheric_attenuation as serving_atmospheric_attenuation
from app.services.linkbudget import calculate_fspl as serving_fspl
from app.services.linkbudget import calculate_snr as serving_snr
from app.services.ranker import FEATURES, PairwiseRanker, RankerConfigurationError


def _services(tmp_path: Path):
    return build_services(
        Settings(
            database_path=str(tmp_path / "orbiqt-test.db"),
            dataset_path=str(DEFAULT_DATASET_PATH),
            ranker_path=str(DEFAULT_RANKER_PATH),
        )
    )


ARCHIVED_V1_RANKER = Path(__file__).resolve().parents[1] / "archive" / "models" / "sat_xai_ranker_v1.json"


def test_served_ranker_loads_and_matches_the_live_roster():
    """T8 promoted the v2 artifact; it must satisfy both guards, not just one."""

    ranker = PairwiseRanker.load(DEFAULT_RANKER_PATH)
    assert tuple(ranker.metadata["features"]) == FEATURES
    assert ranker.roster_matches(CatalogService(DEFAULT_CATALOG_PATH))


def test_archived_v1_ranker_still_fails_the_feature_contract():
    """The guard that paused v1 must keep working, so it cannot be re-promoted."""

    if not ARCHIVED_V1_RANKER.exists():
        pytest.skip("archived v1 artifact is not present")
    with pytest.raises(RankerConfigurationError):
        PairwiseRanker.load(ARCHIVED_V1_RANKER)


def test_dataset_and_serving_physics_are_identical():
    catalog = CatalogService(DEFAULT_CATALOG_PATH)
    config, _station, _satellite = resolve_link_budget(catalog, LinkBudgetConfig(satellite_name="SDGSAT-1"))
    fspl_inputs = (1840.0, config.freq_ghz)
    atmospheric_inputs = (config.lat, config.lon, config.freq_ghz, 37.0, 8.5, 62.0)
    fspl = pipeline.calculate_fspl(*fspl_inputs)
    atmospheric = pipeline.calculate_atmospheric_attenuation(*atmospheric_inputs)

    assert serving_fspl(*fspl_inputs) == pytest.approx(fspl)
    assert serving_atmospheric_attenuation(*atmospheric_inputs) == pytest.approx(atmospheric)
    assert serving_snr(fspl, atmospheric, config) == pytest.approx(pipeline.calculate_snr(fspl, atmospheric, config, config.bandwidth_hz))


def test_live_simulation_uses_pairwise_ranker(tmp_path):
    result = simulate_pass(_services(tmp_path), LinkBudgetConfig(satellite_name="ISS (ZARYA)"))

    assert result["ranker_status"] == "loaded"
    assert result["snr_source"] == "pairwise_ranker"
    assert len(result["pass_data"]) > 0
    assert sum(record["is_best_predicted"] for record in result["pass_data"]) == 1

    # The receipt must come from the model, over the same six features the
    # contract declares -- not from the zero-filled physics fallback.
    receipt = result["shap_receipt"]
    contributions = receipt["additive_contributions"]
    assert tuple(item["name"] for item in contributions) == FEATURES
    assert any(abs(float(item["contribution"])) > 0.0 for item in contributions)

    # Provenance drops ranker_status once the learned ranking is actually served.
    assert result["provenance"]["model"]["source"] == "pairwise_ranker"
    assert "ranker_status" not in result["provenance"]["model"]


def test_historical_replay_uses_model_predictions(tmp_path):
    result = simulate_test_pass(_services(tmp_path))

    assert result["is_test_set"] is True
    assert result["records"]
    # v2 pass ids are "<norad>_<station>_<n>" over the promoted roster; a v1 id
    # such as 25544_bengaluru_1 here would mean the dataset did not move with
    # the model.
    station = result["pass_id"].split("_")[1]
    assert station in {"kmitl", "miyun"}
    assert len({record["predicted_rank"] for record in result["records"]}) > 1
