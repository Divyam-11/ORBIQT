from __future__ import annotations

from pathlib import Path

import pytest

try:
    import data_pipeline as pipeline
except ModuleNotFoundError:  # pragma: no cover - supports repository-root pytest runs
    from backend import data_pipeline as pipeline

from app.config import DEFAULT_DATASET_PATH, DEFAULT_RANKER_PATH, LinkBudgetConfig, Settings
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
    config = LinkBudgetConfig()
    fspl_inputs = (1840.0, config.freq_ghz)
    atmospheric_inputs = (config.lat, config.lon, config.freq_ghz, 37.0, 8.5, 62.0)
    fspl = pipeline.calculate_fspl(*fspl_inputs)
    atmospheric = pipeline.calculate_atmospheric_attenuation(*atmospheric_inputs)

    assert serving_fspl(*fspl_inputs) == pytest.approx(fspl)
    assert serving_atmospheric_attenuation(*atmospheric_inputs) == pytest.approx(atmospheric)
    assert serving_snr(fspl, atmospheric, config) == pytest.approx(pipeline.calculate_snr(fspl, atmospheric, config, 36e6))


def test_live_simulation_uses_pairwise_ranker(tmp_path):
    result = simulate_pass(_services(tmp_path), LinkBudgetConfig())

    assert result["snr_source"] == "pairwise_ranker"
    assert result["model_version"].startswith("xgboost-pairwise:")
    assert len({record["rank_score"] for record in result["pass_data"]}) > 1
    assert sum(record["is_best_predicted"] for record in result["pass_data"]) == 1


def test_historical_replay_uses_model_predictions(tmp_path):
    result = simulate_test_pass(_services(tmp_path))
    predictions = [record["predicted_rank"] for record in result["records"]]

    assert result["is_test_set"] is True
    assert isinstance(result["pass_id"], str)
    assert len(set(predictions)) > 1
    assert sum(record["is_best_predicted"] for record in result["records"]) == 1
