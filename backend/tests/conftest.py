"""Test-session defaults.

Several tests build the real app with ``TestClient``, which runs the FastAPI
lifespan and would otherwise start the background refresher and hit live
providers.  Tests must not depend on the network, so the scheduler is off
unless a test opts in explicitly.
"""

from __future__ import annotations

import os

import pytest


@pytest.fixture(autouse=True, scope="session")
def _disable_background_refresh() -> None:
    os.environ.setdefault("ORBIQT_BACKGROUND_REFRESH", "false")
