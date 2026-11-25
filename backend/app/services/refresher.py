"""Background refresh of the live prediction inputs.

Without this, every input is refreshed lazily on the request path: the first
caller after ``tle_refresh_interval_hours`` elapses pays the provider latency,
and if the provider is unreachable at that exact moment every response stays
degraded until somebody happens to try again.  This moves the fetch off the
request path and onto a clock.

It deliberately reuses ``TLEStore.refresh_catalog`` and the weather /
space-weather services rather than adding a third fetch implementation -- those
already own caching, last-known-good retention, and provenance.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

LOGGER = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class InputRefresher:
    """Runs one refresh tick on a schedule and records the outcome.

    The recorded outcome is the operator-facing half of provenance: the
    per-response block says *this answer is degraded*, while this says *why the
    last refresh failed*, which is a different question.
    """

    def __init__(self, services: Any) -> None:
        self._services = services
        self._task: asyncio.Task[None] | None = None
        self.last_run_at: datetime | None = None
        self.last_error: str | None = None
        self.last_run_completed: bool | None = None
        self.last_run_provider_failures: list[str] = []
        self.tle: dict[str, Any] = {}
        self.weather: dict[str, Any] = {}
        self.space_weather: dict[str, Any] = {}

    # ── one tick ─────────────────────────────────────────────────────────
    def refresh_once(self) -> None:
        """Refresh every live input.  Blocking; call through a worker thread.

        Each input is isolated: a provider outage on one must not stop the
        others from refreshing.
        """

        self.last_error = None
        self.last_run_completed = False
        self.last_run_provider_failures = []
        errors: list[str] = []
        failures: list[str] = []

        try:
            result = self._services.tle_store.refresh_catalog()
            self.tle = dict(result)
            self.tle["execution_ok"] = True
        except Exception as error:  # provider outage must not stop the clock
            errors.append(f"tle: {error}")
            failures.append("tle")
            self.tle = {"execution_ok": False, "error": str(error)}
            LOGGER.warning("Scheduled TLE refresh failed: %s", error)

        start = utc_now()
        hours = int(getattr(self._services.settings, "background_weather_hours", 12))
        weather: dict[str, Any] = {}
        for station in self._services.catalog.stations():
            failure_key = f"weather[{station.id}]"
            try:
                minutes = self._services.weather.refresh(station, start, hours=hours)
                outcome: dict[str, Any] = {
                    "ok": True,
                    "execution_ok": True,
                    "minutes": minutes,
                }
                provenance = getattr(self._services.weather, "last_refresh_provenance", None)
                if isinstance(provenance, dict):
                    source = provenance.get("source")
                    degraded = bool(provenance.get("degraded", True))
                    outcome["source"] = source
                    outcome["input_quality"] = self._input_quality(source, degraded)
                    outcome["provider_data_available"] = source not in {None, "nominal_fallback"}
                    outcome["provenance"] = dict(provenance)
                weather[str(station.id)] = outcome
            except Exception as error:
                weather[str(station.id)] = {
                    "ok": False,
                    "execution_ok": False,
                    "input_quality": "unavailable",
                    "error": str(error),
                }
                errors.append(f"{failure_key}: {error}")
                failures.append(failure_key)
                LOGGER.warning("Scheduled weather refresh failed for %s: %s", station.id, error)
        self.weather = weather

        try:
            _values, provenance = self._services.space_weather.current()
            source = provenance.get("source")
            degraded = bool(provenance.get("degraded", True))
            self.space_weather = {
                "ok": True,
                "execution_ok": True,
                "source": source,
                "input_quality": self._input_quality(source, degraded),
                "provider_data_available": source not in {None, "nominal_fallback"},
                "degraded": degraded,
                "provenance": dict(provenance),
            }
        except Exception as error:
            self.space_weather = {
                "ok": False,
                "execution_ok": False,
                "input_quality": "unavailable",
                "provider_data_available": False,
                "error": str(error),
            }
            errors.append(f"space_weather: {error}")
            failures.append("space_weather")
            LOGGER.warning("Scheduled space-weather refresh failed: %s", error)

        self.last_run_at = utc_now()
        self.last_error = "; ".join(errors) or None
        self.last_run_completed = True
        self.last_run_provider_failures = failures

    @staticmethod
    def _input_quality(source: Any, degraded: bool) -> str:
        if source == "nominal_fallback":
            return "nominal_fallback"
        if source is None:
            return "unknown"
        if degraded:
            return "partial_provider_data"
        return "provider_data"

    # ── the clock ────────────────────────────────────────────────────────
    async def _loop(self) -> None:
        interval = max(
            60.0,
            float(getattr(self._services.settings, "tle_refresh_interval_hours", 6.0)) * 3600.0,
        )
        while True:
            try:
                await asyncio.to_thread(self.refresh_once)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                # refresh_once already isolates each input; this is the last
                # resort so a bug in it can never kill the loop.
                self.last_error = str(error)
                LOGGER.exception("Scheduled input refresh raised: %s", error)
            await asyncio.sleep(interval)

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop(), name="orbiqt-input-refresh")

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is None or task.done():
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    # ── reporting ────────────────────────────────────────────────────────
    def status(self) -> dict[str, Any]:
        return {
            "enabled": bool(getattr(self._services.settings, "background_refresh_enabled", False)),
            "running": self._task is not None and not self._task.done(),
            "interval_hours": float(getattr(self._services.settings, "tle_refresh_interval_hours", 6.0)),
            "last_run_at": self.last_run_at.isoformat() if self.last_run_at else None,
            "last_run_completed": self.last_run_completed,
            "last_run_provider_failures": list(self.last_run_provider_failures),
            "last_error": self.last_error,
            "tle": self.tle,
            "weather": self.weather,
            "space_weather": self.space_weather,
        }
