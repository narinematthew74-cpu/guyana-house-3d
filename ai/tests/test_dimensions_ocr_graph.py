"""OCR / dimension foundation and the architectural relationship graph."""

import pytest
from conftest import NOW, human_sheet, obj

from ghai.dimensions import classify_text, metres_per_pixel, parse_length, parse_scale, room_type_from_name
from ghai.graph import EXTERIOR, Graph
from ghai.normalize import normalize
from ghai.ocr import ocr_to_annotation, run_ocr
from ghai.schemas import OcrResult
from ghai.validate import validate_annotation


@pytest.mark.parametrize(
    "text,value,unit,metres,how",
    [
        ("10'-6\"", 10.5, "ft", 3.2004, "parsed"),
        ("12'-0\"", 12.0, "ft", 3.6576, "parsed"),
        ("10' 6\"", 10.5, "ft", 3.2004, "parsed"),
        ("10ft 6in", 10.5, "ft", 3.2004, "parsed"),
        ("8′-4″", 8 + 4 / 12, "ft", 2.54, "parsed"),
        ('6"', 6.0, "in", 0.1524, "parsed"),
        ("3600mm", 3600.0, "mm", 3.6, "parsed"),
        ("3.6 m", 3.6, "m", 3.6, "parsed"),
        ("360 cm", 360.0, "cm", 3.6, "parsed"),
        ("3,600", 3600.0, None, None, "no_unit"),
        ("3600", 3600.0, None, None, "no_unit"),
        ("12'-13\"", None, None, None, "unparsed"),
        ("KITCHEN", None, None, None, "unparsed"),
    ],
)
def test_parse_length(text, value, unit, metres, how):
    ln = parse_length(text)
    assert ln.parse == how and ln.unit == unit
    assert ln.value == pytest.approx(value) if value is not None else ln.value is None
    assert ln.metres == pytest.approx(metres, abs=1e-4) if metres is not None else ln.metres is None


def test_bare_numbers_only_get_a_unit_the_sheet_states():
    assert parse_length("3600").metres is None
    ln = parse_length("3600", default_unit="mm")
    assert ln.metres == 3.6 and ln.parse == "unit_from_sheet"


def test_scales():
    assert parse_scale("SCALE 1:100") == 100 and parse_scale("1:50") == 50
    assert parse_scale('1/4" = 1\'-0"') == 48 and parse_scale("1/8in=1ft") == 96
    assert parse_scale("10/12") is None and parse_scale("BEDROOM") is None
    assert metres_per_pixel(100, 300) == pytest.approx(100 * 0.0254 / 300)


def test_text_classification():
    assert classify_text("BEDROOM 2")[0] == "room_label" and room_type_from_name("MASTER BED") == "bedroom"
    assert classify_text("W.C.")[1]["roomType"] == "toilet"
    assert classify_text("VERANDAH")[1]["roomType"] == "gallery_veranda"
    assert classify_text("12'-0\"")[0] == "dimension"
    assert classify_text("SCALE 1:100") == ("scale", {"ratio": 100})
    assert classify_text("GROUND FLOOR PLAN") == ("title", {"level": "L0"})
    assert classify_text("FIRST FLOOR")[1]["level"] == "L1"
    assert room_type_from_name("Room 4") is None  # never guessed


def _dim_plan(**attrs):
    line = obj("dim1", "dimension", "polyline", [[50, 30], [450, 30]], **attrs)
    return normalize([human_sheet([line])], now=NOW).dimensions[0]


def test_dimension_values_in_the_plan():
    d = _dim_plan(value=10.5, unit="ft", value_text="10'-6\"")
    assert (d.value, d.unit, d.parse) == (10.5, "ft", "parsed") and d.valueM == pytest.approx(3.2004)
    d = _dim_plan(value_mm=8000)  # taxonomy 1.0 annotations still read
    assert (d.unit, d.valueM, d.parse) == ("mm", 8.0, "annotated_mm")
    d = _dim_plan(value_text="3600")
    assert d.valueM is None and d.parse == "no_unit"  # not silently assumed to be mm
    d = _dim_plan(value_text="12'-0\"")
    assert d.valueM == pytest.approx(3.6576) and d.textSource == "annotation"


def test_dimension_text_is_linked_to_its_line_and_gives_the_scale():
    line = obj("dim1", "dimension", "polyline", [[50, 30], [450, 30]])
    text = obj("t1", "text", "box", [[230, 10], [270, 25]], content="26'-3\"")
    far = obj("t2", "text", "box", [[230, 300], [270, 315]], content="9'-0\"")
    ocr = human_sheet([line, text, far], metresPerPixel=None)
    p = normalize([ocr], now=NOW)
    d = p.dimensions[0]
    assert d.valueText == "26'-3\"" and d.valueM == pytest.approx(26.25 * 0.3048)
    assert ("t-0001-L0:t1", "t-0001-L0:dim1") in {(r.source, r.target) for r in p.relationships if r.type == "dimension_measures"}
    s = p.sheets[0].scale
    assert s.status == "estimated" and s.metresPerPixel == pytest.approx(26.25 * 0.3048 / 400)
    assert any("estimated from dimensions" in w for w in p.warnings)


class FakeEngine:
    name = "fake"

    def version(self):
        return "0"

    def read(self, image):
        return [([100, 100, 180, 120], "BEDROOM", 0.93), ([200, 40, 260, 55], "12'-0\"", 0.88), ([10, 380, 200, 395], "GROUND FLOOR PLAN", 0.9),
                ([400, 380, 480, 395], "SCALE 1:100", 0.8), ([300, 300, 310, 310], "~", 0.2)]


def test_ocr_to_reviewable_annotation():
    Image = pytest.importorskip("PIL.Image")
    img = Image.new("L", (500, 400), 255)
    res = run_ocr(img, "HP-000001", "HP-000001-D01", "x.png", FakeEngine())
    assert isinstance(res, OcrResult) and [b.classification for b in res.blocks] == ["room_label", "dimension", "title", "scale", "unknown"]
    ann = ocr_to_annotation(res, min_confidence=0.5)
    assert ann.producedBy["kind"] == "ocr" and all(o.confidence is not None for o in ann.objects)
    assert sorted(o.label for o in ann.objects) == ["drawing_title", "room_label", "scale_indicator", "text"]
    assert validate_annotation(ann).ok


def test_tesseract_reads_a_rendered_plan_label():
    if not __import__("shutil").which("tesseract"):
        pytest.skip("tesseract not installed (optional)")
    pytest.importorskip("PIL")
    from PIL import Image, ImageDraw, ImageFont

    from ghai.ocr import TesseractEngine

    img = Image.new("L", (900, 500), 255)
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=40)
    d.text((80, 80), "KITCHEN", fill=0, font=font)
    d.text((80, 300), "12'-0\"", fill=0, font=font)
    res = run_ocr(img, "HP-000001", "HP-000001-D01", "x.png", TesseractEngine())
    texts = {b.text.upper(): b.classification for b in res.blocks}
    assert texts.get("KITCHEN") == "room_label"


# --- relationship graph ---------------------------------------------------------------------------


def test_graph_on_the_two_storey_fixture(plan):
    g = Graph(plan)
    bed, gallery, up = "demo-0001-L0:room-9", "demo-0001-L0:room-10", "demo-0001-L1:room-6"
    assert g.walls_of(bed) == ["demo-0001-L0:wall-1", "demo-0001-L0:wall-2", "demo-0001-L0:wall-3", "demo-0001-L0:wall-5"]
    assert g.openings_of(bed) == ["demo-0001-L0:door-6", "demo-0001-L0:window-8"]  # room CONTAINS door/window
    assert g.neighbours(bed) == [(gallery, "demo-0001-L0:door-6")]  # door CONNECTS the two rooms
    assert (EXTERIOR, "demo-0001-L0:door-7") in g.neighbours(gallery)
    assert g.wall_of("demo-0001-L0:window-8") == "demo-0001-L0:wall-1"  # window LOCATED_ON wall
    assert g.rooms_on("L0") == sorted([bed, gallery]) and g.rooms_on("L1") == [up]  # room BELONGS_TO level
    assert g.stair_levels("demo-0001-L0:stair-13") == ["L0", "L1"]  # stair CONNECTS level 0 and 1
    assert all(r.origin == "derived" for r in plan.relationships if r.type in ("bounds", "contains", "connects", "located_on"))


def test_graph_on_synthetic_plans_every_door_connects_something():
    pytest.importorskip("PIL")
    from ghai.synthetic import synthetic_sheet

    for seed in (3, 7, 11):
        _, ann, _ = synthetic_sheet(seed)
        p = normalize([ann])
        g = Graph(p)
        via = {r.via for r in p.relationships if r.type == "connects"}
        assert {d.id for d in p.doors} <= via
        assert all(g.walls_of(r.id) for r in p.rooms)
