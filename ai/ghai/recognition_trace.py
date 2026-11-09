"""Bounded production diagnostics. These records never select or repair geometry.

Component envelopes explain discarded evidence; they are not room polygons and
must not be promoted to physical rooms without a separate review/edit action.
"""
from __future__ import annotations

import copy
import json
import math

import numpy as np

VERSION = "ghai.recognition-trace/1"
MAX_CANDIDATES = 128
MAX_POINTS = 96
MAX_BYTES = 128 * 1024


def _optional_recording(function):
    """A diagnostics failure cannot change which baseline objects are emitted."""
    def record(trace, *args, **kwargs):
        if trace is None or trace.get("_diagnosticError"):
            return None
        try:
            return function(trace, *args, **kwargs)
        except Exception as error:  # Diagnostics must not invalidate a baseline prediction.
            trace["_diagnosticError"] = f"{function.__name__}: {type(error).__name__}"
            return None
    return record


def extraction_trace() -> dict:
    return {"rawComponents": None, "afterMorphology": None, "afterClosure": None,
            "candidates": [], "omittedCandidates": 0}


@_optional_recording
def record_candidate(trace: dict | None, component: int, bounds, *, stage: str, reason: str,
                     points=None, source_object_id: str | None = None) -> None:
    if trace is None:
        return
    if len(trace["candidates"]) >= MAX_CANDIDATES:
        trace["omittedCandidates"] += 1
        return
    x, y, width, height = [int(v) for v in bounds]
    envelope = [[x, y], [x + width, y], [x + width, y + height], [x, y + height]]
    exact = points is not None and 3 <= len(points) <= MAX_POINTS
    trace["candidates"].append({
        "id": f"trace-{stage}-{component}", "sourceObjectId": source_object_id,
        "stage": stage, "status": "retained" if source_object_id else "excluded", "reason": reason,
        "geometry": {"type": "polygon", "points": copy.deepcopy(points) if exact else envelope},
        "geometryBasis": "extracted-polygon" if exact else "component-envelope", "houseRoomIds": [],
    })


@_optional_recording
def record_removed_components(trace: dict, before: np.ndarray, after: np.ndarray, stage: str) -> None:
    """Record only components wholly removed by this exact existing operation.

    Partial erosion, splits and merges are represented by stage counts rather than
    assigning an unsupported one-to-one identity to changed components.
    """
    import cv2

    number, labels, stats, _ = cv2.connectedComponentsWithStats(before.astype(np.uint8), connectivity=4)
    trace["rawComponents" if stage == "morphology" else "afterMorphology"] = int(number - 1)
    surviving = np.zeros(number, dtype=bool)
    surviving[np.unique(labels[(after > 0) & (before > 0)])] = True
    surviving[0] = True
    removed = np.flatnonzero(~surviving)
    available = max(0, MAX_CANDIDATES - len(trace["candidates"]))
    trace["omittedCandidates"] += max(0, len(removed) - available)
    reason = "removed-by-morphology" if stage == "morphology" else "removed-by-wall-or-opening-closure"
    for component in removed[:available]:
        record_candidate(trace, int(component), stats[component, :4], stage=stage, reason=reason)


def _map_points(points, matrix):
    p = np.asarray(points, dtype=float)
    homogeneous = np.c_[p, np.ones(len(p))] @ np.asarray(matrix, dtype=float).T
    if not np.isfinite(homogeneous).all() or np.any(np.abs(homogeneous[:, 2]) < 1e-12):
        raise ValueError("Cannot map diagnostic coordinates")
    return (homogeneous[:, :2] / homogeneous[:, 2, None]).tolist()


def _clip_to_image(points, width, height):
    polygon = points
    for axis, limit, keep_less in [(0, 0., False), (0, float(width), True), (1, 0., False), (1, float(height), True)]:
        output = []
        if not polygon:
            break
        previous = polygon[-1]
        inside = lambda p: p[axis] <= limit if keep_less else p[axis] >= limit
        for current in polygon:
            a, b = inside(previous), inside(current)
            if a != b:
                ratio = (limit - previous[axis]) / (current[axis] - previous[axis])
                output.append([previous[i] + ratio * (current[i] - previous[i]) for i in (0, 1)])
            if b:
                output.append(list(current))
            previous = current
        polygon = output
    cleaned = []
    for point in polygon:
        if not cleaned or not np.allclose(point, cleaned[-1], rtol=0, atol=1e-9):
            cleaned.append(point)
    if len(cleaned) > 1 and np.allclose(cleaned[0], cleaned[-1], rtol=0, atol=1e-9):
        cleaned.pop()
    return cleaned


def _area(points):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))) / 2


def build_trace(extracted: dict, annotation, plan, room_decisions: list[dict], *, meta: dict,
                prepared_shape, crop_shape, reconstructed_count: int | None) -> dict:
    """Assemble sidecar in full prepared-sheet pixels, not extraction-crop pixels."""
    if extracted.get("_diagnosticError"):
        raise ValueError("Extraction diagnostics unavailable: " + extracted["_diagnosticError"])
    height, width = [int(v) for v in prepared_shape]
    cy, cx = int(meta["cy"]), int(meta["cx"])
    crop_height, crop_width = [int(v) for v in crop_shape]
    bounds = [cx, cy, min(width, cx + crop_width), min(height, cy + crop_height)]
    source_size = meta.get("sourceSize")
    transform = meta.get("sourceToPrepared")
    source_polygon = fraction = None
    notes = ["Counts describe pipeline evidence, not the true number of architectural rooms.",
             "Retained means present in the valid reconstructed draft; architectural correctness still needs review.",
             "Component envelopes are inspection bounds, not recovered room geometry.",
             "Coverage measures the spatial processing footprint, not retained detail or semantic completeness."]
    if source_size is not None and transform is not None:
        try:
            matrix = np.asarray(transform, dtype=float)
            if matrix.shape != (3, 3) or not np.isfinite(matrix).all():
                raise ValueError("Invalid source transform")
            x0, y0, x1, y1 = bounds
            polygon = _map_points([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], np.linalg.inv(matrix))
            polygon = _clip_to_image(polygon, *source_size)
            if len(polygon) >= 3 and _area(polygon) > 0:
                from .geometry import self_intersects
                rounded = _clip_to_image([[round(float(v), 4) for v in point] for point in polygon], *source_size)
                if len(rounded) >= 3 and _area(rounded) >= 1e-6 and not self_intersects(rounded):
                    source_polygon = rounded
                    fraction = round(min(1., max(0., _area(polygon) / (source_size[0] * source_size[1]))), 6)
            if source_polygon is None:
                notes.append("The source processing footprint could not be represented. Candidate coordinates remain in prepared-sheet pixels.")
        except (ValueError, TypeError, ZeroDivisionError, np.linalg.LinAlgError):
            source_size = transform = None
    else:
        source_size = transform = None
    if transform is None:
        notes.append("Original-source coverage is unavailable; no transform was guessed.")

    normalized = {source for room in plan.rooms for source in room.sourceIds}
    decisions = {record["sourceId"].removeprefix(annotation.documentId + ":"): record for record in room_decisions}
    candidates = copy.deepcopy(extracted["candidates"])
    factor = float(meta["f"])
    for candidate in candidates:
        candidate["geometry"]["points"] = [[round(point[0] / factor + cx, 1), round(point[1] / factor + cy, 1)]
                                               for point in candidate["geometry"]["points"]]
        if candidate["geometryBasis"] == "component-envelope":
            # cv2.resize rounds each dimension; an envelope's one-past edge may
            # otherwise extend a fraction of a pixel beyond the prepared image.
            candidate["geometry"]["points"] = [[min(width, max(0., x)), min(height, max(0., y))]
                                                   for x, y in candidate["geometry"]["points"]]
        source = candidate["sourceObjectId"]
        if source is None:
            continue
        candidate["stage"] = "normalization" if source not in normalized else "reconstruction"
        if source not in normalized:
            candidate.update(status="excluded", reason="not-normalized")
        elif reconstructed_count is None:
            candidate.update(status="unresolved", reason="reconstruction-unavailable")
        elif source in decisions:
            record = decisions[source]
            candidate.update(status=record["status"], reason=record["reason"], houseRoomIds=record["houseRoomIds"])
        else:
            candidate.update(status="unresolved", reason="reconstruction-unavailable")

    value = {"schemaVersion": VERSION, "coordinateFrame": "prepared-sheet-pixels",
             "sourceCoordinateFrame": "exif-oriented-source-pixels", "sourceSize": source_size,
             "preparedSize": [width, height], "sourceToPrepared": transform,
             "processedBounds": bounds, "processedSourcePolygon": source_polygon, "sourceAreaFraction": fraction,
             "counts": {**{key: extracted[key] for key in ("rawComponents", "afterMorphology", "afterClosure")},
                        "extracted": sum(obj.label == "room" for obj in annotation.objects),
                        "normalized": len(plan.rooms), "reconstructed": reconstructed_count},
             "candidates": candidates, "omittedCandidates": int(extracted["omittedCandidates"]), "notes": notes}
    # A bounded explanation must never turn a successful inference into a huge response.
    while len(json.dumps(value, allow_nan=False).encode("utf-8")) > MAX_BYTES and value["candidates"]:
        value["candidates"].pop()
        value["omittedCandidates"] += 1
    validate_trace(value)
    return value


def retarget_trace(value: dict, plan, document_id: str, room_decisions: list[dict], *, reconstructed: bool) -> dict:
    """Attribute a sheet's final multilevel decisions without re-running perception.

    An unregistered or unconverted floor has unavailable reconstruction, never the
    earlier single-floor draft's count or room IDs.
    """
    trace = copy.deepcopy(value)
    rooms = [] if plan is None else [room for room in plan.rooms if room.sheet == document_id]
    normalized = {source for room in rooms for source in room.sourceIds}
    decision_by_source = {record["sourceId"]: record for record in room_decisions}
    trace["counts"]["normalized"] = None if plan is None else len(rooms)
    trace["counts"]["reconstructed"] = sum(len(decision_by_source[room.id]["houseRoomIds"]) for room in rooms if room.id in decision_by_source) if reconstructed else None
    for candidate in trace["candidates"]:
        source = candidate["sourceObjectId"]
        if source is None:
            continue
        candidate["houseRoomIds"] = []
        candidate["stage"] = "normalization" if source not in normalized else "reconstruction"
        if plan is None:
            candidate.update(status="unresolved", reason="normalization-unavailable")
        elif source not in normalized:
            candidate.update(status="excluded", reason="not-normalized")
        elif reconstructed and (decision := decision_by_source.get(document_id + ":" + source)):
            candidate.update(status=decision["status"], reason=decision["reason"], houseRoomIds=decision["houseRoomIds"])
        else:
            candidate.update(status="unresolved", reason="reconstruction-unavailable")
    validate_trace(trace)
    return trace


def validate_trace(value: dict) -> None:
    """Validate the optional transport contract before emitting it to the application."""
    try:
        _validate_trace(value)
    except ValueError:
        raise
    except (TypeError, KeyError, AttributeError, OverflowError, RecursionError) as error:
        raise ValueError("Malformed recognition diagnostics") from error


def _validate_trace(value: dict) -> None:
    from .geometry import self_intersects

    fields = {"schemaVersion", "coordinateFrame", "sourceCoordinateFrame", "sourceSize", "preparedSize", "sourceToPrepared",
              "processedBounds", "processedSourcePolygon", "sourceAreaFraction", "counts", "candidates", "omittedCandidates", "notes"}
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError("Invalid recognition trace fields")
    if value.get("schemaVersion") != VERSION or value.get("coordinateFrame") != "prepared-sheet-pixels":
        raise ValueError("Unsupported recognition trace")
    if value.get("sourceCoordinateFrame") != "exif-oriented-source-pixels":
        raise ValueError("Invalid recognition source frame")
    if len(json.dumps(value, allow_nan=False).encode("utf-8")) > MAX_BYTES:
        raise ValueError("Recognition trace exceeds byte limit")
    finite = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    count = lambda v: isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 1_000_000_000
    size = lambda v: isinstance(v, list) and len(v) == 2 and all(count(n) and 0 < n <= 10_000_000 for n in v)
    def polygon_valid(points, width, height, maximum):
        return (isinstance(points, list) and 3 <= len(points) <= maximum
                and all(isinstance(point, list) and len(point) == 2 and all(finite(n) for n in point)
                        and 0 <= point[0] <= width and 0 <= point[1] <= height for point in points)
                and not self_intersects(points) and _area(points) >= 1e-6)
    if not size(value.get("preparedSize")) or (value.get("sourceSize") is not None and not size(value["sourceSize"])):
        raise ValueError("Invalid recognition image size")
    bounds = value.get("processedBounds", [])
    if len(bounds) != 4 or not all(finite(n) for n in bounds) or not (0 <= bounds[0] < bounds[2] <= value["preparedSize"][0] and 0 <= bounds[1] < bounds[3] <= value["preparedSize"][1]):
        raise ValueError("Invalid recognition processed bounds")
    matrix = value.get("sourceToPrepared")
    if matrix is not None and (not isinstance(matrix, list) or len(matrix) != 3 or any(not isinstance(row, list) or len(row) != 3 or not all(finite(n) for n in row) for row in matrix)):
        raise ValueError("Invalid recognition source transform")
    if matrix is not None and (value["sourceSize"] is None or not math.isfinite(float(np.linalg.det(matrix))) or np.linalg.det(matrix) == 0):
        raise ValueError("Invalid recognition source transform")
    polygon = value.get("processedSourcePolygon")
    if polygon is not None and (value["sourceSize"] is None or not polygon_valid(polygon, *value["sourceSize"], 8)):
        raise ValueError("Invalid recognition source footprint")
    fraction = value.get("sourceAreaFraction")
    if fraction is not None and (value["sourceSize"] is None or not finite(fraction) or not 0 <= fraction <= 1):
        raise ValueError("Invalid recognition coverage fraction")
    counts = value.get("counts", {})
    if not isinstance(counts, dict) or set(counts) != {"rawComponents", "afterMorphology", "afterClosure", "extracted", "normalized", "reconstructed"}:
        raise ValueError("Invalid recognition stage count fields")
    for key in ("rawComponents", "afterMorphology", "afterClosure", "extracted", "normalized", "reconstructed"):
        if key not in counts or (counts[key] is None and key == "extracted") or (counts[key] is not None and not count(counts[key])):
            raise ValueError("Invalid recognition stage count")
    candidates = value.get("candidates", [])
    if not isinstance(candidates, list) or len(candidates) > MAX_CANDIDATES or not count(value.get("omittedCandidates")):
        raise ValueError("Invalid recognition candidate count")
    identities = set()
    for candidate in candidates:
        if not isinstance(candidate, dict) or set(candidate) != {"id", "sourceObjectId", "stage", "status", "reason", "geometry", "geometryBasis", "houseRoomIds"}:
            raise ValueError("Invalid recognition candidate fields")
        if not isinstance(candidate.get("id"), str) or not 1 <= len(candidate["id"]) <= 256 or candidate["id"] in identities:
            raise ValueError("Invalid recognition candidate ID")
        identities.add(candidate["id"])
        source = candidate.get("sourceObjectId")
        if source is not None and (not isinstance(source, str) or not 1 <= len(source) <= 256):
            raise ValueError("Invalid recognition source object ID")
        if candidate.get("stage") not in ("morphology", "closure", "extraction", "normalization", "reconstruction") or candidate.get("status") not in ("retained", "excluded", "unresolved"):
            raise ValueError("Invalid recognition candidate state")
        if not isinstance(candidate.get("reason"), str) or not 1 <= len(candidate["reason"]) <= 500:
            raise ValueError("Invalid recognition candidate reason")
        geometry = candidate.get("geometry", {})
        points = geometry.get("points", [])
        if set(geometry) != {"type", "points"} or geometry.get("type") != "polygon" or not polygon_valid(points, *value["preparedSize"], MAX_POINTS):
            raise ValueError("Invalid recognition candidate geometry")
        if candidate.get("geometryBasis") not in ("extracted-polygon", "component-envelope"):
            raise ValueError("Invalid recognition geometry basis")
        room_ids = candidate.get("houseRoomIds", [])
        if not isinstance(room_ids, list) or len(room_ids) > 128 or any(not isinstance(room_id, str) or not 1 <= len(room_id) <= 256 for room_id in room_ids) or len(set(room_ids)) != len(room_ids):
            raise ValueError("Invalid recognition target room IDs")
    notes = value.get("notes", [])
    if not isinstance(notes, list) or len(notes) > 32 or any(not isinstance(note, str) or not 1 <= len(note) <= 500 for note in notes):
        raise ValueError("Invalid recognition notes")
