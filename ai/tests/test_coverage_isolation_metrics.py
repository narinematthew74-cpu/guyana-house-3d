"""Authored metric oracles: no neural weights, training, or production mutation."""
import copy
import hashlib
import json

import numpy as np
import pytest
from shapely.geometry import Polygon

from conftest import human_sheet, obj
from ghai.realworld.coverage_isolation_metrics import aggregate_cases, evaluate_case, _raster

SOURCE = "a" * 64
PROTOCOL = "b" * 64
CHANNELS = ["background", "wall", "door", "window", "room"]
IDENTITY = np.eye(3).tolist()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def fixture():
    objects = [obj("r1", "room", "polygon", [[20, 20], [80, 20], [80, 80], [20, 80]]),
               obj("r2", "room", "polygon", [[80, 20], [140, 20], [140, 80], [80, 80]]),
               obj("w1", "wall", "polygon", [[10, 8], [150, 8], [150, 12], [10, 12]]),
               obj("d1", "door", "box", [[45, 8], [55, 12]])]
    reference = human_sheet(objects, width=200, height=120, documentId="metrics-L0", metresPerPixel=.1,
                            relationships=[{"type": "located_on", "source": "d1", "target": "w1"}]).model_dump(by_alias=True)
    case = {"caseId": "metrics-case", "familyId": "authored-family", "sheetId": "metrics-L0",
            "kind": "synthetic-regression", "source": {"sha256": SOURCE},
            "scale": {"metresPerPixel": .1, "basis": "confirmed", "coordinateFrame": "prepared-sheet-pixels"},
            "labelEligibility": {label: "complete" for label in ("room", "wall", "door", "window")}}
    config = {"classes": CHANNELS, "inputSize": 128}
    model = {"kind": "oracle", "classes": CHANNELS, "inputSize": 128, "config": config, "configSha256": digest(config)}
    arm = {"caseId": case["caseId"], "arm": "A", "status": "conversion-failed", "annotation": copy.deepcopy(reference),
           "houseModel": None, "metresPerPreparedPixel": .1, "reconstructionFrames": [], "conversionErrors": ["Authored fixture has no house"], "warnings": [],
           "provenance": {"caseId": case["caseId"], "arm": "A", "sourceSha256": SOURCE, "protocolSha256": PROTOCOL,
                          "model": model, "sourceToPrepared": IDENTITY, "sourceSize": [200, 120],
                          "coordinateFrame": "prepared-sheet-pixels", "preparedSize": [200, 120]}}
    return case, reference, arm


def arm_named(arm, name):
    result = copy.deepcopy(arm)
    result["arm"] = result["provenance"]["arm"] = name
    return result


def score(case, reference, arms, **kwargs):
    return evaluate_case(case, reference, arms, source_to_prepared=kwargs.pop("source_to_prepared", IDENTITY),
                         prepared_size=kwargs.pop("prepared_size", [200, 120]), **kwargs)


def rooms(report, arm="A", stage="extraction"):
    return report["arms"][arm][stage]["classes"]["room"]


def test_perfect_instances_empty_verified_class_and_unknown_class_are_distinct():
    case, reference, arm = fixture()
    case["labelEligibility"]["door"] = "unknown"
    del case["labelEligibility"]["wall"]
    report = score(case, reference, {"A": arm})
    assert rooms(report)["instances"]["recall"] == 1
    classes = report["arms"]["A"]["extraction"]["classes"]
    assert classes["door"]["eligible"] is False and classes["door"]["instances"] is None
    assert classes["wall"]["eligible"] is False and classes["wall"]["boundary"] is None
    assert classes["window"]["eligible"] is True
    assert classes["window"]["instances"]["predicted"] == classes["window"]["instances"]["groundTruth"] == 0
    assert classes["window"]["instances"]["recall"] is None


@pytest.mark.parametrize("same_id", [False, True])
def test_duplicate_room_never_becomes_a_second_match_or_disappears(same_id):
    case, reference, arm = fixture()
    duplicate = copy.deepcopy(arm["annotation"]["objects"][0])
    if not same_id: duplicate["id"] = "extra-room"
    arm["annotation"]["objects"].append(duplicate)
    report = score(case, reference, {"A": arm})
    scores = rooms(report)["instances"]
    assert (scores["predicted"], scores["groundTruth"], scores["matched"]) == (3, 2, 2)
    assert scores["precision"] == pytest.approx(2 / 3)
    assert len(scores["falsePositiveIds"]) == 1
    assert report["arms"]["A"]["extraction"]["duplicatePredictionIds"] == (["r1"] if same_id else [])


def test_invalid_prediction_is_a_false_positive_and_invalid_truth_is_unavailable():
    case, reference, arm = fixture()
    arm["annotation"]["objects"][0]["geometry"]["points"] = [[20, 20], [80, 80], [80, 20], [20, 80]]
    report = score(case, reference, {"A": arm})
    assert rooms(report)["instances"]["predicted"] == 2
    assert rooms(report)["instances"]["matched"] == 1
    assert rooms(report)["invalidPredictionIds"] == ["r1"]
    reference["objects"][0]["geometry"] = copy.deepcopy(arm["annotation"]["objects"][0]["geometry"])
    bad = score(case, reference, {"A": arm})
    assert rooms(bad)["eligible"] is False and rooms(bad)["instances"] is None
    assert rooms(bad)["status"] == "invalid-reference"


def test_duplicate_reference_ids_and_missing_annotation_cannot_invent_negative_truth():
    case, reference, arm = fixture()
    reference["objects"][1]["id"] = "r1"
    bad = score(case, reference, {"A": arm})
    assert rooms(bad)["status"] == "invalid-reference"
    assert rooms(bad)["instances"] is None
    missing = score(case, None, {"A": arm})
    assert rooms(missing)["status"] == "missing-reference"
    assert rooms(missing)["instances"] is None


def test_truth_and_predictions_use_actual_source_to_prepared_homography():
    case, reference, arm = fixture()
    matrix = [[.5, 0, 5], [0, .5, 3], [0, 0, 1]]
    arm["provenance"]["sourceToPrepared"] = matrix
    arm["annotation"]["image"].update(width=100, height=60)
    arm["provenance"]["preparedSize"] = [100, 60]
    for record in arm["annotation"]["objects"]:
        record["geometry"]["points"] = [[x * .5 + 5, y * .5 + 3] for x, y in record["geometry"]["points"]]
    report = score(case, reference, {"A": arm}, source_to_prepared=matrix, prepared_size=[100, 60])
    assert rooms(report)["instances"]["recall"] == 1
    assert all(match["iou"] == pytest.approx(1) for match in rooms(report)["instances"]["matches"])
    assert report["arms"]["A"]["extraction"]["classes"]["wall"]["boundary"]["meanDistancePx"] == 0
    arm["provenance"]["sourceToPrepared"] = IDENTITY
    wrong = score(case, reference, {"A": arm}, source_to_prepared=matrix, prepared_size=[100, 60])
    assert rooms(wrong)["instances"] is None
    assert "registration" in wrong["arms"]["A"]["metricError"]


@pytest.mark.parametrize("matrix", [None, [[0, 0, 0], [0, 0, 0], [0, 0, 1]], [[1, 0, 0], [0, float("nan"), 0], [0, 0, 1]]])
def test_unknown_or_invalid_transform_never_defaults_to_identity(matrix):
    case, reference, arm = fixture()
    if matrix is None: del arm["provenance"]["sourceToPrepared"]
    report = evaluate_case(case, reference, {"A": arm}, source_to_prepared=matrix, prepared_size=[200, 120])
    assert report["registrationErrors"]
    assert rooms(report)["instances"] is None


def test_declared_merge_and_split_definitions_detect_real_overlap_errors():
    case, reference, arm = fixture()
    merged = arm_named(arm, "B")
    merged["annotation"]["objects"] = [o for o in merged["annotation"]["objects"] if o["label"] != "room"]
    merged["annotation"]["objects"].append(obj("merged", "room", "polygon", [[20, 20], [140, 20], [140, 80], [20, 80]]))
    split = arm_named(arm, "C")
    split["annotation"]["objects"] = [o for o in split["annotation"]["objects"] if o["id"] != "r1"]
    split["annotation"]["objects"] += [obj("half-a", "room", "polygon", [[20, 20], [50, 20], [50, 80], [20, 80]]), obj("half-b", "room", "polygon", [[50, 20], [80, 20], [80, 80], [50, 80]])]
    report = score(case, reference, {"A": arm, "B": merged, "C": split})
    assert rooms(report, "B")["roomOverlap"]["mergedPredictedRooms"] == 1
    assert rooms(report, "C")["roomOverlap"]["splitReferenceSpaces"] == 1
    paired = aggregate_cases([report])
    assert paired["allCases"]["pairs"]["A-to-B"]["extraction"]["room"]["regressionCaseIds"] == [case["caseId"]]
    assert paired["families"][case["familyId"]]["pairs"]["A-to-C"]["extraction"]["room"]["regressionCaseIds"] == [case["caseId"]]


def house_arm(arm):
    result = copy.deepcopy(arm)
    result.update(status="ok", conversionErrors=[], houseModel={"defaults": {"wallThickness": .4},
        "walls": [{"id": "hw1", "start": [1, 1], "end": [15, 1], "thickness": .4}],
        "rooms": [{"id": "hr1", "polygon": [[2, 2], [8, 2], [8, 8], [2, 8]]}, {"id": "hr2", "polygon": [[8, 2], [14, 2], [14, 8], [8, 8]]}],
        "openings": [{"id": "hd1", "type": "door", "wallId": "hw1", "offset": 4, "width": 1}]},
        reconstructionFrames=[{"documentId": "metrics-L0", "floorId": "ground", "metresPerPixel": .1, "originM": [0, 0]}])
    return result


def test_reconstruction_uses_frozen_origin_scale_and_explicit_support_not_nearest_guess():
    case, reference, arm = fixture()
    arm = house_arm(arm)
    report = score(case, reference, {"A": arm})
    assert rooms(report, stage="reconstruction")["instances"]["recall"] == 1
    doors = report["arms"]["A"]["reconstruction"]["classes"]["door"]
    assert doors["instances"]["recall"] == 1 and doors["support"]["correctSupportingWalls"] == 1
    assert report["arms"]["A"]["reconstruction"]["junctions"]["metrics"] is None
    del reference["relationships"]
    unavailable = score(case, reference, {"A": arm})
    assert unavailable["arms"]["A"]["reconstruction"]["classes"]["door"]["support"] is None
    arm["reconstructionFrames"][0]["originM"] = [2, 0]
    shifted = score(case, reference, {"A": arm})
    assert rooms(shifted, stage="reconstruction")["instances"]["matches"][0]["centreErrorPx"] == pytest.approx(20)


def test_failed_conversion_missing_arm_and_family_regressions_stay_in_denominators():
    case, reference, arm = fixture()
    successful = house_arm(arm)
    first = score(case, reference, {"A": successful, "B": arm_named(successful, "B"), "C": arm_named(successful, "C")})
    second_case = {**case, "caseId": "failed-revision"}
    second_a, second_c = arm_named(successful, "A"), arm_named(arm, "C")
    for result in (second_a, second_c): result["caseId"] = result["provenance"]["caseId"] = second_case["caseId"]
    second = score(second_case, reference, {"A": second_a, "C": second_c})
    summary = aggregate_cases([first, second])
    counts = summary["allCases"]["arms"]["C"]["stages"]["reconstruction"]["room"]
    assert counts["eligibleCaseCount"] == 2 and counts["scoredCaseCount"] == 1
    assert counts["referenceInstanceCount"] == 4 and counts["meanMetrics"] is None
    assert counts["failedOrUnavailableCaseIds"] == [second_case["caseId"]]
    assert summary["allCases"]["arms"]["B"]["missingArmCaseIds"] == [second_case["caseId"]]
    pair = summary["families"][case["familyId"]]["pairs"]["A-to-C"]["reconstruction"]["room"]
    assert pair["plannedCaseCount"] == pair["eligibleCaseCount"] == 2
    assert pair["comparedCaseCount"] == 1 and pair["delta"] is None
    assert pair["incompleteCaseIds"] == [second_case["caseId"]]
    assert rooms(second, "C")["instances"] is not None  # Extraction remains inspectable.
    json.dumps(summary, allow_nan=False)


@pytest.mark.parametrize("fault", ["case", "source", "protocol", "model", "unknown-model", "missing-identity"])
def test_wrong_or_unverified_identity_cannot_be_a_successful_pair(fault):
    case, reference, arm = fixture()
    other = arm_named(arm, "B")
    if fault == "case": other["caseId"] = "wrong-case"
    elif fault == "source": other["provenance"]["sourceSha256"] = "c" * 64
    elif fault == "protocol": other["provenance"]["protocolSha256"] = "c" * 64
    elif fault == "model":
        other["provenance"]["model"]["config"]["inputSize"] = 64
        other["provenance"]["model"]["inputSize"] = 64
        other["provenance"]["model"]["configSha256"] = digest(other["provenance"]["model"]["config"])
    elif fault == "unknown-model": other["provenance"]["model"] = None
    else: other["provenance"] = {}
    report = score(case, reference, {"A": arm, "B": other})
    assert rooms(report, "A")["instances"] is not None
    assert rooms(report, "B")["instances"] is None
    pair = aggregate_cases([report])["allCases"]["pairs"]["A-to-B"]["extraction"]["room"]
    assert pair["eligibleCaseCount"] == 1 and pair["comparedCaseCount"] == 0 and pair["delta"] is None


def test_wall_raster_union_is_order_independent_for_ring_and_internal_partition():
    ring = Polygon([[0, 0], [100, 0], [100, 100], [0, 100]], [[[10, 10], [90, 10], [90, 90], [10, 90]]])
    partition = Polygon([[48, 10], [52, 10], [52, 90], [48, 90]])
    a, _ = _raster([("ring", ring), ("partition", partition)], [120, 120])
    b, _ = _raster([("partition", partition), ("ring", ring)], [120, 120])
    assert np.array_equal(a, b) and a[50, 50]


def test_empty_aggregation_and_duplicate_case_ids_are_explicit():
    empty = aggregate_cases([])
    assert empty["status"] == "empty" and empty["allCases"]["caseCount"] == 0
    assert empty["allCases"]["pairs"]["A-to-B"]["extraction"]["room"]["delta"] is None
    case, reference, arm = fixture()
    report = score(case, reference, {"A": arm})
    with pytest.raises(ValueError, match="Duplicate"):
        aggregate_cases([report, report])


@pytest.mark.parametrize("scale_fault", ["unknown", "wrong-arm-scale", "wrong-frame-scale", "wrong-annotation-scale", "wrong-frame-contract"])
def test_reconstruction_requires_independent_confirmed_scale_but_extraction_does_not(scale_fault):
    case, reference, arm = fixture()
    arm = house_arm(arm)
    if scale_fault == "unknown": case["scale"].update(basis="unknown", metresPerPixel=None)
    elif scale_fault == "wrong-arm-scale": arm["metresPerPreparedPixel"] = .2
    elif scale_fault == "wrong-frame-scale":
        arm["reconstructionFrames"][0]["metresPerPixel"] = .2
        for room in arm["houseModel"]["rooms"]: room["polygon"] = [[2 * x, 2 * y] for x, y in room["polygon"]]
    elif scale_fault == "wrong-annotation-scale": arm["annotation"]["metresPerPixel"] = .2
    else: case["scale"]["coordinateFrame"] = "source-pixels"
    report = score(case, reference, {"A": arm})
    assert rooms(report)["instances"]["recall"] == 1
    assert rooms(report, stage="reconstruction")["instances"] is None
    assert "scale" in report["arms"]["A"]["metricError"] or "anchor" in report["arms"]["A"]["metricError"]


def test_reconstructed_wall_boundary_includes_actual_opening_cuts():
    case, reference, arm = fixture()
    arm = house_arm(arm)
    reference["relationships"] = []
    reference["objects"] = [o for o in reference["objects"] if o["label"] != "wall"]
    reference["objects"] += [obj("wall-left", "wall", "polygon", [[10, 8], [45, 8], [45, 12], [10, 12]]),
                             obj("wall-right", "wall", "polygon", [[55, 8], [150, 8], [150, 12], [55, 12]])]
    report = score(case, reference, {"A": arm})
    wall = report["arms"]["A"]["reconstruction"]["classes"]["wall"]
    assert wall["boundary"]["extraRasterPixels"] == wall["boundary"]["missingRasterPixels"] == 0
    assert wall["boundary"]["meanDistancePx"] == 0


def test_blocked_declared_complete_case_cannot_leave_complete_cohort_gain():
    case, reference, arm = fixture()
    complete = score(case, reference, {"A": arm, "B": arm_named(arm, "B"), "C": arm_named(arm, "C")})
    blocked_case = {**case, "caseId": "unprocessed-case"}
    blocked = evaluate_case(blocked_case, None, {})
    summary = aggregate_cases([complete, blocked])
    arm_summary = summary["allCases"]["arms"]["A"]["stages"]["extraction"]["room"]
    assert summary["allCases"]["caseCount"] == 2
    assert arm_summary["declaredCompleteCaseCount"] == 2 and arm_summary["eligibleCaseCount"] == 1
    assert arm_summary["referenceCountStatus"] == "partial-unavailable" and arm_summary["meanMetrics"] is None
    paired = summary["allCases"]["pairs"]["A-to-B"]["extraction"]["room"]
    assert paired["delta"] is None and paired["incompleteCaseIds"] == [blocked_case["caseId"]]


def test_empty_verified_class_penalizes_a_false_aperture_without_inventing_recall():
    case, reference, arm = fixture()
    arm["annotation"]["objects"].append(obj("false-window", "window", "box", [[90, 8], [100, 12]]))
    report = score(case, reference, {"A": arm})
    window = report["arms"]["A"]["extraction"]["classes"]["window"]["instances"]
    assert window["groundTruth"] == 0 and window["predicted"] == 1
    assert window["precision"] == window["f1"] == 0 and window["recall"] is None


def test_reference_outside_its_source_frame_is_invalid_not_empty():
    case, reference, arm = fixture()
    reference["objects"][0]["geometry"]["points"][0] = [-1, 20]
    report = score(case, reference, {"A": arm})
    assert rooms(report)["status"] == "invalid-reference" and rooms(report)["instances"] is None


def test_protocol_anchor_is_deterministic_when_input_dictionary_order_changes():
    case, reference, arm = fixture()
    other = arm_named(arm, "B");other["provenance"]["protocolSha256"] = "c" * 64
    first = score(case, reference, {"A": arm, "B": other})
    second = score(case, reference, {"B": other, "A": arm})
    assert first == second


def test_real_e0_replay_contract_scores_against_independently_authored_room_truth():
    from ghai.realworld.coverage_isolation_replay import replay_arm
    mask = np.zeros((120, 180), np.uint8)
    mask[5:110, 5:10] = mask[5:110, 115:120] = 1
    mask[5:10, 5:120] = mask[105:110, 5:120] = 1
    mask[10:105, 10:115] = 4
    case, _, template = fixture()
    case.update(caseId="e0-metric-integration", sheetId="e0-metric-integration-L0")
    case["scale"]["metresPerPixel"] = .05
    case["labelEligibility"]["wall"] = "unknown"
    reference = human_sheet([obj("authored-room", "room", "polygon", [[10, 10], [115, 10], [115, 105], [10, 105]])],
                            documentId=case["sheetId"], width=180, height=120, metresPerPixel=.05).model_dump(by_alias=True)
    metadata = copy.deepcopy(template["provenance"])
    preprocessing = {"name": "authored-oracle-control"}
    metadata.update(schemaVersion="ghai.coverage-arm/1", caseId=case["caseId"], arm="A", preparedSize=[180, 120], sourceSize=[180, 120],
                    documentId=case["sheetId"], workResizeFactor=1., processedBounds=[0, 0, 180, 120],
                    preprocessing=preprocessing, preprocessingSha256=digest(preprocessing))
    evidence = {"arm": "A", "workProbabilities": np.eye(5, dtype=np.float32)[mask], "workGray": np.where(mask == 1, 0, 255).astype(np.uint8),
                "workToPrepared": np.eye(3, dtype=np.float64), "preparedSize": [180, 120], "coverage": np.ones((120, 180), np.uint16),
                "metresPerPreparedPixel": .05, "metadata": metadata}
    result = replay_arm(evidence, now="2026-11-09T00:00:00Z")
    assert result["status"] == "ok", result["failures"]
    report = score(case, reference, {"A": result}, prepared_size=[180, 120])
    assert rooms(report)["instances"]["matched"] == 1
    assert rooms(report, stage="reconstruction")["instances"]["matched"] == 1
    assert report["kind"] == "synthetic-regression"


def test_valid_wall_centreline_without_verified_width_has_unavailable_boundary():
    case, reference, arm = fixture()
    wall = next(record for record in reference["objects"] if record["label"] == "wall")
    wall["geometry"] = {"type": "polyline", "points": [[10, 10], [150, 10]]}
    report = score(case, reference, {"A": arm})
    result = report["arms"]["A"]["extraction"]["classes"]["wall"]
    assert result["status"] == "unavailable-reference-geometry" and result["boundary"] is None
    assert rooms(report)["instances"]["recall"] == 1
