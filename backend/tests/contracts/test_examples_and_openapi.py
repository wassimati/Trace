"""Contract examples validate, web fixtures are in sync, OpenAPI is up to date."""

import json

import pytest

from app.main import create_app

from ..conftest import REPO_ROOT

EXAMPLES = REPO_ROOT / "docs/contracts/examples"
WEB_FIXTURES = REPO_ROOT / "web/src/mocks/fixtures"
MANIFEST = {
    k: v
    for k, v in json.loads((EXAMPLES / "manifest.json").read_text(encoding="utf-8")).items()
    if not k.startswith("_")
}


def _adapter(spec: str):
    import importlib

    from pydantic import TypeAdapter

    is_list = spec.startswith("list[")
    module, name = (spec[5:-1] if is_list else spec).split(":")
    model = getattr(importlib.import_module(module), name)
    return TypeAdapter(list[model] if is_list else model)


def test_every_example_is_listed():
    files = {p.name for p in EXAMPLES.glob("*.json")} - {"manifest.json"}
    assert files == set(MANIFEST)


@pytest.mark.parametrize("name", sorted(MANIFEST))
def test_example_validates(name):
    _adapter(MANIFEST[name]).validate_json((EXAMPLES / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", sorted(MANIFEST))
def test_web_fixture_in_sync(name):
    assert (WEB_FIXTURES / name).read_bytes() == (EXAMPLES / name).read_bytes(), (
        "Run `make contracts`"
    )


def test_examples_never_claim_engine_origin():
    for name in MANIFEST:
        assert '"ENGINE"' not in (EXAMPLES / name).read_text(encoding="utf-8"), name


def test_openapi_is_up_to_date():
    committed = (REPO_ROOT / "docs/contracts/openapi.json").read_text(encoding="utf-8")
    current = json.dumps(create_app().openapi(), indent=2, sort_keys=True) + "\n"
    assert committed == current, "Run `make contracts` and commit docs/contracts/openapi.json"
