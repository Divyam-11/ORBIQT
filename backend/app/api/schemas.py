"""Request models for the retained compatibility endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from ..config import LinkBudgetConfig


class SourceProvenance(BaseModel):
    """Canonical provenance for one prediction input source.

    The prediction endpoints deliberately return this same shape for TLE,
    weather, and space-weather inputs.  ``valid_until`` describes the
    covered/usable interval when the provider supplies one; ``freshness`` is
    computed by the backend and is not inferred by the browser.
    """

    source: str
    retrieved_at: datetime
    valid_until: datetime | None = None
    age_seconds: float | None = None
    freshness: Literal["fresh", "stale", "expired"]
    degraded: bool = False
    detail: str | None = None


class ExplainRequest(LinkBudgetConfig):
    base_value: float | None = None
    additive_contributions: list[dict[str, Any]] = Field(default_factory=list)
    facts: list[dict[str, Any]] = Field(default_factory=list)
    pass_id: str | None = None
    minute_offset: int | None = Field(default=None, ge=0)
    timestamp: str | None = None
    rank_score: float | None = None
    runner_up: dict[str, Any] | None = None


class AnalyzeRequest(LinkBudgetConfig):
    """Alias retained for the original /api/analyze client contract."""
