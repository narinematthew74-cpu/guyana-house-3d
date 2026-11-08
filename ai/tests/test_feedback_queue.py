import base64
import copy
import hashlib
import io
import struct
import zlib

import pytest
from PIL import Image

from ghai.feedback import asset_id, build_queue, review_checksum


def intake(id="intake-1", owner="owner-1", label="door"):
    sheet = {"documentId": "plan-L0", "sourceDocument": "redacted.png", "sourceHash": "a" * 64,
             "sourcePage": 1, "sourceView": "L0", "coordinateFrame": "prepared-sheet-pixels",
             "width": 20, "height": 20, "modelVersion": "checkpoint-hash", "pipelineVersion": "pipeline-1",
             "objects": []}
    geometry = {"type": "box", "points": [[2, 2], [10, 10]]}
    example = {"exampleId": "e1", "objectId": "human-1", **{k: sheet[k] for k in
               ("documentId", "sourceDocument", "sourceHash", "sourcePage", "sourceView", "coordinateFrame", "modelVersion", "pipelineVersion")},
               "sourceImageRef": asset_id(sheet), "sourceGeometry": geometry, "humanGeometry": geometry,
               "aiPrediction": None, "aiConfidence": None, "aiAttributes": {}, "humanLabel": label,
               "humanAttributes": {}, "humanCreated": True, "correctionType": "manual_addition", "polarity": "positive",
               "reviewer": owner, "timestamp": "2026-10-09T15:00:00Z", "validationStatus": "pending"}
    image = io.BytesIO()
    Image.new("L", (20, 20), "white").save(image, "PNG")
    raw = image.getvalue()
    return {"id": id, "owner_id": owner, "project_id": "project-1", "status": "pending",
            "created_at": "2026-10-09T15:00:00Z", "review": {"schemaVersion": 1, "sheets": [sheet], "examples": [example]},
            "assets": {asset_id(sheet): "data:image/png;base64," + base64.b64encode(raw).decode()},
            "prepared_image_hashes": {asset_id(sheet): hashlib.sha256(raw).hexdigest()},
            "consent": {"version": "ghx.training-consent/1", "training": True, "rightsConfirmed": True, "redacted": True},
            "payload_hash": "intake-content-hash"}


def decision(record, **patch):
    s = record["review"]["sheets"][0]
    return {"ownerId": record["owner_id"], "intakeId": record["id"], **{k: s[k] for k in ("documentId", "sourceHash", "modelVersion", "pipelineVersion")},
            "payloadHash": record["payload_hash"], "reviewChecksum": review_checksum(record), "reviewer": "independent-architect", "outcome": "approved",
            "completeSheetReviewed": True, "segmentationGeometryChecked": True, "commercialRightsChecked": True,
            "houseGroup": "verified-house-1", "split": "train", "benchmark": False, **patch}


def result(record, curator=None, ledger=None):
    report, updated = build_queue([record], [curator] if curator else [], ledger)
    return report["items"][0], updated


def test_consent_does_not_train_or_self_validate_feedback():
    r = intake()
    r["review"]["examples"][0]["validationStatus"] = "validated"
    before = copy.deepcopy(r)
    report, ledger = build_queue([r])
    assert report["trainingReady"] is False
    assert report["items"][0]["status"] == "pending"
    assert ledger["groups"] == {}
    assert r == before


@pytest.mark.parametrize("field", ["training", "rightsConfirmed", "redacted", "version"])
def test_missing_consent_or_rights_is_excluded(field):
    r = intake()
    r["consent"].pop(field)
    assert result(r, decision(r))[0]["status"] == "excluded"


def test_withdrawal_blocks_old_approval_and_missing_image():
    r = intake()
    d = decision(r)
    r.update(status="withdrawn", assets={}, prepared_image_hashes={}, review={})
    item, ledger = result(r, d)
    assert item["reasons"] == ["consent withdrawn"]
    assert ledger["groups"] == {}


@pytest.mark.parametrize("patch", [{"reviewer": "owner-1"}, {"payloadHash": "stale"}, {"reviewChecksum": "stale"}, {"completeSheetReviewed": False},
                                  {"segmentationGeometryChecked": False}, {"commercialRightsChecked": False}])
def test_approval_requires_independent_exact_revision_complete_sheet_and_geometry(patch):
    r = intake()
    item, ledger = result(r, decision(r, **patch))
    assert item["status"] == "pending"
    assert item["reasons"]
    assert ledger["groups"] == {}


def test_approved_candidate_freezes_split_but_is_not_training_data():
    r = intake()
    report, ledger = build_queue([r], [decision(r)])
    assert report["items"][0]["status"] == "approved_candidate"
    assert report["trainingReady"] is False
    assert ledger["groups"]["verified-house-1"] == {"split": "train", "benchmark": False}
    item, same = result(r, decision(r, split="validation"), ledger)
    assert item["status"] == "pending"
    assert "split" in item["reasons"][0]
    assert same == ledger


@pytest.mark.parametrize("label", ["stair", "balcony", "dimension", "other"])
def test_unsupported_classes_preserved_with_exclusion_reason(label):
    r = intake(label=label)
    item, _ = result(r, decision(r))
    assert item["humanLabel"] == label
    assert item["status"] == "excluded"
    assert any("unsupported" in x for x in item["reasons"])


def test_points_and_polylines_cannot_become_pixel_training_targets():
    r = intake()
    e = r["review"]["examples"][0]
    e["humanGeometry"] = {"type": "polyline", "points": [[2, 2], [10, 10]]}
    item, _ = result(r, decision(r))
    assert item["status"] == "excluded"
    assert any("pixel target" in x for x in item["reasons"])


@pytest.mark.parametrize("kind", ["uncertain", "false_positive"])
def test_uncertainty_and_false_positive_not_silently_treated_as_background(kind):
    r = intake()
    e = r["review"]["examples"][0]
    e.update(correctionType=kind, humanLabel=None, polarity="ambiguous" if kind == "uncertain" else "negative")
    assert result(r, decision(r))[0]["status"] == "excluded"


def test_predicted_structural_objects_must_all_be_resolved():
    r = intake()
    r["review"]["sheets"][0]["objects"].append({"id": "wall-unreviewed", "label": "wall", "confidence": .8,
       "geometry": {"type": "box", "points": [[1, 1], [2, 10]]}, "attributes": {}})
    item, ledger = result(r, decision(r))
    assert item["status"] == "pending"
    assert "wall-unreviewed" in " ".join(item["reasons"])
    assert ledger["groups"] == {}


def test_latest_correction_supersedes_previous_history():
    r = intake()
    later = copy.deepcopy(r["review"]["examples"][0])
    later.update(exampleId="e2", humanLabel="window", correctionType="correction")
    r["review"]["examples"].append(later)
    report, _ = build_queue([r])
    assert len(report["items"]) == 1
    assert report["items"][0]["humanLabel"] == "window"


def test_newer_intake_supersedes_old_snapshot_even_if_input_order_reversed():
    old = intake()
    new = copy.deepcopy(old)
    new.update(id="intake-2", created_at="2026-10-09T16:00:00Z")
    new["review"]["examples"][0].update(exampleId="e2", humanLabel="window")
    report, _ = build_queue([new, old])
    assert len(report["items"]) == 2
    assert report["items"][0]["status"] == "excluded"
    assert "superseded" in " ".join(report["items"][0]["reasons"])
    assert report["items"][1]["humanLabel"] == "window"


@pytest.mark.parametrize("tamper", ["owner", "hash", "image", "geometry", "original_prediction"])
def test_intake_tampering_cannot_be_approved(tamper):
    r = intake()
    s, e = r["review"]["sheets"][0], r["review"]["examples"][0]
    if tamper == "owner":
        e["reviewer"] = "other-account"
    elif tamper == "hash":
        r["prepared_image_hashes"][asset_id(s)] = "0" * 64
    elif tamper == "image":
        r["assets"][asset_id(s)] = "data:image/png;base64,YWJj"
    elif tamper == "geometry":
        e["humanGeometry"] = {"type": "box", "points": [[-1, 0], [10, 10]]}
    else:
        e.update(aiPrediction="door", aiConfidence=.9)
    item, ledger = result(r, decision(r))
    assert item["status"] != "approved_candidate"
    assert item["reasons"]
    assert ledger["groups"] == {}


def test_same_upload_or_prepared_image_cannot_cross_house_groups_or_accounts():
    first = intake()
    _, ledger = result(first, decision(first))
    other = intake(id="intake-2", owner="owner-2")
    item, unchanged = result(other, decision(other, houseGroup="different-house", split="test", benchmark=True), ledger)
    assert item["status"] == "pending"
    assert "conflicting house groups" in " ".join(item["reasons"])
    assert unchanged == ledger
    # Renaming the upload changes original SHA but cannot evade prepared-image protection.
    s, e = other["review"]["sheets"][0], other["review"]["examples"][0]
    old_key = asset_id(s)
    s["sourceHash"] = e["sourceHash"] = "b" * 64
    new_key = asset_id(s)
    e["sourceImageRef"] = new_key
    for field in ("assets", "prepared_image_hashes"):
        other[field][new_key] = other[field].pop(old_key)
    assert result(other, decision(other, houseGroup="different-house"), ledger)[0]["status"] == "pending"


def test_benchmark_cannot_enter_training_or_change_to_training_later():
    r = intake()
    assert result(r, decision(r, benchmark=True))[0]["status"] == "pending"
    item, ledger = result(r, decision(r, split="test", benchmark=True))
    assert item["status"] == "approved_candidate" and item["split"] == "test"
    assert result(r, decision(r), ledger)[0]["status"] == "pending"


def test_curator_rejection_is_retained():
    r = intake()
    assert result(r, decision(r, outcome="rejected"))[0]["status"] == "rejected"


def test_duplicate_intakes_or_decisions_fail_closed():
    r = intake()
    with pytest.raises(ValueError, match="duplicate intake"):
        build_queue([r, r])
    with pytest.raises(ValueError, match="duplicate curator"):
        build_queue([r], [decision(r), decision(r)])


def test_same_submission_id_for_different_owners_is_not_cross_authorized():
    a, b = intake(), intake(owner="owner-2")
    report, _ = build_queue([a, b], [decision(a)])
    assert report["items"][0]["status"] == "approved_candidate"
    assert report["items"][1]["status"] == "pending"


def test_uploader_hash_cannot_replay_curator_approval_on_changed_review():
    r = intake()
    approved = decision(r)
    r["review"]["examples"][0]["humanLabel"] = "window"
    item, ledger = result(r, approved)
    assert item["status"] == "pending"
    assert "exact intake revision" in " ".join(item["reasons"])
    assert ledger["groups"] == {}


def test_valid_png_header_and_crc_do_not_hide_invalid_compressed_pixels():
    r = intake()
    s = r["review"]["sheets"][0]
    key = asset_id(s)
    raw = base64.b64decode(r["assets"][key].split(",")[1])
    # Keep a valid PNG chunk layout and CRC, but break the zlib pixel stream.
    offset = 8
    chunks = [raw[:8]]
    while offset < len(raw):
        length = struct.unpack(">I", raw[offset:offset + 4])[0]
        kind = raw[offset + 4:offset + 8]
        if kind == b"IDAT":
            data = b"invalid pixel stream"
            chunks.append(struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data)))
        else:
            chunks.append(raw[offset:offset + length + 12])
        offset += length + 12
    corrupt = b"".join(chunks)
    with Image.open(io.BytesIO(corrupt)) as im:
        im.verify()  # This alone is insufficient, which the gate must account for.
    r["assets"][key] = "data:image/png;base64," + base64.b64encode(corrupt).decode()
    r["prepared_image_hashes"][key] = hashlib.sha256(corrupt).hexdigest()
    item, ledger = result(r, decision(r))
    assert item["status"] == "pending"
    assert "invalid prepared image" in item["reasons"]
    assert ledger["groups"] == {}
