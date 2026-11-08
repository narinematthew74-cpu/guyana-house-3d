"""Several floor plans → ONE canonical HouseModel (ghai/to_house.py to_house_levels).

The controlled package (tests/two_storey_package.py) is the app's two-storey sample house drawn as
two separate annotated sheets with known geometry. The bridge must reproduce it: both floors'
walls, rooms, doors and windows, the first floor's elevation, and the stair joining them — and it
must refuse to invent what the drawings don't settle (stair direction, a flight too short for the
rise, an upper floor that doesn't sit on the ground floor).
"""

import json

from conftest import AI, NOW
from two_storey_package import annotations, expected

from ghai.normalize import normalize
from ghai.to_house import project_document, to_house, to_house_levels, validate_house

EXPECTED_DOC = AI / "tests" / "fixtures" / "expected" / "two-storey.project.json"


def test_review_frames_keep_exact_floor_registration_and_entity_links():
    res = to_house_levels(normalize(annotations(), now=NOW), now=NOW)
    assert {f["floorId"] for f in res.review_frames} == {"ground", "first"}
    for frame in res.review_frames:
        floor = res.house if frame["floorId"] == "ground" else next(f for f in res.house["upperFloors"] if f["id"] == frame["floorId"])
        for kind in ("walls", "openings", "rooms"):
            assert sorted(i for b in frame["bindings"].values() for i in b[kind]) == sorted(o["id"] for o in floor[kind])


def _segs(walls):
    return {tuple(sorted(tuple(round(v, 2) for v in p) for p in (w["start"], w["end"]))) for w in walls}


def _expected_segs(pairs):
    return {tuple(sorted(tuple(round(v, 2) for v in p) for p in pair)) for pair in pairs}


def _build(**kw):
    plan = normalize(annotations(**kw), "two-storey-fixture", now=NOW)
    return plan, to_house_levels(plan, now=NOW)


def test_two_floor_plans_become_one_two_storey_house():
    _, res = _build()
    h, exp = res.house, expected()
    assert res.errors == [] and validate_house(h) == []
    # ground floor: exactly the drawn walls, rooms (with their names), doors and windows
    assert _segs(h["walls"]) == _expected_segs(exp["ground"]["walls"])
    assert {r["name"] for r in h["rooms"]} == set(exp["ground"]["rooms"])
    assert sum(o["type"] == "door" for o in h["openings"]) == exp["ground"]["doors"]
    assert sum(o["type"] == "window" for o in h["openings"]) == exp["ground"]["windows"]
    # first floor: placed over the ground floor (different page margins) at its elevation
    (f,) = h["upperFloors"]
    assert f["id"] == "first" and f["elevation"] == exp["first"]["elevation"]
    assert _segs(f["walls"]) == _expected_segs(exp["first"]["walls"])
    for r in f["rooms"]:
        want = exp["first"]["rooms"][r["name"]]
        assert sorted(tuple(p) for p in r["polygon"]) == sorted(tuple(p) for p in want)
    assert sum(o["type"] == "door" for o in f["openings"]) == exp["first"]["doors"]
    assert sum(o["type"] == "window" for o in f["openings"]) == exp["first"]["windows"]
    # the stair joins the floors exactly where it is drawn, foot to head
    (st,) = h["stairs"]
    assert st["from"] == "ground" and st["to"] == "first"
    assert tuple(st["start"]) == exp["stair"]["start"] and tuple(st["end"]) == exp["stair"]["end"]
    assert st["width"] == exp["stair"]["width"]
    # ids are unique across floors; assumptions are listed, nothing silently assumed
    ids = [x["id"] for x in h["walls"] + h["openings"] + h["rooms"]] + [x["id"] for x in f["walls"] + f["openings"] + f["rooms"]]
    assert len(ids) == len(set(ids))
    assert any("Storey height" in a for a in h["source"]["assumptions"])


def test_matches_the_committed_fixture_used_by_the_frontend_test():
    """frontend/src/lib/__tests__/aiMultiStorey.test.ts loads this file with the app's own loader and walks the stair."""
    _, res = _build()
    doc = project_document(res.house, "ai-two-storey-fixture", "Two-storey fixture (two floor plans)", NOW,
                           sheet_files=["two-storey-fixture-L0.png", "two-storey-fixture-L1.png"])
    assert doc == json.loads(EXPECTED_DOC.read_text(encoding="utf-8")), "converter output changed: regenerate the fixture and re-run the frontend test"
    assert doc["project"]["brief"]["projectType"] == "two-storey"
    assert [s["level"] for s in doc["project"]["drawings"]["sheets"]] == ["ground", "first"]


def test_a_single_floor_plan_is_converted_exactly_as_before(plan):
    """One floor-plan level: to_house_levels gives to_house's house, unchanged."""
    from ghai.schemas import NormalizedPlan

    only_l0 = NormalizedPlan.model_validate({**plan.model_dump(by_alias=True), "sheets": [s.model_dump() for s in plan.sheets if s.level == "L0"]})
    assert to_house_levels(only_l0, now=NOW).house == to_house(only_l0, now=NOW).house


def test_stair_without_a_marked_up_direction_is_not_guessed():
    _, res = _build(up_on_lower=None, up_on_upper=None)
    assert res.errors == []
    assert "stairs" not in res.house and len(res.house["upperFloors"]) == 1  # floors still placed
    assert any("no up direction marked" in w for w in res.warnings)
    assert any("never guessed" in w for w in res.warnings)


def test_up_direction_can_come_from_the_upper_plan_and_must_agree():
    _, res = _build(up_on_lower=None, up_on_upper="bottom")
    assert len(res.house["stairs"]) == 1
    _, res = _build(up_on_lower="bottom", up_on_upper="top")
    assert "stairs" not in res.house and any("different up directions" in w for w in res.warnings)


def test_stair_drawn_on_one_plan_only_is_built_but_flagged():
    _, res = _build(stair_on_upper=False)
    assert len(res.house["stairs"]) == 1
    assert any("seen on the L0 plan only" in w for w in res.warnings)


def test_a_flight_too_short_for_the_rise_is_reported_not_built(plan):
    """The hand-made CVAT fixture's stair is 1.6 m long for a 3 m rise (62°): not a buildable stair."""
    res = to_house_levels(plan, now=NOW)
    assert res.errors == [] and len(res.house["upperFloors"]) == 1
    assert "stairs" not in res.house and any("too steep" in w for w in res.warnings)


def test_an_upper_floor_that_does_not_sit_on_the_ground_floor_is_left_out():
    anns = annotations()
    # Shrink the first floor's drawing to 73%: only two of its outside walls can line up with anything below.
    for o in anns[1].objects:
        o.geometry.points = [[p[0] * 0.73, p[1] * 0.73] for p in o.geometry.points]
    plan = normalize(anns, "two-storey-fixture", now=NOW)
    res = to_house_levels(plan, now=NOW)
    assert "upperFloors" not in res.house
    assert any("could not be placed" in w for w in res.warnings)


def test_a_declared_registration_wins():
    from ghai.schemas import SheetRegistration

    plan = normalize(annotations(), "two-storey-fixture", now=NOW)
    auto = to_house_levels(plan, now=NOW).house
    l1 = next(s for s in plan.sheets if s.level == "L1")
    # Stated by a reviewer: the first-floor sheet's page margin (140, 35) px at 0.02 m/px, minus half a
    # wall (the house origin is the outer corner of the walls).
    l1.registration = SheetRegistration(offsetM=[140 * 0.02 - 0.1, 35 * 0.02 - 0.1], method="declared")
    declared = to_house_levels(plan, now=NOW)
    assert declared.house["upperFloors"][0]["walls"] == auto["upperFloors"][0]["walls"]
    assert not any("placed over the ground floor by" in w for w in declared.warnings)


def test_backend_accepts_the_two_storey_project_document():
    """The backend's pydantic ProjectDocument (the API contract) accepts it, upper floors and stairs included."""
    import sys

    backend = AI.parent / "backend"
    sys.path.insert(0, str(backend))
    try:
        from app.models import ProjectDocument
    finally:
        sys.path.remove(str(backend))
    raw = json.loads(EXPECTED_DOC.read_text(encoding="utf-8"))
    doc = ProjectDocument.model_validate(raw)
    assert doc.model_dump(mode="json", exclude_unset=True)["project"]["house"] == raw["project"]["house"]


def test_plan_to_house_with_two_images_gives_one_house(tmp_path, monkeypatch):
    """The website's import command with a ground-floor and a first-floor image: each goes through
    perception (faked here with the package's sheets as its prediction), then ONE HouseModel comes back."""
    from ghai.cli import main
    from ghai.nn import infer, runs

    run_dir = tmp_path / "R1"
    run_dir.mkdir()
    (run_dir / "run.json").write_text(json.dumps({"runId": "R1", "lineage": {"licenceClass": "commercial_compatible", "datasets": ["resplan"]}}))
    monkeypatch.setattr(runs, "resolve_inference", lambda r: run_dir)
    sheets = {f"{a.level}.png": a for a in annotations()}

    def fake_run(img, rd, out, *, width=None, house_id=None, **kw):
        ann = sheets[img.name]
        if not width:
            ann = ann.model_copy(update={"metresPerPixel": None})
        out.mkdir(parents=True, exist_ok=True)
        p = out / "x.prediction.json"
        p.write_text(ann.model_dump_json(by_alias=True), encoding="utf-8")
        return {"ok": True, "objects": {"wall": 8}, "warnings": [], "files": {"prediction": str(p)}}

    monkeypatch.setattr(infer, "run", fake_run)
    out = tmp_path / "o"
    assert main(["plan-to-house", "--input", "L0.png", "--width", "10.2m", "--input", "L1.png", "--width", "10.2m", "--out", str(out)]) == 0
    r = json.loads((out / "ai-plan.json").read_text())
    assert r["ok"] and r["problems"] == [] and [f["name"] for f in r["floors"]] == ["Ground floor", "First floor"]
    assert any(w.startswith("First floor: placed over the ground floor") for w in r["warnings"])
    h = r["house"]
    assert validate_house(h) == [] and len(h["upperFloors"]) == 1 and len(h["stairs"]) == 1
    assert r["objects"]["wall"] == 16

    # the first floor's width left out: the pages differ in size, so its scale is unknown → asked for, not guessed
    assert main(["plan-to-house", "--input", "L0.png", "--width", "10.2m", "--input", "L1.png", "--out", str(out)]) == 0
    r = json.loads((out / "ai-plan.json").read_text())
    assert not r["ok"] and r["house"] is None and "enter its overall width" in r["problems"][0]


def test_a_floor_left_out_still_counts_for_the_height_of_the_floors_above():
    """Three plans; the first floor can't be placed. The second floor stays the second floor, two
    storeys up — not dropped down to where the first floor would be."""
    anns = annotations()
    second = anns[1].model_copy(deep=True, update={"level": "L2", "documentId": "two-storey-fixture-L2"})
    for o in anns[1].objects:
        o.geometry.points = [[p[0] * 0.73, p[1] * 0.73] for p in o.geometry.points]
    plan = normalize([*anns, second], "two-storey-fixture", now=NOW)
    res = to_house_levels(plan, now=NOW)
    (f,) = res.house["upperFloors"]
    assert f["id"] == "second" and f["elevation"] == 6.0
    assert any("first floor" in w.lower() or "L1: could not be placed" in w for w in res.warnings)
    assert sum("Storey height" in a for a in res.house["source"]["assumptions"]) == 1
