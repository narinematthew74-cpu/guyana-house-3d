"""Production-side explanations using fixed evidence; no neural weights or research data."""
import copy
import json
from pathlib import Path

import numpy as np
import pytest

from conftest import NOW, human_sheet, obj
from ghai.normalize import normalize
from ghai.recognition_trace import (MAX_BYTES, MAX_CANDIDATES, build_trace, extraction_trace,
                                    record_candidate, record_removed_components, retarget_trace, validate_trace)
from ghai.to_house import to_house


def annotated_rooms(mpp=.02):
    return human_sheet([
        obj("large", "room", "polygon", [[10, 10], [110, 10], [110, 110], [10, 110]], roomType="unknown"),
        obj("small1", "room", "polygon", [[120, 10], [140, 10], [140, 30], [120, 30]], roomType="unknown"),
        obj("small2", "room", "polygon", [[150, 10], [170, 10], [170, 30], [150, 30]], roomType="unknown"),
        obj("wall", "wall", "polygon", [[5, 5], [180, 5], [180, 10], [5, 10]], wallType="exterior"),
    ], level="L0", metresPerPixel=mpp)


def annotation_trace(ann):
    trace = extraction_trace()
    trace.update(rawComponents=3, afterMorphology=3, afterClosure=3)
    for i, room in enumerate((o for o in ann.objects if o.label == "room"), 1):
        points = room.geometry.points
        xs, ys = zip(*points)
        record_candidate(trace, i, [min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)],
                         stage="extraction", reason="extracted", points=points, source_object_id=room.id)
    return trace


def make_trace(*, meta=None, ann=None, reconstructed=True):
    ann = ann or annotated_rooms()
    plan = normalize([ann], now=NOW)
    decisions = []
    house = to_house(plan, now=NOW, room_trace=decisions) if reconstructed else None
    metadata = {"cx": 0, "cy": 0, "f": 1., "sourceSize": [500, 400], "sourceToPrepared": np.eye(3).tolist()}
    metadata.update(meta or {})
    trace = build_trace(annotation_trace(ann), ann, plan, decisions, meta=metadata,
                        prepared_shape=(400, 500), crop_shape=(400, 500),
                        reconstructed_count=None if house is None else len(house.house["rooms"]))
    return trace, ann, plan, decisions


def test_extraction_diagnostics_do_not_change_any_annotation_or_input():
    from ghai.nn.extract import extract, one_hot

    mask = np.zeros((120, 180), np.uint8)
    mask[5:110, 5:10] = mask[5:110, 115:120] = 1
    mask[5:10, 5:120] = mask[105:110, 5:120] = 1
    mask[15:95, 15:105] = 4
    mask[50:57, 140:147] = 4  # Survives morphology, below existing thickness-dependent area limit.
    mask[90:92, 150:152] = 4  # Entirely removed by existing 3x3 opening.
    probabilities = one_hot(mask)
    before = probabilities.copy()
    kwargs = dict(house_id="fixed", document_id="fixed-L0", image_file="fixed.png", metres_per_pixel=.05)
    baseline = extract(probabilities, **kwargs)
    trace = extraction_trace()
    actual = extract(probabilities, **kwargs, diagnostics=trace)

    assert actual.model_dump() == baseline.model_dump()
    assert np.array_equal(probabilities, before)
    assert trace["rawComponents"] == 3
    assert trace["afterMorphology"] == trace["afterClosure"] == 2
    assert {c["reason"] for c in trace["candidates"]} == {"removed-by-morphology", "below-extraction-area-limit", "extracted"}
    assert next(c for c in trace["candidates"] if c["reason"] == "extracted")["geometryBasis"] == "extracted-polygon"


def test_completely_removed_closure_component_has_an_explicit_envelope():
    before = np.zeros((20, 30), np.uint8)
    before[2:8, 3:11] = before[12:18, 20:28] = 1
    after = before.copy()
    after[12:18, 20:28] = 0
    trace = extraction_trace()
    record_removed_components(trace, before, after, "closure")
    assert trace["afterMorphology"] == 2
    (candidate,) = trace["candidates"]
    assert candidate["reason"] == "removed-by-wall-or-opening-closure"
    assert candidate["geometryBasis"] == "component-envelope"
    assert candidate["geometry"]["points"] == [[20, 12], [28, 12], [28, 18], [20, 18]]


def test_many_removed_components_count_omissions_without_recording_each_one():
    before = np.zeros((40, 40), np.uint8)
    before[::2, ::2] = 1
    trace = extraction_trace()
    record_removed_components(trace, before, np.zeros_like(before), "morphology")
    assert trace["rawComponents"] == 400
    assert len(trace["candidates"]) == MAX_CANDIDATES
    assert trace["omittedCandidates"] == 400 - MAX_CANDIDATES


def test_three_to_one_loss_is_explained_without_changing_house_or_review_bindings():
    ann = annotated_rooms()
    plan = normalize([ann], now=NOW)
    baseline = to_house(plan, now=NOW)
    decisions = []
    actual = to_house(plan, now=NOW, room_trace=decisions)
    assert actual == baseline
    trace, _, _, _ = make_trace()
    assert trace["counts"] == {"rawComponents": 3, "afterMorphology": 3, "afterClosure": 3, "extracted": 3, "normalized": 3, "reconstructed": 1}
    assert [c["sourceObjectId"] for c in trace["candidates"] if c["reason"] == "below-reconstruction-area-limit"] == ["small1", "small2"]
    assert next(c for c in trace["candidates"] if c["status"] == "retained")["houseRoomIds"] == [actual.house["rooms"][0]["id"]]
    assert ann.objects[0].geometry.points == [[10, 10], [110, 10], [110, 110], [10, 110]]


def test_no_scale_marks_reconstruction_unavailable_instead_of_zero_rooms():
    trace, _, _, _ = make_trace(ann=annotated_rooms(None), reconstructed=False)
    assert trace["counts"]["reconstructed"] is None
    assert all(c["status"] == "unresolved" and c["reason"] == "reconstruction-unavailable" for c in trace["candidates"])


def test_processed_crop_and_candidate_coordinates_are_prepared_sheet_pixels():
    ann = annotated_rooms()
    plan = normalize([ann], now=NOW)
    raw = extraction_trace()
    record_candidate(raw, 1, [2, 3, 4, 5], stage="extraction", reason="below-extraction-area-limit")
    trace = build_trace(raw, ann, plan, [], meta={"cx": 20, "cy": 30, "f": .5,
                        "sourceSize": [500, 400], "sourceToPrepared": np.eye(3).tolist()},
                        prepared_shape=(400, 500), crop_shape=(80, 120), reconstructed_count=None)
    assert trace["processedBounds"] == [20, 30, 140, 110]
    assert trace["candidates"][0]["geometry"]["points"] == [[24, 36], [32, 36], [32, 46], [24, 46]]
    assert trace["sourceAreaFraction"] == .048
    assert trace["processedSourcePolygon"] == [[20, 30], [140, 30], [140, 110], [20, 110]]


def test_resize_rounding_cannot_put_diagnostic_envelopes_outside_prepared_image():
    ann = annotated_rooms()
    raw = extraction_trace()
    record_candidate(raw, 1, [268, 5, 1, 1], stage="extraction", reason="below-extraction-area-limit")
    trace = build_trace(raw, ann, normalize([ann], now=NOW), [], meta={"cx": 0, "cy": 0, "f": .8},
                        prepared_shape=(1000, 336), crop_shape=(1000, 336), reconstructed_count=None)
    assert trace["candidates"][0]["geometry"]["points"] == [[335, 6.2], [336, 6.2], [336, 7.5], [335, 7.5]]
    validate_trace(trace)


def test_exact_rotation_transform_round_trips_and_clips_source_footprint():
    trace, _, _, _ = make_trace(meta={"sourceSize": [400, 500],
                                     "sourceToPrepared": [[0., -1., 500.], [1., 0., 0.], [0., 0., 1.]]})
    assert trace["sourceAreaFraction"] == 1
    assert all(0 <= point[0] <= 400 and 0 <= point[1] <= 500 for point in trace["processedSourcePolygon"])


def test_clipped_source_polygon_has_no_duplicate_endpoint_or_adjacent_vertices():
    from ghai.recognition_trace import _clip_to_image

    polygon = _clip_to_image([[-1, 0], [0, 0], [1, 1], [0, 1]], 1, 1)
    assert len(polygon) == 3
    assert polygon[0] != polygon[-1]
    assert all(a != b for a, b in zip(polygon, polygon[1:]))


def test_preprocessing_reports_the_actual_used_affine_matrix():
    import cv2
    from ghai.nn.infer import deskew

    image = np.full((600, 800), 255, np.uint8)
    for y in range(100, 501, 100):
        cv2.line(image, (100, y), (700, y), 0, 5)
    original_matrix = cv2.getRotationMatrix2D((400, 300), 2, 1.)
    tilted = cv2.warpAffine(image, original_matrix, (800, 600), borderValue=255)
    actual, info = deskew(tilted)
    assert info is not None
    matrix = np.asarray(info["sourceToPrepared"])
    reconstructed = cv2.warpAffine(tilted, matrix[:2], (actual.shape[1], actual.shape[0]), flags=cv2.INTER_CUBIC, borderValue=255)
    assert np.array_equal(actual, reconstructed)


@pytest.mark.parametrize("bad", [None, [], {"schemaVersion": "future"}])
def test_malformed_trace_types_fail_with_a_validation_error(bad):
    with pytest.raises(ValueError):
        validate_trace(bad)


def test_legacy_replay_does_not_guess_original_transform_or_coverage():
    trace, _, _, _ = make_trace(meta={"sourceSize": None, "sourceToPrepared": None})
    assert trace["sourceSize"] is trace["sourceToPrepared"] is trace["processedSourcePolygon"] is trace["sourceAreaFraction"] is None
    assert any("no transform was guessed" in note for note in trace["notes"])


def test_omitted_candidates_and_envelopes_make_payload_limits_explicit():
    trace = extraction_trace()
    for i in range(MAX_CANDIDATES + 7):
        record_candidate(trace, i, [0, 0, 1, 1], stage="extraction", reason="extracted",
                         source_object_id=f"room-{i}", points=[[float(i), float(i)]] * 97)
    assert len(trace["candidates"]) == MAX_CANDIDATES
    assert trace["omittedCandidates"] == 7
    assert all(c["geometryBasis"] == "component-envelope" for c in trace["candidates"])
    ann = annotated_rooms()
    value = build_trace(trace, ann, normalize([ann], now=NOW), [], meta={"cx": 0, "cy": 0, "f": 1.},
                        prepared_shape=(400, 500), crop_shape=(400, 500), reconstructed_count=None)
    assert len(json.dumps(value).encode()) <= MAX_BYTES
    assert value["omittedCandidates"] >= 7


def test_byte_budget_trimming_reports_every_omitted_candidate():
    ann = annotated_rooms()
    raw = extraction_trace()
    circle = [[5_000_000 + 1000 * np.cos(angle), 5_000_000 + 1000 * np.sin(angle)] for angle in np.linspace(0, 2 * np.pi, 96, endpoint=False)]
    for index in range(MAX_CANDIDATES):
        record_candidate(raw, index, [4_999_000, 4_999_000, 2000, 2000], stage="extraction", reason="below-extraction-area-limit", points=circle)
    trace = build_trace(raw, ann, normalize([ann], now=NOW), [], meta={"cx": 0, "cy": 0, "f": 1.},
                        prepared_shape=(10_000_000, 10_000_000), crop_shape=(10_000_000, 10_000_000), reconstructed_count=None)
    assert len(json.dumps(trace, allow_nan=False).encode()) <= MAX_BYTES
    assert trace["omittedCandidates"] > 0
    assert len(trace["candidates"]) + trace["omittedCandidates"] == MAX_CANDIDATES


def test_shared_transport_fixture_matches_python_builder():
    expected = json.loads((Path(__file__).parent / "fixtures/recognition-trace.v1.json").read_text())
    assert make_trace()[0] == expected


@pytest.mark.parametrize("fault", ["version", "bounds", "nonfinite", "oversized", "unknown-state", "negative-count", "duplicate-id", "singular-matrix", "outside-candidate", "outside-source", "huge-count"])
def test_optional_transport_validation_rejects_invalid_diagnostics(fault):
    trace, _, _, _ = make_trace()
    if fault == "version": trace["schemaVersion"] = "future"
    elif fault == "bounds": trace["processedBounds"] = [-1, 0, 500, 400]
    elif fault == "nonfinite": trace["candidates"][0]["geometry"]["points"][0][0] = float("nan")
    elif fault == "oversized": trace["notes"] = ["x" * MAX_BYTES]
    elif fault == "unknown-state": trace["candidates"][0]["status"] = "approved-automatically"
    elif fault == "negative-count": trace["counts"]["reconstructed"] = -1
    elif fault == "duplicate-id": trace["candidates"][1]["id"] = trace["candidates"][0]["id"]
    elif fault == "singular-matrix": trace["sourceToPrepared"] = [[0, 0, 0]] * 3
    elif fault == "outside-candidate": trace["candidates"][0]["geometry"]["points"][0][0] = 501
    elif fault == "outside-source": trace["processedSourcePolygon"][0][0] = -1
    elif fault == "huge-count": trace["counts"]["rawComponents"] = 10 ** 10
    with pytest.raises(ValueError):
        validate_trace(trace)


def test_python_and_frontend_reject_sub_epsilon_polygon_area():
    trace, _, _, _ = make_trace()
    trace["candidates"][0]["geometry"]["points"] = [[0., 0.], [.0001, 0.], [0., .0001]]
    with pytest.raises(ValueError, match="geometry"):
        validate_trace(trace)


def test_multifloor_retargeting_never_borrows_another_sheets_room_id():
    trace, ann, _, _ = make_trace()
    second = ann.model_copy(deep=True, update={"documentId": "upper-sheet", "level": "L1"})
    plan = normalize([ann, second], now=NOW)
    decisions = [{"sourceId": ann.documentId + ":large", "status": "retained", "reason": "retained-in-house", "houseRoomIds": ["r1"]},
                 {"sourceId": "upper-sheet:large", "status": "retained", "reason": "retained-in-house", "houseRoomIds": ["l1-r1"]}]
    ground = retarget_trace(trace, plan, ann.documentId, decisions, reconstructed=True)
    upper = retarget_trace(trace, plan, "upper-sheet", decisions, reconstructed=True)
    assert ground["candidates"][0]["houseRoomIds"] == ["r1"]
    assert upper["candidates"][0]["houseRoomIds"] == ["l1-r1"]
    assert upper["counts"]["normalized"] == 3 and upper["counts"]["reconstructed"] == 1
    skipped = retarget_trace(trace, plan, "upper-sheet", decisions, reconstructed=False)
    assert skipped["counts"]["reconstructed"] is None
    assert all(c["status"] == "unresolved" and c["houseRoomIds"] == [] for c in skipped["candidates"])
    not_normalized = retarget_trace(trace, None, "upper-sheet", [], reconstructed=False)
    assert not_normalized["counts"]["normalized"] is None
    assert all(c["reason"] == "normalization-unavailable" for c in not_normalized["candidates"])
    assert trace["candidates"][0]["houseRoomIds"] == ["r3"]  # Original sidecar unchanged.


def fixed_finish(tmp_path, *, meta_extra=None):
    from ghai.nn.infer import finish
    from ghai.nn.extract import one_hot

    mask = np.zeros((120, 120), np.uint8)
    mask[25:95, 15:20] = mask[25:95, 100:105] = 1
    mask[25:30, 15:105] = mask[90:95, 15:105] = 1
    mask[30:90, 20:100] = 4
    gray0 = np.full((160, 200), 255, np.uint8)
    gray = np.full((80, 120), 255, np.uint8)
    meta = {"cx": 20, "cy": 30, "f": 1., "diag": {}, "rect": None,
            "imageSha256": "a" * 64, "imageName": "fixed.png", "sourceSize": [200, 160], "sourceToPrepared": np.eye(3).tolist()}
    meta.update(meta_extra or {})
    return finish(one_hot(mask), gray0, gray, gray, meta, tmp_path, "fixed", mpp=.05)


def test_inference_result_and_review_share_bounded_trace(tmp_path):
    result = fixed_finish(tmp_path)
    assert result["house"]["ok"]
    assert result["review"]["recognitionTrace"] == result["recognitionTrace"]
    assert result["recognitionTrace"]["counts"]["reconstructed"] == len(result["houseModel"]["rooms"])
    assert result["recognitionTrace"]["processedBounds"] == [20, 30, 140, 110]


def test_diagnostic_failure_keeps_the_same_successful_house_and_explicit_warning(tmp_path, monkeypatch):
    import ghai.recognition_trace as module

    baseline = fixed_finish(tmp_path / "before")
    def broken(*args, **kwargs):
        raise ValueError("test-only diagnostics failure")
    monkeypatch.setattr(module, "build_trace", broken)
    actual = fixed_finish(tmp_path / "after")
    assert actual["house"]["ok"]
    for key in ("walls", "rooms", "openings", "defaults", "roof", "spawn"):
        assert actual["houseModel"].get(key) == baseline["houseModel"].get(key)
    assert "recognitionTrace" not in actual and "recognitionTrace" not in actual["review"]
    assert actual["recognitionTraceError"] in actual["warnings"]


def test_recording_failure_does_not_change_extraction(tmp_path, monkeypatch):
    import cv2
    from ghai.nn.extract import extract, one_hot

    mask = np.zeros((40, 60), np.uint8)
    mask[5:35, 5:55] = 4
    args = dict(house_id="f", document_id="f-L0", image_file="f.png", metres_per_pixel=.05)
    baseline = extract(one_hot(mask), **args)
    original = cv2.connectedComponentsWithStats
    failed = False
    def failing_diagnostic(*args, **kwargs):
        nonlocal failed
        if not failed and np.array_equal(args[0], (mask == 4).astype(np.uint8)):
            failed = True
            raise ValueError("diagnostic-only failure")
        return original(*args, **kwargs)
    monkeypatch.setattr(cv2, "connectedComponentsWithStats", failing_diagnostic)
    trace = extraction_trace()
    actual = extract(one_hot(mask), **args, diagnostics=trace)
    assert actual.model_dump() == baseline.model_dump()
    assert trace["_diagnosticError"]


def test_invalid_reconstruction_does_not_advertise_accepted_room_ids(tmp_path, monkeypatch):
    import ghai.to_house as converter

    monkeypatch.setattr(converter, "validate_house", lambda house: ["controlled invalid geometry"])
    result = fixed_finish(tmp_path)
    assert not result["house"]["ok"] and "houseModel" not in result
    trace = result["recognitionTrace"]
    assert trace["counts"]["reconstructed"] is None
    assert all(candidate["status"] == "unresolved" and candidate["houseRoomIds"] == []
               for candidate in trace["candidates"] if candidate["sourceObjectId"] is not None)


def test_multifloor_cli_transports_final_per_sheet_counts_and_bindings(tmp_path, monkeypatch):
    from ghai.cli import main
    from ghai.nn import infer, runs
    from two_storey_package import annotations

    run_dir = tmp_path / "R-fixture"
    run_dir.mkdir()
    (run_dir / "run.json").write_text(json.dumps({"runId": "R-fixture", "lineage": {"licenceClass": "synthetic", "datasets": []}}))
    monkeypatch.setattr(runs, "resolve_inference", lambda name: run_dir)
    sheets = {f"{ann.level}.png": ann for ann in annotations()}
    def fake_run(image, _run, output, **kwargs):
        ann = sheets[image.name]
        output.mkdir(parents=True, exist_ok=True)
        prediction = output / "fixture.prediction.json"
        prediction.write_text(ann.model_dump_json(by_alias=True))
        plan = normalize([ann], now=NOW)
        decisions = []
        # The trace deliberately carries stale single-floor IDs; final CLI must retarget it.
        candidate_trace = annotation_trace(ann)
        trace = build_trace(candidate_trace, ann, plan, decisions, meta={"cx": 0, "cy": 0, "f": 1.},
                            prepared_shape=(ann.image.height, ann.image.width), crop_shape=(ann.image.height, ann.image.width), reconstructed_count=None)
        for candidate in trace["candidates"]:
            candidate.update(status="retained", reason="retained-in-house", houseRoomIds=["stale-single-floor-room"])
        return {"objects": {"room": len(plan.rooms)}, "warnings": [], "files": {"prediction": str(prediction)},
                "review": {"annotation": ann.model_dump(by_alias=True), "recognitionTrace": trace}}
    monkeypatch.setattr(infer, "run", fake_run)
    output = tmp_path / "output"
    assert main(["plan-to-house", "--input", "L0.png", "--width", "10.2m", "--input", "L1.png", "--width", "10.2m", "--out", str(output)]) == 0
    result = json.loads((output / "ai-plan.json").read_text())
    assert result["ok"]
    for sheet in result["reviewSheets"]:
        frame = sheet["reconstruction"]
        floor = result["house"] if frame["floorId"] == "ground" else next(f for f in result["house"]["upperFloors"] if f["id"] == frame["floorId"])
        trace = sheet["recognitionTrace"]
        assert trace["counts"]["reconstructed"] == len(floor["rooms"])
        assert sorted(room for candidate in trace["candidates"] for room in candidate["houseRoomIds"]) == sorted(room["id"] for room in floor["rooms"])
        assert all("stale" not in room for candidate in trace["candidates"] for room in candidate["houseRoomIds"])
