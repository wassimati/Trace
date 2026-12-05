"""Deterministic replay records (ENG-02). Pure: no I/O, no model, no clock.

Spec: docs/architecture/snapshot-v2.md, "Deterministic replay". A run records what is needed to
re-run its deterministic part: snapshot hash, the typed engine incident, engine version and
settings, run settings (search budget, beam, depth, seed), every evaluation (as one ordered
digest of plan hash + state hash), the kept scenarios, and every LLM output actually used.

Replay (app.platform.replay for stored analyses) re-runs the deterministic part with the stored
inputs and compares. It never calls a model: stored LLM outputs are read back through
`StoredLLMOutputs`. If the engine version differs, the outcome is `RESIMULATED` and carries the
label "re-simulated with engine vX"; it is never presented as the original result.

LLM outputs - the recording interface for the AI orchestrator (app.agents, Soultane)
-------------------------------------------------------------------------------------
`LLMOutputRecorder` is the narrow port: `record(LLMOutput(...))` once per model reply that the
run actually used (after validation), in call order. `ReplayLog` is an in-memory
implementation whose `outputs()` go into `ReplayRecord.llm_outputs`. On replay,
`StoredLLMOutputs.next(purpose)` returns the stored reply in the same order, or raises
`ReplayExhausted` (the replay asked for a reply the run never got: it diverged).
The wiring is described in docs/architecture/snapshot-v2.md ("LLM outputs").
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from app.domain.incident import Incident
from app.engine.cache_keys import sha256

REPLAY_SCHEMA = "trace.replay/1"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class LLMOutput(_Frozen):
    """One model reply that the run used. Stored verbatim; never re-generated on replay."""

    seq: int = Field(ge=0)
    """Order of the call within the run (0, 1, ...)."""
    purpose: str = Field(min_length=1, max_length=40)
    """e.g. "intake" or "strategist"."""
    model_id: str = Field(min_length=1, max_length=100)
    """Provider model id actually used (FakeLLM: "fake")."""
    prompt_version: str = Field(min_length=1, max_length=40)
    raw_text: str = Field(max_length=100_000)
    """The reply text exactly as received (the text that was validated)."""
    proposal: dict[str, Any]
    """The validated typed output (`model_dump(mode="json")` of the Pydantic model)."""
    plan_ids: tuple[str, ...] = ()
    """Ids of the typed plans built from this proposal and evaluated by the engine."""


class LLMOutputRecorder(Protocol):
    def record(self, output: LLMOutput) -> None: ...


class ReplayLog:
    """In-memory LLMOutputRecorder for one run."""

    def __init__(self) -> None:
        self._outputs: list[LLMOutput] = []

    def record(self, output: LLMOutput) -> None:
        if output.seq != len(self._outputs):
            expected = len(self._outputs)
            raise ValueError(f"LLM output seq {output.seq} out of order (expected {expected})")
        self._outputs.append(output)

    def outputs(self) -> tuple[LLMOutput, ...]:
        return tuple(self._outputs)


class ReplayExhausted(LookupError):
    """Replay asked for a model reply the original run did not record."""


class StoredLLMOutputs:
    """Read stored replies back in order during replay. Never calls a model."""

    def __init__(self, outputs: tuple[LLMOutput, ...] | list[LLMOutput]) -> None:
        self._outputs = list(outputs)
        self._next = 0

    def next(self, purpose: str) -> LLMOutput:
        if self._next >= len(self._outputs):
            raise ReplayExhausted(f"no stored LLM output #{self._next} ({purpose})")
        out = self._outputs[self._next]
        if out.purpose != purpose:
            raise ReplayExhausted(
                f"stored LLM output #{self._next} is for {out.purpose!r}, replay asked {purpose!r}"
            )
        self._next += 1
        return out

    @property
    def unused(self) -> int:
        return len(self._outputs) - self._next


class RunSettings(_Frozen):
    strategy: str
    max_simulations: int
    beam_width: int
    depth: int
    keep: int
    """Best feasible search plans kept as scenarios."""
    seed: int | None = None
    """None: the deterministic workflow uses no randomness."""


class EvaluationsDigest(_Frozen):
    count: int
    digest: str
    """sha256 of the ordered [[plan hash, state hash], ...] of every requested evaluation."""


class ScenarioKey(_Frozen):
    plan_id: str
    plan_hash: str
    scenario_id: str
    state_hash: str


class ReplayRecord(_Frozen):
    schema_: Literal["trace.replay/1"] = Field(REPLAY_SCHEMA, alias="schema")
    snapshot_hash: str
    world_id: str
    world_version: int
    incident: dict[str, Any]
    """The typed engine incident (JSON), `source_text` excluded."""
    incident_hash: str
    engine_version: str
    engine_settings: str
    run: RunSettings
    evaluations: EvaluationsDigest
    scenarios: tuple[ScenarioKey, ...]
    """The kept scenarios, in stored order."""
    recommended_plan_id: str | None
    llm_outputs: tuple[LLMOutput, ...] = ()

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    def dump(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True)


def evaluations_digest(trace: list[tuple[str, str]]) -> EvaluationsDigest:
    return EvaluationsDigest(count=len(trace), digest=sha256([list(t) for t in trace]))


def incident_json(incident: Incident) -> dict[str, Any]:
    return incident.model_dump(mode="json", exclude={"source_text"})


class ReplayStatus(StrEnum):
    IDENTICAL = "IDENTICAL"
    """Same engine version; every compared value is identical."""
    DIFFERENT = "DIFFERENT"
    """Same engine version but a value differs: a determinism defect."""
    RESIMULATED = "RESIMULATED"
    """The engine version differs: a new computation, never the original result."""


class ReplayOutcome(_Frozen):
    status: ReplayStatus
    label: str
    original_engine_version: str
    replay_engine_version: str
    differences: tuple[str, ...] = ()
    model_calls: int = 0
    """Always 0: replay never calls a model (asserted by tests)."""
    engine_runs: int = 0
    evaluations: int = 0


def compare(original: ReplayRecord, replayed: ReplayRecord) -> ReplayOutcome:
    """Field-by-field comparison of two records (the stored one and the re-run)."""
    diffs: list[str] = []
    a, b = original.dump(), replayed.dump()
    for key in sorted(set(a) | set(b)):
        if key == "engine_version":
            continue
        if a.get(key) != b.get(key):
            diffs.append(_describe(key, a.get(key), b.get(key)))
    return outcome(original.engine_version, replayed.engine_version, diffs)


def outcome(
    original_version: str, replay_version: str, diffs: list[str], **counts: int
) -> ReplayOutcome:
    if original_version != replay_version:
        return ReplayOutcome(
            status=ReplayStatus.RESIMULATED,
            label=f"re-simulated with engine v{replay_version} "
            f"(original: engine v{original_version}); not the original result",
            original_engine_version=original_version,
            replay_engine_version=replay_version,
            differences=tuple(diffs),
            **counts,
        )
    return ReplayOutcome(
        status=ReplayStatus.DIFFERENT if diffs else ReplayStatus.IDENTICAL,
        label=f"replay with engine v{replay_version}: "
        + ("differs from the original" if diffs else "identical to the original"),
        original_engine_version=original_version,
        replay_engine_version=replay_version,
        differences=tuple(diffs),
        **counts,
    )


def _describe(key: str, a: Any, b: Any) -> str:
    text = f"{key}: {a!r} != {b!r}"
    return text if len(text) <= 300 else text[:297] + "..."
