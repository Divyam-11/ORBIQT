from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from app.ingest import spacetrack
from app.ingest.environment import _parse_gfz_kp_f107


def _tle_row(day_of_year: str, name: str = "ISS (ZARYA)") -> dict[str, str]:
    line1 = f"1 25544U 98067A   26{day_of_year}.00000000  .00010000  00000-0  18000-3 0  9999"
    line2 = "2 25544  51.6400 100.0000 0005000 120.0000 240.0000 15.50000000123456"
    return {"OBJECT_NAME": name, "TLE_LINE1": line1, "TLE_LINE2": line2}


def test_gfz_parser_preserves_three_hour_kp_steps() -> None:
    line = "2026 08 01 34462 34462.5 2628 20  0.000  1.333  2.667  3.000  4.000  5.333  6.667  7.000    0    2    9   12   12   18   24   27     13  90     119.5    123.0 0"
    frame = _parse_gfz_kp_f107(line, datetime(2026, 8, 1, tzinfo=timezone.utc).date(), datetime(2026, 8, 1, tzinfo=timezone.utc).date())

    assert len(frame) == 8
    assert frame.index[1] - frame.index[0] == pd.Timedelta(hours=3)
    assert frame.iloc[0]["f107_flux"] == 119.5
    assert frame.iloc[0]["k_index"] == 0.0
    assert frame.iloc[1]["k_index"] == 1.333
    assert frame.iloc[0]["space_weather_source"] == "gfz_kp_f107"


def test_spacetrack_history_logs_in_caches_and_orders_records(monkeypatch, tmp_path: Path) -> None:
    rows = [_tle_row("030"), _tle_row("029")]

    class FakeSession:
        instances: list["FakeSession"] = []

        def __init__(self):
            self.cookies = {"spacetrack": "session"}
            self.urls: list[str] = []
            FakeSession.instances.append(self)

        def post(self, url, **kwargs):
            self.urls.append(url)
            return SimpleNamespace(status_code=200, raise_for_status=lambda: None, json=lambda: {"Login": "OK"})

        def get(self, url, **kwargs):
            self.urls.append(url)
            return SimpleNamespace(status_code=200, raise_for_status=lambda: None, json=lambda: rows)

    monkeypatch.setenv("SPACETRACK_USER", "user@example.test")
    monkeypatch.setenv("SPACETRACK_PASSWORD", "secret")
    monkeypatch.setattr(spacetrack.requests, "Session", FakeSession)

    records = spacetrack.fetch_tle_history(25544, "2026-01-29", "2026-01-30", cache_dir=tmp_path)

    assert [record.epoch.day for record in records] == [29, 30]
    assert all(record.source == "spacetrack" for record in records)
    cache_files = list(tmp_path.glob("spacetrack_25544_*.json"))
    assert len(cache_files) == 1
    assert "/EPOCH/2026-01-29--2026-01-30/" in FakeSession.instances[0].urls[-1]

    def fail_session():
        raise AssertionError("cached history should not log in again")

    monkeypatch.setattr(spacetrack.requests, "Session", fail_session)
    cached = spacetrack.fetch_tle_history(25544, "2026-01-29", "2026-01-30", cache_dir=tmp_path)
    assert [record.line1 for record in cached] == [record.line1 for record in records]
