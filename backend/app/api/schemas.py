"""Request models for the retained compatibility endpoints."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from ..config import LinkBudgetConfig


class ExplainRequest(LinkBudgetConfig):
    base_value: float | None = None
    additive_contributions: list[dict[str, Any]] = Field(default_factory=list)
    facts: list[dict[str, Any]] = Field(default_factory=list)


class AnalyzeRequest(LinkBudgetConfig):
    """Alias retained for the original /api/analyze client contract."""
