"""Golden oracle tests (QA-01, owner: Aya 2; engine: Wassim).

Skipped until BOTH exist:
  * docs/golden/demo_expected.json — hand-computed by Aya 2, independent of the engine
  * a working DeterministicEngine (SYS-03)
Never generate the expected file from the engine under test.
"""

import pytest

from ..conftest import REPO_ROOT

EXPECTED = REPO_ROOT / "docs/golden/demo_expected.json"


@pytest.mark.skipif(not EXPECTED.exists(), reason="QA-01: independent oracle not written yet")
def test_engine_matches_independent_oracle():
    pytest.skip("SYS-03: implement once DeterministicEngine exists (compare per scenario)")
