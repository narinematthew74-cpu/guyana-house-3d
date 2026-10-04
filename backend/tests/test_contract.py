"""Drift test: the Pydantic models against the TypeScript contract (docs/CONTRACT.md).

The fixtures in /contract are type-checked against the TS model
(frontend/src/lib/__tests__/contractFixtures.ts, with excess-property checks)
and validated by the TS rules (contract.test.ts). Here they must:

1. validate with the Pydantic models;
2. round-trip losslessly (nothing dropped, renamed or re-typed);
3. use only declared fields (no fixture field lands in `model_extra`, i.e. a
   field the TS model has but Pydantic lacks);
4. between them, set every field Pydantic declares (a field Pydantic has
   but TS lacks would then break the TS type-check of the fixtures).

And the committed JSON Schema must match the models.
"""

import json
from pathlib import Path

import pytest
from pydantic import BaseModel

from app.models import ProjectDocument
from app.schema import SCHEMA_PATH, render

CONTRACT_DIR = Path(__file__).resolve().parents[2] / "contract"
FIXTURES = ["project-full.json", "project-alt.json"]


def load(name: str) -> dict:
    return json.loads((CONTRACT_DIR / name).read_text(encoding="utf-8"))


def walk(value, path: str, visit) -> None:
    if isinstance(value, BaseModel):
        visit(value, path)
        for field in type(value).model_fields:
            walk(getattr(value, field), f"{path}.{field}", visit)
    elif isinstance(value, (list, tuple)):
        for i, item in enumerate(value):
            walk(item, f"{path}[{i}]", visit)


@pytest.mark.parametrize("name", FIXTURES)
def test_fixture_validates_and_round_trips(name):
    raw = load(name)
    doc = ProjectDocument.model_validate(raw)
    assert doc.model_dump(mode="json", exclude_unset=True) == raw


@pytest.mark.parametrize("name", FIXTURES)
def test_fixture_uses_only_declared_fields(name):
    doc = ProjectDocument.model_validate(load(name))
    undeclared: list[str] = []

    def visit(model: BaseModel, path: str) -> None:
        undeclared.extend(f"{path}.{k}" for k in (model.model_extra or {}))

    walk(doc, "document", visit)
    assert undeclared == [], f"fields the TS model has but Pydantic does not declare: {undeclared}"


def test_fixtures_cover_every_declared_field():
    seen: dict[type, set[str]] = {}

    def visit(model: BaseModel, path: str) -> None:
        # by the JSON name (alias) — e.g. Stair.from_ is "from" in the file and the schema
        fields = type(model).model_fields
        seen.setdefault(type(model), set()).update(fields[f].alias or f for f in model.model_fields_set)

    for name in FIXTURES:
        walk(ProjectDocument.model_validate(load(name)), "document", visit)

    # Every model class reachable from ProjectDocument, found through the JSON schema.
    defs = json.loads(render()).get("$defs", {})
    by_name = {cls.__name__: cls for cls in seen}
    missing: list[str] = []
    for def_name, schema in defs.items():
        if "properties" not in schema:
            continue
        cls = by_name.get(def_name)
        if cls is None:
            missing.append(f"{def_name} (never used)")
            continue
        missing.extend(f"{def_name}.{f}" for f in set(schema["properties"]) - seen[cls])
    top = set(ProjectDocument.model_fields) - seen.get(ProjectDocument, set())
    missing.extend(f"ProjectDocument.{f}" for f in top)
    assert sorted(missing) == [], "add these to the contract fixtures (frontend/src/lib/__tests__/contractFixtures.ts)"


def test_unknown_fields_are_preserved_not_dropped():
    raw = load("project-alt.json")
    raw["futureField"] = {"a": 1}
    raw["project"]["site"]["futureSiteField"] = [1, 2]
    doc = ProjectDocument.model_validate(raw)
    assert doc.model_dump(mode="json", exclude_unset=True) == raw


def test_committed_json_schema_is_current():
    assert SCHEMA_PATH.exists(), "run: python -m app.schema --write"
    assert SCHEMA_PATH.read_text(encoding="utf-8") == render(), "contract/project.schema.json is stale; run: python -m app.schema --write"
