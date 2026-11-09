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
    review_frames: list[dict[str, Any]] = field(default_factory=list)


def _r(v: float) -> float:
    r = round(v, 3)
    return 0.0 if r == 0 else r


def to_house(plan: NormalizedPlan, level: str = "L0", name: str | None = None, assumptions: dict | None = None, now: str | None = None,
             room_trace: list[dict] | None = None) -> HouseResult:
    """One level of the plan as a single-storey HouseModel."""
    A = {**DEFAULT_ASSUMPTIONS, **(assumptions or {})}
    warnings: list[str] = []
    used: list[str] = []
    lv = _convert_level(plan, level, A, warnings, used, room_trace=room_trace)
    house = _house_dict(plan, level, lv, A, used, name, now)
    return HouseResult(house=house, warnings=warnings, errors=validate_house(house), origin_m=lv["origin"], review_frames=[_review_frame(lv, "ground")])


def _convert_level(plan: NormalizedPlan, level: str, A: dict, warnings: list[str], used: list[str], origin: tuple[float, float] | None = None, prefix: str = "",
                   room_trace: list[dict] | None = None) -> dict:
    """Walls, openings and rooms of one level in house metres. The house origin is the outer
    corner of this level's exterior walls, unless `origin` (this sheet's metres) is given — how
    an upper floor is placed in the ground floor's frame. Ids get `prefix` (unique across floors)."""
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
    if origin is None:
        xs, zs = [], []
        for w in walls:
            if w["exterior"]:
                for p in (w["a"], w["b"]):
                    xs += [p[0] - w["t"] / 2, p[0] + w["t"] / 2]
                    zs += [p[1] - w["t"] / 2, p[1] + w["t"] / 2]
        ox, oz = min(xs), min(zs)
    else:
        ox, oz = origin
    shift = lambda p: [_r(p[0] - ox), _r(p[1] - oz)]  # noqa: E731

    walls.sort(key=lambda w: (round(min(w["a"][1], w["b"][1]), 2), round(min(w["a"][0], w["b"][0]), 2)))
    house_walls = []
    for i, w in enumerate(walls, 1):
        w["id"] = f"{prefix}w{i}"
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
    opening_links = []
    nd = nw = 0
    for o in openings:
        if o["kind"] == "door":
            nd += 1
            oid = f"{prefix}d{nd}"
        else:
            nw += 1
            oid = f"{prefix}win{nw}"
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
        opening_links.append((o["src"], oid))

    # ── Rooms ───────────────────────────────────────────────────────────
    house_rooms = []
    room_links = []
    level_rooms = [r for r in plan.rooms if r.sheet == sheet.id and r.level == level and r.reviewStatus != "rejected"]
    level_rooms.sort(key=lambda r: tuple(round(v, 1) for v in geo.centroid([m(p) for p in r.polygon])[::-1]))
    for i, r in enumerate(level_rooms, 1):
        poly = [shift(m(p)) for p in r.polygon]
        poly = [p for j, p in enumerate(poly) if p != poly[j - 1]]
        if len(poly) < 3 or geo.area(poly) < 0.5:
            warnings.append(f"{r.id}: room too small or degenerate; skipped")
            if room_trace is not None:
                reason = "degenerate-after-rounding" if len(poly) < 3 or geo.area(poly) <= 0 else "below-reconstruction-area-limit"
                room_trace.append({"sourceId": r.id, "status": "excluded", "reason": reason, "houseRoomIds": []})
            continue
        room_name = r.name or (r.roomType.replace("_", " ").title() if r.roomType not in ("unknown", "other") else f"Room {i}")
        house_rooms.append({"id": f"{prefix}r{i}", "name": room_name[:60], "polygon": poly})
        room_links.append((r.id, f"{prefix}r{i}"))
        if room_trace is not None:
            room_trace.append({"sourceId": r.id, "status": "retained", "reason": "retained-in-house", "houseRoomIds": [f"{prefix}r{i}"]})

    return {
        "sheet": sheet,
        "mpp": mpp,
        "walls": walls,
        "house_walls": house_walls,
        "openings": house_openings,
        "rooms": house_rooms,
        "origin": (ox, oz),
        "wall_height": wall_height,
        "shift": shift,
        "m": m,
        "opening_links": opening_links,
        "room_links": room_links,
    }


def _review_frame(lv: dict, floor_id: str) -> dict:
    """Exact source-to-house links, without changing reconstruction geometry or ids."""
    sheet = lv["sheet"]
    bindings: dict[str, dict] = {}
    def add(source, kind, target):
        source = source.removeprefix(sheet.id + ":")
        bindings.setdefault(source, {"walls": [], "openings": [], "rooms": []})[kind].append(target)
    for wall in lv["walls"]:
        add(wall["src"], "walls", wall["id"])
    for source, target in lv["opening_links"]:
        add(source, "openings", target)
    for source, target in lv["room_links"]:
        add(source, "rooms", target)
    return {"documentId": sheet.id, "floorId": floor_id, "metresPerPixel": lv["mpp"],
            "originM": list(lv["origin"]), "scaleStatus": sheet.scale.status,
            "scaleBasis": sheet.scale.basis or "supplied drawing scale", "bindings": bindings}


def _house_dict(plan: NormalizedPlan, level: str, lv: dict, A: dict, used: list[str], name: str | None, now: str | None) -> dict:
    sheet, walls, mpp, wall_height = lv["sheet"], lv["walls"], lv["mpp"], lv["wall_height"]
    house_walls, house_openings, house_rooms = lv["house_walls"], lv["openings"], lv["rooms"]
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
    return house


# ── Several floors → one house ──────────────────────────────────────────────

FLOOR_IDS = {1: "first", 2: "second", 3: "third", 4: "fourth"}
FLOOR_THICKNESS_M = 0.3  # assumed structural floor depth when a storey height isn't stated
MIN_STOREY_M = 2.0
MAX_STAIR_PITCH_DEG = 50.0
REGISTRATION_MIN_SCORE = 0.6
UP_ENDS = {"top": (0.0, -1.0), "bottom": (0.0, 1.0), "left": (-1.0, 0.0), "right": (1.0, 0.0)}  # sheet directions (y down)


def to_house_levels(plan: NormalizedPlan, name: str | None = None, assumptions: dict | None = None, now: str | None = None,
                    room_trace: list[dict] | None = None) -> HouseResult:
    """Every floor-plan level of the plan as ONE HouseModel: L0 is the ground floor (the house's
    top-level walls, openings and rooms); L1, L2… become `upperFloors`, placed in the ground
    floor's frame (sheet registration) at their elevations; stairs join floors only where the
    drawings determine them. A plan with one floor-plan level gives exactly `to_house`'s house.

    Nothing is invented: an upper floor that can't be aligned confidently, or a stair whose
    position, direction or slope isn't settled by the drawings, is reported in the warnings
    (for review) instead of being guessed."""
    floor_levels = sorted({s.level for s in plan.sheets if s.kind == "floor_plan" and s.level}, key=_level_index(plan))
    if len(floor_levels) <= 1:
        return to_house(plan, floor_levels[0] if floor_levels else "L0", name=name, assumptions=assumptions, now=now, room_trace=room_trace)
    A = {**DEFAULT_ASSUMPTIONS, **(assumptions or {})}
    warnings: list[str] = []
    used: list[str] = []
    ground_id = floor_levels[0]
    ground = _convert_level(plan, ground_id, A, warnings, used, room_trace=room_trace)
    house = _house_dict(plan, ground_id, ground, A, used, name, now)
    house["id"] = f"ai-{plan.source.get('houseId', 'plan')}".lower().replace(" ", "-")[:60]
    house["name"] = name or str(plan.source.get("houseId", "Plan"))

    levels_by_id = {lv.id: lv for lv in plan.levels}
    frames = {ground_id: {"level": ground, "elevation": 0.0, "floor": "ground"}}
    elevation = 0.0
    upper = []
    for i, level_id in enumerate(floor_levels[1:], 1):
        sheet = next(s for s in plan.sheets if s.level == level_id and s.kind == "floor_plan")
        # The elevation counts every storey below, also one that is left out (a second floor
        # stays a second floor when the first can't be placed).
        stated = levels_by_id.get(level_id).elevationM if level_id in levels_by_id else None
        if stated is not None:
            elevation = stated
        else:
            below = levels_by_id.get(floor_levels[i - 1])
            storey = (below.heightM if below and below.heightM else A["wallHeight"]) + FLOOR_THICKNESS_M
            elevation = round(elevation + storey, 3)
            note = f"Storey height {storey:g} m: {A['wallHeight']} m walls + {FLOOR_THICKNESS_M} m floor (not in a floor plan)"
            if note not in used:
                used.append(note)
        reg = _register(plan, ground, ground_id, sheet, level_id, A, warnings)
        if reg is None:
            warnings.append(f"{level_id}: could not be placed over the ground floor; left out (review: state where it sits)")
            continue
        lv = _convert_level(plan, level_id, A, warnings, used, origin=reg["offset"], prefix=f"{level_id.lower()}-", room_trace=room_trace)
        floor_id = FLOOR_IDS.get(i, f"level-{i}")
        frames[level_id] = {"level": lv, "elevation": elevation, "floor": floor_id}
        if reg["method"] != "declared":
            warnings.append(f"{level_id}: placed over the ground floor by {reg['label']} (outside walls on ground-floor walls: {reg['score']:.0%}) — check")
        upper.append({
            "id": floor_id,
            "name": (levels_by_id[level_id].name if level_id in levels_by_id else level_id)[:60],
            "elevation": elevation,
            "wallHeight": lv["wall_height"],
            "walls": lv["house_walls"],
            "openings": lv["openings"],
            "rooms": lv["rooms"],
        })
    if upper:
        house["upperFloors"] = upper
    stairs = _stairs(plan, frames, floor_levels, warnings)
    if stairs:
        house["stairs"] = stairs
    elif len(frames) > 1:
        warnings.append("No stair joins the floors: none was drawn on both plans with its up direction marked (stairs are never guessed)")
    house["source"]["assumptions"] = sorted(set(used))
    return HouseResult(house=house, warnings=warnings, errors=validate_house(house), origin_m=ground["origin"],
                       review_frames=[_review_frame(f["level"], f["floor"]) for f in frames.values()])


def _level_index(plan: NormalizedPlan):
    order = {lv.id: lv.index for lv in plan.levels}
    return lambda level_id: order.get(level_id, 99)


def _exterior_samples(walls: list[dict], step: float = 0.2) -> list[tuple[float, float]]:
    pts = []
    for w in walls:
        if not w["exterior"]:
            continue
        n = max(1, int(math.dist(w["a"], w["b"]) / step))
        pts += [(w["a"][0] + (w["b"][0] - w["a"][0]) * k / n, w["a"][1] + (w["b"][1] - w["a"][1]) * k / n) for k in range(n + 1)]
    return pts


def _register(plan: NormalizedPlan, ground: dict, ground_id: str, sheet, level_id: str, A: dict, warnings: list[str]) -> dict | None:
    """Offset (this sheet's metres → ground-floor house metres) for an upper floor. A declared
    registration is used as is. Otherwise candidates are tried — same page frame, matching outline
    corners, matching stair positions — and scored by how much of this floor's outside walls lies
    on ground-floor walls; the best is used if it scores well enough."""
    if sheet.registration is not None:
        off = tuple(sheet.registration.offsetM)
        return {"offset": off, "method": "declared", "label": "declared registration", "score": 1.0}
    try:
        probe = _convert_level(plan, level_id, A, [], [], origin=(0.0, 0.0))
    except ConversionError as err:
        warnings.append(f"{level_id}: {err}")
        return None
    up_pts = _exterior_samples(probe["walls"])  # this sheet's metres (origin 0)
    g_walls = [{"a": [p - o for p, o in zip(w["a"], ground["origin"])], "b": [p - o for p, o in zip(w["b"], ground["origin"])], "t": w["t"]} for w in ground["walls"]]
    if not up_pts or not g_walls:
        return None

    def bbox(pts):
        xs, zs = [p[0] for p in pts], [p[1] for p in pts]
        return min(xs), min(zs), max(xs), max(zs)

    gx0, gz0, gx1, gz1 = bbox([p for w in g_walls for p in (w["a"], w["b"])])
    ux0, uz0, ux1, uz1 = bbox(up_pts)
    cands: list[tuple[str, str, tuple[float, float]]] = []
    if math.isclose(sheet.scale.metresPerPixel or 0, ground["mpp"], rel_tol=1e-6):
        cands.append(("same_frame", "the same page frame as the ground floor", ground["origin"]))
    for cname, (gx, gz), (ux, uz) in (
        ("top-left", (gx0, gz0), (ux0, uz0)), ("top-right", (gx1, gz0), (ux1, uz0)),
        ("bottom-left", (gx0, gz1), (ux0, uz1)), ("bottom-right", (gx1, gz1), (ux1, uz1)),
    ):
        cands.append(("outline_corner", f"its outline's {cname} corner", (ux - gx, uz - gz)))
    g_st = [st for st in plan.stairs if st.level == ground_id and st.reviewStatus != "rejected"]
    u_st = [st for st in plan.stairs if st.level == level_id and st.reviewStatus != "rejected"]
    if len(g_st) == 1 and len(u_st) == 1:
        gc = geo.centroid([ground["m"](p) for p in g_st[0].polygon])
        uc = geo.centroid([probe["m"](p) for p in u_st[0].polygon])
        cands.append(("stair", "its stair over the ground-floor stair", (uc[0] - (gc[0] - ground["origin"][0]), uc[1] - (gc[1] - ground["origin"][1]))))

    def score(off):
        tol = [w["t"] / 2 + 0.12 for w in g_walls]
        hits = 0
        for x, z in up_pts:
            q = (x - off[0], z - off[1])
            if any(geo.project_on_segment(q, w["a"], w["b"])[1] <= t for w, t in zip(g_walls, tol)):
                hits += 1
        return hits / len(up_pts)

    scored = sorted(((score(off), method, label, off) for method, label, off in cands), key=lambda c: -c[0])
    best = scored[0]
    if best[0] < REGISTRATION_MIN_SCORE:
        warnings.append(f"{level_id}: best alignment over the ground floor ({best[2]}) puts only {best[0]:.0%} of its outside walls on ground-floor walls")
        return None
    rivals = [c for c in scored[1:] if c[0] >= best[0] - 0.05 and math.dist(c[3], best[3]) > 0.3]
    if rivals:
        warnings.append(f"{level_id}: alignment ambiguous ({best[2]} vs {rivals[0][2]}); review")
        return None
    return {"offset": (best[3][0], best[3][1]), "method": best[1], "label": best[2], "score": best[0]}


def _stairs(plan: NormalizedPlan, frames: dict, floor_levels: list[str], warnings: list[str]) -> list[dict]:
    """Flights between consecutive floors, built only when the drawings settle them: the stair is
    drawn on the lower floor's plan (and, if shown there, over the same spot on the upper one),
    its up end is marked (attribute upEnd: top/bottom/left/right on the sheet, or a walkline
    from foot to head), and the result is no steeper than a real stair."""
    out: list[dict] = []
    placed = [lv for lv in floor_levels if lv in frames]
    for lo, hi in zip(placed, placed[1:]):
        f_lo, f_hi = frames[lo], frames[hi]
        rise = f_hi["elevation"] - f_lo["elevation"]

        def ring(st, f):
            lvl = f["level"]
            return [tuple(lvl["shift"](lvl["m"](p))) for p in st.polygon]

        lows = [st for st in plan.stairs if st.level == lo and st.reviewStatus != "rejected" and st.toLevel in (None, hi)]
        highs = [st for st in plan.stairs if st.level == hi and st.reviewStatus != "rejected" and st.fromLevel in (None, lo)]
        for st in lows:
            r_lo = ring(st, f_lo)
            match = next((h for h in highs if _overlap(r_lo, ring(h, f_hi)) >= 0.5), None)
            (cx, cz), length, width, ang = geo.min_area_rect(r_lo)
            pitch = math.degrees(math.atan2(rise, length)) if length > 0 else 90.0
            if pitch > MAX_STAIR_PITCH_DEG:
                warnings.append(f"{st.id}: drawn flight is {length:.2f} m long for a {rise:.2f} m rise ({pitch:.0f}°) — too steep for a stair, so the drawing doesn't show the whole flight; left out (review)")
                continue
            up = _up_direction(st) or (_up_direction(match) if match else None)
            if match is not None and _up_direction(st) and _up_direction(match) and _dot(_up_direction(st), _up_direction(match)) < 0.5:
                warnings.append(f"{st.id}: the two plans mark different up directions; stair left out (review)")
                continue
            if up is None:
                warnings.append(f"{st.id}: stair from {lo} to {hi} has no up direction marked (upEnd or walkline); left out (review)")
                continue
            axis = (math.cos(ang), math.sin(ang))
            if abs(_dot(axis, up)) < 0.7:
                warnings.append(f"{st.id}: marked up direction runs across the stair, not along it; left out (review)")
                continue
            d = axis if _dot(axis, up) > 0 else (-axis[0], -axis[1])
            start = (cx - d[0] * length / 2, cz - d[1] * length / 2)
            end = (cx + d[0] * length / 2, cz + d[1] * length / 2)
            if match is None:
                warnings.append(f"{st.id}: stair seen on the {lo} plan only (not over the same spot on {hi}) — check")
            stair = {"id": f"stair{len(out) + 1}", "from": f_lo["floor"], "to": f_hi["floor"], "start": [_r(start[0]), _r(start[1])], "end": [_r(end[0]), _r(end[1])], "width": _r(width)}
            n = st.attributes.get("risers") or (match.attributes.get("risers") if match else None)
            if isinstance(n, int) and n >= 2:
                stair["risers"] = n
            out.append(stair)
    return out


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1]


def _up_direction(st) -> tuple[float, float] | None:
    if st is None:
        return None
    up = st.attributes.get("upEnd")
    if up in UP_ENDS:
        return UP_ENDS[up]
    wl = st.attributes.get("walkline")
    if isinstance(wl, list) and len(wl) >= 2:
        (x0, y0), (x1, y1) = wl[0], wl[-1]
        L = math.hypot(x1 - x0, y1 - y0)
        if L > 0:
            return ((x1 - x0) / L, (y1 - y0) / L)
    return None


def _overlap(a: list, b: list) -> float:
    """Overlap of two (roughly rectangular) outlines: intersection over the smaller bbox."""
    ax0, az0, ax1, az1 = geo.ring_bbox(a)
    bx0, bz0, bx1, bz1 = geo.ring_bbox(b)
    iw, ih = min(ax1, bx1) - max(ax0, bx0), min(az1, bz1) - max(az0, bz0)
    if iw <= 0 or ih <= 0:
        return 0.0
    small = min((ax1 - ax0) * (az1 - az0), (bx1 - bx0) * (bz1 - bz0)) or 1e-9
    return iw * ih / small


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
    upper = h.get("upperFloors") or []
    if not any(w["exterior"] for w in h["walls"]) and not any(w["exterior"] for f in upper for w in f["walls"]):
        e.append("Model has no exterior walls")
    e += _check_floor(h["walls"], h["openings"], h["rooms"], d.get("wallHeight", 0), check, walls)
    e += _check_upper(h, upper, check)
    roof = h.get("roof", {})
    if not (0 < roof.get("pitchDeg", 0) < 80) or roof.get("overhang", -1) < 0:
        e.append("roof is invalid")
    return e


def _check_floor(wall_list: list[dict], openings: list[dict], rooms: list[dict], wall_height: float, check, walls: dict | None = None) -> list[str]:
    e: list[str] = []
    if walls is None:
        walls = {}
        for w in wall_list:
            check(w["id"])
            walls[w["id"]] = w
            if math.dist(w["start"], w["end"]) <= 0:
                e.append(f"Wall {w['id']} has zero length")
    d = {"wallHeight": wall_height}
    by_wall: dict[str, list[dict]] = {}
    for o in openings:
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
    for r in rooms:
        check(r["id"])
        if len(r["polygon"]) < 3:
            e.append(f"Room {r['id']} needs at least 3 points")
    return e


def _check_upper(h: dict, upper: list[dict], check) -> list[str]:
    """Upper floors, stairs and columns: the rules of frontend/src/lib/houseModel.ts."""
    e: list[str] = []
    elevation = {"ground": 0.0}
    below = 0.0
    for f in upper:
        check(f["id"])
        if f["id"] == "ground":
            e.append('Upper floor id "ground" is reserved for the ground floor')
        if not f.get("elevation", 0) >= below + 2.0:
            e.append(f"Upper floor {f['id']} must be at least 2.0 m above the floor below")
        below = f.get("elevation", below)
        elevation[f["id"]] = f.get("elevation", 0)
        e += _check_floor(f["walls"], f["openings"], f["rooms"], f.get("wallHeight") or h["defaults"]["wallHeight"], check)
    for st in h.get("stairs") or []:
        check(st["id"])
        a, b = elevation.get(st["from"]), elevation.get(st["to"])
        if a is None or b is None:
            e.append(f"Stair {st['id']} joins an unknown floor")
            continue
        run = math.dist(st["start"], st["end"])
        if not b > a:
            e.append(f"Stair {st['id']} must go up")
        elif not run > 0 or math.degrees(math.atan2(b - a, run)) > 50:
            e.append(f"Stair {st['id']} is too steep")
        if not st.get("width", 0) > 0:
            e.append(f"Stair {st['id']} width must be > 0")
        if "risers" in st and not (isinstance(st["risers"], int) and st["risers"] >= 2):
            e.append(f"Stair {st['id']} risers must be a whole number >= 2")
    for c in h.get("columns") or []:
        check(c["id"])
        if c.get("floor", "ground") not in elevation:
            e.append(f"Column {c['id']} stands on an unknown floor")
        if not c.get("size", 0) > 0:
            e.append(f"Column {c['id']} size must be > 0")
    return e


def _drawing_sheets(house: dict, sheet_files: list[str] | None) -> list[dict]:
    """One floor-plan sheet per floor (the app's level slots: ground, first, second, additional)."""
    slots = ["ground", "first", "second"] + ["additional"] * 8
    files = sheet_files or [house["source"]["fileName"]]
    out = []
    for i, f in enumerate(files[: 1 + len(house.get("upperFloors") or [])]):
        level = slots[i]
        out.append({
            "id": f"sheet-floor-{level}" if level != "additional" else f"sheet-floor-additional-{i}",
            "category": "floor-plan",
            "level": level,
            "fileName": f,
            "format": "png" if str(f).lower().endswith(".png") else "jpg" if str(f).lower().endswith((".jpg", ".jpeg")) else "svg",
            "addedAt": house["source"]["importedAt"],
            "contentHash": house["source"]["contentHash"],
            "usedFor": "house",
        })
    return out


def project_document(house: dict, project_id: str, name: str, saved_at: str | None = None, sheet_files: list[str] | None = None) -> dict:
    """A .project.json the app can import (Projects → Import), with a plain local lot around the house."""
    all_walls = house["walls"] + [w for f in house.get("upperFloors") or [] for w in f["walls"]]
    xs = [p[0] for w in all_walls for p in (w["start"], w["end"])] + [p[0] for st in house.get("stairs") or [] for p in (st["start"], st["end"])]
    zs = [p[1] for w in all_walls for p in (w["start"], w["end"])] + [p[1] for st in house.get("stairs") or [] for p in (st["start"], st["end"])]
    pad = max([w.get("thickness", house["defaults"]["wallThickness"]) for w in all_walls] + [st["width"] for st in house.get("stairs") or []]) / 2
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
            "brief": {"projectType": {0: "single-storey", 1: "two-storey", 2: "three-storey"}.get(len(house.get("upperFloors") or []), "multi-storey")},
            "drawings": {"sheets": _drawing_sheets(house, sheet_files)},
        },
    }
