"""Evaluation cache keys and a bounded in-process evaluation cache. ENG-02.

The spec (docs/architecture/snapshot-v2.md, "Cache keys") keys a computed result by

    (snapshot hash, incident hash, plan hash, engine version)

This module makes that key exact for what `SnapshotEngine.evaluate` returns:

* `snapshot_hash` covers the tenant and everything the engine reads. Today's
  `content_hash` digests the whole snapshot dump, `snapshot_id` and `revision` included (the
  spec lists `snapshot_id` as excluded; see the ENG-02 notes in snapshot-v2.md). The result
  carries them as `world_id` / `world_version`, so they are also explicit key fields: the key
  stays exact if the digest is later narrowed to the spec.
* `incident_hash` is the canonical hash of the typed engine incident without `source_text`
  (the engine never reads it; the state hash excludes it the same way).
* `plan_hash` is the canonical hash of the **whole typed plan**: ordered actions, id, source
  and rationale. The result depends on all of them (the action index appears in violations and
  causal keys; id, source and rationale are in `plan_id` and the state hash).
  `app.recovery.scoring.signature` is not reused on purpose: it is a 40-bit, order-independent
  digest of an action *set* used to name and de-duplicate candidates, so two plans with the
  same signature can produce different results.
* `engine_version` (ENGINE_VERSION) and `engine_settings` (the engine's constructor options,
  e.g. `turnaround_after_deadhead`) identify the semantics.

Run-level settings (search budget, beam width, depth, kept scenarios) are not part of the
per-evaluation key; they are in the replay record (app.engine.replay).

Canonical JSON: sorted keys, separators `,` `:`, UTF-8, Pydantic JSON-mode values, the same
layout as the snapshot content hash (app.domain.v2.snapshot.canonical_json).
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

from app.domain.actions import RecoveryPlan
from app.domain.incident import Incident
from app.engine.simulator import ENGINE_VERSION


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sha256(value: Any) -> str:
    return "sha256:" + hashlib.sha256(canonical(value)).hexdigest()


def incident_hash(incident: Incident) -> str:
    return sha256(incident.model_dump(mode="json", exclude={"source_text"}))


def plan_hash(plan: RecoveryPlan) -> str:
    return sha256(plan.model_dump(mode="json"))


def engine_settings(engine: Any) -> str:
    """Canonical JSON of the engine's constructor options (DeterministicEngine attributes)."""
    options = {k: v for k, v in vars(engine).items() if not k.startswith("_")}
    return canonical(options).decode()


@dataclass(frozen=True)
class EvaluationKey:
    snapshot_hash: str
    world_id: str
    world_version: int
    incident_hash: str
    plan_hash: str
    engine_version: str
    engine_settings: str


def evaluation_key(
    prepared: Any, incident: Incident, plan: RecoveryPlan, engine: Any
) -> EvaluationKey:
    """Key of `SnapshotEngine(engine).evaluate(prepared, incident, plan)`."""
    world = prepared.world
    return EvaluationKey(
        snapshot_hash=world.snapshot_hash,
        world_id=world.world_id,
        world_version=world.version,
        incident_hash=incident_hash(incident),
        plan_hash=plan_hash(plan),
        engine_version=ENGINE_VERSION,
        engine_settings=engine_settings(engine),
    )


class EvaluationCache:
    """Bounded LRU of SnapshotEvaluation by EvaluationKey; thread-safe; in-process only.

    Values are frozen dataclasses of frozen Pydantic models and are shared, never copied:
    callers must not mutate them. `max_entries = 0` disables the cache.
    """

    def __init__(self, max_entries: int = 256) -> None:
        if max_entries < 0:
            raise ValueError("max_entries must be >= 0")
        self.max_entries = max_entries
        self._items: OrderedDict[EvaluationKey, Any] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def __len__(self) -> int:
        return len(self._items)

    def get(self, key: EvaluationKey) -> Any | None:
        with self._lock:
            value = self._items.get(key)
            if value is None:
                self.misses += 1
                return None
            self._items.move_to_end(key)
            self.hits += 1
            return value

    def put(self, key: EvaluationKey, value: Any) -> None:
        if self.max_entries == 0:
            return
        with self._lock:
            self._items[key] = value
            self._items.move_to_end(key)
            while len(self._items) > self.max_entries:
                self._items.popitem(last=False)
                self.evictions += 1

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self.hits = self.misses = self.evictions = 0

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "entries": len(self._items),
                "max_entries": self.max_entries,
                "hits": self.hits,
                "misses": self.misses,
                "evictions": self.evictions,
            }
