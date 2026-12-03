"""FakeLLM: scripted, deterministic LLMPort for tests and CI. Never present as live AI."""

from __future__ import annotations

from app.agents.llm_port import FailureKind, ProviderUnavailable, Reply


class FakeLLM:
    def __init__(self, *replies: str | BaseException) -> None:
        self._replies = list(replies)
        self.prompts: list[str] = []

    async def generate(self, *, system: str, prompt: str, schema: dict) -> Reply:
        self.prompts.append(prompt)
        if not self._replies:
            raise ProviderUnavailable(FailureKind.PROVIDER, "no scripted reply")
        item = self._replies.pop(0)
        if isinstance(item, BaseException):
            raise item
        return Reply(item)
