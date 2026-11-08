"""Scoring and leakage invariants without training or model selection."""
import json
from types import SimpleNamespace

import numpy as np
import pytest
from shapely.geometry import box, Polygon

from ghai.benchmark.manifest import assert_training_disjoint, canonical, digest, freeze, verify
from ghai.benchmark.metrics import match_instances, boundary_metrics, reconstructed_wall_mask, occupancy
from ghai.benchmark.viewer import write_viewer


def test_instance_matching_does_not_reward_duplicate_predictions():
    r = match_instances([("p1", box(0, 0, 4, 4)), ("p2", box(0, 0, 4, 4))], [("g", box(0, 0, 4, 4))])
    assert r["matched"] == 1 and r["precision"] == .5 and r["recall"] == 1
    assert r["falsePositiveIds"] == ["p2"]
    assert r["matches"][0]["centreErrorPx"] == 0


def test_absent_annotations_have_no_recall_and_misses_are_explicit():
    assert match_instances([], [])["recall"] is None
    r = match_instances([], [("missing", box(0, 0, 2, 2))])
    assert r["missedIds"] == ["missing"] and r["recall"] == 0
    assert r["precision"] is None


def test_holes_affect_source_iou():
    p = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)], holes=[[(1, 1), (9, 1), (9, 9), (1, 9)]])
    assert match_instances([("p", box(0, 0, 10, 10))], [("g", p)])["matched"] == 0


def test_boundary_detects_position_error():
    p, g = np.zeros((30, 30), bool), np.zeros((30, 30), bool)
    g[5:20, 5:8] = True
    p[5:20, 13:16] = True
    assert boundary_metrics(p, g)["meanDistancePx"] > 2
    assert boundary_metrics(g, g)["meanDistancePx"] == 0
    assert boundary_metrics(p, np.zeros_like(p))["recallWithin2Px"] is None


def test_house_backprojection_restores_origin_and_cuts_openings():
    h = {"walls": [{"id": "w", "start": [0, 0], "end": [10, 0], "thickness": 2}],
         "openings": [{"wallId": "w", "offset": 5, "width": 2}]}
    m = reconstructed_wall_mask(h, [2, 5], 1, (20, 20))
    assert m[5, 3] and not m[5, 7] and m[5, 11]
    assert occupancy(m, m)["iou"] == 1


def reserve(tmp_path, record):
    (tmp_path / "reserve.json").write_text(json.dumps({"schema": "ghx.benchmark-manifest/1", "examples": [record]}))


@pytest.mark.parametrize("violation", ["id", "group", "bytes", "fingerprint"])
def test_training_exclusion_cannot_be_bypassed_by_split_relabelling(tmp_path, violation):
    from ghai.datasets.checks import fingerprint
    image = tmp_path / "image.png"
    image.write_bytes(b"training")
    mask = np.zeros((64, 64), np.uint8)
    mask[8:50, 8:12] = 1
    fp = fingerprint(mask)
    r = {"id": "reserved", "dataset": "source", "sourceGroup": "house1", "imageSha256": "other", "fingerprint": None}
    ex = SimpleNamespace(exampleId="train", dataset="source", sourceId="house2", metadata={})
    if violation == "id": ex.exampleId = "reserved"
    if violation == "group": ex.sourceId = "house1"
    if violation == "bytes": r["imageSha256"] = digest(image)
    if violation == "fingerprint":
        r["fingerprint"] = fp
        ex.metadata["fingerprint"] = fp
    reserve(tmp_path, r)
    with pytest.raises(ValueError, match="Benchmark leakage"):
        assert_training_disjoint([(image, None, ex)], tmp_path)


def test_unrelated_training_data_allowed(tmp_path):
    image = tmp_path / "image.png"
    image.write_bytes(b"new")
    reserve(tmp_path, {"id": "reserved", "dataset": "source", "sourceGroup": "house1", "imageSha256": "other"})
    ex = SimpleNamespace(exampleId="new", dataset="source", sourceId="house2", metadata={})
    assert_training_disjoint([(image, None, ex)], tmp_path)


def test_metadata_only_test_reservation_blocks_before_opening_pixels(tmp_path, monkeypatch):
    from ghai.benchmark import manifest
    reserve(tmp_path, {"id": "sealed-test", "dataset": "source", "sourceGroup": "test-house", "imageSha256": None})
    ex = SimpleNamespace(exampleId="sealed-test", dataset="source", sourceId="test-house", metadata={})
    def no_pixels(_):
        raise AssertionError("Reserved test images must not be opened")
    monkeypatch.setattr(manifest, "digest", no_pixels)
    with pytest.raises(ValueError, match="Benchmark leakage"):
        assert_training_disjoint([(tmp_path / "unopened.png", None, ex)], tmp_path)


def test_freeze_will_not_overwrite_existing_manifest(tmp_path):
    p = tmp_path / "frozen.json"
    p.write_text("original")
    with pytest.raises(FileExistsError): freeze(p, tmp_path)
    assert p.read_text() == "original"


def test_hashes_are_order_independent_and_reject_nan():
    assert canonical({"b": 1, "a": 2}) == canonical({"a": 2, "b": 1})
    with pytest.raises(ValueError): canonical({"bad": float("nan")})


def test_offline_viewer_escapes_embedded_data_and_never_fetches(tmp_path):
    write_viewer(tmp_path, {"models": [], "malicious": "</script><script>alert(1)</script>"})
    text = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "</script><script>alert(1)" not in text
    assert "connect-src 'none'" in text
    assert "fetch(" not in text
