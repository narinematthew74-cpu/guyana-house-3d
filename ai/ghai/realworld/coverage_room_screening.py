"""Annotation-assisted screening of saved rooms in a local research preview."""
from __future__ import annotations

from shapely import union_all

from .coverage_isolation_metrics import _hash, _matrix, _polygon
from .coverage_review import ReviewError, _geometry
from .coverage_room_exterior import _bounded_wall_pockets, _geometry_by_id, _processing_frame, analyze_arm
from .coverage_room_recovery import _same_run

SHEET_KINDS = {"dimension", "title_block", "legend", "north_arrow", "note", "sheet_frame"}
MIN_NOTE_COVERAGE = .60


def _note_polygons(notes, provenance):
    if (not isinstance(notes, dict) or notes.get("schema") != "ghai.sheet-notes/1"
            or notes.get("coordinateFrame") != "exif-oriented-source-pixels"):
        raise ReviewError("Expected an authored ghai.sheet-notes/1 record in oriented source pixels")
    digest, size = notes.get("sourceSha256"), notes.get("sourceSize")
    if (not _hash(digest) or digest != provenance.get("sourceSha256") or size != provenance.get("sourceSize")
            or not isinstance(size, list) or len(size) != 2 or any(type(n) is not int or n <= 0 for n in size)):
        raise ReviewError("Sheet annotations do not match the saved source fingerprint and dimensions")
    regions = notes.get("regions")
    if not isinstance(regions, list) or not 1 <= len(regions) <= 128:
        raise ReviewError("Sheet annotations must have 1 to 128 independently authored regions")
    seen, polygons, budget = set(), [], [0]
    transform = _matrix(provenance["sourceToPrepared"])
    for item in regions:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not 1 <= len(item["id"]) <= 128:
            raise ReviewError("Invalid sheet annotation identity")
        if item["id"] in seen or not isinstance(item.get("kind"), str) or item["kind"] not in SHEET_KINDS:
            raise ReviewError("Duplicate or unsupported sheet annotation")
        geom = _geometry(item.get("geometry"), size, budget, maximum=128)
        if geom["type"] not in ("polygon", "box"):
            raise ReviewError("Sheet annotations require a polygon or box")
        try:
            polygons.append((item["id"], _polygon({"geometry": geom}, transform)))
        except ValueError as error:
            raise ReviewError(f"Invalid sheet annotation geometry for {item['id']}") from error
        seen.add(item["id"])
    return polygons


def _structure(arm):
    objects = (arm.get("annotation") or {}).get("objects", [])
    walls, invalid_walls = _geometry_by_id(objects, "wall")
    doors, invalid_doors = _geometry_by_id(objects, "door")
    openings, invalid_openings = _geometry_by_id(objects, "opening")
    if invalid_walls or invalid_doors or invalid_openings:
        return None
    return _bounded_wall_pockets(union_all(list(walls.values()))), [*doors.values(), *openings.values()]


def screen_pair(crop_arm, full_arm, sheet_notes):
    """Preview withholding supported sheet artifacts, preserving both saved arms."""
    unavailable = {"status": "unavailable", "rooms": {}}
    frame = _processing_frame(full_arm)
    if frame is None or not _same_run(crop_arm, full_arm):
        return {**unavailable, "reason": "incompatible-registered-runs"}
    marks = _note_polygons(sheet_notes, full_arm["provenance"])
    crop_support, full_support = [analyze_arm(arm) for arm in (crop_arm, full_arm)]
    structures = [_structure(arm) for arm in (crop_arm, full_arm)]
    if any(support["status"] != "available" for support in (crop_support, full_support)) or None in structures:
        return {**unavailable, "reason": "insufficient-paired-structure"}
    pockets = union_all([polygon for structure in structures for polygon in structure[0]])
    access = union_all([polygon for structure in structures for polygon in structure[1]])
    notes = union_all([polygon for _, polygon in marks])
    rooms, _ = _geometry_by_id((full_arm.get("annotation") or {}).get("objects", []), "room")
    processed, _ = frame
    tolerance = full_support["processingEdgeProximityPx"]
    result = {"status": "available", "rooms": {}}
    for identity, room in rooms.items():
        overlap = room.intersection(notes).area / room.area
        if room.intersection(pockets).area > 0:
            status, reason = "retained", "bounded-room-evidence"
        elif not processed.covers(room) or room.distance(processed.boundary) <= tolerance:
            status, reason = "review", "processing-edge"
        elif not access.is_empty and room.distance(access) <= tolerance:
            status, reason = "review", "possible-access"
        elif overlap >= MIN_NOTE_COVERAGE and notes.covers(room.representative_point()):
            status, reason = "screened", "authored-sheet-annotation"
        else:
            status, reason = "review", "insufficient-sheet-annotation-evidence"
        result["rooms"][identity] = {"status": status, "reason": reason, "sheetAreaFraction": round(overlap, 6),
                                     "sheetRegionIds": [key for key, polygon in marks if room.intersection(polygon).area > 0]}
    return result
