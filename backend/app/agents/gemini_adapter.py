"""Gemini free-tier adapter (google-genai). Exercised live once for the AI-05 benchmark
(bench/results/20261204T231419Z.json); never called in CI.

Free tier only. Construct only when Settings.llm_enabled is True.
"""

from __future__ import annotations

from app.agents.budget import BudgetedLLM, DailyLimit
from app.agents.llm_port import FailureKind, ProviderUnavailable, Reply


def portable(node):
    """Rewrite Pydantic's tagged unions into plainer JSON Schema (anyOf and enum)."""
    if isinstance(node, list):
        return [portable(item) for item in node]
    if not isinstance(node, dict):
        return node
    out = {}
    for key, value in node.items():
        if key == "discriminator":
            continue
        if key == "const":
            out["enum"] = [value]
        else:
            out["anyOf" if key == "oneOf" else key] = portable(value)
    return out


class GeminiAdapter:
    def __init__(self, api_key: str, model: str) -> None:
        from google import genai

        self.client = genai.Client(api_key=api_key)
        self.model = model

    async def generate(self, *, system: str, prompt: str, schema: dict) -> Reply:
        from google.genai import types

        response = await self.client.aio.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                response_json_schema=portable(schema),
            ),
        )
        if not response.text:
            raise ProviderUnavailable(FailureKind.INVALID, "empty response")
        usage = response.usage_metadata
        return Reply(
            response.text,
            (usage.prompt_token_count or 0) if usage else 0,
            (usage.candidates_token_count or 0) if usage else 0,
        )


def build_llm(settings, daily: DailyLimit) -> BudgetedLLM | None:
    """A fresh budgeted client for one run, or None for deterministic mode."""
    if not settings.llm_enabled:
        return None
    adapter = GeminiAdapter(settings.gemini_api_key.get_secret_value(), settings.gemini_model)
    return BudgetedLLM(
        adapter,
        max_calls=settings.trace_max_llm_calls,
        timeout_s=settings.trace_llm_timeout_seconds,
        daily=daily,
    )
