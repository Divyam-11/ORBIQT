"""Optional fact-constrained Gemini translator.

The deterministic renderer is the default.  If an API key is configured, this
service may polish verified facts, but it never receives raw solver state or
gets to invent a decision.
"""

from __future__ import annotations

import json
import os
from typing import Any


class FactConstrainedNarrator:
    def __init__(self, deterministic_renderer):
        self.deterministic_renderer = deterministic_renderer
        self.model = None
        api_key = os.getenv("GEMINI_API_KEY")
        if api_key:
            try:
                import google.generativeai as genai

                genai.configure(api_key=api_key)
                self.model = genai.GenerativeModel("gemini-2.5-flash")
            except Exception:
                self.model = None

    def render(self, facts: list[dict[str, Any]]) -> dict[str, Any]:
        fallback = self.deterministic_renderer(facts)
        if self.model is None or not facts:
            return {"text": fallback, "source": "deterministic_template", "facts": facts}
        prompt = (
            "Rephrase the verified facts into two or three concise sentences. "
            "Invent nothing and add no number that is not present. Facts:\n"
            + json.dumps(facts, sort_keys=True)
        )
        try:
            response = self.model.generate_content(prompt)
            text = str(response.text).strip()
            return {"text": text or fallback, "source": "gemini_fact_constrained", "facts": facts}
        except Exception:
            return {"text": fallback, "source": "deterministic_template", "facts": facts}

