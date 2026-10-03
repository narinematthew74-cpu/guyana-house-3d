"""GuyanaHouse annotations (one or more sheets of a plan) → NormalizedPlan.

Deterministic: it only reorganises what was annotated (or predicted / read by OCR), reads
dimension values, links dimension texts to their lines, derives the relationship graph
(ghai/graph.py: located_on, bounds, contains, connects, belongs_to, labels, stairs and levels)
and estimates the scale from dimensions when no scale is stated — flagged as estimated.
It never invents objects or attribute values.
"""

from __future__ import annotations

import datetime as _dt
import math
import statistics
from typing import Any, Iterable

from . import geometry as geo
from . import graph
from .dimensions import parse_length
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
    house_id: str | None = None,
    tax: Taxonomy | None = None,
    scale_basis: str | None = None,
    now: str | None = None,
) -> NormalizedPlan:
    tax = tax or load_taxonomy()
    anns = list(annotations)
    if not anns:
        raise ValueError("no sheets to normalise")
    house_id = house_id or anns[0].houseId
    warnings: list[str] = []
    sheets: list[PlanSheet] = []
    out: dict[str, list[Any]] = {k: [] for k in ("walls", "rooms", "doors", "windows", "stairs", "columns", "beams", "openings", "slabs", "railings", "floors", "ceilings", "dimensions", "text", "annotations")}
    rels: list[Relationship] = []
    confidences: list[float] = []
    kinds = {a.producedBy.get("kind") for a in anns}

    for ann in anns:
        if ann.houseId != house_id:
            raise ValueError(f"sheet {ann.documentId} belongs to plan {ann.houseId}, not {house_id}")
        mpp = ann.metresPerPixel
        scale = Scale(metresPerPixel=mpp, status="known" if mpp else "unknown", basis=scale_basis if mpp else None)
        sheet_level = ann.level or "L0"
        for o in ann.objects:
            label = tax.label(o.label)
            if label is None:
                warnings.append(f"{ann.documentId}/{o.id}: label '{o.label}' is not in the taxonomy; skipped")
                continue
            if o.reviewStatus == "rejected":
                continue
            if o.confidence is not None:
                confidences.append(o.confidence)
            common = dict(
                id=f"{ann.documentId}:{o.id}",
                sheet=ann.documentId,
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
                out["dimensions"].append(_dimension(common, g.points, o.attributes, ann.defaultDimensionUnit))
            elif o.label in ("text", "room_label"):
                content = o.attributes.get("content") if o.label == "text" else o.attributes.get("name")
                src = "ocr" if (ann.producedBy.get("kind") == "ocr") else "annotation"
                out["text"].append(PlanText(**common, box=_box_of(g), content=content or None, role=o.label, source=src))
            elif o.label in ("north_arrow", "scale_indicator", "drawing_title", "architectural_symbol"):
                out["annotations"].append(PlanAnnotation(**common, kind=o.label, geometry=g))

        # Dimension lines without a value take the dimension text written next to them.
        rels.extend(_link_dimension_texts([d for d in out["dimensions"] if d.sheet == ann.documentId], [t for t in out["text"] if t.sheet == ann.documentId], ann.defaultDimensionUnit))
        # Scale from annotated dimensions when the sheet has no stated scale.
        if mpp is None:
            est = _scale_from_dimensions([d for d in out["dimensions"] if d.sheet == ann.documentId])
            if est is not None:
                scale = Scale(metresPerPixel=est[0], status="estimated", basis=f"median of {est[1]} annotated dimension(s)")
                warnings.append(f"{ann.documentId}: scale estimated from dimensions ({est[0]:.5f} m/px) — confirm before use")
        sheets.append(PlanSheet(id=ann.documentId, kind=ann.sheetKind, level=ann.level, file=ann.image.file, sha256=ann.image.sha256, widthPx=ann.image.width, heightPx=ann.image.height, scale=scale))

    # Levels, in building order, with sheet links and "above" relationships.
    level_ids = sorted({s.level for s in sheets if s.level} | {x.level for group in out.values() for x in group}, key=lambda l: (LEVEL_ORDER + ["site"]).index(l) if l in LEVEL_ORDER + ["site"] else 99)
    levels = [PlanLevel(id=l, name=LEVEL_NAMES.get(l, l), index=i, documentIds=[s.id for s in sheets if s.level == l]) for i, l in enumerate(level_ids)]
    for s in sheets:
        if s.level:
            rels.append(Relationship(type="sheet_shows_level", source=s.id, target=s.level, origin="annotated"))
    building = [l for l in level_ids if l in LEVEL_ORDER]
    for lo, hi in zip(building, building[1:]):
        rels.append(Relationship(type="level_above", source=hi, target=lo))

    rels.extend(_derive_labels_in_rooms(out["rooms"], out["text"]))

    # Room names from their label when the room itself has none.
    label_text = {t.id: t.content for t in out["text"]}
    for r in rels:
        if r.type == "labels":
            room = next(x for x in out["rooms"] if x.id == r.target)
            if not room.name and label_text.get(r.source):
                room.name = label_text[r.source]

    human = kinds <= {"human"}
    overall = None if human or not confidences else round(sum(confidences) / len(confidences), 4)
    plan = NormalizedPlan(
        id=f"{house_id}:normalized",
        source={"houseId": house_id, "producedBy": sorted(k for k in kinds if k), "taxonomyVersion": tax.version, "createdAt": now or _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")},
        sheets=sheets,
        levels=levels,
        **out,
        relationships=rels,
        confidence=Confidence(overall=overall, method="human annotation (not scored)" if human else "mean object confidence"),
        warnings=warnings,
    )
    # The relationship graph (deterministic geometry engine).
    derived = graph.derive(plan)
    plan.relationships.extend(derived)
    located = {r.source for r in plan.relationships if r.type == "located_on"}
    for group in ("doors", "windows"):
        for o in getattr(plan, group):
            if o.id not in located:
                plan.warnings.append(f"{o.id}: {group[:-1]} is not in any annotated wall")
    return plan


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


def _derive_labels_in_rooms(rooms: list[PlanRoom], texts: list[PlanText]) -> list[Relationship]:
    out = []
    for t in texts:
        if t.role != "room_label":
            continue
        x0, y0, x1, y1 = t.box
        c = ((x0 + x1) / 2, (y0 + y1) / 2)
        for r in rooms:
            if r.sheet == t.sheet and geo.point_in_polygon(c, r.polygon):
                out.append(Relationship(type="labels", source=t.id, target=r.id))
                break
    return out


def _dimension(common: dict, line, attrs: dict, sheet_unit: str | None) -> PlanDimension:
    """Dimension value from its attributes. Order: explicit value+unit, value_mm (taxonomy 1.0),
    then the written text (unit from the text, or from the sheet's stated unit)."""
    text = attrs.get("value_text") or None
    unit = attrs.get("unit")
    value = attrs.get("value")
    if isinstance(value, (int, float)) and unit not in (None, UNKNOWN):
        from .dimensions import TO_M

        return PlanDimension(**common, line=line, valueText=text, value=float(value), unit=unit, valueM=round(float(value) * TO_M[unit], 6), parse="parsed", textSource="annotation")
    vmm = attrs.get("value_mm")
    if isinstance(vmm, (int, float)):
        return PlanDimension(**common, line=line, valueText=text, value=float(vmm), unit="mm", valueM=float(vmm) / 1000, parse="annotated_mm", textSource="annotation")
    if text:
        ln = parse_length(text, sheet_unit)
        return PlanDimension(**common, line=line, valueText=text, value=ln.value, unit=ln.unit, valueM=ln.metres, parse=ln.parse, textSource="annotation")
    return PlanDimension(**common, line=line)


def _link_dimension_texts(dims: list[PlanDimension], texts: list[PlanText], sheet_unit: str | None) -> list[Relationship]:
    """A dimension line with no value takes the length text written beside it (annotated or OCR).
    Only texts that parse as a length count; each text is used once, nearest line first."""
    rels = []
    cands = []
    for t in texts:
        if t.role != "text" or not t.content:
            continue
        ln = parse_length(t.content, sheet_unit)
        if ln.parse not in ("parsed", "unit_from_sheet", "no_unit"):
            continue
        x0, y0, x1, y1 = t.box
        c = ((x0 + x1) / 2, (y0 + y1) / 2)
        for d in dims:
            if d.valueText or len(d.line) < 2:
                continue
            a, b = d.line[0], d.line[-1]
            tpos, dist, length = geo.project_on_segment(c, a, b)
            if length <= 0 or not (0 <= tpos <= length):
                continue
            if dist <= max(25.0, 0.15 * length):
                cands.append((dist, t, d, ln))
    used_t, used_d = set(), set()
    for dist, t, d, ln in sorted(cands, key=lambda x: x[0]):
        if t.id in used_t or d.id in used_d:
            continue
        used_t.add(t.id)
        used_d.add(d.id)
        d.valueText, d.value, d.unit, d.valueM, d.parse = t.content, ln.value, ln.unit, ln.metres, ln.parse
        d.textSource = "ocr" if t.source == "ocr" else "annotation"
        if t.confidence is not None:
            d.confidence = t.confidence if d.confidence is None else min(d.confidence, t.confidence)
        rels.append(Relationship(type="dimension_measures", source=t.id, target=d.id, confidence=t.confidence))
    return rels
