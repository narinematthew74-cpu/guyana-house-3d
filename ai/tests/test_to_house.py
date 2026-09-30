import json
import sys

import pytest
from conftest import AI, NOW, human_sheet, obj

from ghai.normalize import normalize
from ghai.to_house import project_document, to_house, validate_house

EXPECTED = AI / "tests" / "fixtures" / "expected" / "demo-0001.project.json"


def build(plan):
    res = to_house(plan, now=NOW)
    return res, project_document(res.house, "ai-demo-0001", "Demo 0001 (test fixture)", NOW)


def test_matches_the_committed_fixture_used_by_the_frontend_test(plan):
    """frontend/src/lib/__tests__/aiNormalizedPlan.test.ts loads this file with the app's own loader."""
    _, doc = build(plan)
    assert doc == json.loads(EXPECTED.read_text(encoding="utf-8")), "converter output changed: regenerate the fixture and re-run the frontend test"


def test_house_is_valid_and_in_metres(plan):
    res, _ = build(plan)
    assert res.errors == [] and validate_house(res.house) == []
    h = res.house
    assert h["units"] == "meters" and len(h["walls"]) == 5
    xs = [p for w in h["walls"] for p in (w["start"][0], w["end"][0])]
    assert max(xs) - min(xs) == pytest.approx(7.8)
    thick = sorted({w["thickness"] for w in h["walls"]})
    assert thick == [0.12, 0.2]


def test_openings_use_annotated_positions_and_stated_sizes(plan):
    h = build(plan)[0].house
    win = next(o for o in h["openings"] if o["type"] == "window")
    assert (win["wallId"], win["offset"], win["width"]) == ("w1", 1.5, 1.2)
    doors = sorted((o["wallId"], o["offset"], o["width"]) for o in h["openings"] if o["type"] == "door")
    assert doors == [("w3", 2.35, 0.9), ("w5", 5.35, 0.9)]


def test_unknown_wall_type_is_inferred_with_a_warning(plan):
    res, _ = build(plan)
    assert any("wall-4" in w and "inferred exterior" in w for w in res.warnings)
    assert all(w["exterior"] for w in res.house["walls"] if w["thickness"] == 0.2)


def test_assumptions_and_provenance_are_recorded(plan):
    h = build(plan)[0].house
    s = h["source"]
    assert s["kind"] == "normalized-plan" and s["fileName"] == "demo-0001-L0.png" and s["metresPerUnit"] == 0.02
    assert any("2.7" in a for a in s["assumptions"]) and any("Door height" in a for a in s["assumptions"])


def test_rooms_keep_names_and_never_invent_them(plan):
    h = build(plan)[0].house
    assert sorted(r["name"] for r in h["rooms"]) == ["Bedroom", "Gallery"]
    ann = human_sheet([obj("r1", "room", "polygon", [[60, 60], [240, 60], [240, 300], [60, 300]], roomType="unknown"),
                       obj("w1", "wall", "polygon", [[50, 50], [250, 50], [250, 60], [50, 60]], wallType="exterior")])
    h2 = to_house(normalize([ann], now=NOW), now=NOW).house
    assert h2["rooms"][0]["name"] == "Room 1"


def test_upper_level_converts_on_its_own(plan):
    res = to_house(plan, level="L1", now=NOW)
    assert res.errors == [] and len(res.house["walls"]) == 4 and res.house["rooms"][0]["name"] == "Upstairs"


def test_refuses_without_scale_or_sheet():
    from ghai.to_house import ConversionError

    p = normalize([human_sheet([obj("w1", "wall", "polygon", [[10, 10], [200, 10], [200, 20], [10, 20]], wallType="interior")], metresPerPixel=None)], now=NOW)
    with pytest.raises(ConversionError, match="scale"):
        to_house(p)
    with pytest.raises(ConversionError):
        to_house(p, level="L3")


def test_backend_accepts_the_project_document(plan):
    """The backend's pydantic ProjectDocument (the API contract) accepts the converted project."""
    backend = AI.parent / "backend"
    sys.path.insert(0, str(backend))
    try:
        from app.models import ProjectDocument
    finally:
        sys.path.remove(str(backend))
    _, doc = build(plan)
    ProjectDocument.model_validate(doc)
