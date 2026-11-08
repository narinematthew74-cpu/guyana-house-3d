"""Offline, fail-closed curation of consented human feedback.

This produces a queue, never segmentation masks or training-ready data. Curator
decisions are a separate trusted operator input, not fields accepted from users.
Sparse labels must become complete independently checked annotations before a
dataset adapter may use them. The split ledger is persisted by the caller.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import math
from datetime import datetime

from PIL import Image

SUPPORTED = frozenset(("wall", "door", "window", "room"))
SPLITS = frozenset(("train", "validation", "test"))
CONSENT_VERSION = "ghx.training-consent/1"


def review_checksum(record):
    """Operator revision binding independent of uploader-supplied payload_hash."""
    value = {key: record.get(key) for key in ("id", "owner_id", "project_id", "status", "review", "consent", "prepared_image_hashes")}
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()).hexdigest()


def asset_id(sheet):
    return ":".join((sheet["sourceHash"], sheet["modelVersion"], sheet["pipelineVersion"],
                     f'{sheet["width"]}x{sheet["height"]}'))


def _geometry(g, sheet, segmentation=False):
    if not isinstance(g, dict) or g.get("type") not in ("polygon", "polyline", "box", "points"):
        return False
    points = g.get("points")
    kind = g["type"]
    if segmentation and kind not in ("polygon", "box"):
        return False
    if not isinstance(points, list) or len(points) < (3 if kind == "polygon" else 1 if kind == "points" else 2):
        return False
    if any(not isinstance(p, list) or len(p) != 2 or any(type(v) not in (int, float) or not math.isfinite(v) for v in p)
           or not (0 <= p[0] <= sheet["width"] and 0 <= p[1] <= sheet["height"]) for p in points):
        return False
    if kind == "box":
        return len(points) == 2 and points[1][0] > points[0][0] and points[1][1] > points[0][1]
    if kind == "polygon":
        from shapely.geometry import Polygon
        shape = Polygon(points)
        return shape.is_valid and shape.area > 0
    return kind == "points" or any(p != points[0] for p in points)


def _key(value):
    return tuple(value.get(k) for k in ("documentId", "sourceHash", "modelVersion", "pipelineVersion"))


def _image_reason(record, sheet):
    key = asset_id(sheet)
    image = record.get("assets", {}).get(key)
    digest = record.get("prepared_image_hashes", {}).get(key)
    if not isinstance(image, str) or not image.startswith("data:image/png;base64,") or not digest:
        return "missing prepared image or checksum"
    try:
        if len(image) > 16 * 1024 * 1024:
            return "prepared image exceeds size limit"
        raw = base64.b64decode(image.split(",", 1)[1], validate=True)
        if hashlib.sha256(raw).hexdigest() != digest:
            return "prepared image checksum mismatch"
        with Image.open(io.BytesIO(raw)) as im:
            if im.format != "PNG" or im.size != (sheet["width"], sheet["height"]) or im.width * im.height > 32_000_000:
                return "prepared image dimensions or format mismatch"
            im.verify()
        # PNG verify checks chunks/checksums, but does not decompress IDAT.
        # Reopen and decode after dimension bounds so invalid pixel data fails.
        with Image.open(io.BytesIO(raw)) as im:
            im.load()
    except Exception:
        return "invalid prepared image"
    return None


def _validate_review(record):
    review = record.get("review")
    if not isinstance(review, dict) or review.get("schemaVersion") != 1:
        raise ValueError("invalid review schema")
    sheets, examples = review.get("sheets"), review.get("examples")
    if not isinstance(sheets, list) or not sheets or not isinstance(examples, list):
        raise ValueError("missing review sheets or examples")
    keys, ids = set(), set()
    for s in sheets:
        if any(not isinstance(s.get(k), str) or not s[k] for k in ("documentId", "sourceHash", "modelVersion", "pipelineVersion", "sourceDocument", "sourceView")):
            raise ValueError("invalid sheet provenance")
        if len(s["sourceHash"]) != 64 or any(c not in "0123456789abcdef" for c in s["sourceHash"]):
            raise ValueError("invalid source hash")
        if type(s.get("width")) is not int or type(s.get("height")) is not int or min(s["width"], s["height"]) <= 0 or s["width"] * s["height"] > 32_000_000:
            raise ValueError("invalid sheet dimensions")
        if s.get("coordinateFrame") != "prepared-sheet-pixels" or type(s.get("sourcePage")) is not int or s["sourcePage"] < 1:
            raise ValueError("invalid coordinate provenance")
        if _key(s) in keys:
            raise ValueError("duplicate sheet")
        keys.add(_key(s))
        objects = s.get("objects")
        if not isinstance(objects, list) or len({o.get("id") for o in objects}) != len(objects):
            raise ValueError("duplicate or invalid source objects")
        for o in objects:
            if not o.get("id") or not isinstance(o.get("label"), str) or not _geometry(o.get("geometry"), s):
                raise ValueError("invalid source object")
    for e in examples:
        if not isinstance(e, dict) or not e.get("exampleId") or e["exampleId"] in ids:
            raise ValueError("duplicate or invalid feedback ID")
        ids.add(e["exampleId"])
        s = next((s for s in sheets if _key(s) == _key(e)), None)
        if not s or not e.get("objectId") or e.get("reviewer") != record.get("owner_id"):
            raise ValueError("feedback owner or source mismatch")
        if any(e.get(k) != s[k] for k in ("sourceDocument", "sourcePage", "sourceView", "coordinateFrame")) or e.get("sourceImageRef") != asset_id(s):
            raise ValueError("feedback provenance mismatch")
        if not _geometry(e.get("sourceGeometry"), s) or not _geometry(e.get("humanGeometry"), s):
            raise ValueError("invalid feedback geometry")
        try:
            datetime.fromisoformat(e["timestamp"].replace("Z", "+00:00"))
        except (KeyError, ValueError, TypeError):
            raise ValueError("invalid feedback timestamp") from None
        original = next((o for o in s["objects"] if o["id"] == e["objectId"]), None)
        if e.get("humanCreated") is True:
            if original or e.get("aiPrediction") is not None or e.get("aiConfidence") is not None:
                raise ValueError("human-created object has an AI prediction")
        elif not original or any(e.get(ek) != original.get(ok) for ek, ok in (("aiPrediction", "label"), ("aiConfidence", "confidence"), ("aiAttributes", "attributes"), ("sourceGeometry", "geometry"))):
            raise ValueError("original AI prediction changed")
        if e.get("correctionType") not in ("acceptance", "correction", "manual_addition", "false_positive", "attribute_correction", "geometry_correction", "uncertain"):
            raise ValueError("invalid correction type")
        negative = e["correctionType"] == "false_positive" or (original and e.get("humanLabel") != original["label"])
        expected = "ambiguous" if e["correctionType"] == "uncertain" else "negative" if negative else "positive"
        if e.get("polarity") != expected or ((e["correctionType"] in ("uncertain", "false_positive")) != (e.get("humanLabel") is None)):
            raise ValueError("invalid correction semantics")
    return sheets, examples


def _claim(ledger, source, prepared, group, split, benchmark):
    """Both upload hashes and prepared-image hashes stay in one frozen house split."""
    groups, sources = ledger["groups"], ledger["sources"]
    previous = groups.get(group)
    current = {"split": split, "benchmark": benchmark}
    if previous is not None and previous != current:
        raise ValueError("house group split or benchmark classification changed")
    for key in (f"source:{source}", f"prepared:{prepared}"):
        if key in sources and sources[key] != group:
            raise ValueError("same drawing belongs to conflicting house groups")
    groups[group] = current
    for key in (f"source:{source}", f"prepared:{prepared}"):
        sources[key] = group


def build_queue(records, decisions=(), ledger=None):
    """Return (report, updated ledger); input order preserves append-only review history.

    Decision shape: ownerId, intakeId, documentId, sourceHash, modelVersion, pipelineVersion,
    payloadHash, reviewChecksum, reviewer, outcome (approved/rejected), and for approval: houseGroup,
    split, benchmark, completeSheetReviewed, segmentationGeometryChecked,
    commercialRightsChecked. Decisions are operator-authored, never uploader input.
    """
    ledger = copy.deepcopy(ledger or {"schema": "ghx.feedback-splits/1", "groups": {}, "sources": {}})
    if ledger.get("schema") != "ghx.feedback-splits/1" or not isinstance(ledger.get("groups"), dict) or not isinstance(ledger.get("sources"), dict):
        raise ValueError("invalid split ledger")
    records, decisions = list(records), list(decisions)
    decision_keys = [(d.get("ownerId"), d.get("intakeId"), *_key(d)) for d in decisions]
    if len(set(decision_keys)) != len(decision_keys):
        raise ValueError("duplicate curator decisions")
    if len({(r.get("owner_id"), r.get("id")) for r in records}) != len(records):
        raise ValueError("duplicate intake records; export current database state")
    # A repeated submission is a newer snapshot, not another independent label.
    # Database created_at is trusted; human feedback timestamps are not used for
    # ordering different intake records. Withdrawal never resurrects that row.
    records.sort(key=lambda r: (r.get("created_at", ""), str(r.get("id", ""))))
    newest = {}
    for record in records:
        for e in (record.get("review") or {}).get("examples", []):
            newest[(record.get("owner_id"), record.get("project_id"), *_key(e), e.get("objectId"))] = record.get("id")
    report = {"schema": "ghx.feedback-queue/1", "trainingReady": False,
              "note": "Candidate queue only. No masks, weight updates or training-ready datasets are produced.", "items": []}
    for record in records:
        base = {"intakeId": record.get("id"), "ownerId": record.get("owner_id"), "projectId": record.get("project_id")}
        if record.get("status") == "withdrawn":
            report["items"].append({**base, "status": "excluded", "reasons": ["consent withdrawn"]})
            continue
        consent = record.get("consent", {})
        if record.get("status") != "pending" or consent.get("version") != CONSENT_VERSION or any(consent.get(k) is not True for k in ("training", "rightsConfirmed", "redacted")):
            report["items"].append({**base, "status": "excluded", "reasons": ["missing current training consent, rights or redaction"]})
            continue
        if not record.get("owner_id") or not record.get("id") or not record.get("payload_hash"):
            report["items"].append({**base, "status": "excluded", "reasons": ["missing intake provenance"]})
            continue
        try:
            sheets, examples = _validate_review(record)
            base["reviewChecksum"] = review_checksum(record)
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            report["items"].append({**base, "status": "excluded", "reasons": [str(error)]})
            continue
        for sheet in sheets:
            latest = {}
            for example in examples:
                if _key(example) == _key(sheet):
                    latest[example["objectId"]] = example
            decision = next((d for d in decisions if d.get("ownerId") == record["owner_id"] and d.get("intakeId") == record["id"] and _key(d) == _key(sheet)), None)
            reasons = []
            image_reason = _image_reason(record, sheet)
            if image_reason:
                reasons.append(image_reason)
            sheet_status = "pending"
            split = None
            if decision:
                if not decision.get("reviewer") or decision["reviewer"] == record["owner_id"] or decision.get("payloadHash") != record["payload_hash"] or decision.get("reviewChecksum") != base["reviewChecksum"]:
                    reasons.append("curator must be independent and review the exact intake revision")
                elif decision.get("outcome") == "rejected":
                    sheet_status = "rejected"
                    reasons.append("independent curator rejected the sheet")
                elif decision.get("outcome") == "approved":
                    if any(decision.get(k) is not True for k in ("completeSheetReviewed", "segmentationGeometryChecked", "commercialRightsChecked")):
                        reasons.append("complete sheet, pixel target geometry and commercial rights must be checked")
                    unresolved = [o["id"] for o in sheet["objects"] if o["label"] in SUPPORTED and (o["id"] not in latest or latest[o["id"]].get("correctionType") == "uncertain")]
                    if unresolved:
                        reasons.append("unresolved predicted structural objects: " + ", ".join(unresolved))
                    if any(e.get("correctionType") == "uncertain" for e in latest.values()):
                        reasons.append("sheet still contains uncertain feedback")
                    group, split, benchmark = decision.get("houseGroup"), decision.get("split"), decision.get("benchmark")
                    if not isinstance(group, str) or not group.strip() or split not in SPLITS or type(benchmark) is not bool or (benchmark and split != "test"):
                        reasons.append("explicit house group and valid frozen split required; benchmarks are test-only")
                    if not reasons:
                        candidate_ledger = copy.deepcopy(ledger)
                        try:
                            _claim(candidate_ledger, sheet["sourceHash"], record["prepared_image_hashes"][asset_id(sheet)], group, split, benchmark)
                        except ValueError as error:
                            reasons.append(str(error))
                        else:
                            ledger = candidate_ledger
                            sheet_status = "approved_candidate"
                else:
                    reasons.append("invalid curator outcome")
            for e in latest.values():
                item_reasons = list(reasons)
                status = sheet_status
                if newest.get((record["owner_id"], record.get("project_id"), *_key(e), e["objectId"])) != record["id"]:
                    item_reasons.append("superseded by a newer intake snapshot")
                    status = "excluded"
                elif e.get("correctionType") == "uncertain":
                    item_reasons.append("ambiguous human label")
                    status = "excluded"
                elif e.get("correctionType") == "false_positive":
                    item_reasons.append("false positive requires independently annotated pixel replacement target")
                    status = "excluded"
                elif e.get("humanLabel") not in SUPPORTED:
                    item_reasons.append("unsupported segmentation class; retained for a future detector")
                    status = "excluded"
                elif not _geometry(e["humanGeometry"], sheet, segmentation=True):
                    item_reasons.append("pixel target area missing; sparse points or polylines are insufficient")
                    status = "excluded"
                report["items"].append({**base, "documentId": sheet["documentId"], "sourceHash": sheet["sourceHash"],
                    "preparedImageSha256": record.get("prepared_image_hashes", {}).get(asset_id(sheet)),
                    "exampleId": e["exampleId"], "objectId": e["objectId"], "humanLabel": e.get("humanLabel"),
                    "modelVersion": sheet["modelVersion"], "pipelineVersion": sheet["pipelineVersion"],
                    "status": status, "split": split if status == "approved_candidate" else None,
                    "houseGroup": decision.get("houseGroup") if status == "approved_candidate" else None,
                    "benchmark": decision.get("benchmark") if status == "approved_candidate" else None,
                    "curatorReviewer": decision.get("reviewer") if status == "approved_candidate" else None,
                    "payloadHash": record["payload_hash"],
                    "reasons": item_reasons or (["awaiting independent complete-sheet curation"] if status == "pending" else [])})
            if not latest:
                report["items"].append({**base, "documentId": sheet["documentId"], "status": "excluded", "reasons": ["no feedback on this sheet"]})
    report["counts"] = {status: sum(i["status"] == status for i in report["items"]) for status in ("pending", "rejected", "excluded", "approved_candidate")}
    return report, ledger
