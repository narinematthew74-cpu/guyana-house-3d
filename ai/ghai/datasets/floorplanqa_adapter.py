"""FloorplanQA Layouts adapter: layouts/<subset>/room_N.json → TrainingExamples (source frame, metres).

Each file is ONE room: ``room_boundary`` (polygon), ``walls`` (start/end segments along the
boundary, no thickness), ``openings.windows`` / ``openings.doors`` (thin polygons) and
furniture ``objects`` (polygons). Furniture has no class in our taxonomy yet, so it is kept with
``cls=None`` and its label (``bed``, ``wardrobe``…) — not discarded.

Subsets have different licences: bedroom/kitchen/living_room are synthetic (CC BY 4.0) →
registry ``floorplanqa-synthetic``; ``hssd`` comes from HSSD-200 (CC BY-NC 4.0) →
``floorplanqa-hssd`` (research only). The subset folder decides which registry entry an example
belongs to; a file outside those folders is refused.

Use: structured reasoning, geometry validation and relationship tests (single rooms, no drawings).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from .example import Geom, TrainingExample, TrainingObject, TrainingRelationship

SUBSETS = {"bedroom": "floorplanqa-synthetic", "kitchen": "floorplanqa-synthetic", "living_room": "floorplanqa-synthetic", "hssd": "floorplanqa-hssd"}
GROUPS = {"floorplanqa-synthetic": "synthetic", "floorplanqa-hssd": "research_only"}
ROOM_TYPES = {"bedroom": "bedroom", "kitchen": "kitchen", "living_room": "living", "living": "living", "bathroom": "bathroom", "dining_room": "dining", "dining": "dining", "office": "office"}


def _pts(seq) -> list[list[float]]:
    out = [[float(p["x"]), float(p["y"])] if isinstance(p, dict) else [float(p[0]), float(p[1])] for p in seq or []]
    if len(out) > 2 and out[0] == out[-1]:
        out = out[:-1]
    return out


def layout_to_example(rec: dict, subset: str, file_id: str) -> TrainingExample:
    ds = SUBSETS[subset]
    sid = f"{subset}/{file_id}"
    objs: list[TrainingObject] = []
    warnings: list[str] = []
    units = "m" if str(rec.get("units", "")).lower() in ("m", "meter", "meters", "metre", "metres") else "unknown"

    def add(cls, label, kind, pts, attrs=None):
        if (kind == "polygon" and len(pts) < 3) or len(pts) < 2:
            warnings.append(f"{label}: too few points, skipped")
            return None
        oid = f"o{len(objs) + 1}"
        objs.append(TrainingObject(id=oid, cls=cls, sourceLabel=label, geometry=Geom(kind=kind, points=pts), attributes=attrs or {}, sourceDataset=ds, sourceId=sid))
        return oid

    rt = str(rec.get("room_type", "unknown"))
    room = add("room", rt, "polygon", _pts(rec.get("room_boundary")), {"roomType": ROOM_TYPES.get(rt, "other"), "name": rt})
    for w in rec.get("walls") or []:
        add("wall", "wall", "polyline", _pts([w.get("start"), w.get("end")]), {"thickness": None})
    rels: list[TrainingRelationship] = []
    op = rec.get("openings") or {}
    for key, cls in (("windows", "window"), ("doors", "door")):
        for o in op.get(key) or []:
            oid = add(cls, str(o.get("label", cls)), "polygon", _pts(o.get("points") or o.get("polygon")))
            if oid and room:
                rels.append(TrainingRelationship(type="located_on_boundary_of", source=oid, target=room, origin="derived"))
    for k, v in op.items():
        if k not in ("windows", "doors"):
            for o in v or []:
                add(None, str(o.get("label", k)), "polygon", _pts(o.get("points")))
    for o in rec.get("objects") or []:
        oid = add(None, str(o.get("label", "object")), "polygon", _pts(o.get("points") or o.get("polygon")))
        if oid and room:
            rels.append(TrainingRelationship(type="contains", source=room, target=oid, origin="dataset"))
    extra = {k: v for k, v in rec.items() if k not in ("room_boundary", "walls", "openings", "objects")}
    return TrainingExample(exampleId=f"{ds}-{subset}-{file_id}", dataset=ds, datasetGroup=GROUPS[ds], sourceId=sid, documentKind="room_layout",
                           units=units, unitsBasis=f"file states units={rec.get('units')!r}", objects=objs, relationships=rels,
                           metadata={"source": extra, "subset": subset}, warnings=warnings)


def adapt(raw: Path, dataset_id: str) -> Iterable[TrainingExample]:
    subsets = [s for s, d in SUBSETS.items() if d == dataset_id]
    for subset in subsets:
        folder = next((p for p in raw.rglob(subset) if p.is_dir() and p.parent.name == "layouts"), None)
        if folder is None:
            continue
        for f in sorted(folder.glob("*.json")):
            rec = json.loads(f.read_text(encoding="utf-8"))
            yield layout_to_example(rec, subset, f.stem)
