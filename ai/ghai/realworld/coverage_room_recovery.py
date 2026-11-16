"""Research-only room splits using wall evidence from two saved coverage arms."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import permutations

from shapely import union_all
from shapely.geometry import LineString

from .coverage_isolation_metrics import _hash, _matrix, _model_identity
from .coverage_room_exterior import _geometry_by_id, _processing_frame

MIN_DONOR_CONTAINMENT = .80
MIN_WALL_SUPPORT = .60
MIN_PART_IOU = .60
MIN_RETAINED_AREA = .95


@dataclass(frozen=True)
class WallBand:
    horizontal: bool
    start: float
    end: float
    low: float
    high: float

    @property
    def width(self):
        return self.high - self.low


def _band(geometry, *, aspect=3):
    x0, y0, x1, y1 = geometry.bounds
    width, height = x1 - x0, y1 - y0
    if max(width, height) < aspect * min(width, height) or geometry.area < .9 * width * height:
        return None
    return WallBand(True, x0, x1, y0, y1) if width > height else WallBand(False, y0, y1, x0, x1)


def _shared_span(a, b):
    if a.horizontal != b.horizontal or min(a.high, b.high) - max(a.low, b.low) < .5 * min(a.width, b.width):
        return None
    lo, hi = max(a.start, b.start), min(a.end, b.end)
    return (lo, hi) if lo < hi else None


def _axis_extent(geometry, band):
    x0, y0, x1, y1 = geometry.bounds
    return (x0, x1) if band.horizontal else (y0, y1)


def _support(band, other_bands, parent, cut, donors):
    extents = [_axis_extent(room, band) for room in (parent, *(shape for _, shape in donors))]
    # Where the same wall keeps running past either room, it is no longer
    # evidence for the shared separator. Endpoint contact alone earns no span.
    start = max(band.start, *(span[0] for span in extents))
    end = min(band.end, *(span[1] for span in extents))
    if start >= end:
        return 0
    local_band = WallBand(band.horizontal, start, end, band.low, band.high)
    spans = [_shared_span(local_band, other) for other in other_bands]
    lines = [LineString([(span[0], 0), (span[1], 0)]) for span in spans if span]
    if not lines:
        return 0
    lo, hi = _axis_extent(cut, band)
    support = union_all(lines)
    if support.distance(LineString([(lo, 0), (hi, 0)])) > band.width:
        return 0
    return support.length / (local_band.end - local_band.start)


def _same_run(crop_arm, full_arm):
    crop, full = [arm.get("provenance") or {} for arm in (crop_arm, full_arm)]
    if crop.get("arm") != "A" or full.get("arm") not in ("B", "C"):
        return False
    keys = ("caseId", "sourceSize", "preparedSize", "sourceToPrepared", "sourceSha256", "protocolSha256")
    if any(crop.get(key) is None or crop[key] != full.get(key) for key in keys):
        return False
    if any(p.get("sourceHashKind") != "original-file" or p.get("coordinateFrame") != "prepared-sheet-pixels" for p in (crop, full)):
        return False
    if not _hash(crop["sourceSha256"]) or not _hash(crop["protocolSha256"]):
        return False
    try:
        _matrix(crop["sourceToPrepared"])
        return _model_identity(crop.get("model")) == _model_identity(full.get("model"))
    except (TypeError, ValueError):
        return False


def _objects(arm):
    return (arm.get("annotation") or {}).get("objects", [])


def _donors(parent_id, parent, crop_rooms, full_rooms, crop_frame):
    candidates = [(identity, room) for identity, room in crop_rooms.items()
                  if crop_frame.covers(room) and room.distance(crop_frame.boundary) > 1
                  and parent.intersection(room).area >= MIN_DONOR_CONTAINMENT * room.area]
    if len(candidates) != 2:
        return None
    first, second = (room for _, room in candidates)
    if first.intersection(second).area > .02 * min(first.area, second.area):
        return None
    if any(other.intersection(room).area > .20 * room.area
           for identity, other in full_rooms.items() if identity != parent_id for _, room in candidates):
        return None
    return candidates


def _propose(parent_id, parent, donors, walls, full_bands, openings, crop_frame):
    cuts = []
    passage_blocked = False
    for wall_id, wall, band in walls:
        if any(wall.distance(room) > .5 * band.width for _, room in donors):
            continue
        intersection = parent.intersection(wall)
        pieces = intersection.geoms if hasattr(intersection, "geoms") else (intersection,)
        # A cut must reach the existing perimeter. Isolated bits of wall ink
        # inside a room can create holes, but cannot separate two rooms.
        cut = union_all([piece for piece in pieces if piece.area > 0 and piece.intersects(parent.exterior)])
        if cut.is_empty or not crop_frame.covers(cut):
            continue
        if any((aperture is None or _shared_span(band, aperture)) and cut.distance(shape) <= .5 * band.width
               for shape, aperture in openings):
            passage_blocked = True
            continue
        support = _support(band, full_bands, parent, cut, donors)
        if support < MIN_WALL_SUPPORT:
            continue
        cuts.append((wall_id, cut, support))
    if not cuts:
        return None, "aligned-open-passage" if passage_blocked else "insufficient-aligned-wall-evidence"

    remainder = parent.difference(union_all([cut for _, cut, _ in cuts]))
    if remainder.geom_type != "MultiPolygon" or len(remainder.geoms) != 2 or remainder.area < MIN_RETAINED_AREA * parent.area:
        return None, "no-bounded-two-room-split"
    parts = list(remainder.geoms)
    if any(part.interiors for part in parts):
        return None, "split-parts-have-holes"
    for ordered in permutations(parts):
        overlap = [part.intersection(donor).area / part.union(donor).area for part, (_, donor) in zip(ordered, donors)]
        if min(overlap) < MIN_PART_IOU:
            continue
        return {"parentId": parent_id, "wallSupport": [{"cropWallId": key, "targetFraction": round(fraction, 4)}
                                                        for key, _, fraction in cuts],
                "retainedAreaFraction": round(remainder.area / parent.area, 6),
                "parts": [{"cropRoomId": identity, "iouWithCropRoom": round(iou, 4),
                           "geometry": {"type": "polygon", "points": [list(xy) for xy in list(part.exterior.coords)[:-1]]}}
                          for part, (identity, _), iou in zip(ordered, donors, overlap)]}, "supported-split"
    return None, "parts-do-not-match-crop-rooms"


def propose_pair(crop_arm, full_arm):
    """Describe proposed partitions without changing geometry in either input arm."""
    result = {"status": "unavailable", "proposals": [], "reviews": {}}
    crop_frame, full_frame = _processing_frame(crop_arm), _processing_frame(full_arm)
    if not crop_frame or not full_frame or not _same_run(crop_arm, full_arm):
        return {**result, "reason": "incompatible-run-or-processing-frame"}
    crop_objects, full_objects = _objects(crop_arm), _objects(full_arm)
    crop_rooms, invalid_crop = _geometry_by_id(crop_objects, "room")
    full_rooms, invalid_full = _geometry_by_id(full_objects, "room")
    crop_walls, invalid_crop_walls = _geometry_by_id(crop_objects, "wall")
    full_walls, invalid_full_walls = _geometry_by_id(full_objects, "wall")
    crop_openings, invalid_crop_openings = _geometry_by_id(crop_objects, "opening")
    full_openings, invalid_full_openings = _geometry_by_id(full_objects, "opening")
    if any((invalid_crop, invalid_full, invalid_crop_walls, invalid_full_walls, invalid_crop_openings, invalid_full_openings)):
        return {**result, "reason": "invalid-saved-geometry"}
    full_bands = [band for wall in full_walls.values() if (band := _band(wall))]
    walls = [(key, wall, band) for key, wall in crop_walls.items() if (band := _band(wall))]
    openings = [(shape, _band(shape, aspect=1.25)) for shape in (*crop_openings.values(), *full_openings.values())]
    result["status"] = "available"
    for parent_id, parent in full_rooms.items():
        if not full_frame[0].covers(parent):
            continue
        donors = _donors(parent_id, parent, crop_rooms, full_rooms, crop_frame[0])
        if not donors:
            continue
        proposal, reason = _propose(parent_id, parent, donors, walls, full_bands, openings, crop_frame[0])
        result["reviews"][parent_id] = reason
        if proposal:
            result["proposals"].append(proposal)
    return result
