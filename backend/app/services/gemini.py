"""Server-side Gemini narrative generation for ranking explanations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Mapping, Sequence

from ..config import Settings

NarrativeStatus = Literal["received", "failed", "skipped"]

FEATURE_CONTEXT: dict[str, tuple[str, str, str]] = {
    "slant_range_km": (
        "Slant range",
        "km",
        "distance between the satellite and ground station; shorter is generally favorable for link quality",
    ),
    "elevation_deg": (
        "Elevation angle",
        "degrees",
        "satellite angle above the ground-station horizon; higher usually improves visibility and link margin",
    ),
    "rain_rate_mmh": (
        "Rain rate",
        "mm/h",
        "modeled precipitation intensity; higher rain can reduce the downlink margin",
    ),
    "humidity": (
        "Humidity",
        "%",
        "modeled atmospheric humidity used by the link-budget features",
    ),
    "ionospheric_loss_db": (
        "Ionospheric loss",
        "dB",
        "F10.7/Kp-driven VHF propagation loss from the link-budget physics",
    ),
    "f107_flux": (
        "F10.7 solar flux",
        "sfu",
        "space-weather proxy included in the trained feature contract",
    ),
    "k_index": (
        "K-index",
        "index",
        "geomagnetic activity proxy included in the trained feature contract",
    ),
}

SYSTEM_INSTRUCTION = """You are an explainability assistant for a satellite downlink scheduler.
Explain the selected minute using only the supplied ranking receipt and physical
context. The rank score is ordinal: it ranks minutes within one pass and is not
a probability, confidence, or guarantee of successful transmission.

Treat each signed SHAP contribution as evidence: a positive value increased the
model score and a negative value reduced it. Do not invent measurements,
causal certainty, mission requirements, or facts that are not supplied. Make
clear when a feature is modeled context rather than a direct measurement.

Return concise Markdown using exactly these headings:
**Summary**
**Positive Factors**
**Negative Factors**
**Conclusion**
Use bullets under the factor headings. Keep the complete response under 250
words and make it useful to an operator deciding why this minute was selected.
"""


@dataclass(frozen=True)
class NarrativeResult:
    text: str | None
    status: NarrativeStatus
    provider: str | None
    error: str | None = None

    def as_receipt_fields(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"llm_status": self.status}
        if self.provider is not None:
            payload["llm_provider"] = self.provider
        if self.text is not None:
            payload["llm_explanation"] = self.text
        if self.error is not None:
            payload["llm_error"] = self.error
        return payload


class GeminiNarrativeService:
    """Generate optional prose without ever sending the API key to clients."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @property
    def provider(self) -> str:
        return f"Gemini ({self.settings.gemini_model})"

    def explain_rank_decision(
        self,
        *,
        satellite_name: str,
        pass_id: str | None,
        minute_offset: int | None,
        timestamp: str | None,
        rank_score: float | None,
        base_value: float,
        contributions: Sequence[Mapping[str, Any]],
        runner_up: Mapping[str, Any] | None = None,
    ) -> NarrativeResult:
        if not self.settings.gemini_api_key:
            return NarrativeResult(
                text=None,
                status="skipped",
                provider=None,
                error="GEMINI_API_KEY is not configured.",
            )

        prompt = self._build_prompt(
            satellite_name=satellite_name,
            pass_id=pass_id,
            minute_offset=minute_offset,
            timestamp=timestamp,
            rank_score=rank_score,
            base_value=base_value,
            contributions=contributions,
            runner_up=runner_up,
        )

        try:
            from google import genai
            from google.genai import types

            client = genai.Client(
                api_key=self.settings.gemini_api_key,
                http_options=types.HttpOptions(timeout=int(self.settings.gemini_timeout_s * 1000)),
            )
            response = client.models.generate_content(
                model=self.settings.gemini_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                    temperature=0.2,
                    max_output_tokens=900,
                    # This is a short, evidence-grounded explanation rather
                    # than a reasoning task. Leaving Gemini 2.5 Flash's
                    # dynamic thinking budget enabled can consume the whole
                    # output budget before the Markdown reaches the client.
                    thinking_config=types.ThinkingConfig(thinking_budget=0),
                ),
            )
            text = (response.text or "").strip()
            if not text:
                raise RuntimeError("Gemini returned an empty explanation.")
            finish_reason = getattr((response.candidates or [None])[0], "finish_reason", None)
            if str(finish_reason).upper().endswith("MAX_TOKENS"):
                raise RuntimeError("Gemini truncated the explanation before it was complete.")
            return NarrativeResult(text=text, status="received", provider=self.provider)
        except Exception as error:  # The numeric SHAP receipt must remain usable.
            message = self._safe_error(error)
            return NarrativeResult(
                text=f"Explanation generation failed: {message}",
                status="failed",
                provider=self.provider,
                error=message,
            )

    def _build_prompt(
        self,
        *,
        satellite_name: str,
        pass_id: str | None,
        minute_offset: int | None,
        timestamp: str | None,
        rank_score: float | None,
        base_value: float,
        contributions: Sequence[Mapping[str, Any]],
        runner_up: Mapping[str, Any] | None,
    ) -> str:
        feature_lines: list[str] = []
        for item in contributions:
            name = str(item.get("name", "unknown_feature"))
            label, unit, meaning = FEATURE_CONTEXT.get(name, (name, "", "model feature"))
            actual = self._number(item.get("actual_value"))
            contribution = self._number(item.get("contribution"), signed=True)
            feature_lines.append(
                f"- {label} ({name}, {unit or 'unitless'}): observed {actual}; "
                f"SHAP contribution {contribution}; {meaning}."
            )

        runner_line = "No runner-up comparison was supplied."
        if runner_up:
            runner_line = (
                f"The next-ranked minute was offset +{runner_up.get('minute_offset', 'unknown')} "
                f"with ordinal score {self._number(runner_up.get('rank_score'))}."
            )

        return "\n".join(
            [
                "Explain this satellite downlink ranking decision:",
                f"Satellite: {satellite_name}",
                f"Pass: {pass_id or 'not supplied'}",
                f"Selected minute offset: {minute_offset if minute_offset is not None else 'not supplied'}",
                f"Selected timestamp: {timestamp or 'not supplied'}",
                f"Selected ordinal rank score: {self._number(rank_score)}",
                f"SHAP base value: {self._number(base_value)}",
                runner_line,
                "Feature receipt:",
                *(feature_lines or ["- No feature contributions were supplied."]),
                "",
                "Explain why the selected minute won in plain language. Refer to the signed contributions and observed values, and do not call the score a probability.",
            ]
        )

    @staticmethod
    def _number(value: Any, *, signed: bool = False) -> str:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return "not available"
        return f"{number:+.4f}" if signed else f"{number:.4f}"

    def _safe_error(self, error: Exception) -> str:
        message = str(error).strip() or error.__class__.__name__
        if self.settings.gemini_api_key:
            message = message.replace(self.settings.gemini_api_key, "[redacted]")
        return message[:360]
