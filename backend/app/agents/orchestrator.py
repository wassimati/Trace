"""Explicit run state machine.

Status: NOT IMPLEMENTED — owner: Soultane, ticket AI-05.

RECEIVED -> INTAKE -> IMPACT -> PROPOSING -> EVALUATING -> [REVISING] -> RANKING ->
COMPLETED | NEEDS_CLARIFICATION | FAILED | CANCELLED. Emits real RunEvents.
Deterministic proposals first; LLM failures -> LLM_DEGRADED + deterministic fallback.
"""
