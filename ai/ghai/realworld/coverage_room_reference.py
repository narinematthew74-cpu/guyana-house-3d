"""Score a complete human room reference against saved local A/B/C detections."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re

from shapely.geometry import Polygon

from ..schemas import SheetAnnotation
from .coverage_isolation_metrics import ARMS, CLASSES, evaluate_case
from .coverage_review import ReviewError, _read_report, _room_trace_target, review_payload

REFERENCE_SCHEMA = "ghai.local-room-reference/1"
MAX_REFERENCE_BYTES = 2 * 1024 * 1024
MAX_ROOMS = 200
MAX_CORNERS = 100


def _load_reference(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_REFERENCE_BYTES + 1)
    if len(raw) > MAX_REFERENCE_BYTES:
        raise ReviewError("Room reference exceeds 2 MiB")
    def unique(pairs):
        record = {}
        for key, value in pairs:
            if key in record:
                raise ReviewError("Duplicate JSON key in room reference")
            record[key] = value
        return record

    def invalid(value):
        raise ReviewError(f"Nonfinite JSON constant in room reference: {value}")

    record = json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)
    if not isinstance(record, dict) or record.get("schema") != REFERENCE_SCHEMA or record.get("allRoomsTraced") is not True:
        raise ReviewError("A complete human room reference is required")
    annotation = record.get("annotation")
    if not isinstance(annotation, dict) or annotation.get("schema") != "ghx.annotation/1":
        raise ReviewError("Expected a ghx.annotation/1 room reference")
    annotation = SheetAnnotation.model_validate(annotation)
    if (annotation.producedBy.get("kind") != "human" or annotation.metresPerPixel is not None
            or not 1 <= len(annotation.objects) <= MAX_ROOMS
            or any(obj.label != "room" or obj.geometry.type != "polygon" or not 3 <= len(obj.geometry.points) <= MAX_CORNERS
                   for obj in annotation.objects)):
        raise ReviewError("The reference must contain human-traced room polygons in source pixels")
    seen = set()
    for room in annotation.objects:
        polygon = Polygon(room.geometry.points)
        if polygon.is_empty or not polygon.is_valid or polygon.area <= 0:
            raise ReviewError(f"Invalid room boundary: {room.id}")
        boundary = polygon.simplify(0).normalize().wkb
        if boundary in seen:
            raise ReviewError(f"Duplicate room boundary: {room.id}")
        seen.add(boundary)
    return record.get("caseId"), annotation, hashlib.sha256(raw).hexdigest()


def _bound_room_reference(report_path, reference_path):
    """Load and bind the complete reference to the saved intake and registration."""
    report, report_sha = _read_report(report_path)
    view = review_payload(report)
    case_id, annotation, reference_sha = _load_reference(reference_path)
    viewed = next((case for case in view["cases"] if case["caseId"] == case_id), None)
    if viewed is None or "roomTrace" not in viewed:
        raise ReviewError("The room reference does not identify a verified drawing case in this saved run")
    attachment = viewed["sourceAttachment"]
    case = _room_trace_target(report, case_id, attachment)
    if (annotation.houseId != case_id or annotation.documentId != case["sheetId"]
            or annotation.image.sha256 != case["source"]["sha256"]
            or [annotation.image.width, annotation.image.height] != attachment["size"]):
        raise ReviewError("Room reference sheet identity, image hash or oriented dimensions differ from the saved drawing")
    saved = next(item for item in report["cases"] if item["caseId"] == case_id)
    protocol_sha = report.get("protocolSha256")
    if not isinstance(protocol_sha, str) or not re.fullmatch(r"[a-f0-9]{64}", protocol_sha):
        raise ReviewError("Saved comparison is missing a protocol fingerprint")
    case = {**case, "protocolSha256": protocol_sha,
            "labelEligibility": {label: "complete" if label == "room" else "unknown" for label in CLASSES}}
    return case, annotation, saved, viewed, report_sha, reference_sha


def _score_room_arms(case, annotation, arms):
    """Score only extraction for the supplied variants of the saved annotations."""
    # Conversion results are deliberately excluded. Image-coordinate truth is
    # enough to score extraction and supplies no independent physical scale.
    arms = {name: {**arm, "houseModel": None} for name, arm in arms.items() if name in ARMS}
    scored = evaluate_case(case, annotation, arms)
    truth = scored["reference"]["room"]
    if not truth["eligible"]:
        raise ReviewError(truth.get("reason") or "Room reference geometry is unavailable for scoring")
    results = {}
    for name in ARMS:
        arm = scored["arms"][name]
        room = arm["extraction"]["classes"]["room"]
        results[name] = {"status": room["status"], "instances": room["instances"], "roomOverlap": room["roomOverlap"]}
        if "metricError" in arm:
            results[name]["reason"] = arm["metricError"]
    return truth, results


def score_saved_rooms(report_path, reference_path):
    """Rescore extraction only. Original report and model files are read-only."""
    case, annotation, saved, viewed, report_sha, reference_sha = _bound_room_reference(report_path, reference_path)
    truth, results = _score_room_arms(case, annotation, saved["arms"])
    return {"schema": "ghai.local-room-scores/1", "caseId": case["caseId"], "kind": viewed["kind"],
            "reportSha256": report_sha, "referenceSha256": reference_sha, "roomsTraced": truth["count"],
            "matchIoUThreshold": .5, "arms": results}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True)
    parser.add_argument("--reference", required=True)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        result = score_saved_rooms(args.report, args.reference)
        text = json.dumps(result, indent=2, allow_nan=False) + "\n"
        with args.out.open("x", encoding="utf-8") as stream:
            stream.write(text)
    except (OSError, RecursionError, ValueError) as error:
        print(f"Room scoring blocked: {error}")
        return 2
    print(f"Reference rooms: {result['roomsTraced']}")
    for name, arm in result["arms"].items():
        score = arm["instances"]
        if score is None:
            print(f"Arm {name}: {arm['status']}")
            continue
        overlap = arm["roomOverlap"]
        print(f"Arm {name}: matched={score['matched']}, missed={len(score['missedIds'])}, "
              f"extra={len(score['falsePositiveIds'])}, merged={overlap['mergedPredictedRooms']}, "
              f"split={overlap['splitReferenceSpaces']}, F1={score['f1']:.3f}")
    print(f"Room scores: {args.out}")
    return 0 if all(arm["instances"] is not None for arm in result["arms"].values()) else 2


if __name__ == "__main__":
    raise SystemExit(main())
