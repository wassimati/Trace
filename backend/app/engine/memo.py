"""Share identical, immutable result parts between evaluations of one prepared input. ENG-03.

A recovery analysis evaluates ~100 plans on the same snapshot; ~90 % of each result's events,
~98 % of its leg timings and ~93 % of its shipment outcomes are field-for-field identical to
ones an earlier evaluation already built (measured on the 250-vehicle ENG-03 network). Building
and serialising those pydantic models was most of the time of one evaluation, and keeping a
separate copy in every retained result was most of the memory.

`ResultMemo` returns the already-built model (and its canonical JSON text) when every
input field is identical, value AND type; otherwise it builds the model exactly as the engine
did before and remembers it. The models are frozen, so sharing one instance between results is
indistinguishable from holding equal copies (an event's `detail` is a plain dict inside the
frozen model: nothing may mutate it, and nothing in the code base does). The v1
`DeterministicEngine.evaluate` path does not use a memo. A memo belongs to one
PreparedSnapshot; each table is bounded and simply starts over when full (results stay
identical, only sharing is lost).
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel

MAX_ENTRIES = 1 << 18
"""Per table. Beyond this the table is cleared: a bound on memory, never on correctness."""

PLAIN = frozenset({int, str, type(None)})
"""Classes whose values are their own key part (no two of them compare equal)."""


def atom(value: Any) -> Any:
    """A hashable key part that is equal only for values the models would treat identically:
    1, 1.0 and True compare (and hash) equal in Python, and a StrEnum member equals its string,
    so the type is part of the key; floats are keyed by repr (keeps -0.0 apart from 0.0)."""
    cls = value.__class__
    if cls in PLAIN:
        return value
    if cls is float:
        return (float, repr(value))
    return (cls, value)


def items_key(fields: dict[str, Any]) -> tuple:
    """Key of a flat dict of scalars: its items plus the class of every value (so 1, 1.0,
    True and a StrEnum member never share a key with 1 or its string). Floats go through
    `atom`, since 0.0 and -0.0 are equal but serialise differently. Mostly C-level loops."""
    types = tuple(map(type, fields.values()))
    if float in types:
        return tuple((k, atom(v)) for k, v in fields.items())
    return (tuple(fields.items()), types)


def dumps(value: Any) -> str:
    """The engine's canonical JSON text (sorted keys, no spaces)."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def canonical(parts: dict[str, str]) -> str:
    """`dumps(obj)` for a dict whose values are already canonical JSON texts: json.dumps with
    sort_keys writes `{` + `"key":value` pairs in key order joined by `,` + `}`."""
    return "{" + ",".join(f"{json.dumps(k)}:{parts[k]}" for k in sorted(parts)) + "}"


def array(texts: list[str]) -> str:
    """`dumps(list)` for items that are already canonical JSON texts."""
    return "[" + ",".join(texts) + "]"


class Table:
    """key -> (model, canonical JSON text of model_dump(mode="json"))."""

    __slots__ = ("items",)

    def __init__(self) -> None:
        self.items: dict[tuple, tuple[BaseModel, str]] = {}

    def put(self, key: tuple, model: BaseModel) -> tuple[BaseModel, str]:
        hit = (model, dumps(model.model_dump(mode="json")))
        if len(self.items) >= MAX_ENTRIES:
            self.items.clear()
        self.items[key] = hit
        return hit


class ResultMemo:
    """Interning tables for SimulationEvent, LegTiming and ShipmentOutcome."""

    __slots__ = ("events", "outcomes", "timings")

    def __init__(self) -> None:
        self.events = Table()
        self.timings = Table()
        self.outcomes = Table()
