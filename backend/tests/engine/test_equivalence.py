"""ENG-03: performance changes leave every engine output bit-identical.

Against `equivalence_reference.json`, produced by the engine before the ENG-03 hot-path
changes (see `equivalence_corpus.py`): every evaluated plan (feasible or not), the greedy
choice, the ranked search output, `options_for_leg` and `alternatives`, on 9 cases.
"""

from __future__ import annotations

import json

import pytest

from .equivalence_corpus import REFERENCE, cases, run_case

REF = json.loads(REFERENCE.read_text())
CASES = {c.name: c for c in cases()}


def test_reference_covers_every_case() -> None:
    assert set(REF) == set(CASES)
    assert sum(len(v["evaluations"]) for v in REF.values()) > 1000


@pytest.mark.parametrize("name", sorted(CASES))
def test_outputs_match_the_pre_optimisation_engine(name: str) -> None:
    got, want = run_case(CASES[name]), REF[name]
    # plan by plan first, so a failure names the first plan whose result changed
    for n, (g, w) in enumerate(zip(got["evaluations"], want["evaluations"], strict=False)):
        assert g == w, f"evaluation #{n} differs"
    assert got == want
