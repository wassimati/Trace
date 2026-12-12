"""Where an AI answer came from: a live model reply, a recorded reply, or the deterministic rules.

The agents (Soultane's `app.agents`) fall back to their rules when the model fails, and the
copilot then still reports `parser="llm"`. An answer must never be labelled as live AI when the
model did not answer, so the API wraps the model client and records what really happened:

* `TrackedLLM` notes each call's outcome (reply, or the failure kind; never the content).
* `RecordingLLM` (opt-in, `TRACE_LLM_RECORD_PATH`) appends each live reply to a JSONL file keyed by
  a hash of the request, for offline replay. Synthetic data only; never a key or a header.
* `ReplayLLM` (`TRACE_LLM_REPLAY_PATH`, only when live use is off) answers from that file and
  never contacts a provider; a request that was not recorded fails like an unavailable model.

`source_of()` turns the record into one label for the response:

* `live_model`: a live model reply was used;
* `recorded_model`: a recorded reply was used (replay, no provider contacted);
* `rules`: no model was involved (none configured, or the rules understood the text first);
* `rules_after_model_failure`: the model was asked but failed (quota, timeout, provider error,
  invalid reply), so the rules answered;
* `model_output_rejected`: the model replied but its output was refused by validation (an id
  the text did not name, an unsupported request), so nothing it proposed was used.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ValidationError

from app.agents.llm_port import FailureKind, LLMPort, ProviderUnavailable, Reply

LIVE, RECORDED = "live_model", "recorded_model"
RULES, FAILED, REJECTED = "rules", "rules_after_model_failure", "model_output_rejected"
SOURCES = (LIVE, RECORDED, RULES, FAILED, REJECTED)

_write_lock = threading.Lock()


_FAILURE_OUTCOME = {
    FailureKind.BUDGET: "budget_refused",
    FailureKind.TIMEOUT: "timeout",
    FailureKind.PROVIDER: "provider_error",
    FailureKind.INVALID: "invalid_output",
}


def request_key(system: str, prompt: str, schema: dict) -> str:
    body = json.dumps([system, prompt, schema], sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(body.encode()).hexdigest()


@dataclass
class TrackedLLM:
    inner: LLMPort
    kind: str  # LIVE or RECORDED
    validator: type[BaseModel] | None = None
    """The model the agent parses the reply with (as `app.agents.structured.ask` does): a reply
    counts as usable only if it validates, exactly as the agent decides."""
    purpose: str = "intake"
    """Closed metric label (app.platform.ai_metrics.PURPOSES)."""
    outcomes: list[str] = field(default_factory=list)
    valid_reply: str | None = None
    valid_replies: list[str] = field(default_factory=list)
    """Every reply that validated, in call order (stored as LLM outputs for replay)."""

    async def generate(self, *, system: str, prompt: str, schema: dict) -> Reply:
        from app.platform.ai_metrics import AI

        started = time.monotonic()
        try:
            reply = await self.inner.generate(system=system, prompt=prompt, schema=schema)
        except ProviderUnavailable as exc:
            self.outcomes.append(f"failed:{exc.kind.value}")
            outcome = _FAILURE_OUTCOME.get(exc.kind, "provider_error")
            AI.requests.inc(purpose=self.purpose, outcome=outcome)
            if outcome != "budget_refused":
                AI.latency.observe(time.monotonic() - started, purpose=self.purpose)
            raise
        AI.latency.observe(time.monotonic() - started, purpose=self.purpose)
        valid = True
        if self.validator is not None:
            try:
                self.validator.model_validate_json(reply.text)
            except ValidationError:
                valid = False
        self.outcomes.append("reply" if valid else "invalid_reply")
        AI.requests.inc(purpose=self.purpose, outcome="reply" if valid else "invalid_reply")
        if valid:
            self.valid_replies.append(reply.text)
            if self.valid_reply is None:
                self.valid_reply = reply.text
        return reply

    @property
    def calls(self) -> int:
        """Requests that reached the provider or the recording (budget refusals excluded)."""
        return sum(1 for o in self.outcomes if o != f"failed:{FailureKind.BUDGET.value}")

    @property
    def replied(self) -> bool:
        return self.valid_reply is not None

    @property
    def failure(self) -> str | None:
        return next((o.split(":", 1)[1] for o in self.outcomes if o.startswith("failed:")), None)


@dataclass
class RecordingLLM:
    inner: LLMPort
    path: Path

    async def generate(self, *, system: str, prompt: str, schema: dict) -> Reply:
        reply = await self.inner.generate(system=system, prompt=prompt, schema=schema)
        line = json.dumps({"key": request_key(system, prompt, schema), "text": reply.text})
        with _write_lock, self.path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
        return reply


class ReplayLLM:
    def __init__(self, path: Path) -> None:
        self.replies: dict[str, str] = {}
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    self.replies[row["key"]] = row["text"]

    async def generate(self, *, system: str, prompt: str, schema: dict) -> Reply:
        text = self.replies.get(request_key(system, prompt, schema))
        if text is None:
            raise ProviderUnavailable(FailureKind.PROVIDER, "no recorded reply for this request")
        return Reply(text, 0, 0)


def source_of(tracked: TrackedLLM | None, *, model_output_used: bool) -> str:
    """The label for one answer. `model_output_used`: the agent built its answer from the
    model's reply (as the agent reports it), which counts only if the model really replied."""
    if tracked is None or not tracked.outcomes:
        return RULES
    if tracked.replied and model_output_used:
        return tracked.kind
    if tracked.replied or "invalid_reply" in tracked.outcomes:
        return REJECTED
    return FAILED
