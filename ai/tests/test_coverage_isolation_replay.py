"""E0 mechanics over authored masks; these are not neural or real-plan results."""
import builtins
import copy
import hashlib
import json

import numpy as np
import pytest

from ghai.realworld.coverage_isolation_replay import replay_arm, canonical_geometry, canonical_geometry_sha256
from ghai.realworld.coverage_isolation_cache import save_cache, load_cache


def sha(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def evidence(*, mpp=.05, cropped=False):
    mask = np.zeros((120, 180), np.uint8)
    mask[5:110, 5:10] = mask[5:110, 115:120] = 1
    mask[5:10, 5:120] = mask[105:110, 5:120] = 1
    mask[10:105, 10:115] = 4
    mask[90:92, 150:152] = 4  # Explicit, discarded mask evidence.
    gray = np.where(mask == 1, 0, 255).astype(np.uint8)
    width, height = (400, 300) if cropped else (180, 120)
    factor, cx, cy, crop_width, crop_height = (.7, 20, 30, 257, 171) if cropped else (1., 0, 0, 180, 120)
    coverage = np.zeros((height, width), np.uint16)
    coverage[cy:cy+crop_height, cx:cx+crop_width] = 1
    preprocessing = {"name": "authored-replay-mask", "workResizeFactor": factor, "processedBounds": [cx, cy, cx+crop_width, cy+crop_height]}
    model_config = {"inputSize": 120, "classes": ["background", "wall", "door", "window", "room"]}
    return {"arm": "A" if cropped else "oracle", "workProbabilities": np.eye(5, dtype=np.float32)[mask], "workGray": gray,
            "workToPrepared": np.asarray([[1/factor, 0, cx], [0, 1/factor, cy], [0, 0, 1]], dtype=np.float64),
            "preparedSize": [width, height], "coverage": coverage, "metresPerPreparedPixel": mpp,
            "metadata": {"schemaVersion": "ghai.coverage-arm/1", "caseId": "replay-fixture", "arm": "A" if cropped else "oracle",
                "coordinateFrame": "prepared-sheet-pixels", "preparedSize": [width, height], "sourceSize": [width, height], "sourceToPrepared": np.eye(3).tolist(),
                "sourceSha256": hashlib.sha256(gray.tobytes()).hexdigest(), "sourceHashKind": "decoded-gray-array",
                "protocolSha256": sha({"testProtocol": "e0-authored-mask"}), "preprocessing": preprocessing,
                "preprocessingSha256": sha(preprocessing), "workResizeFactor": factor,
                "processedBounds": [cx, cy, cx+crop_width, cy+crop_height], "imageName": "replay-fixture.png",
                "model": {"kind": "oracle", "name": "authored-five-class-mask", "runId": "synthetic-oracle",
                          "lineage": {"licenceClass": "synthetic-test", "datasets": []}, "checkpointSha256": None,
                          "inputSize": 120, "classes": model_config["classes"], "config": model_config, "configSha256": sha(model_config)},
                "parameters": {"adapt": False, "maxSide": 120, "tileSide": None, "tileOverlap": None},
                "sampling": [], "confounds": ["Authored fixture: not a trained prediction or an accuracy evaluation."]}}


def test_oracle_e0_uses_no_torch_model_registry_or_research_repair(monkeypatch):
    original_import = builtins.__import__
    def guarded_import(name, *args, **kwargs):
        if name == "torch" or name.startswith("torch.") or any(part in name for part in ("stage6a_reconstruction", "stage6a_geometry", "stage5g_geometry", "nn.runs")):
            raise AssertionError("E0 attempted a forbidden inference/repair dependency: " + name)
        return original_import(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", guarded_import)
    arm = evidence()
    arrays = {key: arm[key].copy() for key in ("workProbabilities", "workGray", "workToPrepared", "coverage")}
    result = replay_arm(arm, now="2026-11-09T00:00:00Z")
    assert result["status"] == "ok", result["failures"]
    assert result["houseModel"] and result["normalizedPlan"] and result["annotation"]
    assert result["recognitionTrace"]["coordinateFrame"] == "prepared-sheet-pixels"
    assert result["recognitionTrace"]["counts"]["rawComponents"] == 2
    assert any(c["reason"] == "removed-by-morphology" for c in result["recognitionTrace"]["candidates"])
    assert result["reconstructionFrames"][0]["floorId"] == "ground"
    for key, before in arrays.items():
        assert np.array_equal(arm[key], before)
    for name in ("extraction", "normalization", "conversion", "trace"):
        assert result["timings"][name+"Seconds"] >= 0
        assert result["resources"]["stagePeakBytes"][name] is None or result["resources"]["stagePeakBytes"][name] > 0
    assert "process-lifetime" in result["resources"]["measurement"]


def test_noninteger_resize_preserves_work_extraction_then_restores_prepared_coordinates():
    from ghai.nn.extract import extract
    arm = evidence(cropped=True)
    result = replay_arm(arm)
    expected = extract(arm["workProbabilities"], house_id="replay-fixture", document_id="replay-fixture-L0",
                       image_file="replay-fixture.png", metres_per_pixel=.05/.7, gray=arm["workGray"],
                       model_meta={"model": "authored-five-class-mask", "runId": "synthetic-oracle"})
    assert result["status"] == "ok", result["failures"]
    for actual, original in zip(result["annotation"]["objects"], expected.objects, strict=True):
        assert actual["geometry"]["points"] == [[round(p[0]/.7+20, 1), round(p[1]/.7+30, 1)] for p in original.geometry.points]
        assert actual["id"] == original.id and actual["confidence"] == original.confidence
    assert result["annotation"]["image"]["width"] == 400
    assert result["annotation"]["image"]["height"] == 300
    assert result["annotation"]["metresPerPixel"] == .05
    assert result["recognitionTrace"]["processedBounds"] == [20, 30, 277, 201]
    assert result["reconstructionFrames"][0]["metresPerPixel"] == .05


def test_verified_cache_replays_identical_geometry_including_warning_and_error_evidence(tmp_path):
    arm = evidence(cropped=True)
    receipt = save_cache(tmp_path / "arm.npz", arm)
    restored = load_cache(tmp_path / "arm.npz", receipt["sha256"])
    a = replay_arm(arm, now="2026-11-09T00:00:00Z")
    b = replay_arm(restored, now="2026-11-10T01:02:03Z")
    assert a["houseModel"]["source"]["importedAt"] != b["houseModel"]["source"]["importedAt"]
    assert canonical_geometry(a) == canonical_geometry(b)
    assert canonical_geometry_sha256(a) == canonical_geometry_sha256(b)
    b["warnings"].append("A retained diagnostic warning")
    assert canonical_geometry_sha256(a) != canonical_geometry_sha256(b)


def test_canonicalization_removes_only_declared_measurements_timestamps_and_output_paths():
    a = replay_arm(evidence())
    b = copy.deepcopy(a)
    b["timings"] = {"totalSeconds": 999}; b["resources"] = {"measurement": "unavailable"}
    a["provenance"]["outputPaths"] = {"root": "/first/output"}
    b["provenance"]["outputPaths"] = {"root": "/second/output"}
    a["provenance"]["measurements"] = {"predictionAndResamplingSeconds": .1, "sharedPreparationSeconds": .2}
    b["provenance"]["measurements"] = {"predictionAndResamplingSeconds": 4., "sharedPreparationSeconds": 5.}
    assert canonical_geometry(a) == canonical_geometry(b)
    b["futureFailureEvidence"] = {"errors": ["Never silently discard this field"]}
    assert canonical_geometry(b)["futureFailureEvidence"] == b["futureFailureEvidence"]
    assert canonical_geometry_sha256(a) != canonical_geometry_sha256(b)
    b = copy.deepcopy(a); b["conversionErrors"].append("retained conversion error")
    assert canonical_geometry_sha256(a) != canonical_geometry_sha256(b)


def test_unknown_scale_retains_annotation_normalized_candidates_and_explicit_conversion_failure():
    result = replay_arm(evidence(mpp=None))
    assert result["status"] == "conversion-failed"
    assert result["metresPerPreparedPixel"] is None and result["houseModel"] is None
    assert result["annotation"] and result["normalizedPlan"]["sheets"][0]["scale"]["status"] == "unknown"
    assert any("no scale" in message for message in result["conversionErrors"])
    assert result["failures"][0]["stage"] == "conversion"
    assert result["recognitionTrace"]["counts"]["reconstructed"] is None
    assert all(c["status"] == "unresolved" for c in result["recognitionTrace"]["candidates"] if c["sourceObjectId"] is not None)


def test_conversion_exceptions_remain_explicit_without_becoming_zero_room_success(monkeypatch):
    import ghai.to_house as module
    def fail(*args, **kwargs):
        raise module.ConversionError("Deliberate conversion failure with diagnostic reason")
    monkeypatch.setattr(module, "to_house", fail)
    result = replay_arm(evidence())
    assert result["status"] == "conversion-failed" and result["houseModel"] is None
    assert result["annotation"] and result["normalizedPlan"]
    assert result["conversionErrors"] == ["Deliberate conversion failure with diagnostic reason"]
    assert result["recognitionTrace"]["counts"]["reconstructed"] is None


def test_invalid_converted_house_and_errors_are_retained_but_not_offered_as_valid(monkeypatch):
    import ghai.to_house as module
    original = module.to_house
    def invalid(*args, **kwargs):
        converted = original(*args, **kwargs)
        converted.errors.append("Deliberate invalid house fixture")
        return converted
    monkeypatch.setattr(module, "to_house", invalid)
    result = replay_arm(evidence())
    assert result["status"] == "validation-failed" and result["houseModel"] is None
    assert result["rejectedHouseModel"]["rooms"]
    assert result["conversionErrors"] == ["Deliberate invalid house fixture"]
    assert result["recognitionTrace"]["counts"]["reconstructed"] is None
    assert all(c["houseRoomIds"] == [] for c in result["recognitionTrace"]["candidates"])


@pytest.mark.parametrize("fault", ["transform", "missing-coverage", "invented-A-coverage", "dtype", "probability-sum", "factor"])
def test_shared_outer_contract_rejects_bad_evidence_before_any_extraction(fault):
    arm = evidence(cropped=True)
    if fault == "transform": arm["workToPrepared"][0, 2] += 1
    elif fault == "missing-coverage": arm["coverage"][40, 40] = 0
    elif fault == "invented-A-coverage": arm["coverage"][0, 0] = 1
    elif fault == "dtype": arm["workProbabilities"] = arm["workProbabilities"].astype(np.float64)
    elif fault == "probability-sum": arm["workProbabilities"][0, 0, 0] = .99
    elif fault == "factor": arm["metadata"]["workResizeFactor"] = .8
    result = replay_arm(arm)
    assert result["status"] == "invalid-evidence" and result["failures"]
    assert result["annotation"] is result["normalizedPlan"] is result["houseModel"] is None
    assert "extractionSeconds" not in result["timings"]
