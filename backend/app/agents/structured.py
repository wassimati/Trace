"""Typed model call with at most one schema-repair attempt."""

from __future__ import annotations

from pydantic import BaseModel, ValidationError

from app.agents.llm_port import FailureKind, LLMPort, ProviderUnavailable


async def ask[T: BaseModel](llm: LLMPort, system: str, prompt: str, model: type[T]) -> T:
    schema = model.model_json_schema()
    text = prompt
    for _ in range(2):
        reply = await llm.generate(system=system, prompt=text, schema=schema)
        try:
            return model.model_validate_json(reply.text)
        except ValidationError as exc:
            errors = "; ".join(
                f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:5]
            )
            text = f"{prompt}\n\nYour last reply was invalid ({errors}). Return corrected JSON."
    raise ProviderUnavailable(FailureKind.INVALID, "schema validation failed twice")
