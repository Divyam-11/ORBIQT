"""The scheduled refresh must degrade, never crash.

A provider outage is the normal case this exists for, so the contract under
test is: one failing input is recorded and isolated, the others still refresh,
and nothing propagates out to kill the loop or the app.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.services.refresher import InputRefresher


class _Boom(RuntimeError):
    pass


def _services(*, tle=None, weather=None, space_weather=None):
    station = SimpleNamespace(id="kmitl")

    def ok_tle():
        return {"outcomes": {"ISS (ZARYA)": {"status": "refreshed", "source": "celestrak"}}}

    def ok_weather(_station, _start, hours=12):
        del hours
        return 721

    def ok_space_weather():
        return {"f107_flux": 122.0}, {"source": "noaa_swpc"}

    return SimpleNamespace(
        settings=Settings(background_weather_hours=12),
        catalog=SimpleNamespace(stations=lambda: [station]),
        tle_store=SimpleNamespace(refresh_catalog=tle or ok_tle),
        weather=SimpleNamespace(refresh=weather or ok_weather),
        space_weather=SimpleNamespace(current=space_weather or ok_space_weather),
    )


def test_successful_tick_records_every_input():
    refresher = InputRefresher(_services())
    refresher.refresh_once()

    assert refresher.last_error is None
    assert refresher.last_run_at is not None
    assert refresher.weather["kmitl"] == {"ok": True, "minutes": 721}
    assert refresher.space_weather == {"ok": True, "source": "noaa_swpc"}


@pytest.mark.parametrize(
    "failing",
    ["tle", "weather", "space_weather"],
)
def test_one_failing_provider_is_isolated_and_recorded(failing):
    def boom(*_args, **_kwargs):
        raise _Boom("provider unreachable")

    refresher = InputRefresher(_services(**{failing: boom}))
    # Must not raise: the loop and the app outlive any provider outage.
    refresher.refresh_once()

    assert refresher.last_error is not None
    assert failing.split("_")[0] in refresher.last_error
    assert "provider unreachable" in refresher.last_error
    # The tick still completed, so the clock keeps its cadence.
    assert refresher.last_run_at is not None

    if failing != "weather":
        assert refresher.weather["kmitl"]["ok"] is True
    if failing != "space_weather":
        assert refresher.space_weather["ok"] is True


def test_status_reports_the_schedule_without_a_running_task():
    refresher = InputRefresher(_services())
    status = refresher.status()

    assert status["running"] is False
    assert status["interval_hours"] == pytest.approx(6.0)
    assert status["last_run_at"] is None


def test_stop_is_safe_when_never_started():
    refresher = InputRefresher(_services())
    asyncio.run(refresher.stop())
