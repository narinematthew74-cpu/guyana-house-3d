"""Sampling parity and fail-closed mechanics; authored controls, no model weights."""
import copy
import json
from pathlib import Path

import numpy as np
import pytest

from ghai.realworld.coverage_isolation import (InferenceBlocked, _cached_arms, _checkpoint_predictor,
    _read_oracle, code_hashes, oracle_evidence, run_arms)
from ghai.realworld.coverage_isolation_cache import (EvidenceError, json_sha256, load_bundle,
    load_cache, save_bundle, save_cache, sha256_file)


def source():
    gray = np.full((300, 420), 255, np.uint8)
    gray[70:230, 90:98] = gray[70:230, 320:328] = 0
    gray[70:78, 90:328] = gray[222:230, 90:328] = 0
    return gray


def small(size=64):
    mask = np.zeros((size, size), np.uint8)
    mask[9:-9, 9:-9] = 1
    mask[12:-12, 12:-12] = 4
    return np.eye(5, dtype=np.float32)[mask]


def arms(*, gray=None, mpp=.025, **kwargs):
    return run_arms(source() if gray is None else gray, lambda _: small(), 64,
                    case_id="runner-fixture", adapt=False, max_side=137, tile_side=200,
                    tile_overlap=32, metres_per_prepared_pixel=mpp, **kwargs)


def test_A_preserves_exact_production_crop_resize_probabilities_and_shared_pixels():
    import cv2
    from ghai.nn.infer import prepare_input, probs_from_small
    gray = source(); before = gray.copy()
    crop, (cx, cy), diag = prepare_input(gray, 64, adapt=False)
    factor = 137 / max(crop.shape)
    work = cv2.resize(crop, (round(crop.shape[1]*factor), round(crop.shape[0]*factor)), interpolation=cv2.INTER_AREA)
    evidence = arms(gray=gray)
    a, b, c = (evidence[name] for name in "ABC")
    assert 0 < factor < 1 and factor != round(factor, 1)
    assert a["metadata"]["workResizeFactor"] == factor
    assert a["metadata"]["preparation"] == diag
    assert np.array_equal(a["workGray"], work)
    assert np.array_equal(a["workProbabilities"], probs_from_small(small(), *work.shape))
    assert np.array_equal(a["workToPrepared"], [[1/factor,0,cx],[0,1/factor,cy],[0,0,1]])
    assert np.array_equal(b["workGray"][cy:cy+crop.shape[0], cx:cx+crop.shape[1]], crop)
    assert np.array_equal(b["workGray"], c["workGray"])
    assert np.count_nonzero(a["coverage"]) == crop.size
    assert np.all(b["coverage"] == 1) and np.all(c["coverage"] >= 1)
    assert len({e["metadata"]["preprocessingSha256"] for e in evidence.values()}) == 1
    assert np.array_equal(gray, before)
    assert any("Crop-dependent" in note for note in a["metadata"]["confounds"])


@pytest.mark.parametrize("mpp", [.025, None])
def test_A_E0_matches_actual_production_finish_at_work_resolution(tmp_path, mpp):
    from ghai.nn.infer import finish, prepare_input
    from ghai.realworld.coverage_isolation_replay import replay_arm, canonical_geometry
    gray = source()
    a = arms(gray=gray, mpp=mpp)["A"]
    a["metadata"]["imageName"] = "runner-fixture.png"
    crop, (cx, cy), diag = prepare_input(gray, 64, adapt=False)
    model = a["metadata"]["model"]
    meta = {"cx":cx, "cy":cy, "f":a["metadata"]["workResizeFactor"], "diag":diag,
            "rect":None, "runId":model["runId"], "lineage":model["lineage"],
            "imageName":"runner-fixture.png", "imageSha256":a["metadata"]["sourceSha256"],
            "sourceSize":[420,300], "sourceToPrepared":np.eye(3).tolist()}
    baseline = finish(small(), gray, crop, a["workGray"], meta, tmp_path, "runner-fixture", mpp=mpp)
    replay = replay_arm(a)
    assert replay["annotation"] == baseline["review"]["annotation"]
    expected_plan = json.loads((tmp_path / "runner-fixture.normalized-plan.json").read_text())
    # Production omits optional null fields on disk; compare schema objects.
    from ghai.schemas import NormalizedPlan
    actual_plan = NormalizedPlan.model_validate(replay["normalizedPlan"]).model_dump(by_alias=True, exclude_none=True)
    expected = canonical_geometry({"normalizedPlan":expected_plan, "houseModel":baseline.get("houseModel")})
    actual = canonical_geometry({"normalizedPlan":actual_plan, "houseModel":replay["houseModel"]})
    assert actual == expected
    assert replay["recognitionTrace"] == baseline["recognitionTrace"]
    assert replay["reconstructionFrames"] == baseline.get("reconstructionFrames", [])
    assert (replay["status"] == "ok") == bool(baseline.get("houseModel"))
    if mpp is None:
        assert replay["conversionErrors"] == baseline["house"]["errors"]


def test_source_registration_records_actual_shared_geometry_composition(monkeypatch):
    import ghai.nn.infer as infer
    r = np.array([[1,0,-10],[0,1,-20],[0,0,1]], float)
    d = np.array([[1,0,3],[0,1,-4],[0,0,1]], float)
    monkeypatch.setattr(infer, "rectify_page", lambda g:(g[20:280,10:400], {"sourceToPrepared":r.tolist(), "aspectFrom":"edge lengths"}))
    monkeypatch.setattr(infer, "deskew", lambda g:(g, {"sourceToPrepared":d.tolist()}))
    evidence = run_arms(source(), lambda _:small(), 64, case_id="geometry-ledger", adapt=True, max_side=137, tile_side=200, tile_overlap=32)
    for arm in evidence.values():
        assert np.array_equal(arm["metadata"]["sourceToPrepared"], d @ r)
        assert arm["metadata"]["sourceSize"] == [420,300]
        assert arm["preparedSize"] == [390,260]
        assert arm["metadata"]["preparation"]["rectified"]["sourceToPrepared"] == r.tolist()
        assert any("aspect" in note for note in arm["metadata"]["confounds"])


@pytest.mark.parametrize("fault", ["tile-budget", "source-budget", "square-budget"])
def test_resource_bounds_reject_before_prediction(fault):
    called = []
    gray, options = source(), {}
    if fault == "tile-budget": options["maximum_tiles"] = 1
    elif fault == "source-budget": options["maximum_pixels"] = 100
    else: gray = np.full((2, 4000), 255, np.uint8)
    with pytest.raises(EvidenceError, match="budget|pixel|bound"):
        run_arms(gray, lambda g:called.append(g) or small(), 64, case_id="bounded", adapt=False, tile_side=200, tile_overlap=32, **options)
    assert called == []


def test_code_and_dependency_provenance_includes_actual_replay_and_taxonomy():
    hashes = code_hashes()
    assert {"ghai/realworld/coverage_isolation_replay.py", "ghai/nn/infer.py", "ghai/recognition_trace.py", "taxonomy/labels.v1.json"} <= set(hashes)
    assert all(len(value) == 64 for value in hashes.values())


@pytest.mark.parametrize("suffix", [".npy", ".npz"])
def test_oracle_bad_array_header_is_rejected_before_np_load(tmp_path, monkeypatch, suffix):
    path = tmp_path / ("mask" + suffix)
    array = np.zeros((4,4), np.float64)
    if suffix == ".npy": np.save(path, array)
    else: np.savez_compressed(path, mask=array)
    called = []
    monkeypatch.setattr(np, "load", lambda *a, **kw:called.append(True))
    with pytest.raises(EvidenceError, match="shape/dtype"):
        _read_oracle(path, (4,4), 100)
    assert called == []


def test_missing_or_unverified_checkpoint_is_blocked_before_model_import(tmp_path):
    protocol = {"inputSize":64}
    with pytest.raises(InferenceBlocked, match="Explicit"):
        _checkpoint_predictor(None, None, protocol)
    with pytest.raises(InferenceBlocked, match="missing"):
        _checkpoint_predictor(tmp_path, "0"*64, protocol)
    (tmp_path / "model.pt").write_bytes(b"not a checkpoint")
    (tmp_path / "run.json").write_text("{}")
    with pytest.raises(EvidenceError, match="hash mismatch"):
        _checkpoint_predictor(tmp_path, "0"*64, protocol)


@pytest.mark.parametrize("fault", ["input-size", "projective-horizon"])
def test_invalid_network_budget_or_projective_source_registration_fails_closed(fault):
    from ghai.realworld.coverage_isolation_cache import validate_evidence
    evidence = oracle_evidence(np.full((16,16), 255, np.uint8), np.zeros((16,16), np.uint8), case_id="strict-guard")
    if fault == "input-size":
        evidence["metadata"]["model"]["inputSize"] = None
    else:
        # Finite, invertible matrix whose denominator crosses zero at x=8.
        evidence["metadata"]["sourceToPrepared"] = [[1,0,0],[0,1,0],[1,0,-8]]
    with pytest.raises(EvidenceError, match="input size|projective horizon"):
        validate_evidence(evidence)


def test_bundle_pins_paired_model_preprocessing_and_child_bytes(tmp_path):
    evidence = arms()
    receipts = {name:save_cache(tmp_path / (name+".npz"), arm) for name,arm in evidence.items()}
    index = tmp_path / "bundle.json"
    receipt = save_bundle(index, evidence, receipts)
    restored = load_bundle(index, receipt["sha256"], private_root=tmp_path)
    assert set(restored) == {"A","B","C"}
    for name in restored:
        assert np.array_equal(restored[name]["workProbabilities"], evidence[name]["workProbabilities"])
    changed = json.loads(index.read_text()); changed["arms"]["C"]["sha256"] = "0"*64
    index.write_text(json.dumps(changed))
    with pytest.raises(EvidenceError, match="hash"):
        load_bundle(index, sha256_file(index), private_root=tmp_path)


@pytest.mark.parametrize("fault", ["traversal", "symlink", "model", "preprocessing"])
def test_bundle_cannot_escape_or_mix_identity(tmp_path, fault):
    evidence = arms()
    directory = tmp_path / "private"; directory.mkdir()
    receipts = {name:save_cache(directory / (name+".npz"), arm) for name,arm in evidence.items()}
    index = directory / "bundle.json"
    if fault in ("model", "preprocessing"):
        if fault == "model": evidence["C"]["metadata"]["model"]["runId"] = "other-run"
        else: evidence["C"]["metadata"]["preprocessingSha256"] = "0"*64
        with pytest.raises(EvidenceError): save_bundle(index, evidence, receipts)
        return
    save_bundle(index, evidence, receipts)
    payload = json.loads(index.read_text())
    if fault == "traversal": payload["arms"]["A"]["path"] = "../A.npz"
    else:
        outside = tmp_path / "outside.npz"; outside.write_bytes((directory/"A.npz").read_bytes())
        (directory/"escape.npz").symlink_to(outside)
        payload["arms"]["A"]["path"] = "escape.npz"
    index.write_text(json.dumps(payload))
    with pytest.raises(EvidenceError, match="path|escaped"):
        load_bundle(index, sha256_file(index), private_root=directory)


def test_cache_cli_expected_case_protocol_preprocessing_and_scale_are_checked(tmp_path):
    evidence = arms()
    example = evidence["A"]
    effective = example["metadata"]["parameters"]
    protocol = {"inputSize":64,"adapt":False,"maxSide":137,"tileSide":200,"tileOverlap":32,
                "limits":{"maximumSourcePixels":12_000_000,"maximumTiles":196}}
    case = {"caseId":"runner-fixture","source":{"sha256":example["metadata"]["sourceSha256"]},"scale":{"metresPerPixel":.025}}
    receipt = save_cache(tmp_path/"A.npz",example)
    args = (receipt["path"], receipt["sha256"], tmp_path, case, protocol, example["metadata"]["protocolSha256"])
    assert set(_cached_arms(*args, source_size=[420,300])) == {"A"}
    with pytest.raises(EvidenceError, match="sourceSize"):
        _cached_arms(*args, source_size=[421,300])
    protocol["maxSide"] = effective["maxSide"] + 1
    with pytest.raises(EvidenceError, match="preprocessing parameters"):
        _cached_arms(*args)


def test_unexpected_metrics_failure_retains_all_planned_rows_and_unavailable_means(tmp_path, monkeypatch):
    from ghai.realworld import coverage_isolation as runner, coverage_isolation_data as data, coverage_isolation_metrics as metrics
    protocol_file = Path(__file__).resolve().parents[1] / "experiments/coverage-isolation-v1/protocol.json"
    cases = [{"caseId":f"blocked-{n}", "familyId":f"family-{n}", "kind":"synthetic-regression",
              "labelEligibility":{label:"complete" for label in ("room","wall","door","window")}}
             for n in range(3)]
    intake = {"cases":cases, "caseResults":[{"status":"blocked", "problems":["missing source"]} for _ in cases],
              "problems":["missing source"], "counts":{"readyGenuineFamilies":0}}
    monkeypatch.setattr(data, "load_manifest", lambda *a, **kw:intake)
    def unexpected(*a, **kw): raise RuntimeError("deliberate metrics implementation failure")
    monkeypatch.setattr(metrics, "evaluate_case", unexpected)
    out = tmp_path / "result"
    status = runner.main(["--manifest","unused.json", "--protocol",str(protocol_file), "--private-root",str(tmp_path),
                          "--out",str(out), "--mode","oracle"])
    report = json.loads((out / "report.json").read_text())
    assert status == 2 and report["status"] == "blocked"
    assert len(report["cases"]) == report["metrics"]["allCases"]["caseCount"] == 3
    assert all(row["status"] == "failed" and "Metrics unavailable" in row["problems"][-1] for row in report["cases"])
    assert report["metrics"]["allCases"]["arms"]["A"]["stages"]["extraction"]["room"]["meanMetrics"] is None
