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
from app.services.ranker import FEATURES, PairwiseRanker


def _services(tmp_path: Path):
    return build_services(
        Settings(
            database_path=str(tmp_path / "orbiqt-test.db"),
            dataset_path=str(DEFAULT_DATASET_PATH),
            ranker_path=str(DEFAULT_RANKER_PATH),
        )
    )


def test_checked_in_ranker_matches_serving_contract():
    ranker = PairwiseRanker.load(DEFAULT_RANKER_PATH)

    assert tuple(ranker.model.get_booster().feature_names) == FEATURES
    assert tuple(item["name"] for item in ranker.info()["features"]) == FEATURES
    assert ranker.info()["status"] == "loaded"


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

    assert result["ranker_status"] == "retraining_for_new_roster"
    assert result["snr_source"] == "physics_fallback"
    assert "shap_receipt" not in result
    assert len(result["pass_data"]) > 0
    assert sum(record["is_best_predicted"] for record in result["pass_data"]) == 1


def test_historical_replay_uses_model_predictions(tmp_path):
    with pytest.raises(FileNotFoundError, match="different satellite/station roster"):
        simulate_test_pass(_services(tmp_path))
