"""Flag saved room detections with weak wall support for local review."""
from __future__ import annotations

import math
from statistics import median

from shapely import union_all
from shapely.geometry import Polygon, box

from .coverage_isolation_metrics import _polygon


def _processing_frame(arm):
    size = (arm.get("provenance") or {}).get("preparedSize")
    bounds = (arm.get("recognitionTrace") or {}).get("processedBounds")
    if not isinstance(size, list) or len(size) != 2 or any(type(n) is not int or n <= 0 for n in size):
        return None
    if not isinstance(bounds, list) or len(bounds) != 4 or any(type(n) not in (float, int) or not math.isfinite(n) for n in bounds):
        return None
    if not (0 <= bounds[0] < bounds[2] <= size[0] and 0 <= bounds[1] < bounds[3] <= size[1]):
        return None
    return box(*bounds), min(size)


def _geometry_by_id(objects, label):
    valid, unavailable = {}, set()
    for obj in objects:
        if obj.get("label") != label:
            continue
        identity = obj.get("id")
        if not isinstance(identity, str) or not identity or identity in valid or identity in unavailable:
            unavailable.add(identity if isinstance(identity, str) else "")
            if isinstance(identity, str):
                valid.pop(identity, None)
            continue
        try:
            valid[identity] = _polygon(obj)
        except (TypeError, ValueError, KeyError):
            unavailable.add(identity)
    return valid, unavailable


def _reason(room, enclosed_fraction, walls, frame, tolerance, reliable):
    if enclosed_fraction >= .5:
        return "enclosed", "bounded-wall-interior"
    if not reliable:
        return "review", "incomplete-enclosure-evidence"
    if not frame.covers(room) or room.distance(frame.boundary) <= tolerance:
        return "review", "processing-edge"
    if enclosed_fraction > 0:
        return "review", "partly-enclosed"
    if room.distance(walls) <= 2 * tolerance:
        return "review", "near-wall-evidence"
    return "flagged", "outside-enclosures-without-nearby-walls"


def _bounded_wall_pockets(bands):
    components = [bands] if bands.geom_type == "Polygon" else bands.geoms
    return [Polygon(ring) for component in components for ring in component.interiors]


def analyze_arm(arm):
    """Read an arm's detections. Keep every detection, including flagged rooms."""
    objects = (arm.get("annotation") or {}).get("objects", [])
    walls, invalid_walls = _geometry_by_id(objects, "wall")
    rooms, invalid_rooms = _geometry_by_id(objects, "room")
    frame = _processing_frame(arm)
    result = {"status": "unavailable", "boundedInteriors": 0, "enclosedRoomAreaFraction": None,
              "wallProximityPx": None, "processingEdgeProximityPx": None,
              "rooms": {key: {"status": "review", "reason": "invalid-room-geometry"}
                                                for key in sorted(invalid_rooms) if key}}
    if frame is None or not walls or invalid_walls:
        reason = "unavailable-processing-frame" if frame is None else "unavailable-wall-evidence"
        result["rooms"].update({key: {"status": "review", "reason": reason} for key in rooms})
        return result

    processed, short_side = frame
    bands = union_all(list(walls.values()))
    # Keep every enclosed pocket. A bounding rectangle or convex hull would
    # hide courtyard cutouts and erase real detached building components.
    pockets = _bounded_wall_pockets(bands)
    enclosure = union_all(pockets)
    areas = {key: room.intersection(enclosure).area for key, room in rooms.items()}
    total = sum(room.area for room in rooms.values())
    fraction = sum(areas.values()) / total if total else 0
    # An isolated small closed component alone cannot establish a reliable
    # perimeter for the rest of the drawing. Keep the remaining rooms uncertain.
    reliable = bool(pockets) and fraction >= .5 and not invalid_rooms
    # Twice area over perimeter approximates a band width. Cap it to keep a
    # thick false wall or tiny drawing from dominating the proximity test.
    typical_width = median(2 * wall.area / wall.length for wall in walls.values())
    tolerance = max(1., min(32., short_side * .02, typical_width))
    result.update(status="available" if reliable else "uncertain", boundedInteriors=len(pockets),
                  enclosedRoomAreaFraction=round(fraction, 6), wallProximityPx=round(2 * tolerance, 3),
                  processingEdgeProximityPx=round(tolerance, 3))
    for key, room in rooms.items():
        overlap = areas[key] / room.area
        status, reason = _reason(room, overlap, bands, processed, tolerance, reliable)
        result["rooms"][key] = {"status": status, "reason": reason,
                                "enclosedAreaFraction": round(overlap, 6),
                                "outsideBoundedInteriors": overlap == 0,
                                "distanceToWallPx": round(room.distance(bands), 3)}
    return result
