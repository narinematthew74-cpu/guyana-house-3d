"""Regression checks for room preview composition and retained failure rows."""
from __future__ import annotations

import copy
import json

import pytest

from ghai.realworld import coverage_room_evaluation as evaluation


def _room(identity):
    return {"id": identity, "label": "room", "geometry": {"type": "polygon", "points": [[0, 0], [20, 0], [20, 10], [0, 10]]}}


def _split(identity):
    return {"parentId": identity, "parts": [
        {"cropRoomId": "left", "geometry": {"type": "polygon", "points": [[0, 0], [10, 0], [10, 10], [0, 10]]}},
        {"cropRoomId": "right", "geometry": {"type": "polygon", "points": [[10, 0], [20, 0], [20, 10], [10, 10]]}},
    ]}


def test_combined_conflict_preserves_parent_and_unique_preview_ids(monkeypatch):
    reserved = {**_room("preview-room-1"), "label": "wall"}
    arm = {"annotation": {"objects": [reserved, _room("conflict"), _room("split"), _room("screen")]}}
    snapshot = copy.deepcopy(arm)
    score = {"instances": {"matched": 2, "predicted": 3, "groundTruth": 2, "f1": .8, "precision": 2/3, "recall": 1,
                           "matches": [], "missedIds": [], "falsePositiveIds": ["conflict"]}, "roomOverlap": {}}

    def observe(case, reference, variants):
        assert [obj["id"] for obj in variants["C"]["annotation"]["objects"]] == [
            "preview-room-1", "conflict", "preview-room-2", "preview-room-3"]
        return {"count": 2}, {"C": score}

    monkeypatch.setattr(evaluation.coverage_room_reference, "_score_room_arms", observe)
    baseline = {"metrics": {"matched": 1, "missed": 1, "extra": 2, "f1": .4}}
    row = evaluation._preview({}, None, "C", arm, baseline,
        recovery={"status": "available", "proposals": [_split("conflict"), _split("split")]},
        screening={"status": "available", "rooms": {key: {"status": "screened"} for key in ("conflict", "screen")}})
    assert row["change"] == {"splits": [{"parentId": "split", "parts": [
        {"id": "preview-room-2", "cropRoomId": "left"}, {"id": "preview-room-3", "cropRoomId": "right"}]}],
        "screenedIds": ["screen"], "conflictedIds": ["conflict"]}
    assert row["deltaFromBaseline"] == {"matched": 1, "missed": -1, "extra": -1, "f1": .4}
    assert arm == snapshot


def test_recovery_error_does_not_hide_screening_results(monkeypatch):
    def failed_recovery(*args):
        raise ValueError("corrupt saved wall evidence")

    monkeypatch.setattr(evaluation.coverage_room_recovery, "propose_pair", failed_recovery)
    decision = {"status": "available", "rooms": {"artifact": {"status": "screened"}}}
    monkeypatch.setattr(evaluation.coverage_room_screening, "screen_pair", lambda *args: decision)
    recovery, screening = evaluation._paired_decisions({}, {}, True, {"schema": "notes"}, None)
    assert recovery == {"status": "unavailable", "reason": "corrupt saved wall evidence"}
    assert screening == decision


def test_batch_keeps_blocked_row_and_will_not_overwrite_output(tmp_path):
    batch = tmp_path / "requested.json"
    batch.write_text(json.dumps({"schema": evaluation.REQUEST_SCHEMA, "cases": [
        {"id": "missing", "report": "missing-report.json", "reference": "missing-reference.json",
         "sheetNotes": None, "syntheticRegression": True}]}))
    original = batch.read_bytes()
    output = tmp_path / "evaluation.json"
    argv = ["--batch", str(batch), "--out", str(output)]
    assert evaluation.main(argv) == 2
    stored = output.read_bytes()
    result = json.loads(stored)
    assert result["status"] == "blocked" and result["summary"]["requestedCases"] == 1
    row, = result["cases"]
    assert row["requestId"] == "missing" and row["caseId"] is None and row["problems"]
    assert row["arms"]["C"]["baseline"]["metrics"] is None
    assert evaluation.main(argv) == 2 and output.read_bytes() == stored and batch.read_bytes() == original


@pytest.mark.parametrize("bad_json", ['{"schema":1,"schema":2}', '{"schema":NaN}'])
def test_malformed_local_metadata_cannot_be_loaded_as_evidence(tmp_path, bad_json):
    metadata = tmp_path / "metadata.json"
    metadata.write_text(bad_json)
    with pytest.raises(ValueError):
        evaluation._load_json(metadata)
