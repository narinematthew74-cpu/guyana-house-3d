"""A controlled two-storey drawing package with known geometry, for the multi-floor bridge.

The two-storey sample house the app ships (frontend/src/data/sample-two-storey.json) is drawn as
two separate annotated floor-plan sheets — ground floor (L0) and first floor (L1) — exactly as
the perception step outputs them: wall bands, door/window boxes, room polygons and the stair, in
pixels at 50 px per metre. The sheets have different page margins and sizes (like two separate
drawings), so the converter has to register the upper floor over the ground floor itself.

`expected()` gives the ground truth the converted house must reproduce.
"""

from __future__ import annotations

import json
from pathlib import Path

AI = Path(__file__).resolve().parent.parent
SAMPLE = AI.parent / "frontend" / "src" / "data" / "sample-two-storey.json"
MPP = 0.02  # metres per pixel (50 px = 1 m)
# Page margin of each sheet (px) and its size: different, as on two separate drawings.
SHEETS = {"L0": {"margin": (60, 80), "size": (700, 640)}, "L1": {"margin": (140, 35), "size": (760, 600)}}


def sample() -> dict:
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def _px(level: str, p) -> list[float]:
    mx, my = SHEETS[level]["margin"]
    return [round(mx + p[0] / MPP, 3), round(my + p[1] / MPP, 3)]


def _band(level: str, a, b, t: float) -> list[list[float]]:
    """A wall drawn as a band of thickness t along its centre-line a→b."""
    dx, dz = b[0] - a[0], b[1] - a[1]
    L = (dx * dx + dz * dz) ** 0.5
    nx, nz = -dz / L * t / 2, dx / L * t / 2
    return [_px(level, q) for q in ((a[0] + nx, a[1] + nz), (b[0] + nx, b[1] + nz), (b[0] - nx, b[1] - nz), (a[0] - nx, a[1] - nz))]


def _opening_box(level: str, wall: dict, o: dict, t: float) -> list[list[float]]:
    (ax, az), (bx, bz) = wall["start"], wall["end"]
    L = ((bx - ax) ** 2 + (bz - az) ** 2) ** 0.5
    ux, uz = (bx - ax) / L, (bz - az) / L
    c0, c1 = o["offset"] - o["width"] / 2, o["offset"] + o["width"] / 2
    pts = [(ax + ux * u + (-uz) * v, az + uz * u + ux * v) for u in (c0, c1) for v in (-t / 2, t / 2)]
    xs, ys = [_px(level, p)[0] for p in pts], [_px(level, p)[1] for p in pts]
    return [[min(xs), min(ys)], [max(xs), max(ys)]]


def _objects(level: str, floor: dict, defaults: dict, stairs: list[dict], stair_attrs: dict) -> list[dict]:
    objs: list[dict] = []
    walls = {w["id"]: w for w in floor["walls"]}
    for w in floor["walls"]:
        t = w.get("thickness", defaults["wallThickness"])
        objs.append({"id": w["id"], "label": "wall", "geometry": {"type": "polygon", "points": _band(level, w["start"], w["end"], t)},
                     "attributes": {"wallType": "exterior" if w["exterior"] else "interior", "thickness_mm": round(t * 1000)}})
    for o in floor["openings"]:
        w = walls[o["wallId"]]
        t = w.get("thickness", defaults["wallThickness"])
        attrs = {"width_mm": round(o["width"] * 1000), "height_mm": round(o["height"] * 1000)}
        if o["type"] == "window":
            attrs["sill_mm"] = round(o.get("sillHeight", 0.9) * 1000)
        objs.append({"id": o["id"], "label": o["type"], "geometry": {"type": "box", "points": _opening_box(level, w, o, t)}, "attributes": attrs})
    for r in floor["rooms"]:
        objs.append({"id": r["id"], "label": "room", "geometry": {"type": "polygon", "points": [_px(level, p) for p in r["polygon"]]}, "attributes": {"name": r["name"]}})
    for s in stairs:
        (ax, az), (bx, bz) = s["start"], s["end"]
        L = ((bx - ax) ** 2 + (bz - az) ** 2) ** 0.5
        nx, nz = -(bz - az) / L * s["width"] / 2, (bx - ax) / L * s["width"] / 2
        ring = [(ax + nx, az + nz), (bx + nx, bz + nz), (bx - nx, bz - nz), (ax - nx, az - nz)]
        objs.append({"id": s["id"], "label": "stair", "geometry": {"type": "polygon", "points": [_px(level, p) for p in ring]},
                     "attributes": {"stairType": "straight", **stair_attrs}})
    return objs


def annotations(*, up_on_lower: str | None = "bottom", up_on_upper: str | None = None, stair_on_upper: bool = True) -> list:
    """The two sheets as SheetAnnotations. The stair runs towards +z, i.e. towards the bottom of the
    sheet, so its up end is "bottom"; pass None to leave the direction unmarked."""
    from ghai.schemas import SheetAnnotation

    h = sample()
    floors = {"L0": {"walls": h["walls"], "openings": h["openings"], "rooms": h["rooms"]}, "L1": h["upperFloors"][0]}
    out = []
    for level, floor in floors.items():
        attrs_lo = {"upEnd": up_on_lower} if up_on_lower else {}
        attrs_hi = {"upEnd": up_on_upper} if up_on_upper else {}
        stairs = h["stairs"] if (level == "L0" or stair_on_upper) else []
        w, hgt = SHEETS[level]["size"]
        out.append(SheetAnnotation.model_validate({
            "houseId": "two-storey-fixture",
            "documentId": f"two-storey-fixture-{level}",
            "level": level,
            "image": {"file": f"two-storey-fixture-{level}.png", "width": w, "height": hgt},
            "taxonomyVersion": "1.0.0",
            "producedBy": {"kind": "human", "name": "fixture"},
            "objects": _objects(level, floor, h["defaults"], stairs, attrs_lo if level == "L0" else attrs_hi),
            "metresPerPixel": MPP,
        }))
    return out


def expected() -> dict:
    """Ground truth in the converter's frame: the converter puts the house origin at the outer
    corner of the ground floor's exterior walls, i.e. the sample shifted by half a wall."""
    h = sample()
    half = h["defaults"]["wallThickness"] / 2
    shift = lambda p: (round(p[0] + half, 3), round(p[1] + half, 3))  # noqa: E731
    u = h["upperFloors"][0]
    return {
        "ground": {"walls": {(shift(w["start"]), shift(w["end"])) for w in h["walls"]}, "rooms": {r["name"]: [shift(p) for p in r["polygon"]] for r in h["rooms"]},
                   "doors": sum(o["type"] == "door" for o in h["openings"]), "windows": sum(o["type"] == "window" for o in h["openings"])},
        "first": {"walls": {(shift(w["start"]), shift(w["end"])) for w in u["walls"]}, "rooms": {r["name"]: [shift(p) for p in r["polygon"]] for r in u["rooms"]},
                  "doors": sum(o["type"] == "door" for o in u["openings"]), "windows": sum(o["type"] == "window" for o in u["openings"]), "elevation": u["elevation"]},
        "stair": {"start": shift(h["stairs"][0]["start"]), "end": shift(h["stairs"][0]["end"]), "width": h["stairs"][0]["width"]},
    }
