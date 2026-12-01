"""Optional OpenAI incident summary: turns the rule-based explanation into two plain sentences.

Strictly advisory. It receives the structured incident only (no images, no faces,
no motor access) and its output is display text. If it fails, the incident is unaffected.
"""
from __future__ import annotations

import logging
import os

from ..models import Incident

log = logging.getLogger("dronesec.llm")

PROMPT = ("You write incident notes for a security operator. Use only the facts given. "
          "Two short sentences: what was observed and why it was flagged. Do not speculate "
          "about identity or intent, and never call the person a criminal or threat.")


class LlmSummarizer:
    def __init__(self, model: str) -> None:
        from openai import AsyncOpenAI  # pip install openai
        self.client = AsyncOpenAI()
        self.model = model

    @classmethod
    def from_env(cls, model_env: str = "OPENAI_MODEL") -> LlmSummarizer | None:
        model = os.environ.get(model_env)
        if not os.environ.get("OPENAI_API_KEY") or not model:
            log.info("LLM summary disabled: set OPENAI_API_KEY and %s", model_env)
            return None
        return cls(model)

    async def summarize(self, inc: Incident) -> str | None:
        facts = inc.model_dump(include={"type", "severity", "zone", "checkpoint_id", "score", "explanation"})
        try:
            r = await self.client.responses.create(model=self.model, instructions=PROMPT, input=str(facts))
            return r.output_text.strip()
        except Exception:
            log.exception("LLM summary failed")
            return None
