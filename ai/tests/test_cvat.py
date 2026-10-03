from conftest import SHEETS

from ghai.cvat import convert_cvat_xml, to_cvat_xml
from ghai.taxonomy import UNKNOWN
from ghai.validate import validate_annotation


def test_converts_every_image_and_shape(converted):
    l0, l1 = converted.annotations
    assert (l0.documentId, l0.level, l0.metresPerPixel) == ("demo-0001-L0", "L0", 0.02)
    assert (l1.documentId, l1.level) == ("demo-0001-L1", "L1")
    labels = [o.label for o in l0.objects]
    assert labels.count("wall") == 5 and labels.count("door") == 2 and labels.count("window") == 1
    assert labels.count("room") == 2 and "dimension" in labels and "stair" in labels and "room_label" in labels
    assert l0.producedBy["kind"] == "human" and l0.producedBy["tool"] == "cvat"


def test_unknown_labels_and_unused_shapes_are_reported_not_dropped_silently(converted):
    assert converted.skipped == 2
    assert any("'furniture'" in p for p in converted.problems)
    assert any("<ellipse>" in p for p in converted.problems)


def test_geometry_is_kept_in_image_pixels(converted):
    l0 = converted.annotations[0]
    door = next(o for o in l0.objects if o.label == "door")
    assert door.geometry.type == "box" and door.geometry.points == [[200.0, 150.0], [251.0, 195.0]]
    wall = next(o for o in l0.objects if o.label == "wall")
    assert wall.geometry.points == [[50, 50], [450, 50], [450, 60], [50, 60]]
    dim = next(o for o in l0.objects if o.label == "dimension")
    assert dim.geometry.type == "polyline" and dim.geometry.points == [[50, 30], [450, 30]]


def test_attributes_numbers_and_unknowns(converted):
    objs = {o.id: o for o in converted.annotations[0].objects}
    w1 = objs["wall-1"]
    assert w1.attributes == {"wallType": "exterior", "thickness_mm": 200.0}
    assert objs["wall-4"].attributes["wallType"] == UNKNOWN
    empty_door = objs["door-7"]
    assert empty_door.attributes["doorType"] == UNKNOWN  # empty CVAT value → explicit unknown
    assert objs["wall-2"].attributes.get("thickness_mm") is None  # optional and absent → not invented


def test_converted_annotations_validate(converted):
    for ann in converted.annotations:
        rep = validate_annotation(ann)
        assert rep.ok, rep.errors
    rep0 = validate_annotation(converted.annotations[0])
    assert any("doorType" in r for r in rep0.needs_review)


def test_images_without_metadata_get_ids_from_file_names(cvat_xml):
    conv = convert_cvat_xml(cvat_xml)
    assert conv.annotations[0].houseId == "demo-0001-L0" and conv.annotations[0].metresPerPixel is None


def test_newer_cvat_format_is_flagged(cvat_xml):
    conv = convert_cvat_xml(cvat_xml.replace("<version>1.1</version>", "<version>2.0</version>"), SHEETS)
    assert any("version 2.0" in p for p in conv.problems)


def test_round_trip_to_cvat_and_back(converted):
    xml = to_cvat_xml(converted.annotations, task_name="rt")
    again = convert_cvat_xml(xml, SHEETS)
    assert again.problems == [] and again.skipped == 0
    for a, b in zip(converted.annotations, again.annotations):
        assert [(o.label, o.geometry.type, o.geometry.points) for o in a.objects] == [(o.label, o.geometry.type, o.geometry.points) for o in b.objects]
        assert [o.attributes for o in a.objects] == [o.attributes for o in b.objects]
