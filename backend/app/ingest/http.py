"""Small HTTP and JSON-cache helpers shared by ingest adapters."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import requests


DEFAULT_TIMEOUT_SECONDS = 30
USER_AGENT = "orbiqt-dataset-builder/2"


def http_get(url: str, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> requests.Response:
    try:
        response = requests.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
    except TypeError as exc:
        # Small test doubles often expose only (url, timeout); keep the
        # production request explicit while remaining easy to mock offline.
        if "headers" not in str(exc):
            raise
        response = requests.get(url, timeout=timeout)
    if hasattr(response, "raise_for_status"):
        response.raise_for_status()
    elif getattr(response, "status_code", 200) >= 400:
        raise requests.HTTPError(f"HTTP {response.status_code} for {url}")
    return response


def json_payload(response: requests.Response) -> Any:
    return response.json()


def cache_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def read_cached_json(path: Path) -> Any | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
