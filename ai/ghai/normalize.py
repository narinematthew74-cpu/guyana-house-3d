"""GuyanaHouse annotations (one or more sheets of a plan) → NormalizedPlan.

Deterministic: it only reorganises what was annotated (or predicted), derives simple
relationships (which wall a door sits in, which room a label is in, which levels a stair
connects) and estimates the scale from annotated dimensions when no scale is stated.
It never invents objects or attribute values.
"""

from __future__ import annotations

import datetime as _dt
import math
import statistics
from typing import Any, Iterable

from . import geometry as geo
from .schemas import (
    Confidence,
    Geometry,
    NormalizedPlan,
    PlanAnnotation,
    PlanDimension,
    PlanDoor,
    PlanLevel,
    PlanRoom,
    PlanShape,
    PlanSheet,
    PlanStair,
    PlanText,
    PlanWall,
    PlanWindow,
    Relationship,
    Scale,
    SheetAnnotation,
)
from .taxonomy import UNKNOWN, Taxonomy, load_taxonomy

LEVEL_NAMES = {"L0": "Ground floor", "L1": "First floor", "L2": "Second floor", "L3": "Third floor", "roof": "Roof", "site": "Site"}
LEVEL_ORDER = ["L0", "L1", "L2", "L3", "roof"]
SHAPE_GROUPS = {"column": "columns", "beam": "beams", "opening": "openings", "slab": "slabs", "railing": "railings", "floor": "floors", "ceiling": "ceilings"}


def _box_of(g: Geometry) -> list[float]:
    if g.type == "box":
        (x0, y0), (x1, y1) = g.points
        return [x0, y0, x1, y1]
    return list(geo.ring_bbox(g.points))


def _unknown_required(label, attrs: dict) -> list[str]:
    return [a.name for a in label.attributes if a.required and attrs.get(a.name) in (None, "", UNKNOWN)]


def wall_axis(polygon: list[list[float]]) -> tuple[list[list[float]], float] | None:
    """Centre-line and thickness of a straight wall polygon (its min-area rectangle), or None if not wall-like."""
    (cx, cy), length, width, ang = geo.min_area_rect(polygon)
    if width <= 0 or length < 1.5 * width:
        return None
    dx, dy = math.cos(ang) * length / 2, math.sin(ang) * length / 2
    return [[round(cx - dx, 2), round(cy - dy, 2)], [round(cx + dx, 2), round(cy + dy, 2)]], round(width, 2)


def normalize(
    annotations: Iterable[SheetAnnotation],
    plan_id: str | None = None,
    tax: Taxonomy | None = None,
    scale_basis: str | None = None,
    now: str | None = None,
) -> NormalizedPlan:
    tax = tax or load_taxonomy()
    anns = list(annotations)
    if not anns:
        raise ValueError("no sheets to normalise")
    plan_id = plan_id or anns[0].planId
    warnings: list[str] = []
    sheets: list[PlanSheet] = []
    out: dict[str, list[Any]] = {k: [] for k in ("walls", "rooms", "doors", "windows", "stairs", "columns", "beams", "openings", "slabs", "railings", "floors", "ceilings", "dimensions", "text", "annotations")}
    rels: list[Relationship] = []
    confidences: list[float] = []
    kinds = {a.producedBy.get("kind") for a in anns}

    for ann in anns:
        if ann.planId != plan_id:
            raise ValueError(f"sheet {ann.sheetId} belongs to plan {ann.planId}, not {plan_id}")
        mpp = ann.metresPerPixel
        scale = Scale(metresPerPixel=mpp, status="known" if mpp else "unknown", basis=scale_basis if mpp else None)
        sheet_level = ann.level or "L0"
        for o in ann.objects:
            label = tax.label(o.label)
            if label is None:
                warnings.append(f"{ann.sheetId}/{o.id}: label '{o.label}' is not in the taxonomy; skipped")
                continue
            if o.reviewStatus == "rejected":
                continue
            if o.confidence is not None:
                confidences.append(o.confidence)
            common = dict(
                id=f"{ann.sheetId}:{o.id}",
                sheet=ann.sheetId,
                level=o.level or sheet_level,
                confidence=o.confidence,
                reviewStatus=o.reviewStatus,
                attributes={k: v for k, v in o.attributes.items() if v is not None},
                unknown=_unknown_required(label, o.attributes),
                sourceIds=[o.id],
            )
            g = o.geometry
            if o.label == "wall":
                wall_type = o.attributes.get("wallType") or UNKNOWN
                if g.type == "polygon":
                    axis = wall_axis(g.points)
                    if axis is None:
                        warnings.append(f"{common['id']}: wall polygon is not a straight band; draw one polygon per straight wall")
                    out["walls"].append(PlanWall(**common, polygon=g.points, centerline=axis[0] if axis else None, thicknessPx=axis[1] if axis else None, wallType=wall_type))
                else:
                    t_mm = o.attributes.get("thickness_mm")
                    t_px = (float(t_mm) / 1000 / mpp) if (t_mm not in (None, UNKNOWN) and mpp) else None
                    out["walls"].append(PlanWall(**common, centerline=g.points, thicknessPx=t_px, wallType=wall_type))
            elif o.label == "room":
                out["rooms"].append(PlanRoom(**common, polygon=g.points, name=(o.attributes.get("name") or None), roomType=o.attributes.get("roomType") or UNKNOWN))
            elif o.label == "door":
                out["doors"].append(PlanDoor(**common, box=_box_of(g), polygon=g.points if g.type == "polygon" else None, doorType=o.attributes.get("doorType") or UNKNOWN))
            elif o.label == "window":
                out["windows"].append(PlanWindow(**common, box=_box_of(g), polygon=g.points if g.type == "polygon" else None, windowType=o.attributes.get("windowType") or UNKNOWN))
            elif o.label == "stair":
                fl = o.attributes.get("fromLevel")
                tl = o.attributes.get("toLevel")
                fl = None if fl in (None, UNKNOWN) else fl
                tl = None if tl in (None, UNKNOWN) else tl
                derived = False
                if fl is None and tl is None and o.attributes.get("direction") in ("up", "down"):
                    idx = LEVEL_ORDER.index(common["level"]) if common["level"] in LEVEL_ORDER else None
                    if idx is not None:
                        step = 1 if o.attributes["direction"] == "up" else -1
                        if 0 <= idx + step < len(LEVEL_ORDER):
                            fl, tl, derived = common["level"], LEVEL_ORDER[idx + step], True
                st = PlanStair(**common, polygon=g.points, stairType=o.attributes.get("stairType") or UNKNOWN, fromLevel=fl, toLevel=tl)
                out["stairs"].append(st)
                if fl and tl:
                    rels.append(Relationship(type="stair_connects_levels", source=st.id, target=tl, origin="derived" if derived else "annotated"))
                    rels.append(Relationship(type="stair_connects_levels", source=st.id, target=fl, origin="derived" if derived else "annotated"))
            elif o.label in SHAPE_GROUPS:
                out[SHAPE_GROUPS[o.label]].append(PlanShape(**common, label=o.label, geometry=g))
            elif o.label == "dimension":
                vmm = o.attributes.get("value_mm")
                out["dimensions"].append(PlanDimension(**common, line=g.points, valueText=o.attributes.get("value_text") or None, valueM=(float(vmm) / 1000 if vmm not in (None, UNKNOWN) else None)))
            elif o.label in ("text", "room_label"):
                content = o.attributes.get("content") if o.label == "text" else o.attributes.get("name")
                out["text"].append(PlanText(**common, box=_box_of(g), content=content or None, role=o.label))
            elif o.label in ("north_arrow", "scale_indicator", "drawing_title", "architectural_symbol"):
                out["annotations"].append(PlanAnnotation(**common, kind=o.label, geometry=g))

        # Scale from annotated dimensions when the sheet has no stated scale.
        if mpp is None:
            est = _scale_from_dimensions([d for d in out["dimensions"] if d.sheet == ann.sheetId])
            if est is not None:
                scale = Scale(metresPerPixel=est[0], status="estimated", basis=f"median of {est[1]} annotated dimension(s)")
                warnings.append(f"{ann.sheetId}: scale estimated from dimensions ({est[0]:.5f} m/px) — confirm before use")
        sheets.append(PlanSheet(id=ann.sheetId, kind=ann.sheetKind, level=ann.level, file=ann.image.file, sha256=ann.image.sha256, widthPx=ann.image.width, heightPx=ann.image.height, scale=scale))

    # Levels, in building order, with sheet links and "above" relationships.
    level_ids = sorted({s.level for s in sheets if s.level} | {x.level for group in out.values() for x in group}, key=lambda l: (LEVEL_ORDER + ["site"]).index(l) if l in LEVEL_ORDER + ["site"] else 99)
    levels = [PlanLevel(id=l, name=LEVEL_NAMES.get(l, l), index=i, sheetIds=[s.id for s in sheets if s.level == l]) for i, l in enumerate(level_ids)]
    for s in sheets:
        if s.level:
            rels.append(Relationship(type="sheet_shows_level", source=s.id, target=s.level, origin="annotated"))
    building = [l for l in level_ids if l in LEVEL_ORDER]
    for lo, hi in zip(building, building[1:]):
        rels.append(Relationship(type="level_above", source=hi, target=lo))

    rels.extend(_derive_openings_in_walls(out["walls"], out["doors"], "door_in_wall"))
    rels.extend(_derive_openings_in_walls(out["walls"], out["windows"], "window_in_wall"))
    rels.extend(_derive_openings_in_walls(out["walls"], out["openings"], "opening_in_wall"))
    rels.extend(_derive_labels_in_rooms(out["rooms"], out["text"]))

    # Room names from their label when the room itself has none.
    label_text = {t.id: t.content for t in out["text"]}
    for r in rels:
        if r.type == "room_label_in_room":
            room = next(x for x in out["rooms"] if x.id == r.target)
            if not room.name and label_text.get(r.source):
                room.name = label_text[r.source]

    for group in ("doors", "windows"):
        attached = {r.source for r in rels if r.type in ("door_in_wall", "window_in_wall")}
        for o in out[group]:
            if o.id not in attached:
                warnings.append(f"{o.id}: {group[:-1]} is not in any annotated wall")

    human = kinds == {"human"}
    overall = None if human or not confidences else round(sum(confidences) / len(confidences), 4)
    return NormalizedPlan(
        id=f"{plan_id}:normalized",
        source={"planId": plan_id, "producedBy": sorted(k for k in kinds if k), "taxonomyVersion": tax.version, "createdAt": now or _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")},
        sheets=sheets,
        levels=levels,
        **out,
        relationships=rels,
        confidence=Confidence(overall=overall, method="human annotation (not scored)" if human else "mean object confidence"),
        warnings=warnings,
    )


def _scale_from_dimensions(dims: list[PlanDimension]) -> tuple[float, int] | None:
    vals = []
    for d in dims:
        if d.valueM and len(d.line) >= 2:
            (x0, y0), (x1, y1) = d.line[0], d.line[-1]
            px = math.hypot(x1 - x0, y1 - y0)
            if px > 5:
                vals.append(d.valueM / px)
    if not vals:
        return None
    return statistics.median(vals), len(vals)


def _derive_openings_in_walls(walls: list[PlanWall], items: list, rel: str) -> list[Relationship]:
    out = []
    for it in items:
        x0, y0, x1, y1 = it.box
        c = ((x0 + x1) / 2, (y0 + y1) / 2)
        best = None
        for w in walls:
            if w.level != it.level or w.sheet != it.sheet or not w.centerline:
                continue
            reach = (w.thicknessPx or 0) / 2 + max(x1 - x0, y1 - y0) / 2
            for a, b in zip(w.centerline, w.centerline[1:]):
                t, d, length = geo.project_on_segment(c, a, b)
                if -reach * 0.25 <= t <= length + reach * 0.25 and d <= max(reach, 4):
                    if best is None or d < best[0]:
                        best = (d, w.id)
        if best:
            out.append(Relationship(type=rel, source=it.id, target=best[1]))
    return out


def _derive_labels_in_rooms(rooms: list[PlanRoom], texts: list[PlanText]) -> list[Relationship]:
    out = []
    for t in texts:
        if t.role != "room_label":
            continue
        x0, y0, x1, y1 = t.box
        c = ((x0 + x1) / 2, (y0 + y1) / 2)
        for r in rooms:
            if r.sheet == t.sheet and geo.point_in_polygon(c, r.polygon):
                out.append(Relationship(type="room_label_in_room", source=t.id, target=r.id))
                break
    return out
