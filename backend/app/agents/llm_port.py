"""Provider-independent LLM interface (LLMPort).

Status: NOT IMPLEMENTED — owner: Soultane, ticket AI-02.

Draft shape (Soultane may revise in AI-02):
    class LLMPort(Protocol):
        async def generate(self, *, system: str, prompt: str, schema: type[T],
                           tools: list[ToolSpec] | None = None) -> LlmResult[T]: ...
Must: cap calls via budget.py, enforce timeout, never log keys, raise a typed
ProviderUnavailable on 429/503/timeout so the orchestrator degrades honestly.
"""
