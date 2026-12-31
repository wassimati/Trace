"""A live benchmark or other non-API model use must spend from the shared budget (D-90)."""

from __future__ import annotations

import pytest

from app.config import Settings
from app.platform.llm_budget import SharedBudgetRequired, model_client, require_shared


def test_live_use_outside_the_api_needs_the_shared_database():
    s = Settings(_env_file=None)
    with pytest.raises(SharedBudgetRequired):
        require_shared(s)
    live = Settings(
        _env_file=None,
        trace_llm_enabled=True,
        gemini_api_key="test-only-not-a-key",
        gemini_model="fake-model",
        trace_daily_llm_call_limit=20,
    )
    with pytest.raises(SharedBudgetRequired):  # never a private in-process counter
        model_client(live, purpose="benchmark")
    assert model_client(s, purpose="intake") is None  # no model: deterministic only
