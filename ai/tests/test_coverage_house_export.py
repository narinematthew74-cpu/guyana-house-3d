"""Exercise saved-report to project export with existing conversion fixtures."""
from __future__ import annotations

import copy
import hashlib
import json

import pytest

from ghai.benchmark.manifest import canonical
from ghai.realworld import coverage_house_export as export
from ghai.to_house import validate_house


@pytest.fixture
def inputs(tmp_path, converted):
    annotation = converted.annotations[0].model_dump(mode="json", by_alias=True)
    source_hash = "a" * 64
    annotation["image"].update(file=r"C:\private\drawings\plan.png", sha256=source_hash)
    annotation["metresPerPixel"] = None
    annotation["producedBy"] = {"kind": "model", "name": "test fixture"}
    for obj in annotation["objects"]:
        obj["confidence"] = .9
    size = [annotation["image"]["width"], annotation["image"]["height"]]
    classes = ["background", "wall", "door", "window", "room"]
    protocol = {"inputSize": 512, "classes": classes}
    protocol_sha = canonical(protocol)
    case_id = annotation["houseId"]
    arm = {"schemaVersion": "ghai.coverage-e0-replay/1", "engine": "E0", "arm": "A", "caseId": case_id,
           "status": "conversion-failed", "annotation": annotation,
           "provenance": {"arm": "A", "caseId": case_id, "sourceSha256": source_hash, "sourceHashKind": "original-file",
                          "coordinateFrame": "prepared-sheet-pixels", "sourceSize": size, "preparedSize": size,
                          "sourceToPrepared": [[1, 0, 0], [0, 1, 0], [0, 0, 1]], "protocolSha256": protocol_sha,
                          "model": {"kind": "callback", "classes": classes, "inputSize": 512,
                                    "config": protocol, "configSha256": protocol_sha}}}
    manifest_case = {"caseId": case_id, "sheetId": annotation["documentId"], "floorId": "ground",
                     "source": {"sha256": source_hash}, "permissions": {"evaluation": "granted"}}
    report = {"schemaVersion": "ghai.coverage-isolation-report/1", "researchOnly": True, "mode": "model",
              "status": "partial", "protocol": protocol, "protocolSha256": protocol_sha,
              "intake": {"cases": [manifest_case]}, "cases": [{"caseId": case_id, "familyId": "fixture-family",
                "kind": "genuine", "status": "completed-with-failures", "arms": {"A": arm}}]}
    anchors = {"schema": export.ANCHOR_SCHEMA, "coordinateFrame": export.SOURCE_FRAME, "geometryBasis": "undistorted-sheet",
               "caseId": case_id, "sourceSha256": source_hash, "sourceSize": size,
               "dimensions": [{"length": "8m", "endpoints": [[10, 10], [410, 10]]},
                              {"length": "6000mm", "endpoints": [[10, 10], [10, 310]]}]}
    return report, anchors


def write_inputs(tmp_path, report, anchors):
    report_path, anchors_path = tmp_path / "coverage.json", tmp_path / "anchors.json"
    report_path.write_text(json.dumps(report), encoding="utf-8")
    anchors_path.write_text(json.dumps(anchors), encoding="utf-8")
    return report_path, anchors_path


def test_exports_recognized_geometry_at_declared_scale_with_safe_provenance(tmp_path, inputs):
    report_path, anchors_path = write_inputs(tmp_path, *inputs)
    before = [path.read_bytes() for path in (report_path, anchors_path)]
    destination = tmp_path / "draft.project.json"
    document = export.export_project(report_path, anchors_path, destination, synthetic_regression=True)
    project = document["project"]
    house, evidence = project["house"], project["coverageExport"]
    assert validate_house(house) == [] and house["source"]["metresPerUnit"] == .02
    assert (len(house["walls"]), len(house["openings"]), len(house["rooms"])) == (5, 3, 2)
    assert document["kind"] == "guyana-house-3d/project" and document["projectSchemaVersion"] == 2
    assert house["source"]["fileName"] == "plan.png"
    assert evidence["arm"] == "A" and evidence["savedKind"] == "genuine" and evidence["kind"] == "synthetic-regression"
    assert evidence["scaleSpread"] == 0 and evidence["metresPerPreparedPixel"] == .02 and evidence["assumptions"]
    assert [evidence[name] for name in ("reportSha256", "anchorsSha256")] == [hashlib.sha256(raw).hexdigest() for raw in before]
    assert [path.read_bytes() for path in (report_path, anchors_path)] == before
    assert json.loads(destination.read_bytes()) == document and "private" not in destination.read_text()
    with pytest.raises(ValueError, match="new .project.json"):
        export.export_project(report_path, anchors_path, destination)
    assert json.loads(destination.read_bytes()) == document


def test_explicit_full_arm_and_uniform_registration_map_anchors(tmp_path, inputs):
    report, anchors = inputs
    crop = report["cases"][0]["arms"]["A"]
    crop["provenance"]["sourceSize"] = [1000, 800]
    crop["provenance"]["sourceToPrepared"] = [[.5, 0, 0], [0, .5, 0], [0, 0, 1]]
    target = copy.deepcopy(crop)
    target["arm"] = target["provenance"]["arm"] = "C"
    report["cases"][0]["arms"]["C"] = target
    anchors["sourceSize"] = [1000, 800]
    anchors["dimensions"][0]["endpoints"] = [[20, 20], [820, 20]]
    anchors["dimensions"][1]["endpoints"] = [[20, 20], [20, 620]]
    document = export.build_project(*write_inputs(tmp_path, report, anchors), arm="C")
    receipt = document["project"]["coverageExport"]
    assert receipt["arm"] == "C" and receipt["metresPerPreparedPixel"] == .02
    assert receipt["dimensions"][0]["preparedEndpoints"] == [[10, 10], [410, 10]]


@pytest.mark.parametrize("fault, reason", [
    ("projective", "uniform source-to-prepared scale"), ("stretched", "uniform source-to-prepared scale"),
    ("rectified", "perspective rectification"), ("source", "match the saved source"),
    ("protocol", "protocol does not match"), ("dimension-bare", "explicit unit"),
    ("dimension-conflict", "inconsistent scales"), ("endpoints", "inside the declared drawing"),
    ("preview", "original raw coverage report"), ("rights", "permitted"),
    ("missing-arm", "raw E0 replay"), ("annotation-source", "annotation does not match"),
])
def test_missing_or_inconsistent_evidence_blocks_export_without_artifact(tmp_path, inputs, fault, reason, capsys):
    report, anchors = inputs
    arm = report["cases"][0]["arms"].get("A")
    if fault == "projective":
        arm["provenance"]["sourceToPrepared"][2][0] = .0001
    elif fault == "stretched":
        arm["provenance"]["sourceToPrepared"][0][0] = 1.2
    elif fault == "rectified":
        arm["provenance"]["rect"] = {"aspectFrom": "edge lengths"}
    elif fault == "source":
        anchors["sourceSha256"] = "b" * 64
    elif fault == "protocol":
        report["protocol"]["inputSize"] = 2048
    elif fault == "dimension-bare":
        anchors["dimensions"][0]["length"] = "36"
    elif fault == "dimension-conflict":
        anchors["dimensions"][0]["length"] = "36ft"
    elif fault == "endpoints":
        anchors["dimensions"][1]["endpoints"][1][1] = 700
    elif fault == "preview":
        report["roomRecoveryPreview"] = {}
    elif fault == "rights":
        report["intake"]["cases"][0]["permissions"]["evaluation"] = "denied"
    elif fault == "annotation-source":
        arm["annotation"]["image"]["sha256"] = "c" * 64
    report_path, anchors_path = write_inputs(tmp_path, report, anchors)
    output = tmp_path / "blocked.project.json"
    argv = ["--report", str(report_path), "--anchors", str(anchors_path), "--out", str(output)]
    if fault == "missing-arm":
        argv.extend(["--arm", "B"])
    assert export.main(argv) == 2 and not output.exists()
    assert reason in capsys.readouterr().out
