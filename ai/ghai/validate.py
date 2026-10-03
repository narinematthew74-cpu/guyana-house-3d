"""Annotation validation: labels, geometry, attributes, relationships, confidence.

Errors make an annotation unusable for training or conversion. Warnings are allowed but
reported. `needsReview` lists objects whose required attributes are still unknown.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from . import geometry as geo
from .schemas import SheetAnnotation
from .taxonomy import UNKNOWN, Taxonomy, compatible, load_taxonomy

LEVEL_IDS = {"L0", "L1", "L2", "L3", "roof", "site"}
MIN_AREA_PX = 4.0


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    needs_review: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "errors": self.errors, "warnings": self.warnings, "needsReview": self.needs_review}


def parse_annotation(raw: dict) -> tuple[SheetAnnotation | None, Report]:
    rep = Report()
    try:
        return SheetAnnotation.model_validate(raw), rep
    except ValidationError as e:
        for err in e.errors():
            rep.errors.append(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}")
        return None, rep


def validate_annotation(ann: SheetAnnotation | dict, tax: Taxonomy | None = None) -> Report:
    if isinstance(ann, dict):
        parsed, rep = parse_annotation(ann)
        if parsed is None:
            return rep
        ann = parsed
    else:
        rep = Report()
    tax = tax or load_taxonomy()
    if not compatible(ann.taxonomyVersion, tax.version):
        rep.errors.append(f"taxonomyVersion {ann.taxonomyVersion} is not compatible with taxonomy {tax.version} (migrate the annotation first)")
    if ann.level is not None and ann.level not in LEVEL_IDS:
        rep.errors.append(f"sheet level '{ann.level}' is not one of {', '.join(sorted(LEVEL_IDS))}")
    W, H = ann.image.width, ann.image.height
    ids: set[str] = set()
    for o in ann.objects:
        where = f"object {o.id} ({o.label})"
        if o.id in ids:
            rep.errors.append(f"{where}: duplicate id")
        ids.add(o.id)
        label = tax.label(o.label)
        if label is None:
            rep.errors.append(f"{where}: '{o.label}' is not a label in taxonomy {tax.version}")
            continue
        if o.geometry.type not in label.geometry:
            rep.errors.append(f"{where}: geometry '{o.geometry.type}' not allowed (use {', '.join(label.geometry)})")
        rep.errors.extend(f"{where}: {m}" for m in geometry_problems(o.geometry.type, o.geometry.points, W, H))
        for name, value in o.attributes.items():
            a = label.attribute(name)
            if a is None:
                rep.errors.append(f"{where}: attribute '{name}' is not defined for {label.id}")
                continue
            msg = a.check(value)
            if msg:
                rep.errors.append(f"{where}: {name}: {msg}")
        missing = [a.name for a in label.attributes if a.required and o.attributes.get(a.name) in (None, "", UNKNOWN)]
        if missing:
            rep.needs_review.append(f"{where}: unknown {', '.join(missing)}")
        if o.level is not None and o.level not in LEVEL_IDS:
            rep.errors.append(f"{where}: level '{o.level}' is not valid")
        if ann.producedBy.get("kind") in ("model", "ocr") and o.confidence is None:
            rep.errors.append(f"{where}: {ann.producedBy.get('kind')} output needs a confidence")
        if ann.producedBy.get("kind") == "human" and o.confidence is not None:
            rep.warnings.append(f"{where}: human annotations normally have no confidence")
    for r in ann.relationships:
        for end in (r.source, r.target):
            if end not in ids and r.type != "stair_connects_levels":
                rep.errors.append(f"relationship {r.type}: unknown object '{end}'")
    return rep


def geometry_problems(kind: str, pts: list, width: int, height: int) -> list[str]:
    out: list[str] = []
    if not all(isinstance(p, (list, tuple)) and len(p) == 2 for p in pts):
        return ["points must be [x, y] pairs"]
    if not all(isinstance(v, (int, float)) and v == v and abs(v) != float("inf") for p in pts for v in p):
        return ["points must be finite numbers"]
    slack = 2.0  # annotation tools can round a point just past the edge
    if any(p[0] < -slack or p[1] < -slack or p[0] > width + slack or p[1] > height + slack for p in pts):
        out.append("point outside the image")
    if kind == "polygon":
        if len(pts) < 3:
            return out + ["polygon needs at least 3 points"]
        if geo.self_intersects(pts):
            out.append("polygon crosses itself")
        elif geo.area(pts) < MIN_AREA_PX:
            out.append("polygon has (almost) no area")
    elif kind == "polyline":
        if len(pts) < 2:
            out.append("polyline needs at least 2 points")
        elif sum(abs(pts[i + 1][0] - pts[i][0]) + abs(pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1)) < 1:
            out.append("polyline has no length")
    elif kind == "box":
        if len(pts) != 2:
            out.append("box needs exactly 2 corner points")
        elif pts[1][0] <= pts[0][0] or pts[1][1] <= pts[0][1]:
            out.append("box corners must be [x0,y0] (top-left) and [x1,y1] (bottom-right)")
    elif kind == "points" and len(pts) < 1:
        out.append("needs at least one point")
    return out
