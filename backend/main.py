"""Compatibility entrypoint.

Run with ``uvicorn main:app`` from ``backend``. The implementation now lives
under ``app/``; these exports keep the original imports and scripts working.
"""

from __future__ import annotations

try:
    from app.config import LinkBudgetConfig, Settings
    from app.main import app, create_app
    from app.services.legacy import fetch_live_api_pass as _fetch_live_api_pass
except ModuleNotFoundError:  # supports ``uvicorn backend.main:app`` from repo root
    from backend.app.config import LinkBudgetConfig, Settings
    from backend.app.main import app, create_app
    from backend.app.services.legacy import fetch_live_api_pass as _fetch_live_api_pass


def fetch_live_api_pass(config: LinkBudgetConfig | None = None):
    return _fetch_live_api_pass(app.state.services, config or LinkBudgetConfig())


tle_cache = app.state.services.tle_store._satellites
ranker = app.state.services.ranker
ranker_error = app.state.services.ranker_error


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
