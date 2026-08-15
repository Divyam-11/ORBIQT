"""Optional APScheduler registration for refresh and health jobs."""

from __future__ import annotations

from typing import Any


def start_scheduler(services: Any):
    """Start jobs when APScheduler is installed; otherwise return ``None``."""

    try:
        from apscheduler.schedulers.background import BackgroundScheduler
    except ImportError:  # optional for the single-process capstone demo
        return None
    scheduler = BackgroundScheduler(timezone="UTC")
    if services.settings.tle_refresh_enabled:
        scheduler.add_job(lambda: _refresh_tle(services), "interval", hours=6, id="tle-refresh", replace_existing=True)
    scheduler.add_job(lambda: _health(services), "interval", minutes=5, id="commitment-health", replace_existing=True)
    scheduler.add_job(lambda: _calibration(services), "interval", hours=24, id="calibration", replace_existing=True)
    scheduler.start()
    return scheduler


def _refresh_tle(services: Any) -> None:
    try:
        services.tle_store.refresh_from_celestrak()
    except Exception:
        pass


def _health(services: Any) -> None:
    plan = services.plans.current()
    if plan:
        services.commitments.health_check(plan.confidence)


def _calibration(services: Any) -> None:
    services.calibration.report()

