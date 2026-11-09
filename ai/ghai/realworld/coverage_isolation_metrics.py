"""Research-only, failure-aware paired scoring in one prepared-sheet frame.

References are independently supplied SheetAnnotation records in EXIF-oriented
source pixels. Unknown classes are never converted into empty negative truth.
This module does not run inference, repair geometry, or import research models.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations
import hashlib
import json
import math
import re

import numpy as np
from shapely.geometry import LineString, Polygon, box

from ..benchmark.metrics import boundary_metrics, match_instances, reconstructed_wall_mask

CLASSES = ("room", "door", "window", "wall")
ARMS = ("A", "B", "C")
STAGES = ("extraction", "reconstruction")
MERGE_DEFINITION = "One prediction covers >=25% of each of at least two reference instances."
SPLIT_DEFINITION = "At least two predictions each cover >=10% of one reference, with >=50% of each prediction inside it."


def _json(value):
    return value.model_dump(by_alias=True, mode="json") if hasattr(value, "model_dump") else value


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _hash(value):
    return isinstance(value, str) and re.fullmatch(r"[a-fA-F0-9]{64}", value) is not None


def _model_identity(value):
    if not isinstance(value, dict) or value.get("kind") not in ("oracle", "callback", "checkpoint") or not isinstance(value.get("config"), dict):
        raise ValueError("Unverified model identity/configuration")
    if value.get("configSha256") != _digest(value["config"]):
        raise ValueError("Model configuration hash does not match its declared configuration")
    channels = ["background", "wall", "door", "window", "room"]
    if value.get("classes") != channels or value["config"].get("classes") != channels or value["config"].get("inputSize") != value.get("inputSize"):
        raise ValueError("Model channel/input configuration mismatch")
    if not isinstance(value.get("inputSize"), int) or isinstance(value["inputSize"], bool) or value["inputSize"] <= 0:
        raise ValueError("Unverified model input size")
    if value["kind"] == "checkpoint" and not all(_hash(value.get(key)) for key in ("checkpointSha256", "runMetadataSha256")):
        raise ValueError("Unverified checkpoint/run-metadata identity")
    return _digest(value)


def _arm_identity(case, arm, name, transform, size, expected_protocol, expected_model):
    provenance = arm.get("provenance", {})
    source_hash = case.get("source", {}).get("sha256")
    if not _hash(source_hash):
        raise ValueError("Unverified source identity: case.source.sha256 is required")
    if arm.get("caseId") != case["caseId"] or provenance.get("caseId") != case["caseId"] or arm.get("arm") != name or provenance.get("arm") != name:
        raise ValueError("Arm identity does not match its case/arm record")
    if provenance.get("sourceSha256") != source_hash:
        raise ValueError("Arm source identity does not match the verified source hash")
    if not _hash(provenance.get("protocolSha256")) or provenance["protocolSha256"] != expected_protocol:
        raise ValueError("Arm protocol identity is missing or differs from the paired protocol")
    if _model_identity(provenance.get("model")) != expected_model:
        raise ValueError("Arm model identity differs from the paired model")
    if provenance.get("coordinateFrame") != "prepared-sheet-pixels" or provenance.get("preparedSize") != list(size) or not np.allclose(_matrix(provenance.get("sourceToPrepared")), transform, atol=1e-8, rtol=0):
        raise ValueError("Arm registration does not match the paired prepared frame")


def _matrix(value):
    result = np.asarray(value, dtype=float)
    if result.shape != (3, 3) or not np.isfinite(result).all() or abs(float(np.linalg.det(result))) < 1e-12:
        raise ValueError("A finite invertible sourceToPrepared 3x3 transform is required")
    return result


def _points(points, transform=None):
    result = np.asarray(points, dtype=float)
    if result.ndim != 2 or result.shape[1] != 2 or not np.isfinite(result).all():
        raise ValueError("Finite two-dimensional geometry is required")
    if transform is not None:
        homogeneous = np.c_[result, np.ones(len(result))] @ transform.T
        denominator = homogeneous[:, 2]
        if np.any(np.abs(denominator) < 1e-12) or (np.any(denominator > 0) and np.any(denominator < 0)):
            raise ValueError("Reference geometry crosses a transform horizon")
        result = homogeneous[:, :2] / homogeneous[:, 2, None]
    if not np.isfinite(result).all():
        raise ValueError("Non-finite transformed geometry")
    return result.tolist()


def _polygon(obj, transform=None):
    geometry = obj["geometry"]
    points = _points(geometry["points"])
    kind = geometry["type"]
    if kind == "box":
        if len(points) != 2 or points[1][0] <= points[0][0] or points[1][1] <= points[0][1]:
            raise ValueError("A box requires ordered nonzero bounds")
        polygon = box(*points[0], *points[1])
    elif kind == "polygon":
        polygon = Polygon(points, geometry.get("holes", []))
    elif kind == "polyline" and obj.get("label") == "wall":
        thickness = obj.get("attributes", {}).get("thicknessPx")
        if not isinstance(thickness, (int, float)) or isinstance(thickness, bool) or not math.isfinite(thickness) or thickness <= 0:
            raise ValueError("Wall boundary unavailable: centreline has no verified thicknessPx")
        polygon = LineString(points).buffer(thickness / 2, cap_style=2, join_style=2)
    else:
        raise ValueError("Instance metrics require polygon or box geometry")
    if polygon.is_empty or not polygon.is_valid or not math.isfinite(polygon.area) or polygon.area <= 0:
        raise ValueError("Invalid geometry is retained as an error; it is not repaired for scoring")
    if transform is not None:
        polygon = Polygon(_points(polygon.exterior.coords, transform),
                          [_points(ring.coords, transform) for ring in polygon.interiors])
    if polygon.is_empty or not polygon.is_valid or not math.isfinite(polygon.area) or polygon.area <= 0:
        raise ValueError("Invalid transformed reference geometry")
    return polygon


def _room_overlap(predicted, truth):
    # Same declared formulas as stage7b_metrics/stage7c_metrics, without importing
    # their reconstruction modules, calibration, or reference-data machinery.
    overlaps = np.array([[p.intersection(g).area for _, g in truth] for _, p in predicted], float).reshape(len(predicted), len(truth))
    ga = np.array([g.area for _, g in truth])
    pa = np.array([p.area for _, p in predicted])
    merged = (overlaps / np.maximum(ga, 1e-12) >= .25).sum(1) >= 2
    fragments = (overlaps / np.maximum(ga, 1e-12) >= .10) & (overlaps / np.maximum(pa[:, None], 1e-12) >= .50)
    split = fragments.sum(0) >= 2
    return {"mergedPredictedRooms": int(merged.sum()), "splitReferenceSpaces": int(split.sum()),
            "mergedPredictionIds": [predicted[i][0] for i in np.flatnonzero(merged)],
            "splitReferenceIds": [truth[i][0] for i in np.flatnonzero(split)],
            "mergeDefinition": MERGE_DEFINITION, "splitDefinition": SPLIT_DEFINITION}


def _instances(predicted, truth, invalid):
    scores = match_instances(predicted, truth)
    # Invalid predictions are false positives, not a free opportunity to vanish.
    scores["predicted"] += len(invalid)
    scores["falsePositiveIds"] += invalid
    p, g, t = scores["predicted"], scores["groundTruth"], scores["matched"]
    scores.update(precision=t / p if p else None, recall=t / g if g else None, f1=2 * t / (p + g) if p + g else None)
    return scores


def _raster(items, size):
    import cv2
    width, height = size
    factor = min(1., 1024 / max(width, height))
    mask = np.zeros((max(1, round(height * factor)), max(1, round(width * factor))), np.uint8)
    for _, polygon in items:
        local = np.zeros_like(mask)
        cv2.fillPoly(local, [np.rint(np.asarray(polygon.exterior.coords) * factor).astype(np.int32)], 1)
        for ring in polygon.interiors:
            cv2.fillPoly(local, [np.rint(np.asarray(ring.coords) * factor).astype(np.int32)], 0)
        mask |= local
    return mask.astype(bool), factor


def _boundary(predicted, truth, size):
    p, factor = _raster(predicted, size)
    g, _ = _raster(truth, size)
    return _boundary_masks(p, g, factor)


def _boundary_masks(p, g, factor):
    scores = boundary_metrics(p, g, tolerance=2 * factor)
    if scores["meanDistancePx"] is not None:
        scores["meanDistancePx"] /= factor
    return {**scores, "extraRasterPixels": int((p & ~g).sum()), "missingRasterPixels": int((~p & g).sum()),
            "tolerancePreparedPixels": 2, "rasterScale": factor,
            "semantics": "Rasterized wall-band boundary agreement; not verified wall connectivity or junction accuracy."}


def _truth(case, reference, transform):
    reference = _json(reference)
    objects = reference.get("objects", []) if isinstance(reference, dict) else []
    image = reference.get("image", {}) if isinstance(reference, dict) else {}
    image_valid = isinstance(image, dict) and all(isinstance(image.get(key), int) and not isinstance(image[key], bool) and image[key] > 0 for key in ("width", "height"))
    malformed = not image_valid or not isinstance(objects, list) or any(not isinstance(obj, dict) or not isinstance(obj.get("id"), str) or not obj["id"] or not isinstance(obj.get("label"), str) for obj in objects)
    counts = Counter(obj["id"] for obj in objects if isinstance(obj, dict) and isinstance(obj.get("id"), str)) if isinstance(objects, list) else Counter()
    items, reports = {}, {}
    for label in CLASSES:
        eligibility = case.get("labelEligibility", {}).get(label)
        if eligibility != "complete":
            items[label] = None
            reports[label] = {"eligible": False, "status": "unknown-reference-class", "count": None,
                              "reason": "Class labels are unknown or missing; absence is not verified negative truth."}
            continue
        if not isinstance(reference, dict) or not isinstance(reference.get("objects"), list):
            items[label] = None
            reports[label] = {"eligible": False, "status": "missing-reference", "count": None, "reason": "Complete class requires an annotation record."}
            continue
        if malformed:
            items[label] = None
            reports[label] = {"eligible": False, "status": "invalid-reference", "count": None, "reason": "Malformed reference image, object identity or label."}
            continue
        selected = [obj for obj in objects if obj.get("label") == label]
        errors, polygons = [], []
        for obj in selected:
            key = obj.get("id")
            if not isinstance(key, str) or not key or counts[key] != 1:
                errors.append(f"Invalid or duplicate reference ID: {key}")
                continue
            try:
                source = reference.get("image", {})
                width, height = source["width"], source["height"]
                if not isinstance(width, int) or not isinstance(height, int) or min(width, height) <= 0:
                    raise ValueError("Invalid reference image dimensions")
                if any(x < 0 or y < 0 or x > width or y > height for x, y in _points(obj["geometry"]["points"])):
                    raise ValueError("Reference geometry lies outside its declared source image")
                polygons.append((key, _polygon(obj, transform)))
            except (ValueError, KeyError, TypeError) as error:
                errors.append(f"{key}: {error}")
        if errors:
            items[label] = None
            unavailable = label == "wall" and all("Wall boundary unavailable" in error for error in errors)
            reports[label] = {"eligible": False, "status": "unavailable-reference-geometry" if unavailable else "invalid-reference", "count": len(selected), "reason": "; ".join(errors)}
        else:
            items[label] = polygons
            reports[label] = {"eligible": True, "status": "complete", "count": len(polygons), "reason": None}
    return items, reports


def _predictions(objects):
    valid = {label: [] for label in CLASSES}
    invalid = {label: [] for label in CLASSES}
    counts = Counter(obj["id"] for obj in objects if isinstance(obj, dict) and isinstance(obj.get("id"), str))
    duplicate = sorted(str(key) for key, count in counts.items() if count > 1)
    seen, links = Counter(), {}
    for index, obj in enumerate(objects):
        if not isinstance(obj, dict) or obj.get("label") not in CLASSES:
            continue
        label, raw_id = obj["label"], obj.get("id") if isinstance(obj.get("id"), str) else None
        seen[raw_id] += 1
        key = raw_id if isinstance(raw_id, str) and raw_id else f"<missing-id:{index}>"
        if counts[raw_id] > 1:
            key = f"{key}#duplicate-{seen[raw_id]}"
        try:
            if not isinstance(raw_id, str) or not raw_id:
                raise ValueError("Missing prediction ID")
            valid[label].append((key, _polygon(obj)))
            links[key] = raw_id
        except (ValueError, KeyError, TypeError):
            invalid[label].append(key)
    return valid, invalid, duplicate, links


def _unavailable_stage(reference_reports, reason):
    return {"status": "unavailable", "reason": reason,
            "classes": {label: {**reference_reports[label], "status": reason if reference_reports[label]["eligible"] else reference_reports[label]["status"],
                                  "instances": None, "boundary": None, "roomOverlap": None} for label in CLASSES},
            "junctions": {"status": "unavailable", "metrics": None, "reason": "No independently verified wall-junction correspondence in the annotation contract."},
            "openingSupport": {"status": "unavailable", "metrics": None, "reason": reason}}


def _support_scores(predicted, truth, class_scores, reference, prediction_support, duplicate_ids):
    if truth["wall"] is None or duplicate_ids:
        return {"status": "unavailable", "metrics": None, "reason": "Unique wall correspondence and complete wall-band truth are required."}
    truth_support = {r["source"]: r["target"] for r in reference.get("relationships", []) if r.get("type") == "located_on"}
    wall_map = {m["prediction"]: m["truth"] for m in match_instances(predicted["wall"], truth["wall"])["matches"]}
    true_wall_ids = {key for key, _ in truth["wall"]}
    result = {}
    for label in ("door", "window"):
        scores = class_scores[label]["instances"]
        if truth[label] is None or scores is None:
            result[label] = None
            continue
        eligible = {key for key, _ in truth[label] if truth_support.get(key) in true_wall_ids}
        if not eligible:
            result[label] = None
            continue
        matches = [m for m in scores["matches"] if m["truth"] in eligible]
        if any(m["prediction"] not in prediction_support for m in matches):
            result[label] = None
            continue
        correct = sum(wall_map.get(prediction_support[m["prediction"]]) == truth_support[m["truth"]] for m in matches)
        result[label] = {"eligibleTruthOpenings": len(eligible), "unlabelledTruthOpenings": len(truth[label]) - len(eligible),
                         "matchedOpenings": len(matches), "correctSupportingWalls": correct,
                         "supportRecall": correct / len(eligible), "supportPrecisionAmongMatched": correct / len(matches) if matches else None}
    return {"status": "scored" if any(value is not None for value in result.values()) else "unavailable", "metrics": result,
            "reason": "Only explicitly labelled located_on truth and IoU-matched walls/openings are eligible; nearest-wall guesses are not reference labels."}


def _score_stage(objects, truth, reference_reports, reference, size, prediction_support=None):
    valid, invalid, duplicate, links = _predictions(objects)
    classes = {}
    for label in CLASSES:
        report = reference_reports[label]
        if not report["eligible"]:
            classes[label] = {**report, "instances": None, "boundary": None, "roomOverlap": None}
            continue
        scores = _instances(valid[label], truth[label], invalid[label]) if label != "wall" else None
        boundary = _boundary(valid[label], truth[label], size) if label == "wall" and not invalid[label] else None
        classes[label] = {**report, "status": "scored" if label != "wall" or boundary is not None else "unavailable-prediction-geometry",
                          "instances": scores, "boundary": boundary,
                          "roomOverlap": _room_overlap(valid[label], truth[label]) if label == "room" else None,
                          "invalidPredictionIds": invalid[label]}
    raw_support = prediction_support or {}  # No inferred supporting walls.
    support = {key: raw_support[raw_id] for key, raw_id in links.items() if raw_id in raw_support}
    support_scores = _support_scores(valid, truth, classes, reference or {}, support, duplicate)
    for label in ("door", "window"):
        classes[label]["support"] = (support_scores.get("metrics") or {}).get(label)
    return {"status": "scored", "classes": classes, "duplicatePredictionIds": duplicate,
            "junctions": {"status": "unavailable", "metrics": None, "reason": "No independently verified wall-junction correspondence in the annotation contract."},
            "openingSupport": support_scores}


def _reconstructed_objects(house, frames, document_id):
    selected = [frame for frame in frames if frame.get("documentId") == document_id]
    if len(selected) != 1:
        raise ValueError("One matching reconstruction frame is required; no world-to-pixel origin is guessed")
    frame = selected[0]
    mpp, origin = frame.get("metresPerPixel"), np.asarray(frame.get("originM"), float)
    if not isinstance(mpp, (float, int)) or isinstance(mpp, bool) or not math.isfinite(mpp) or mpp <= 0 or origin.shape != (2,) or not np.isfinite(origin).all():
        raise ValueError("Invalid reconstruction scale or origin")
    floor = house if frame.get("floorId") == "ground" else next((f for f in house.get("upperFloors", []) if f["id"] == frame.get("floorId")), None)
    if floor is None:
        raise ValueError("Reconstruction frame does not identify an existing floor")
    objects, support = [], {}
    for room in floor.get("rooms", []):
        objects.append({"id": room["id"], "label": "room", "geometry": {"type": "polygon", "points": ((np.asarray(room["polygon"], float) + origin) / mpp).tolist()}})
    walls = {wall["id"]: wall for wall in floor.get("walls", [])}
    for wall in floor.get("walls", []):
        a, b = np.asarray(wall["start"], float), np.asarray(wall["end"], float)
        thickness = wall.get("thickness", house.get("defaults", {}).get("wallThickness"))
        length = np.linalg.norm(b - a)
        if not np.isfinite(length) or length <= 0 or not isinstance(thickness, (int, float)) or not math.isfinite(thickness) or thickness <= 0:
            raise ValueError("Invalid reconstructed wall geometry")
        normal = np.array([-(b - a)[1], (b - a)[0]]) / length * thickness / 2
        points = (np.array([a + normal, b + normal, b - normal, a - normal]) + origin) / mpp
        objects.append({"id": wall["id"], "label": "wall", "geometry": {"type": "polygon", "points": points.tolist()}})
    for opening in floor.get("openings", []):
        wall = walls.get(opening["wallId"])
        if wall is None:
            raise ValueError("Reconstructed opening references an unknown wall")
        a, b = np.asarray(wall["start"], float), np.asarray(wall["end"], float)
        unit = (b - a) / np.linalg.norm(b - a)
        thickness = wall.get("thickness", house["defaults"]["wallThickness"])
        normal = np.array([-unit[1], unit[0]]) * thickness / 2
        low, high = a + unit * (opening["offset"] - opening["width"] / 2), a + unit * (opening["offset"] + opening["width"] / 2)
        points = (np.array([low + normal, high + normal, high - normal, low - normal]) + origin) / mpp
        objects.append({"id": opening["id"], "label": opening["type"], "geometry": {"type": "polygon", "points": points.tolist()}})
        support[opening["id"]] = opening["wallId"]
    return objects, support, frame, floor


def _reconstruction_scale(case, arm, annotation, frame):
    scale = case.get("scale", {})
    mpp = scale.get("metresPerPixel")
    if scale.get("basis") != "confirmed" or scale.get("coordinateFrame") != "prepared-sheet-pixels" or not isinstance(mpp, (int, float)) or isinstance(mpp, bool) or not math.isfinite(mpp) or mpp <= 0:
        raise ValueError("Reconstruction metrics require a confirmed independent prepared-sheet scale anchor")
    for value in (arm.get("metresPerPreparedPixel"), (annotation or {}).get("metresPerPixel"), frame.get("metresPerPixel")):
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or not math.isclose(value, mpp, rel_tol=1e-12, abs_tol=1e-12):
            raise ValueError("Reconstruction/annotation scale does not match the confirmed prepared-sheet anchor")


def evaluate_case(case, reference, arms, *, source_to_prepared=None, prepared_size=None):
    """Score A/B/C replay outputs; keep missing arms and failed stages explicit.

    ``case.labelEligibility`` declares complete|unknown for each class. The
    reference is existing ghx.annotation/1 JSON in oriented source coordinates.
    Replays supply prepared annotations plus HouseModel/reconstructionFrames.
    """
    if not isinstance(case.get("caseId"), str) or not case["caseId"] or not isinstance(case.get("familyId"), str) or not case["familyId"]:
        raise ValueError("caseId and familyId are required")
    arms = {key: _json(value) for key, value in arms.items()}
    reference = _json(reference)
    errors = []
    try:
        if source_to_prepared is None:
            matrices = [value.get("provenance", {}).get("sourceToPrepared") for value in arms.values() if value and value.get("provenance", {}).get("sourceToPrepared") is not None]
            if not matrices:
                raise ValueError("Missing sourceToPrepared registration; identity is not assumed")
            source_to_prepared = matrices[0]
        transform = _matrix(source_to_prepared)
        sizes = [value["annotation"]["image"] for value in arms.values() if value and value.get("annotation")]
        if prepared_size is None:
            if not sizes or len({(image["width"], image["height"]) for image in sizes}) != 1:
                raise ValueError("A coherent prepared_size is required")
            prepared_size = [sizes[0]["width"], sizes[0]["height"]]
        if len(prepared_size) != 2 or any(not isinstance(n, int) or isinstance(n, bool) or n <= 0 for n in prepared_size):
            raise ValueError("Invalid prepared_size")
        if isinstance(reference, dict):
            if case.get("sheetId") and reference.get("documentId") != case["sheetId"]:
                raise ValueError("Reference document identity does not match case.sheetId")
            expected_hash = case.get("source", {}).get("sha256")
            if reference.get("image", {}).get("sha256") is not None and reference["image"]["sha256"] != expected_hash:
                raise ValueError("Reference source image identity does not match the case source")
    except (ValueError, KeyError, TypeError) as error:
        errors.append(str(error))
        transform = None
    truth, reference_reports = _truth(case, reference, transform)
    if errors:
        for label in CLASSES:
            if case.get("labelEligibility", {}).get(label) == "complete":
                truth[label] = None
                reference_reports[label] = {"eligible": False, "status": "invalid-registration", "count": reference_reports[label]["count"], "reason": "; ".join(errors)}
    for label in CLASSES:
        reference_reports[label]["declaredComplete"] = case.get("labelEligibility", {}).get(label) == "complete"
    expected_protocol = case.get("protocolSha256")
    expected_model = None
    arm_names = list(dict.fromkeys([*ARMS, *sorted(arms)]))
    for name in arm_names:
        arm = arms.get(name)
        provenance = arm.get("provenance", {}) if isinstance(arm, dict) else {}
        if provenance.get("caseId") != case["caseId"] or provenance.get("sourceSha256") != case.get("source", {}).get("sha256"):
            continue
        try:
            model = _model_identity(provenance.get("model"))
        except (ValueError, TypeError):
            continue
        if expected_protocol is None and _hash(provenance.get("protocolSha256")):
            expected_protocol = provenance["protocolSha256"]
        if expected_model is None:
            expected_model = model
    results = {}
    for name in arm_names:
        arm = arms.get(name)
        status = arm.get("status", "missing-status") if isinstance(arm, dict) else "missing-arm"
        result = {"status": status, "conversionErrors": arm.get("conversionErrors", []) if arm else [], "warnings": arm.get("warnings", []) if arm else []}
        reason = "missing-arm" if arm is None else "unavailable-extraction"
        extraction = _unavailable_stage(reference_reports, reason)
        reconstruction = _unavailable_stage(reference_reports, "missing-arm" if arm is None else "unavailable-reconstruction")
        if arm and not errors:
            extraction_ready = False
            try:
                _arm_identity(case, arm, name, transform, prepared_size, expected_protocol, expected_model)
                annotation = _json(arm.get("annotation"))
                if reference and arm["provenance"].get("sourceSize") != [reference["image"]["width"], reference["image"]["height"]]:
                    raise ValueError("Arm source registration size does not match the reference image")
                if annotation and status not in ("invalid-evidence", "extraction-failed"):
                    if [annotation["image"]["width"], annotation["image"]["height"]] != list(prepared_size):
                        raise ValueError("Arm annotation does not match prepared_size")
                    if annotation["image"].get("sha256") is not None and annotation["image"]["sha256"] != case["source"]["sha256"]:
                        raise ValueError("Arm annotation source identity does not match the case source")
                    support = {r["source"]: r["target"] for r in annotation.get("relationships", []) if r.get("type") == "located_on"}
                    extraction = _score_stage(annotation["objects"], truth, reference_reports, reference, prepared_size, support)
                    extraction_ready = True
                if status == "ok" and arm.get("houseModel") is not None:
                    document_id = case.get("sheetId") or (annotation or {}).get("documentId")
                    objects, support, frame, floor = _reconstructed_objects(arm["houseModel"], arm.get("reconstructionFrames", []), document_id)
                    _reconstruction_scale(case, arm, annotation, frame)
                    reconstruction = _score_stage(objects, truth, reference_reports, reference, prepared_size, support)
                    if reference_reports["wall"]["eligible"]:
                        g, factor = _raster(truth["wall"], prepared_size)
                        walls = [{**wall, "thickness": wall.get("thickness", arm["houseModel"]["defaults"]["wallThickness"])} for wall in floor["walls"]]
                        p = reconstructed_wall_mask({"walls": walls, "openings": floor.get("openings", [])}, frame["originM"], frame["metresPerPixel"] / factor, g.shape)
                        reconstruction["classes"]["wall"]["boundary"] = _boundary_masks(p, g, factor)
            except (ValueError, KeyError, TypeError) as error:
                result["metricError"] = str(error)
                # Never publish a geometry score in a knowingly mismatched frame.
                if not extraction_ready:
                    extraction = _unavailable_stage(reference_reports, "unverified-or-invalid-arm-evidence")
                reconstruction = _unavailable_stage(reference_reports, "invalid-reconstruction-evidence")
        result.update(extraction=extraction, reconstruction=reconstruction)
        results[name] = result
    return {"schemaVersion": "ghai.coverage-isolation-case-metrics/1", "caseId": case["caseId"], "familyId": case["familyId"],
            "kind": case.get("kind", "unspecified"), "reference": reference_reports, "registrationErrors": errors,
            "coordinateFrame": "prepared-sheet-pixels", "preparedSize": prepared_size,
            "arms": results, "claims": "Paired diagnostic evidence only; synthetic controls are not genuine-plan recognition accuracy."}


def _values(report, label):
    if label == "wall":
        value = report.get("boundary")
        return None if value is None else {key: value[key] for key in ("precisionWithin2Px", "recallWithin2Px", "meanDistancePx", "extraRasterPixels", "missingRasterPixels")}
    value = report.get("instances")
    if value is None:
        return None
    result = {key: value[key] for key in ("predicted", "groundTruth", "matched", "precision", "recall", "f1")}
    result.update(falsePositives=len(value["falsePositiveIds"]), missed=len(value["missedIds"]))
    if report.get("roomOverlap"):
        result.update({key: report["roomOverlap"][key] for key in ("mergedPredictedRooms", "splitReferenceSpaces")})
    if label in ("door", "window"):
        support = report.get("support") or {}
        result.update({key: support.get(key) for key in ("eligibleTruthOpenings", "matchedOpenings", "correctSupportingWalls", "supportRecall", "supportPrecisionAmongMatched")})
    return result


def _pair(case, left, right, stage, label):
    eligible = case["reference"][label]["eligible"]
    a = _values(case["arms"].get(left, {}).get(stage, {}).get("classes", {}).get(label, {}), label)
    b = _values(case["arms"].get(right, {}).get(stage, {}).get("classes", {}).get(label, {}), label)
    status = "compared" if eligible and a is not None and b is not None else "unavailable-reference" if not eligible else "incomplete-arm-pair"
    delta = {key: b[key] - a[key] if a[key] is not None and b[key] is not None else None for key in a} if status == "compared" else None
    higher_better = {"matched", "precision", "recall", "f1", "precisionWithin2Px", "recallWithin2Px", "correctSupportingWalls", "supportRecall", "supportPrecisionAmongMatched"}
    lower_better = {"falsePositives", "missed", "mergedPredictedRooms", "splitReferenceSpaces", "meanDistancePx", "extraRasterPixels", "missingRasterPixels"}
    regression = status == "compared" and any(value is not None and ((key in higher_better and value < -1e-12) or (key in lower_better and value > 1e-12)) for key, value in delta.items())
    improvement = status == "compared" and any(value is not None and ((key in higher_better and value > 1e-12) or (key in lower_better and value < -1e-12)) for key, value in delta.items())
    return {"caseId": case["caseId"], "familyId": case["familyId"], "status": status, "eligible": eligible,
            "declaredComplete": case["reference"][label].get("declaredComplete", eligible),
            "delta": delta, "regression": bool(regression), "improvement": bool(improvement)}


def _means(rows):
    keys = {key for row in rows for key in row}
    return {key: sum(row[key] for row in rows if row.get(key) is not None) / sum(row.get(key) is not None for row in rows)
            if any(row.get(key) is not None for row in rows) else None for key in sorted(keys)}


def _summary(cases, expected_arms):
    result = {"caseCount": len(cases), "familyCount": len({case["familyId"] for case in cases}), "arms": {}, "pairs": {}}
    for arm in expected_arms:
        arm_report = {"plannedCaseCount": len(cases), "missingArmCaseIds": [], "failedReplayCaseIds": [], "stages": {}}
        for case in cases:
            status = case["arms"].get(arm, {}).get("status", "missing-arm")
            if status == "missing-arm": arm_report["missingArmCaseIds"].append(case["caseId"])
            elif status != "ok": arm_report["failedReplayCaseIds"].append(case["caseId"])
        for stage in STAGES:
            class_report = {}
            for label in CLASSES:
                eligible = [case for case in cases if case["reference"][label]["eligible"]]
                declared = [case for case in cases if case["reference"][label].get("declaredComplete", case["reference"][label]["eligible"])]
                scored = [(case, _values(case["arms"].get(arm, {}).get(stage, {}).get("classes", {}).get(label, {}), label)) for case in eligible]
                values = [value for _, value in scored if value is not None]
                complete = len(values) == len(declared) and bool(declared)
                count_keys = ("predicted", "groundTruth", "matched", "falsePositives", "missed", "mergedPredictedRooms", "splitReferenceSpaces")
                class_report[label] = {"eligibleCaseCount": len(eligible), "declaredCompleteCaseCount": len(declared), "scoredCaseCount": len(values),
                                       "unavailableReferenceCaseIds": [case["caseId"] for case in declared if not case["reference"][label]["eligible"]],
                                       "failedOrUnavailableCaseIds": [case["caseId"] for case, value in scored if value is None],
                                       "ineligibleCaseIds": [case["caseId"] for case in cases if not case["reference"][label]["eligible"]],
                                       "referenceInstanceCount": sum(case["reference"][label]["count"] for case in eligible),
                                       "referenceCountStatus": "complete" if len(eligible) == len(declared) else "partial-unavailable",
                                       "scoredInstanceTotals": {key: sum(value.get(key, 0) for value in values) for key in count_keys if any(key in value for value in values)},
                                       "metricAvailableCaseCounts": {key: sum(value.get(key) is not None for value in values) for key in sorted({key for value in values for key in value})},
                                       "meanMetrics": _means(values) if complete else None,
                                       "scoredSubsetMeanMetrics": _means(values) if values else None}
            arm_report["stages"][stage] = class_report
        result["arms"][arm] = arm_report
    for left, right in combinations(expected_arms, 2):
        comparisons = {}
        for stage in STAGES:
            comparisons[stage] = {}
            for label in CLASSES:
                rows = [_pair(case, left, right, stage, label) for case in cases]
                eligible = [row for row in rows if row["eligible"]]
                declared = [row for row in rows if row["declaredComplete"]]
                compared = [row for row in eligible if row["status"] == "compared"]
                means = _means([row["delta"] for row in compared]) if compared else None
                comparisons[stage][label] = {"plannedCaseCount": len(cases), "eligibleCaseCount": len(eligible), "declaredCompleteCaseCount": len(declared), "comparedCaseCount": len(compared),
                                             "delta": means if len(compared) == len(declared) and declared else None,
                                             "comparedSubsetMeanDelta": means, "cases": rows,
                                             "metricComparedCaseCounts": {key: sum(row["delta"].get(key) is not None for row in compared) for key in sorted({key for row in compared for key in row["delta"]})},
                                             "regressionCaseIds": [row["caseId"] for row in rows if row["regression"]],
                                             "improvementCaseIds": [row["caseId"] for row in rows if row["improvement"]],
                                             "incompleteCaseIds": [row["caseId"] for row in declared if row["status"] != "compared"]}
        result["pairs"][f"{left}-to-{right}"] = comparisons
    return result


def aggregate_cases(reports, expected_arms=ARMS):
    """Retain planned/eligible/scored denominators and family-level regressions.

    A complete paired delta is null whenever an eligible arm pair is incomplete.
    Explicitly named subset summaries never stand in for a complete paired gain.
    """
    reports = list(reports)
    ids = [report.get("caseId") for report in reports]
    if len(set(ids)) != len(ids) or any(not key for key in ids):
        raise ValueError("Duplicate or missing caseId in aggregation")
    if any(not report.get("familyId") for report in reports):
        raise ValueError("Missing familyId in aggregation")
    families = defaultdict(list)
    for report in reports: families[report["familyId"]].append(report)
    return {"schemaVersion": "ghai.coverage-isolation-paired-metrics/1", "status": "empty" if not reports else "reported",
            "kindCounts": dict(sorted(Counter(report.get("kind", "unspecified") for report in reports).items())),
            "allCases": _summary(reports, expected_arms), "families": {key: _summary(cases, expected_arms) for key, cases in sorted(families.items())},
            "cases": reports, "claims": "Descriptive paired diagnostic results; no universal accuracy or genuine-plan gains can be inferred from synthetic controls or incomplete pairs."}
