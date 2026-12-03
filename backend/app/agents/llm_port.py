"""Provider-independent LLM interface (LLMPort). Ticket AI-02."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class FailureKind(StrEnum):
    BUDGET = "BUDGET_EXHAUSTED"
    TIMEOUT = "TIMEOUT"
    PROVIDER = "PROVIDER_ERROR"
    INVALID = "INVALID_OUTPUT"


class ProviderUnavailable(Exception):
    """Any reason the model cannot be used. The orchestrator degrades on it."""

    def __init__(self, kind: FailureKind, detail: str = "") -> None:
        super().__init__(f"{kind.value}: {detail}" if detail else kind.value)
        self.kind = kind


@dataclass(frozen=True)
class Reply:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


class LLMPort(Protocol):
    async def generate(self, *, system: str, prompt: str, schema: dict) -> Reply:
        """Return JSON text intended to match `schema`. Callers validate it."""
        ...
