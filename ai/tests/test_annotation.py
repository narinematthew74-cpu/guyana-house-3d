import pytest
from conftest import human_sheet, obj
from pydantic import ValidationError

from ghai.schemas import SheetAnnotation
from ghai.validate import geometry_problems, validate_annotation

WALL = obj("w1", "wall", "polygon", [[10, 10], [200, 10], [200, 20], [10, 20]], wallType="exterior", thickness_mm=200)
DOOR = obj("d1", "door", "box", [[50, 5], [95, 60]], doorType="single_swing")


def test_valid_human_annotation():
    rep = validate_annotation(human_sheet([WALL, DOOR]))
    assert rep.ok and rep.warnings == [] and rep.needs_review == []


def test_schema_rejects_unknown_fields_and_bad_confidence():
    with pytest.raises(ValidationError):
        human_sheet([{**WALL, "colour": "red"}])
    with pytest.raises(ValidationError):
        human_sheet([{**WALL, "confidence": 1.5}])
    with pytest.raises(ValidationError):
        human_sheet([WALL], image={"file": "x.png", "width": 0, "height": 10})


def test_dict_input_reports_schema_errors_instead_of_raising():
    rep = validate_annotation({"schema": "ghx.annotation/1", "houseId": "p"})
    assert not rep.ok and any("documentId" in e for e in rep.errors)


def test_unknown_label_is_an_error():
    rep = validate_annotation(human_sheet([obj("x1", "sofa", "box", [[1, 1], [5, 5]])]))
    assert any("'sofa' is not a label" in e for e in rep.errors)


def test_geometry_type_must_be_allowed_for_the_label():
    rep = validate_annotation(human_sheet([obj("r1", "room", "box", [[1, 1], [50, 50]], roomType="bedroom")]))
    assert any("geometry 'box' not allowed" in e for e in rep.errors)


@pytest.mark.parametrize(
    "gtype,pts,msg",
    [
        ("polygon", [[0, 0], [10, 0]], "at least 3 points"),
        ("polygon", [[0, 0], [10, 10], [10, 0], [0, 10]], "crosses itself"),
        ("polygon", [[0, 0], [1, 0], [2, 0]], "no area"),
        ("polygon", [[0, 0], [600, 0], [600, 10]], "outside the image"),
        ("box", [[10, 10], [5, 20]], "top-left"),
        ("box", [[10, 10]], "exactly 2"),
        ("polyline", [[5, 5], [5, 5]], "no length"),
        ("polyline", [[5, 5]], "at least 2"),
        ("polygon", [[0, 0], [float("nan"), 0], [5, 5]], "finite"),
    ],
)
def test_polygon_and_shape_validity(gtype, pts, msg):
    assert any(msg in p for p in geometry_problems(gtype, pts, 500, 400))


def test_points_just_past_the_edge_are_tolerated():
    assert geometry_problems("polygon", [[-1, -1], [501, 0], [501, 401]], 500, 400) == []


def test_attribute_values_are_checked():
    bad = obj("w1", "wall", "polygon", WALL["geometry"]["points"], wallType="brick", thickness_mm="thick", colour="red")
    rep = validate_annotation(human_sheet([bad]))
    msgs = " ".join(rep.errors)
    assert "wallType" in msgs and "thickness_mm" in msgs and "'colour' is not defined" in msgs


def test_missing_required_attributes_need_review_not_guessing():
    rep = validate_annotation(human_sheet([obj("w1", "wall", "polygon", WALL["geometry"]["points"]), obj("r1", "room", "polygon", [[0, 0], [50, 0], [50, 50]], roomType="unknown")]))
    assert rep.ok
    assert any("w1" in r and "wallType" in r for r in rep.needs_review)
    assert any("r1" in r and "roomType" in r for r in rep.needs_review)


def test_confidence_rules():
    model = human_sheet([{**WALL, "confidence": None}], producedBy={"kind": "model", "name": "m"})
    assert any("needs a confidence" in e for e in validate_annotation(model).errors)
    ocr = human_sheet([{**WALL, "confidence": None}], producedBy={"kind": "ocr", "name": "tesseract"})
    assert any("ocr output needs a confidence" in e for e in validate_annotation(ocr).errors)
    ok = human_sheet([{**WALL, "confidence": 0.7}], producedBy={"kind": "model", "name": "m"})
    assert validate_annotation(ok).ok
    human = human_sheet([{**WALL, "confidence": 0.7}])
    assert any("no confidence" in w for w in validate_annotation(human).warnings)


def test_levels_relationships_and_version():
    ann = human_sheet([{**WALL, "level": "L9"}, DOOR], relationships=[{"type": "located_on", "source": "d1", "target": "w404"}], level="basement", taxonomyVersion="0.9.0")
    msgs = " ".join(validate_annotation(ann).errors)
    assert "level 'L9'" in msgs and "unknown object 'w404'" in msgs and "sheet level 'basement'" in msgs and "taxonomyVersion 0.9.0 is not compatible" in msgs


def test_duplicate_ids():
    assert any("duplicate id" in e for e in validate_annotation(human_sheet([WALL, WALL])).errors)


def test_round_trips_through_json():
    ann = human_sheet([WALL, DOOR])
    again = SheetAnnotation.model_validate_json(ann.model_dump_json(by_alias=True))
    assert again == ann and again.model_dump(by_alias=True)["schema"] == "ghx.annotation/1"
