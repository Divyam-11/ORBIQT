from __future__ import annotations

import json
from types import SimpleNamespace

from app.api.health import liveness, readiness, router


def _services(*, ranker=True, database_available=True, dataset_path="missing.csv"):
    def query_one(_query: str):
        if not database_available:
            raise RuntimeError("database unavailable")
        return {"value": 1}

    return SimpleNamespace(
        db=SimpleNamespace(query_one=query_one),
        ranker=object() if ranker else None,
        settings=SimpleNamespace(dataset_path=dataset_path),
    )


def _request(services):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(services=services)))


def _payload(response):
    return json.loads(response.body)


def test_liveness_is_lightweight_and_returns_live():
    assert liveness() == {"status": "live"}


def test_readiness_returns_503_when_ranker_is_unavailable():
    response = readiness(_request(_services(ranker=False)))

    assert response.status_code == 503
    assert _payload(response) == {
        "status": "not_ready",
        "checks": {"database": "ok", "ranker": "unavailable"},
        "historical_dataset": "missing",
    }


def test_readiness_returns_503_when_database_is_unavailable():
    response = readiness(_request(_services(database_available=False)))

    assert response.status_code == 503
    assert _payload(response)["checks"]["database"] == "unavailable"
    assert b"database unavailable" not in response.body


def test_readiness_does_not_require_historical_dataset(tmp_path):
    response = readiness(
        _request(_services(ranker=True, dataset_path=str(tmp_path / "not-shipped.csv")))
    )

    assert response.status_code == 200
    assert _payload(response)["status"] == "ready"
    assert _payload(response)["historical_dataset"] == "missing"


def test_health_routes_are_registered():
    paths = {route.path for route in router.routes}

    assert {"/health/live", "/health/ready"} <= paths
