"""NormalizedPlan → validated HouseModel (and a project file the 3D viewer can import).

This is the deterministic geometry layer between AI output and the canonical model:
- wall centre-lines are straightened, snapped to exact horizontals/verticals when nearly so,
  and joined at corners / T-junctions;
- doors and windows are attached to the wall they sit in and sized along it;
- rooms keep their polygons and names;
- every value the plan doesn't contain (wall height, door and window heights, sill, roof)
  comes from explicit assumptions listed in house.source.assumptions;
- the result is validated with the same rules as the TypeScript validateHouseModel.

It never adds walls, openings or rooms that were not in the NormalizedPlan.
"""

from __future__ import annotations

import datetime as _dt
import math
import statistics
from dataclasses import dataclass, field
from typing import Any

from . import geometry as geo
from .schemas import NormalizedPlan

DEFAULT_ASSUMPTIONS = {
    "wallHeight": 2.7,
    "doorHeight": 2.1,
    "windowHeight": 1.2,
    "windowSill": 0.9,
    "wallThickness": 0.15,
    "roof": {"type": "gable", "pitchDeg": 25, "overhang": 0.6, "ridgeAxis": "auto"},
}
AXIS_SNAP_DEG = 2.0
MIN_WALL_M = 0.1
PROJECT_FILE_KIND = "guyana-house-3d/project"
PROJECT_SCHEMA_VERSION = 2


class ConversionError(Exception):
    pass


@dataclass
class HouseResult:
    house: dict[str, Any]
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    # House (0, 0) sits at this point of the sheet, in metres (pixel × metresPerPixel).
    origin_m: tuple[float, float] = (0.0, 0.0)


def _r(v: float) -> float:
    r = round(v, 3)
    return 0.0 if r == 0 else r


def to_house(plan: NormalizedPlan, level: str = "L0", name: str | None = None, assumptions: dict | None = None, now: str | None = None) -> HouseResult:
    A = {**DEFAULT_ASSUMPTIONS, **(assumptions or {})}
    warnings: list[str] = []
    used: list[str] = []
    sheets = [s for s in plan.sheets if s.level == level and s.kind == "floor_plan"]
    if not sheets:
        raise ConversionError(f"The plan has no floor-plan sheet for level {level}.")
    if len(sheets) > 1:
        warnings.append(f"{len(sheets)} floor-plan sheets for {level}; using {sheets[0].id}.")
    sheet = sheets[0]
    if sheet.scale.status == "unknown" or not sheet.scale.metresPerPixel:
        raise ConversionError(f"Sheet {sheet.id} has no scale. Add metresPerPixel to the manifest, or annotate dimensions with values, before converting.")
    if sheet.scale.status == "estimated":
        warnings.append(f"Scale of {sheet.id} was estimated from dimensions ({sheet.scale.basis}); check the size of the result.")
    mpp = sheet.scale.metresPerPixel
    m = lambda p: (p[0] * mpp, p[1] * mpp)  # noqa: E731  pixels (y down) → plan metres (x, z), like the SVG importer

    # ── Walls ───────────────────────────────────────────────────────────
    walls: list[dict] = []
    for w in plan.walls:
        if w.sheet != sheet.id or w.level != level or w.reviewStatus == "rejected":
            continue
        if not w.centerline or len(w.centerline) < 2:
            warnings.append(f"{w.id}: no centre-line (wall polygon is not a straight band); skipped")
            continue
        if w.thicknessPx:
            t = w.thicknessPx * mpp
        else:
            t = A["wallThickness"]
            used.append(f"Wall thickness {t} m where not measurable ({w.id})")
        for a, b in zip(w.centerline, w.centerline[1:]):
            walls.append({"src": w.id, "a": list(m(a)), "b": list(m(b)), "t": t, "type": w.wallType})
    if not walls:
        raise ConversionError("No usable walls on this level.")
    _snap_axes(walls)
    _join_walls(walls)
    walls = [w for w in walls if math.dist(w["a"], w["b"]) >= MIN_WALL_M]

    # Exterior walls: from the annotation; otherwise inferred and reported.
    rooms_m = [[m(p) for p in r.polygon] for r in plan.rooms if r.sheet == sheet.id and r.level == level and r.reviewStatus != "rejected"]
    _infer_exterior(walls, rooms_m, warnings)
    if not any(w["exterior"] for w in walls):
        raise ConversionError("No exterior walls could be identified.")

    # Origin: outer corner of the exterior walls (like the SVG importer's exteriorBounds).
    xs, zs = [], []
    for w in walls:
        if w["exterior"]:
            for p in (w["a"], w["b"]):
                xs += [p[0] - w["t"] / 2, p[0] + w["t"] / 2]
                zs += [p[1] - w["t"] / 2, p[1] + w["t"] / 2]
    ox, oz = min(xs), min(zs)
    shift = lambda p: [_r(p[0] - ox), _r(p[1] - oz)]  # noqa: E731

    walls.sort(key=lambda w: (round(min(w["a"][1], w["b"][1]), 2), round(min(w["a"][0], w["b"][0]), 2)))
    house_walls = []
    for i, w in enumerate(walls, 1):
        w["id"] = f"w{i}"
        house_walls.append({"id": w["id"], "start": shift(w["a"]), "end": shift(w["b"]), "exterior": w["exterior"], "thickness": _r(w["t"])})
    wall_height = A["wallHeight"]
    used.append(f"Wall height {wall_height} m (not in a floor plan)")

    # ── Doors and windows ───────────────────────────────────────────────
    openings: list[dict] = []
    per_wall: dict[str, list[dict]] = {}
    rel_wall = {r.source: r.target for r in plan.relationships if r.type == "located_on"}
    items = [("door", d) for d in plan.doors] + [("window", x) for x in plan.windows]
    for kind, it in items:
        if it.sheet != sheet.id or it.level != level or it.reviewStatus == "rejected":
            continue
        x0, y0, x1, y1 = it.box
        corners = [m(p) for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        c = m(((x0 + x1) / 2, (y0 + y1) / 2))
        candidates = [w for w in walls if w["src"] == rel_wall.get(it.id)] or walls
        best = None
        for w in candidates:
            t, d, length = geo.project_on_segment(c, w["a"], w["b"])
            if -0.2 <= t <= length + 0.2 and d <= w["t"] / 2 + 0.6:
                if best is None or d < best[0]:
                    best = (d, w, t, length)
        if best is None:
            warnings.append(f"{it.id}: {kind} is not on any wall; skipped")
            continue
        _, w, t, length = best
        ux, uy = (w["b"][0] - w["a"][0]) / length, (w["b"][1] - w["a"][1]) / length
        along = [(p[0] - w["a"][0]) * ux + (p[1] - w["a"][1]) * uy for p in corners]
        width = max(along) - min(along)
        centre = (max(along) + min(along)) / 2
        stated = it.attributes.get("width_mm")
        if isinstance(stated, (int, float)):
            width = stated / 1000
        width = min(width, length)
        if width < 0.3:
            warnings.append(f"{it.id}: {kind} narrower than 0.3 m along its wall; skipped")
            continue
        centre = min(max(centre, width / 2), length - width / 2)
        if kind == "door":
            h = it.attributes.get("height_mm")
            height = h / 1000 if isinstance(h, (int, float)) else A["doorHeight"]
            sill = 0.0
        else:
            h = it.attributes.get("height_mm")
            s = it.attributes.get("sill_mm")
            height = h / 1000 if isinstance(h, (int, float)) else A["windowHeight"]
            sill = s / 1000 if isinstance(s, (int, float)) else A["windowSill"]
        if sill + height > wall_height:
            warnings.append(f"{it.id}: {kind} taller than the wall; skipped")
            continue
        o = {"kind": kind, "src": it.id, "wall": w["id"], "offset": centre, "width": width, "height": height, "sill": sill}
        clash = next((q for q in per_wall.get(w["id"], []) if abs(q["offset"] - centre) < (q["width"] + width) / 2), None)
        if clash:
            warnings.append(f"{it.id}: overlaps {clash['src']} in the same wall; skipped")
            continue
        per_wall.setdefault(w["id"], []).append(o)
        openings.append(o)
    if any(o["kind"] == "door" for o in openings):
        used.append(f"Door height {A['doorHeight']} m unless stated")
    if any(o["kind"] == "window" for o in openings):
        used.append(f"Window height {A['windowHeight']} m and sill {A['windowSill']} m unless stated")
    wall_order = {w["id"]: i for i, w in enumerate(walls)}
    openings.sort(key=lambda o: (wall_order[o["wall"]], o["offset"]))
    house_openings = []
    nd = nw = 0
    for o in openings:
        if o["kind"] == "door":
            nd += 1
            oid = f"d{nd}"
        else:
            nw += 1
            oid = f"win{nw}"
        # Round to mm without letting rounding push the opening past a wall end (the rounded wall
        # can be a fraction of a mm shorter, and offset ± width/2 must stay inside it).
        hw = next(w for w in house_walls if w["id"] == o["wall"])
        wall_len = math.floor(math.dist(hw["start"], hw["end"]) * 1000) / 1000
        width = min(math.floor(o["width"] * 1000) / 1000, wall_len)
        lo, hi = math.ceil(width / 2 * 1000) / 1000, math.floor((wall_len - width / 2) * 1000) / 1000
        offset = min(max(_r(o["offset"]), lo), hi) if lo <= hi else _r(wall_len / 2)
        op = {"id": oid, "wallId": o["wall"], "type": o["kind"], "offset": offset, "width": _r(width), "height": _r(o["height"])}
        if o["kind"] == "window":
            op["sillHeight"] = _r(o["sill"])
        house_openings.append(op)

    # ── Rooms ───────────────────────────────────────────────────────────
    house_rooms = []
    level_rooms = [r for r in plan.rooms if r.sheet == sheet.id and r.level == level and r.reviewStatus != "rejected"]
    level_rooms.sort(key=lambda r: tuple(round(v, 1) for v in geo.centroid([m(p) for p in r.polygon])[::-1]))
    for i, r in enumerate(level_rooms, 1):
        poly = [shift(m(p)) for p in r.polygon]
        poly = [p for j, p in enumerate(poly) if p != poly[j - 1]]
        if len(poly) < 3 or geo.area(poly) < 0.5:
            warnings.append(f"{r.id}: room too small or degenerate; skipped")
            continue
        room_name = r.name or (r.roomType.replace("_", " ").title() if r.roomType not in ("unknown", "other") else f"Room {i}")
        house_rooms.append({"id": f"r{i}", "name": room_name[:60], "polygon": poly})

    ext = [w["t"] for w in walls if w["exterior"]]
    used.append("Gable roof, 25° pitch, 0.6 m overhang (roof plans are not read yet)")
    sheet_name = (sheet.file or sheet.id).split("/")[-1]
    house = {
        "schemaVersion": 1,
        "id": f"ai-{plan.source.get('houseId', 'plan')}-{level}".lower().replace(" ", "-")[:60],
        "name": name or f"{plan.source.get('houseId', 'Plan')} ({level})",
        "units": "meters",
        "defaults": {"wallHeight": wall_height, "wallThickness": _r(statistics.median(ext))},
        "walls": house_walls,
        "openings": house_openings,
        "rooms": house_rooms,
        "roof": dict(A["roof"]),
        "source": {
            "kind": "normalized-plan",
            "fileName": sheet_name,
            "contentHash": (sheet.sha256 or "unknown")[:16],
            "importedAt": now or _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
            "metresPerUnit": mpp,
            "scaleBasis": "dimensions" if sheet.scale.status == "estimated" else "manual" if str(sheet.scale.basis or "").startswith(("user-stated", "user-supplied")) else "declared",
            "assumptions": sorted(set(used)),
        },
    }
    return HouseResult(house=house, warnings=warnings, errors=validate_house(house), origin_m=(ox, oz))


def _snap_axes(walls: list[dict]) -> None:
    for w in walls:
        (x0, y0), (x1, y1) = w["a"], w["b"]
        ang = math.degrees(math.atan2(y1 - y0, x1 - x0)) % 180
        if min(ang, 180 - ang) <= AXIS_SNAP_DEG:
            y = (y0 + y1) / 2
            w["a"][1] = w["b"][1] = y
        elif abs(ang - 90) <= AXIS_SNAP_DEG:
            x = (x0 + x1) / 2
            w["a"][0] = w["b"][0] = x


def _join_walls(walls: list[dict]) -> None:
    """Move each wall end onto the centre-line of a wall it meets (L corners, T junctions)."""
    original = [(tuple(w["a"]), tuple(w["b"])) for w in walls]
    for i, w in enumerate(walls):
        for key, other_key in (("a", "b"), ("b", "a")):
            e = tuple(w[key])
            best = None
            for j, (oa, ob) in enumerate(original):
                if j == i:
                    continue
                x = geo.line_intersection(original[i][0], original[i][1], oa, ob)
                if x is None:
                    continue
                reach = max(walls[j]["t"], w["t"]) + 0.05
                d = math.dist(e, x)
                if d > reach:
                    continue
                t, _, length = geo.project_on_segment(x, oa, ob)
                if t < -walls[j]["t"] or t > length + walls[j]["t"]:
                    continue
                other = w[other_key]
                if (e[0] - other[0]) * (x[0] - other[0]) + (e[1] - other[1]) * (x[1] - other[1]) <= 0:
                    continue  # would flip the wall
                if best is None or d < best[0]:
                    best = (d, x)
            if best and best[0] > 1e-9:
                w[key] = [best[1][0], best[1][1]]


def _infer_exterior(walls: list[dict], rooms: list[list[tuple[float, float]]], warnings: list[str]) -> None:
    hull = geo.convex_hull([p for w in walls for p in (w["a"], w["b"])])
    for w in walls:
        if w["type"] in ("exterior",):
            w["exterior"] = True
            continue
        if w["type"] in ("interior", "partition"):
            w["exterior"] = False
            continue
        (x0, y0), (x1, y1) = w["a"], w["b"]
        length = math.hypot(x1 - x0, y1 - y0) or 1
        nx, ny = -(y1 - y0) / length, (x1 - x0) / length
        off = w["t"] / 2 + 0.25
        # Probe at several points along the wall: the midpoint alone can land on a T-junction
        # with a partition, where neither side is inside a room.
        probes = []
        for f in (0.5, 0.25, 0.75, 0.15, 0.85):
            mid = (x0 + (x1 - x0) * f, y0 + (y1 - y0) * f)
            probes.append([(mid[0] + nx * off, mid[1] + ny * off), (mid[0] - nx * off, mid[1] - ny * off)])
        if rooms:
            counts = [[any(geo.point_in_polygon(s, r) for r in rooms) for s in sides].count(True) for sides in probes]
            informative = [c for c in counts if c > 0]
            w["exterior"] = bool(informative) and sum(1 for c in informative if c == 1) > len(informative) / 2
            rule = "one side inside a room, the other not" if w["exterior"] else "rooms on both sides (or none)"
        else:
            inside = [geo.point_in_polygon(s, hull) for s in probes[0]]
            w["exterior"] = inside.count(True) == 1
            rule = "on the outline of the building (no rooms annotated)"
        warnings.append(f"{w['src']}: wallType unknown — inferred {'exterior' if w['exterior'] else 'interior'} ({rule})")


def validate_house(h: dict) -> list[str]:
    """The TypeScript validateHouseModel rules, for checking before the file leaves Python."""
    e: list[str] = []
    if h.get("schemaVersion") != 1:
        e.append("schemaVersion must be 1")
    d = h.get("defaults", {})
    if not d.get("wallHeight", 0) > 0 or not d.get("wallThickness", 0) > 0:
        e.append("defaults must be positive")
    ids: set[str] = set()

    def check(i: str):
        if i in ids:
            e.append(f"Duplicate id {i}")
        ids.add(i)

    walls = {}
    for w in h["walls"]:
        check(w["id"])
        walls[w["id"]] = w
        if math.dist(w["start"], w["end"]) <= 0:
            e.append(f"Wall {w['id']} has zero length")
    if not any(w["exterior"] for w in h["walls"]):
        e.append("Model has no exterior walls")
    by_wall: dict[str, list[dict]] = {}
    for o in h["openings"]:
        check(o["id"])
        w = walls.get(o["wallId"])
        if not w:
            e.append(f"Opening {o['id']} references unknown wall")
            continue
        length = math.dist(w["start"], w["end"])
        if not (o["width"] > 0 and o["height"] > 0):
            e.append(f"Opening {o['id']} must have positive size")
        if o["offset"] - o["width"] / 2 < -1e-9 or o["offset"] + o["width"] / 2 > length + 1e-9:
            e.append(f"Opening {o['id']} extends past the ends of wall {w['id']}")
        sill = o.get("sillHeight", 0.9 if o["type"] == "window" else 0) if o["type"] == "window" else 0
        if sill + o["height"] > w.get("height", d.get("wallHeight", 0)) + 1e-9:
            e.append(f"Opening {o['id']} is taller than wall {w['id']}")
        by_wall.setdefault(w["id"], []).append(o)
    for wid, ops in by_wall.items():
        ops = sorted(ops, key=lambda o: o["offset"])
        for p, c in zip(ops, ops[1:]):
            if p["offset"] + p["width"] / 2 > c["offset"] - c["width"] / 2 + 1e-9:
                e.append(f"Openings {p['id']} and {c['id']} overlap on wall {wid}")
    for r in h["rooms"]:
        check(r["id"])
        if len(r["polygon"]) < 3:
            e.append(f"Room {r['id']} needs at least 3 points")
    roof = h.get("roof", {})
    if not (0 < roof.get("pitchDeg", 0) < 80) or roof.get("overhang", -1) < 0:
        e.append("roof is invalid")
    return e


def project_document(house: dict, project_id: str, name: str, saved_at: str | None = None) -> dict:
    """A .project.json the app can import (Projects → Import), with a plain local lot around the house."""
    xs = [p[0] for w in house["walls"] for p in (w["start"], w["end"])]
    zs = [p[1] for w in house["walls"] for p in (w["start"], w["end"])]
    pad = max(w.get("thickness", house["defaults"]["wallThickness"]) for w in house["walls"]) / 2
    minx, maxx, minz, maxz = min(xs) - pad, max(xs) + pad, min(zs) - pad, max(zs) + pad
    sides, front, back = 5.0, 8.0, 6.0
    lot = [[_r(minx - sides), _r(minz - front)], [_r(maxx + sides), _r(minz - front)], [_r(maxx + sides), _r(maxz + back)], [_r(minx - sides), _r(maxz + back)]]
    return {
        "kind": PROJECT_FILE_KIND,
        "projectSchemaVersion": PROJECT_SCHEMA_VERSION,
        "savedAt": saved_at or _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "project": {
            "schemaVersion": 1,
            "id": project_id,
            "name": name,
            "site": {
                "lot": {"polygon": lot},
                "ground": {"finish": "grass"},
                "apron": {"width": 0.6},
                "walkways": [],
                "groundLevel": -0.15,
            },
            "house": house,
            "brief": {"projectType": "single-storey"},
            "drawings": {
                "sheets": [
                    {
                        "id": "sheet-floor-ground",
                        "category": "floor-plan",
                        "level": "ground",
                        "fileName": house["source"]["fileName"],
                        "format": "png" if str(house["source"]["fileName"]).lower().endswith(".png") else "jpg" if str(house["source"]["fileName"]).lower().endswith((".jpg", ".jpeg")) else "svg",
                        "addedAt": house["source"]["importedAt"],
                        "contentHash": house["source"]["contentHash"],
                        "usedFor": "house",
                    }
                ]
            },
        },
    }
