"""CelesTrak TLE acquisition and local-cache helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .catalog import BACKEND_DIR
from .http import DEFAULT_TIMEOUT_SECONDS, http_get


UTC = timezone.utc


class TLEFetchError(RuntimeError):
    """Raised when a real TLE cannot be fetched or loaded from cache."""


@dataclass(frozen=True)
class TLERecord:
    norad_id: int
    name: str
    line1: str
    line2: str
    epoch: datetime
    source: str
    cache_path: Path | None
    # For cached records this is the cache file's modification time.  Keeping
    # it separate from the element epoch lets runtime refresh policy tell the
    # difference between a recently downloaded set and an old cache hit.
    fetched_at: datetime | None = None


def _parse_tle_epoch(line1: str) -> datetime:
    if len(line1) < 32:
        raise ValueError(f"Invalid TLE line 1: {line1!r}")
    year_text = line1[18:20].strip()
    day_text = line1[20:32].strip()
    if not year_text or not day_text:
        raise ValueError(f"TLE epoch is missing from line 1: {line1!r}")
    two_digit_year = int(year_text)
    year = 2000 + two_digit_year if two_digit_year < 57 else 1900 + two_digit_year
    day_of_year = float(day_text)
    return datetime(year, 1, 1, tzinfo=UTC) + timedelta(days=day_of_year - 1.0)


def _parse_tle_text(text: str, norad_id: int, source: str, cache_path: Path | None = None) -> TLERecord:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for index, line1 in enumerate(lines):
        if not line1.startswith("1 ") or index + 1 >= len(lines):
            continue
        line2 = lines[index + 1]
        if not line2.startswith("2 "):
            continue
        try:
            candidate_norad = int(line1[2:7])
        except ValueError:
            continue
        if candidate_norad != int(norad_id):
            continue
        name = f"NORAD-{norad_id}"
        if index > 0 and not lines[index - 1].startswith(("1 ", "2 ")):
            name = lines[index - 1]
        return TLERecord(
            norad_id=int(norad_id),
            name=name,
            line1=line1,
            line2=line2,
            epoch=_parse_tle_epoch(line1),
            source=source,
            cache_path=cache_path,
        )
    raise ValueError(f"No TLE for NORAD {norad_id} was found in the response")


def _tle_epoch_token(epoch: datetime) -> str:
    return epoch.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _cached_tles(norad_id: int, cache_dir: Path) -> list[TLERecord]:
    if not cache_dir.exists():
        return []
    records: list[TLERecord] = []
    for candidate in sorted(cache_dir.glob(f"{int(norad_id)}_*.tle")):
        try:
            record = _parse_tle_text(candidate.read_text(encoding="utf-8"), norad_id, "cache", candidate)
            try:
                fetched_at = datetime.fromtimestamp(candidate.stat().st_mtime, tz=UTC)
            except OSError:
                # A readable cache file without stat metadata is still a valid
                # last-known-good input; the element epoch is the safest
                # conservative fallback for its fetch age.
                fetched_at = record.epoch
            records.append(
                TLERecord(
                    norad_id=record.norad_id,
                    name=record.name,
                    line1=record.line1,
                    line2=record.line2,
                    epoch=record.epoch,
                    source=record.source,
                    cache_path=record.cache_path,
                    fetched_at=fetched_at,
                )
            )
        except (OSError, ValueError):
            continue
    return records


def fetch_tle(
    norad_id: int,
    cache_dir: str | Path | None = None,
    *,
    force_refresh: bool = False,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> TLERecord:
    """Fetch a real Celestrak TLE, using a previously cached real TLE offline."""

    target_cache_dir = Path(cache_dir) if cache_dir is not None else BACKEND_DIR / "data" / "tle_cache"
    target_cache_dir.mkdir(parents=True, exist_ok=True)
    cached = _cached_tles(norad_id, target_cache_dir)
    if cached and not force_refresh:
        return max(cached, key=lambda record: record.epoch)

    url = f"https://celestrak.org/NORAD/elements/gp.php?CATNR={int(norad_id)}&FORMAT=TLE"
    try:
        response = http_get(url, timeout)
        record = _parse_tle_text(response.text, int(norad_id), "celestrak", None)
    except Exception as exc:
        if cached:
            return max(cached, key=lambda item: item.epoch)
        raise TLEFetchError(f"Unable to obtain real TLE for NORAD {norad_id} from {url}: {exc}") from exc

    cache_path = target_cache_dir / f"{record.norad_id}_{_tle_epoch_token(record.epoch)}.tle"
    cache_path.write_text(f"{record.name}\n{record.line1}\n{record.line2}\n", encoding="utf-8")
    fetched_at = datetime.now(UTC)
    return TLERecord(
        norad_id=record.norad_id,
        name=record.name,
        line1=record.line1,
        line2=record.line2,
        epoch=record.epoch,
        source=record.source,
        cache_path=cache_path,
        fetched_at=fetched_at,
    )
