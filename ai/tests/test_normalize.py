from conftest import NOW, human_sheet, obj

from ghai.normalize import normalize
from ghai.schemas import NormalizedPlan


def rels(plan, kind):
    return {(r.source, r.target) for r in plan.relationships if r.type == kind}


def test_levels_are_ordered_and_linked(plan):
    assert [(l.id, l.index, l.name) for l in plan.levels] == [("L0", 0, "Ground floor"), ("L1", 1, "First floor")]
    assert rels(plan, "level_above") == {("L1", "L0")}
    assert rels(plan, "sheet_shows_level") == {("demo-0001-L0", "L0"), ("demo-0001-L1", "L1")}


def test_stairs_connect_levels(plan):
    s0 = next(s for s in plan.stairs if s.level == "L0")
    s1 = next(s for s in plan.stairs if s.level == "L1")
    assert (s0.fromLevel, s0.toLevel) == ("L0", "L1")  # drawn "up" on the ground floor
    assert (s1.fromLevel, s1.toLevel) == ("L1", "L0")  # drawn "down" upstairs
    conn = rels(plan, "stair_connects_levels")
    assert {(s0.id, "L0"), (s0.id, "L1"), (s1.id, "L0"), (s1.id, "L1")} <= conn
    assert all(r.origin == "derived" for r in plan.relationships if r.type == "stair_connects_levels")


def test_stair_with_unknown_direction_stays_unconnected():
    ann = human_sheet([obj("s1", "stair", "polygon", [[0, 0], [40, 0], [40, 80], [0, 80]], stairType="straight", direction="unknown")])
    p = normalize([ann], now=NOW)
    assert p.stairs[0].fromLevel is None and p.stairs[0].toLevel is None
    assert rels(p, "stair_connects_levels") == set()


def test_openings_and_labels_are_related_to_walls_and_rooms(plan):
    assert ("demo-0001-L0:door-6", "demo-0001-L0:wall-5") in rels(plan, "door_in_wall")
    assert ("demo-0001-L0:window-8", "demo-0001-L0:wall-1") in rels(plan, "window_in_wall")
    assert ("demo-0001-L0:room_label-11", "demo-0001-L0:room-10") in rels(plan, "room_label_in_room")
    gallery = next(r for r in plan.rooms if r.id == "demo-0001-L0:room-10")
    assert gallery.name == "Gallery" and gallery.roomType == "unknown"


def test_unknowns_are_listed_not_filled(plan):
    w4 = next(w for w in plan.walls if w.id == "demo-0001-L0:wall-4")
    assert w4.wallType == "unknown" and w4.unknown == ["wallType"]
    door = next(d for d in plan.doors if d.id == "demo-0001-L0:door-7")
    assert door.doorType == "unknown" and "doorType" in door.unknown


def test_wall_centrelines_and_thickness(plan):
    w1 = next(w for w in plan.walls if w.id == "demo-0001-L0:wall-1")
    assert w1.thicknessPx == 10 and sorted(w1.centerline) == [[50, 55], [450, 55]]


def test_human_plans_have_no_made_up_confidence(plan):
    assert plan.confidence.overall is None and "human" in plan.confidence.method
    assert plan.sheets[0].scale.status == "known"


def test_model_confidence_is_the_mean_and_rejected_objects_are_dropped():
    w = obj("w1", "wall", "polygon", [[10, 10], [200, 10], [200, 20], [10, 20]], wallType="unknown")
    a = human_sheet([{**w, "confidence": 0.9}, {**w, "id": "w2", "confidence": 0.5}, {**w, "id": "w3", "confidence": 0.1, "reviewStatus": "rejected"}], producedBy={"kind": "model", "name": "m"})
    p = normalize([a], now=NOW)
    assert [x.id for x in p.walls] == ["t-0001-L0:w1", "t-0001-L0:w2"]
    assert p.confidence.overall == 0.7


def test_scale_is_estimated_from_dimensions_and_flagged():
    dim = obj("dim1", "dimension", "polyline", [[0, 10], [400, 10]], value_mm=8000)
    p = normalize([human_sheet([dim], metresPerPixel=None)], now=NOW)
    s = p.sheets[0].scale
    assert s.status == "estimated" and s.metresPerPixel == 0.02
    assert any("estimated from dimensions" in w for w in p.warnings)


def test_no_scale_without_evidence():
    p = normalize([human_sheet([obj("w1", "wall", "polygon", [[10, 10], [200, 10], [200, 20], [10, 20]], wallType="interior")], metresPerPixel=None)], now=NOW)
    assert p.sheets[0].scale.status == "unknown" and p.sheets[0].scale.metresPerPixel is None


def test_doors_outside_walls_are_warned():
    p = normalize([human_sheet([obj("d1", "door", "box", [[300, 300], [340, 340]], doorType="single_swing")])], now=NOW)
    assert any("not in any annotated wall" in w for w in p.warnings)


def test_normalized_plan_round_trips(plan):
    again = NormalizedPlan.model_validate_json(plan.model_dump_json(by_alias=True))
    assert again == plan


def test_sheets_from_another_plan_are_refused(converted):
    import pytest

    other = converted.annotations[1].model_copy(update={"planId": "other"})
    with pytest.raises(ValueError, match="belongs to plan"):
        normalize([converted.annotations[0], other], "demo-0001", now=NOW)
