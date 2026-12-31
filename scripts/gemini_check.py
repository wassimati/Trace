"""Check the local Gemini configuration before testing live AI (read-only, at most 2 requests).

    cd backend && uv run python ../scripts/gemini_check.py            # list models only
    cd backend && uv run python ../scripts/gemini_check.py --ping     # + one tiny generation

Reads the same settings as the API (REPO_ROOT/.env). Prints model names and outcomes only:
never the key, never a header. `--ping` sends one request with a fixed synthetic prompt and
counts against Google's quota (not against TRACE's daily limit, which is the API's).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.config import get_settings


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ping", action="store_true", help="one tiny generation request")
    args = ap.parse_args()
    s = get_settings()
    key = s.gemini_api_key.get_secret_value().strip() if s.gemini_api_key else ""
    print(
        f"TRACE_LLM_ENABLED={s.trace_llm_enabled}  key set={bool(key)}  "
        f"GEMINI_MODEL={s.gemini_model or '(unset)'}  "
        f"TRACE_DAILY_LLM_CALL_LIMIT={s.trace_daily_llm_call_limit}  "
        f"TRACE_MAX_LLM_CALLS={s.trace_max_llm_calls}"
    )
    if not key:
        print("No key: add GEMINI_API_KEY to .env (docs/infrastructure/gemini-local.md).")
        return 2
    from google import genai

    client = genai.Client(api_key=key)
    try:
        names = sorted(
            m.name.removeprefix("models/")
            for m in client.models.list()
            if "generateContent" in (getattr(m, "supported_actions", None) or [])
        )
    except Exception as exc:  # the provider's message may echo request details: type only
        print(f"model list failed: {type(exc).__name__}")
        return 1
    print(f"{len(names)} models offer generateContent for this key:")
    for n in names:
        print("  " + n + ("   <- GEMINI_MODEL" if n == s.gemini_model else ""))
    if s.gemini_model and s.gemini_model not in names:
        print("GEMINI_MODEL is not offered to this key: pick one of the names above.")
        return 1
    print("API live use:", "ON" if s.llm_enabled else "OFF (needs flag + key + model)")
    if args.ping and s.gemini_model:
        from app.agents.gemini_adapter import GeminiAdapter

        async def ping() -> str:
            reply = await GeminiAdapter(key, s.gemini_model).generate(
                system="Answer with JSON only.",
                prompt='Return {"ok": true}.',
                schema={"type": "object", "properties": {"ok": {"type": "boolean"}}},
            )
            return f"reply ok ({reply.input_tokens} in / {reply.output_tokens} out tokens)"

        try:
            print("ping:", asyncio.run(asyncio.wait_for(ping(), 30)))
        except Exception as exc:
            print(f"ping failed: {type(exc).__name__}")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
