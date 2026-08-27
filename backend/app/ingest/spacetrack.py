"""Space-Track historical TLE acquisition for reproducible dataset builds."""

from __future__ import annotations

import json
import os
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping

import requests

from .catalog import BACKEND_DIR, _safe_name
from .celestrak import TLEFetchError, TLERecord, _parse_tle_epoch


UTC = timezone.utc
SPACE_TRACK_BASE_URL = "https://www.space-track.org"
SPACE_TRACK_LOGIN_URL = f"{SPACE_TRACK_BASE_URL}/ajaxauth/login"
SPACE_TRACK_USER_AGENT = "orbiqt-historical-dataset-builder/1"


def _parse_datetime_utc(value: str | date | datetime, *, end_of_day: bool = False) -> datetime:
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, date):
        result = datetime.combine(value, time.max if end_of_day else time.min)
    else:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if result.tzinfo is None:
        return result.replace(tzinfo=UTC)
    return result.astimezone(UTC)


def _history_cache_path(cache_dir: Path, norad_id: int, start: datetime, end: datetime) -> Path:
    return cache_dir / (
        f"spacetrack_{int(norad_id)}_{start.date().isoformat()}_{end.date().isoformat()}.json"
    )


def _load_credentials() -> tuple[str, str]:
    try:
        from dotenv import load_dotenv

        load_dotenv(BACKEND_DIR / ".env", override=False)
    except ImportError:  # pragma: no cover - dotenv is an optional local convenience
        pass
    username = str(os.getenv("SPACETRACK_USER", "")).strip()
    password = str(os.getenv("SPACETRACK_PASSWORD", ""))
    if not username or not password:
        raise TLEFetchError(
            "Space-Track historical TLE access requires SPACETRACK_USER and "
            "SPACETRACK_PASSWORD in backend/.env"
        )
    return username, password


def _response_json(response: Any, url: str) -> Any:
    if hasattr(response, "raise_for_status"):
        response.raise_for_status()
    elif getattr(response, "status_code", 200) >= 400:
        raise requests.HTTPError(f"HTTP {response.status_code} for {url}")
    try:
        return response.json()
    except (AttributeError, TypeError, ValueError) as error:
        raise TLEFetchError(f"Space-Track returned invalid JSON for {url}") from error


def _record_from_row(
    row: Mapping[str, Any],
    norad_id: int,
    cache_path: Path,
    fetched_at: datetime,
) -> TLERecord:
    line1 = str(row.get("TLE_LINE1") or row.get("LINE1") or "").strip()
    line2 = str(row.get("TLE_LINE2") or row.get("LINE2") or "").strip()
    if not line1.startswith("1 ") or not line2.startswith("2 "):
        raise ValueError("Space-Track row does not contain a complete TLE")
    try:
        candidate_norad = int(line1[2:7])
    except ValueError as error:
        raise ValueError("Space-Track TLE has an invalid NORAD id") from error
    if candidate_norad != int(norad_id):
        raise ValueError(f"Space-Track returned NORAD {candidate_norad}, expected {norad_id}")
    raw_name = str(row.get("TLE_LINE0") or row.get("OBJECT_NAME") or f"NORAD-{norad_id}").strip()
    name = raw_name[2:].strip() if raw_name.startswith("0 ") else raw_name
    return TLERecord(
        norad_id=int(norad_id),
        name=name or f"NORAD-{norad_id}",
        line1=line1,
        line2=line2,
        epoch=_parse_tle_epoch(line1),
        source="spacetrack",
        cache_path=cache_path,
        fetched_at=fetched_at,
    )


def _read_cached_rows(path: Path) -> list[Mapping[str, Any]] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, list):
        return None
    return [row for row in payload if isinstance(row, Mapping)]


def fetch_tle_history(
    norad_id: int,
    start: str | date | datetime,
    end: str | date | datetime,
    *,
    cache_dir: str | Path | None = None,
    force_refresh: bool = False,
    timeout: int = 30,
) -> list[TLERecord]:
    """Return epoch-ordered historical GP element sets for one NORAD object.

    Space-Track requires a session cookie from ``POST /ajaxauth/login`` before
    the ``gp_history`` query.  The raw JSON response is cached so a completed
    dataset build can be audited and reproduced without another provider call.
    """

    start_dt = _parse_datetime_utc(start)
    end_dt = _parse_datetime_utc(end, end_of_day=True)
    if end_dt < start_dt:
        raise ValueError("Historical TLE end must not be before start")
    target_cache_dir = Path(cache_dir) if cache_dir is not None else BACKEND_DIR / "data" / "tle_cache"
    target_cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = _history_cache_path(target_cache_dir, int(norad_id), start_dt, end_dt)

    rows = None if force_refresh else _read_cached_rows(cache_path)
    fetched_at: datetime
    if rows is None:
        username, password = _load_credentials()
        headers = {"User-Agent": SPACE_TRACK_USER_AGENT}
        session = requests.Session()
        try:
            login = session.post(
                SPACE_TRACK_LOGIN_URL,
                data={"identity": username, "password": password},
                headers=headers,
                timeout=timeout,
            )
            _response_json(login, SPACE_TRACK_LOGIN_URL)
            if not getattr(session, "cookies", None):
                raise TLEFetchError("Space-Track login returned no session cookie")
            query_url = (
                f"{SPACE_TRACK_BASE_URL}/basicspacedata/query/class/gp_history/"
                f"NORAD_CAT_ID/{int(norad_id)}/"
                f"EPOCH/{start_dt.date().isoformat()}--{end_dt.date().isoformat()}/"
                "orderby/EPOCH%20asc/format/json"
            )
            response = session.get(query_url, headers=headers, timeout=timeout)
            payload = _response_json(response, query_url)
        except TLEFetchError:
            raise
        except Exception as error:
            raise TLEFetchError(
                f"Unable to obtain historical TLEs for NORAD {norad_id} from Space-Track"
            ) from error
        if not isinstance(payload, list):
            raise TLEFetchError("Space-Track gp_history response was not a JSON list")
        rows = [row for row in payload if isinstance(row, Mapping)]
        cache_path.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
        fetched_at = datetime.now(UTC)
    else:
        try:
            fetched_at = datetime.fromtimestamp(cache_path.stat().st_mtime, tz=UTC)
        except OSError:
            fetched_at = datetime.now(UTC)

    records: list[TLERecord] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        try:
            record = _record_from_row(row, int(norad_id), cache_path, fetched_at)
        except (TypeError, ValueError):
            continue
        if not (start_dt <= record.epoch <= end_dt):
            continue
        key = (record.line1, record.line2)
        if key in seen:
            continue
        seen.add(key)
        records.append(record)
    records.sort(key=lambda item: item.epoch)
    if not records:
        raise TLEFetchError(
            f"Space-Track returned no usable historical TLEs for NORAD {norad_id} "
            f"between {start_dt.isoformat()} and {end_dt.isoformat()}"
        )
    return records
