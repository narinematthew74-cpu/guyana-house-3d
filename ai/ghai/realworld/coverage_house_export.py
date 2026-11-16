"""Export a saved coverage arm as an editable project using measured dimensions."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import median

import numpy as np

from ..benchmark.manifest import canonical
from ..dimensions import parse_length
from ..normalize import normalize
from ..schemas import SheetAnnotation
from ..to_house import ConversionError, project_document, to_house
from ..validate import validate_annotation
from .coverage_isolation_metrics import _arm_identity, _matrix, _model_identity, _points
from .coverage_isolation_replay import SCHEMA as REPLAY_SCHEMA
from .coverage_review import ReviewError, _read_report, _room_trace_target, review_payload

ANCHOR_SCHEMA = "ghai.coverage-house-anchors/1"
EXPORT_SCHEMA = "ghai.coverage-house-export/1"
SOURCE_FRAME = "exif-oriented-source-pixels"
ARMS = ("A", "B", "C")
MAX_ANCHOR_BYTES = 64 * 1024
MIN_ANCHOR_PIXELS = 10
MAX_SCALE_SPREAD = .02
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_HASH = re.compile(r"[a-f0-9]{64}")
_STATUSES_WITH_ANNOTATION = ("ok", "normalization-failed", "conversion-failed", "validation-failed")
_NON_RAW_FIELDS = ("reviewPolicy", "roomRecoveryPreview", "sheetScreeningPreview")


def _dimension_file(path):
    path = Path(path)
    if not path.is_file() or path.stat().st_size > MAX_ANCHOR_BYTES:
        raise ReviewError("Anchor input must be a regular JSON file of at most 64 KiB")
    anchors, digest = _read_report(path)
    keys = {"schema", "caseId", "sourceSha256", "sourceSize", "coordinateFrame", "geometryBasis", "dimensions"}
    if not isinstance(anchors, dict) or set(anchors) != keys or anchors["schema"] != ANCHOR_SCHEMA:
        raise ReviewError(f"Expected a complete {ANCHOR_SCHEMA} object")
    if not isinstance(anchors["caseId"], str) or not _ID.fullmatch(anchors["caseId"]):
        raise ReviewError("Anchor caseId must match a safe saved case ID")
    if not isinstance(anchors["sourceSha256"], str) or not _HASH.fullmatch(anchors["sourceSha256"]):
        raise ReviewError("Anchor sourceSha256 must identify the saved drawing")
    size = anchors["sourceSize"]
    if not isinstance(size, list) or len(size) != 2 or any(type(n) is not int or n <= 0 for n in size) or math.prod(size) > 12_000_000:
        raise ReviewError("Anchor sourceSize must be the bounded original oriented image size")
    if anchors["coordinateFrame"] != SOURCE_FRAME or anchors["geometryBasis"] != "undistorted-sheet":
        raise ReviewError("Use oriented source pixels and independently confirm an undistorted sheet")
    if not isinstance(anchors["dimensions"], list) or not 1 <= len(anchors["dimensions"]) <= 8:
        raise ReviewError("Provide between one and eight independently known dimensions")
    return anchors, digest


def _uniform_registration(arm):
    provenance = arm["provenance"]
    preparation = provenance.get("preparation") or {}
    if not isinstance(preparation, dict):
        raise ReviewError("Invalid saved drawing preparation record")
    if provenance.get("rect") or preparation.get("rectified"):
        raise ReviewError("The saved drawing used perspective rectification. Export requires an undistorted scan or drawing.")
    matrix = _matrix(provenance.get("sourceToPrepared"))
    if matrix[2, 2] == 0:
        raise ReviewError("Source registration is projective. Export requires a uniform source-to-prepared scale.")
    matrix = matrix / matrix[2, 2]
    linear = matrix[:2, :2]
    gram = linear.T @ linear
    magnitude = gram[0, 0]
    if (not np.allclose(matrix[2], (0, 0, 1), rtol=0, atol=1e-12)
            or np.linalg.det(linear) <= 0 or magnitude <= 0
            or not np.allclose(gram, np.eye(2) * magnitude, rtol=1e-6, atol=magnitude * 1e-6)):
        raise ReviewError("Source registration distorts or reflects the drawing. Export requires a uniform source-to-prepared scale.")
    return matrix


def _endpoints(points, size):
    if not isinstance(points, list) or len(points) != 2:
        raise ReviewError("A dimension needs two source-pixel endpoints")
    for point in points:
        if not isinstance(point, list) or len(point) != 2 or any(
            type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v < bound
            for v, bound in zip(point, size, strict=True)
        ):
            raise ReviewError("Dimension endpoints must be finite coordinates inside the declared drawing")
    return points


def _scale(anchors, matrix, prepared_size):
    evidence, seen = [], set()
    for item in anchors["dimensions"]:
        if not isinstance(item, dict) or set(item) != {"length", "endpoints"}:
            raise ReviewError("Each dimension requires length and endpoints")
        text = item["length"]
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= 80 or re.search(r"/\s*0+(?!\d)", text):
            raise ReviewError("Dimension length must have a valid explicit unit")
        length = parse_length(text)
        if length.metres is None or not math.isfinite(length.metres) or length.metres <= 0:
            raise ReviewError("Dimension length must be positive with an explicit unit, like 36ft or 12000mm")
        source_points = _endpoints(item["endpoints"], anchors["sourceSize"])
        edge = tuple(sorted(tuple(point) for point in source_points))
        if edge in seen:
            raise ReviewError("Measurements cannot reuse the exact same endpoints")
        seen.add(edge)
        prepared_points = _endpoints(_points(source_points, matrix), prepared_size)
        span = math.dist(*prepared_points)
        if span < MIN_ANCHOR_PIXELS or math.dist(*source_points) < MIN_ANCHOR_PIXELS:
            raise ReviewError(f"Dimension anchors must span at least {MIN_ANCHOR_PIXELS} pixels")
        evidence.append({"length": text, "metres": length.metres, "sourceEndpoints": source_points,
                         "preparedEndpoints": prepared_points, "preparedPixels": span,
                         "metresPerPreparedPixel": length.metres / span})
    values = [item["metresPerPreparedPixel"] for item in evidence]
    mpp = median(values)
    spread = (max(values) - min(values)) / mpp
    if spread > MAX_SCALE_SPREAD:
        raise ReviewError(f"Dimensions imply inconsistent scales ({spread:.1%} spread). Check units, endpoints and drawing distortion.")
    return mpp, spread, evidence


def _raw_case(report_path, anchors, arm_name):
    path = Path(report_path)
    if not path.is_file():
        raise ReviewError("Expected a regular saved coverage report")
    report, digest = _read_report(path)
    if not isinstance(report, dict) or any(field in report for field in _NON_RAW_FIELDS):
        raise ReviewError("Use the original raw coverage report from the local run")
    view = review_payload(report)
    case_id = anchors["caseId"]
    viewed = next((row for row in view["cases"] if row["caseId"] == case_id), None)
    if viewed is None or "roomTrace" not in viewed:
        raise ReviewError("Saved report has no permitted, registered matching drawing")
    intake = _room_trace_target(report, case_id, viewed["sourceAttachment"])
    if intake.get("split") == "excluded":
        raise ReviewError("The saved case is excluded from evaluation")
    if (intake["source"]["sha256"] != anchors["sourceSha256"]
            or viewed["sourceAttachment"]["size"] != anchors["sourceSize"]):
        raise ReviewError("Anchor fingerprint or dimensions do not match the saved source")
    saved = next(row for row in report["cases"] if row["caseId"] == case_id)
    arm = saved["arms"].get(arm_name)
    if not arm or arm.get("schemaVersion") != REPLAY_SCHEMA or arm.get("engine") != "E0":
        raise ReviewError(f"A raw E0 replay for arm {arm_name} is required")
    if arm.get("status") not in _STATUSES_WITH_ANNOTATION or not arm.get("annotation"):
        raise ReviewError(f"Arm {arm_name} has no usable saved extraction")
    provenance = arm["provenance"]
    protocol_sha = report.get("protocolSha256")
    if not isinstance(report.get("protocol"), dict) or canonical(report["protocol"]) != protocol_sha:
        raise ReviewError("Saved report protocol does not match its fingerprint")
    if (provenance.get("sourceHashKind") != "original-file" or provenance.get("sourceSize") != anchors["sourceSize"]
            or not isinstance(provenance.get("preparedSize"), list)):
        raise ReviewError("Selected arm must have its own saved source registration")
    model = provenance.get("model")
    _arm_identity(intake, arm, arm_name, _matrix(provenance.get("sourceToPrepared")), provenance["preparedSize"],
                  protocol_sha, _model_identity(model))
    if model["kind"] == "oracle":
        raise ReviewError("Use a saved recognition arm to export a house")
    annotation = SheetAnnotation.model_validate(arm["annotation"])
    if (annotation.producedBy.get("kind") != "model" or annotation.houseId != case_id
            or annotation.documentId != intake["sheetId"] or annotation.image.sha256 != anchors["sourceSha256"]
            or annotation.level != "L0" or annotation.sheetKind != "floor_plan"
            or [annotation.image.width, annotation.image.height] != provenance["preparedSize"]):
        raise ReviewError("Saved annotation does not match the selected sheet, source or prepared frame")
    validation = validate_annotation(annotation)
    if not validation.ok:
        raise ReviewError("Saved annotation failed validation: " + "; ".join(validation.errors))
    return arm, annotation, saved, intake, digest


def _basename(name):
    leaf = re.split(r"[/\\]", name)[-1]
    if not leaf or leaf in (".", "..") or len(leaf) > 255 or any(ord(c) < 32 or c in '<>:"|?*' for c in leaf):
        raise ReviewError("Saved source must have a safe filename")
    return leaf


def build_project(report_path, anchors_path, *, arm="A", name=None, synthetic_regression=False):
    """Build a versioned project and keep the original report and anchors read-only."""
    if arm not in ARMS or type(synthetic_regression) is not bool:
        raise ReviewError("Choose arm A, B or C and an explicit synthetic override")
    saved_anchors, anchor_sha = _dimension_file(anchors_path)
    saved_arm, annotation, saved_case, intake, report_sha = _raw_case(report_path, saved_anchors, arm)
    model_provenance = saved_arm["provenance"]
    matrix = _uniform_registration(saved_arm)
    mpp, scale_spread, measurements = _scale(saved_anchors, matrix, model_provenance["preparedSize"])
    basename = _basename(annotation.image.file)
    project_name = f"{Path(basename).stem[:70]} — arm {arm}" if name is None else name
    if (not isinstance(project_name, str) or not project_name.strip() or len(project_name.strip()) > 80
            or any(ord(c) < 32 for c in project_name)):
        raise ReviewError("Project name must be between 1 and 80 characters")
    project_name = project_name.strip()
    prior_scale = annotation.metresPerPixel
    annotation = annotation.model_copy(update={"metresPerPixel": mpp, "image": annotation.image.model_copy(update={"file": basename})})
    normalized = normalize([annotation], house_id=annotation.houseId, scale_basis="Declared source-pixel dimensions mapped into the saved prepared sheet")
    result = to_house(normalized, name=project_name)
    if result.errors:
        raise ReviewError("House conversion failed validation: " + "; ".join(result.errors))
    identity = hashlib.sha256(f"{report_sha}:{anchor_sha}:{arm}".encode("ascii")).hexdigest()[:16]
    project_id = f"coverage-{arm.lower()}-{identity}"
    document = project_document(result.house, project_id, project_name)
    document["project"]["coverageExport"] = {
        "schema": EXPORT_SCHEMA,
        "caseId": intake["caseId"], "savedKind": saved_case.get("kind"),
        "kind": "synthetic-regression" if synthetic_regression else saved_case.get("kind"),
        "arm": arm, "savedArmStatus": saved_arm["status"], "reportSha256": report_sha,
        "anchorsSha256": anchor_sha, "protocolSha256": model_provenance["protocolSha256"],
        "modelConfigSha256": model_provenance["model"]["configSha256"],
        "checkpointSha256": model_provenance["model"].get("checkpointSha256"),
        "sourceSha256": saved_anchors["sourceSha256"], "sourceSize": saved_anchors["sourceSize"],
        "sourceFrame": SOURCE_FRAME, "sourceToPrepared": model_provenance["sourceToPrepared"],
        "preparedSize": model_provenance["preparedSize"], "geometryBasis": saved_anchors["geometryBasis"],
        "sourceFloorId": intake.get("floorId"), "dimensions": measurements,
        "metresPerPreparedPixel": mpp, "priorMetresPerPreparedPixel": prior_scale, "scaleSpread": scale_spread,
        "assumptions": result.house["source"]["assumptions"], "conversionWarnings": result.warnings,
        "scope": "Editable draft created from a single saved floor-plan extraction. Dimensions are supplied by the source reviewer.",
    }
    return document


def export_project(report_path, anchors_path, out, **kwargs):
    """Write exactly one importable project to a new local file."""
    destination = Path(out)
    if not destination.name.lower().endswith(".project.json") or destination.exists():
        raise ReviewError("Output must be a new .project.json file")
    document = build_project(report_path, anchors_path, **kwargs)
    payload = json.dumps(document, indent=2, allow_nan=False) + "\n"
    if len(payload.encode("utf-8")) > 5 * 1024 * 1024:
        raise ReviewError("Project would exceed the app's 5 MiB import limit")
    stream = destination.open("x", encoding="utf-8", newline="\n")
    try:
        with stream:
            stream.write(payload)
    except OSError:
        destination.unlink(missing_ok=True)
        raise
    return document


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True, help="Raw local coverage report")
    parser.add_argument("--anchors", required=True, help="Declared dimensions in oriented source pixels")
    parser.add_argument("--arm", choices=ARMS, default="A")
    parser.add_argument("--name", help="Editable project name")
    parser.add_argument("--synthetic-regression", action="store_true", help="Record a known generated source")
    parser.add_argument("--out", required=True, help="New local .project.json path")
    args = parser.parse_args(argv)
    try:
        document = export_project(args.report, args.anchors, args.out, arm=args.arm, name=args.name,
                                  synthetic_regression=args.synthetic_regression)
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError, ConversionError) as error:
        print(f"House export blocked: {error}")
        return 2
    project = document["project"]
    house = project["house"]
    print(f"Created editable draft from arm {args.arm} with {len(house['walls'])} walls, "
          f"{len(house['openings'])} openings and {len(house['rooms'])} rooms.")
    print(f"Import {args.out} through Editor → Projects → Import.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
