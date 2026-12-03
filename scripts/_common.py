"""Shared helpers for repository scripts. Run scripts with the backend environment:

cd backend && uv run python ../scripts/<script>.py
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND = REPO_ROOT / "backend"
EXAMPLES = REPO_ROOT / "docs/contracts/examples"
OPENAPI = REPO_ROOT / "docs/contracts/openapi.json"
WEB_FIXTURES = REPO_ROOT / "web/src/mocks/fixtures"

if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def resolve_model(spec: str) -> TypeAdapter[Any]:
    """'pkg.mod:Model' or 'list[pkg.mod:Model]' -> TypeAdapter."""
    is_list = spec.startswith("list[") and spec.endswith("]")
    inner = spec[5:-1] if is_list else spec
    module, name = inner.split(":")
    model = getattr(importlib.import_module(module), name)
    return TypeAdapter(list[model] if is_list else model)


def load_manifest() -> dict[str, str]:
    data = json.loads((EXAMPLES / "manifest.json").read_text())
    return {k: v for k, v in data.items() if not k.startswith("_")}


def openapi_text() -> str:
    from app.main import create_app

    return json.dumps(create_app().openapi(), indent=2, sort_keys=True) + "\n"
