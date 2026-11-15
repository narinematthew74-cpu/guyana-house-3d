import copy
import json

from ghai.realworld.coverage_review import generate_review
from ghai.realworld.coverage_room_exterior import analyze_arm


def object_box(identity, label, x0, y0, x1, y1):
    return {"id": identity, "label": label, "geometry": {"type": "box", "points": [[x0, y0], [x1, y1]]}}


def shell(identity, x0, y0, x1, y1):
    return [object_box(f"{identity}-{name}", "wall", *bounds) for name, bounds in (
        ("top", (x0, y0, x1, y0 + 6)), ("bottom", (x0, y1 - 6, x1, y1)),
        ("left", (x0, y0, x0 + 6, y1)), ("right", (x1 - 6, y0, x1, y1)),
    )]


def saved_arm():
    objects = [*shell("main", 20, 40, 210, 240), *shell("annex", 350, 150, 450, 225),
               # A partly observed extension with walls 8 px from the candidate.
               object_box("wing-top", "wall", 210, 80, 312, 86),
               object_box("wing-bottom", "wall", 210, 174, 312, 180),
               object_box("main", "room", 28, 48, 202, 232),
               object_box("annex", "room", 360, 159, 442, 217),
               object_box("open-wing", "room", 225, 94, 305, 166),
               object_box("legend", "room", 355, 40, 425, 80),
               object_box("image-edge", "room", 469, 245, 477, 275)]
    return {"status": "conversion-failed", "provenance": {"preparedSize": [480, 320]},
            "annotation": {"image": {"width": 480, "height": 320}, "objects": objects},
            "recognitionTrace": {"processedBounds": [0, 0, 480, 320]}}


def test_flags_detached_clutter_but_preserves_annex_and_abstains_for_open_wing_and_edge():
    arm = saved_arm()
    before = copy.deepcopy(arm)
    support = analyze_arm(arm)
    assert arm == before
    assert support["status"] == "available" and support["boundedInteriors"] == 2
    rooms = support["rooms"]
    assert {key for key, room in rooms.items() if room["status"] == "flagged"} == {"legend"}
    assert rooms["main"]["status"] == rooms["annex"]["status"] == "enclosed"
    assert rooms["open-wing"]["reason"] == "near-wall-evidence"
    assert rooms["image-edge"]["reason"] == "processing-edge"


def test_open_main_perimeter_cannot_be_certified_by_small_detached_annex():
    arm = saved_arm()
    arm["annotation"]["objects"] = [obj for obj in arm["annotation"]["objects"] if obj["id"] != "main-top"]
    support = analyze_arm(arm)
    assert support["boundedInteriors"] == 1 and support["status"] == "uncertain"
    assert support["rooms"]["main"]["reason"] == "incomplete-enclosure-evidence"
    assert support["rooms"]["annex"]["status"] == "enclosed"
    assert not any(room["status"] == "flagged" for room in support["rooms"].values())


def test_opt_in_offline_review_embeds_support_separately_from_saved_detections(tmp_path):
    arm = saved_arm()
    arm["provenance"].update(sourceHashKind="original-file", sourceSha256="a" * 64, sourceSize=[480, 320],
                             sourceToPrepared=[[1, 0, 0], [0, 1, 0], [0, 0, 1]])
    trace = arm["recognitionTrace"]
    trace.update(schemaVersion="ghai.recognition-trace/1", coordinateFrame="prepared-sheet-pixels",
                 sourceCoordinateFrame="exif-oriented-source-pixels", preparedSize=[480, 320],
                 counts={key: 0 for key in ("rawComponents", "afterMorphology", "afterClosure", "extracted", "normalized", "reconstructed")},
                 candidates=[], omittedCandidates=0, notes=[])
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"schemaVersion": "ghai.coverage-isolation-report/1", "researchOnly": True,
                                  "status": "partial", "cases": [{"caseId": "authored", "kind": "synthetic-regression",
                                                                  "status": "partial", "arms": {"A": arm}}]}))
    original = report.read_bytes()
    for enabled in (False, True):
        html_path = tmp_path / f"review-{enabled}.html"
        generate_review(report, html_path, room_support=enabled)
        encoded = html_path.read_text().split('id="evidence-data" type="application/json">', 1)[1].split("</script>", 1)[0]
        result = json.loads(encoded)["cases"][0]["arms"]["A"]
        assert len(result["objects"]) == len(arm["annotation"]["objects"])
        assert ("roomSupport" in result) is enabled
        if enabled:
            assert result["roomSupport"]["rooms"]["legend"]["status"] == "flagged"
    assert report.read_bytes() == original
