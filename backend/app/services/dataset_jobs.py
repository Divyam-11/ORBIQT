"""Small in-process job runner for dataset build operations.

Dataset construction can involve pandas, Skyfield, weather joins, or model
training, so the API submits it off the request thread and exposes a polling
status record.  The job record is intentionally in-memory for this single-
process capstone deployment; the generated manifests and model metadata are
the durable result.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Lock
from typing import Any, Callable
from uuid import uuid4


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class DatasetJobManager:
    def __init__(self, max_workers: int = 2) -> None:
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="orbiqt-dataset")
        self._lock = Lock()
        self._jobs: dict[str, dict[str, Any]] = {}

    def submit(self, kind: str, payload: dict[str, Any], work: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        job_id = f"job-{uuid4().hex[:16]}"
        record = {
            "job_id": job_id,
            "kind": kind,
            "status": "queued",
            "created_at": _now(),
            "started_at": None,
            "finished_at": None,
            "request": payload,
            "result": None,
            "error": None,
        }
        with self._lock:
            self._jobs[job_id] = record
        self._executor.submit(self._run, job_id, work)
        return self.get(job_id) or record

    def _run(self, job_id: str, work: Callable[[], dict[str, Any]]) -> None:
        with self._lock:
            record = self._jobs.get(job_id)
            if record is None:
                return
            record["status"] = "running"
            record["started_at"] = _now()
        try:
            result = work()
        except Exception as error:  # surfaced through the polling API
            with self._lock:
                record = self._jobs.get(job_id)
                if record is not None:
                    record["status"] = "failed"
                    record["finished_at"] = _now()
                    record["error"] = {"type": type(error).__name__, "message": str(error)}
            return
        with self._lock:
            record = self._jobs.get(job_id)
            if record is not None:
                record["status"] = "succeeded"
                record["finished_at"] = _now()
                record["result"] = result

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            record = self._jobs.get(job_id)
            return dict(record) if record is not None else None

    def list(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            records = sorted(self._jobs.values(), key=lambda item: item["created_at"], reverse=True)
            return [dict(item) for item in records[: max(1, min(int(limit), 200))]]

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)
