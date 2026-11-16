import copy
import hashlib
import json
import subprocess
import sys

import pytest

from ghai.realworld.coverage_review import ReviewError
from ghai.realworld.coverage_room_screening import screen_pair


def paired_example():
    def item(key, label, x0, y0, x1, y1):
        return {"id": key, "label": label, "geometry": {"type": "box", "points": [[x0, y0], [x1, y1]]}}

    def shell(key, x0, y0, x1, y1):
        return [item(f"{key}-{side}", "wall", *coords) for side, coords in (
            ("top", (x0, y0, x1, y0 + 6)), ("bottom", (x0, y1 - 6, x1, y1)),
            ("left", (x0, y0, x0 + 6, y1)), ("right", (x1 - 6, y0, x1, y1)),
        )]

    classes = ["background", "wall", "door", "window", "room"]
    config = {"classes": classes, "inputSize": 128}
    config_hash = hashlib.sha256(json.dumps(config, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    provenance = {"caseId": "sheet-test", "coordinateFrame": "prepared-sheet-pixels", "sourceHashKind": "original-file",
                  "sourceSha256": "a" * 64, "protocolSha256": "b" * 64, "sourceSize": [480, 320], "preparedSize": [480, 320],
                  "sourceToPrepared": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                  "model": {"kind": "callback", "inputSize": 128, "classes": classes, "config": config, "configSha256": config_hash}}
    crop_objects = [*shell("main", 30, 65, 230, 275), item("main", "room", 37, 72, 222, 267),
                    item("access", "door", 70, 269, 95, 275)]
    full_extra = [*shell("annex", 330, 150, 432, 235), item("annex", "room", 340, 160, 422, 225),
                  item("dimension-blob", "room", 125, 35, 210, 62), item("veranda", "room", 57, 276, 167, 302),
                  item("edge", "room", 320, 1, 450, 60)]
    crop = {"provenance": {**provenance, "arm": "A"}, "recognitionTrace": {"processedBounds": [10, 50, 260, 310]},
            "annotation": {"objects": crop_objects}}
    full = {"provenance": {**provenance, "arm": "C"}, "recognitionTrace": {"processedBounds": [0, 0, 480, 320]},
            "annotation": {"objects": [*copy.deepcopy(crop_objects), *full_extra]}}
    notes = {"schema": "ghai.sheet-notes/1", "coordinateFrame": "exif-oriented-source-pixels",
             "sourceSha256": provenance["sourceSha256"], "sourceSize": [480, 320],
             "regions": [{"id": item["id"], "kind": "dimension", "geometry": copy.deepcopy(item["geometry"])}
                         for item in full_extra if item["label"] == "room"]}
    return crop, full, notes


def test_sheet_screening_protects_enclosed_annex_open_veranda_and_processing_edge():
    crop, full, notes = paired_example()
    original = copy.deepcopy((crop, full, notes))
    result = screen_pair(crop, full, notes)
    assert result["status"] == "available"
    assert {key for key, row in result["rooms"].items() if row["status"] == "screened"} == {"dimension-blob"}
    assert result["rooms"]["annex"]["reason"] == "bounded-room-evidence"
    assert result["rooms"]["veranda"]["reason"] == "possible-access"
    assert result["rooms"]["edge"]["reason"] == "processing-edge"
    assert (crop, full, notes) == original


def test_broken_crop_perimeter_blocks_annotation_assisted_screening():
    crop, full, notes = paired_example()
    crop["annotation"]["objects"].pop(0)
    assert screen_pair(crop, full, notes)["reason"] == "insufficient-paired-structure"


@pytest.mark.parametrize("fault", ["source", "invalid-coordinate"])
def test_screening_rejects_unbound_or_unbounded_annotations(fault):
    crop, full, notes = paired_example()
    if fault == "source":
        notes["sourceSha256"] = "c" * 64
    else:
        notes["regions"][0]["geometry"]["points"][0][0] = 10**400
    with pytest.raises(ReviewError):
        screen_pair(crop, full, notes)


def test_cli_reports_invalid_matching_notes_as_blocked(tmp_path):
    crop, full, notes = paired_example()
    for arm in (crop, full):
        arm["status"] = "conversion-failed"
        arm["annotation"]["image"] = {"width": 480, "height": 320}
        arm["recognitionTrace"].update(schemaVersion="ghai.recognition-trace/1", coordinateFrame="prepared-sheet-pixels",
                                       sourceCoordinateFrame="exif-oriented-source-pixels", preparedSize=[480, 320],
                                       counts={key: 0 for key in ("rawComponents", "afterMorphology", "afterClosure", "extracted", "normalized", "reconstructed")},
                                       candidates=[], omittedCandidates=0, notes=[])
    report = tmp_path / "report.json"
    report.write_text(json.dumps({"schemaVersion": "ghai.coverage-isolation-report/1", "researchOnly": True,
                                  "status": "partial", "cases": [{"caseId": "sheet-test", "kind": "synthetic-regression",
                                                                  "status": "partial", "arms": {"A": crop, "C": full}}]}))
    notes["regions"][0]["geometry"]["points"][0][0] = 10**400
    notes_path = tmp_path / "notes.json"
    notes_path.write_text(json.dumps(notes))
    output = tmp_path / "review.html"
    invocation = subprocess.run([sys.executable, "-m", "ghai.realworld.coverage_review", "--report", str(report),
                                 "--sheet-notes", str(notes_path), "--out", str(output)], capture_output=True, text=True,
                                timeout=15)
    assert invocation.returncode == 2 and not output.exists() and not invocation.stderr
    error = json.loads(invocation.stdout)
    assert error["status"] == "blocked" and "unbounded" in error["error"]
