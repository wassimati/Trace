"""AI-01 spike. Needs TRACE_LLM_ENABLED=true, GEMINI_API_KEY and GEMINI_MODEL in <repo>/.env.

    cd backend && uv run python ../bench/provider_spike.py     (about 3-5 requests)
Output contains no key. Plans are checked against the test stub, not the real engine.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend/tests/agents")]

from stub_engine import StubEngine  # noqa: E402

from app.agents.budget import DailyLimit  # noqa: E402
from app.agents.gemini_adapter import build_llm  # noqa: E402
from app.agents.intake import investigate  # noqa: E402
from app.agents.strategist import propose  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.domain.incident import VehicleBreakdownIncident  # noqa: E402
from app.domain.world import World  # noqa: E402
from app.recovery.tools import Toolbox  # noqa: E402


async def probe_tools(adapter) -> bool:
    from google.genai import types

    declaration = types.FunctionDeclaration(
        name="get_impact_summary",
        description="Shipments at risk",
        parameters_json_schema={"type": "object", "properties": {}},
    )
    response = await adapter.client.aio.models.generate_content(
        model=adapter.model,
        contents="Which shipments are at risk? Use the tool.",
        config=types.GenerateContentConfig(tools=[types.Tool(function_declarations=[declaration])]),
    )
    return bool(response.function_calls)


async def main() -> None:
    settings = get_settings()
    llm = build_llm(settings, DailyLimit(10))
    if llm is None:
        raise SystemExit("Set TRACE_LLM_ENABLED=true, GEMINI_API_KEY and GEMINI_MODEL in .env")
    report: dict = {"model": settings.gemini_model}
    try:
        world = World.model_validate_json(
            (ROOT / "backend/app/data/worlds/demo_mini.json").read_text()
        )
        start = time.time()
        got = await investigate(
            world, "Reefer T-07 cooling failed at 08:20, repair 90 minutes", llm
        )
        report["intake"] = {
            "seconds": round(time.time() - start, 1),
            "result": got.model_dump(mode="json"),
        }
        if isinstance(got, VehicleBreakdownIncident):
            engine = StubEngine()
            start = time.time()
            ideas = await propose(llm, Toolbox(engine, world, got), engine.impact(world, got))
            report["plans"] = {
                "seconds": round(time.time() - start, 1),
                "items": [
                    {
                        "feasible": i.result.feasible,
                        "stub_metrics": i.result.metrics.model_dump(),
                        "plan": i.plan.model_dump(mode="json"),
                    }
                    for i in ideas
                ],
            }
        report["function_calling"] = await asyncio.wait_for(probe_tools(llm._inner), 45)
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"[:300]
    report["calls"] = llm.calls
    key = settings.gemini_api_key.get_secret_value()
    print(json.dumps(report, indent=2).replace(key, "***"))


asyncio.run(main())
