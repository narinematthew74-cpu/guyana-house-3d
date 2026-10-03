"""Our own synthetic plans (ghai.synthetic) as TrainingExamples (group: synthetic).

The generator's door boxes cover leaf + swing; for the unified "door = opening in the wall"
definition we convert each door box to the strip of the neighbouring wall it opens (derived=True).
Seeds decide the split, so no plan appears in two splits: train 1…, validation 100001…, test 200001….
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from .example import Geom, ImageInfo, TrainingExample, TrainingObject

DATASET = "ghai-synthetic"
SEED_BASE = {"train": 1, "validation": 100001, "test": 200001}


def _rect_of(points):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def door_opening(box, walls, tol: float = 3.0):
    """The wall strip a door box opens: box extent along the wall × the wall's thickness."""
    x0, y0, x1, y1 = box
    best = None
    for w in walls:
        a0, b0, a1, b1 = _rect_of(w)
        horizontal = (a1 - a0) >= (b1 - b0)
        if horizontal:
            if b0 - tol <= y1 and b1 + tol >= y0 and a0 - tol <= x1 and a1 + tol >= x0:
                d = min(abs(b0 - y0), abs(b1 - y1), abs(b0 - y1), abs(b1 - y0))
                cand = ([[x0, b0], [x1, b0], [x1, b1], [x0, b1]], d)
            else:
                continue
        else:
            if a0 - tol <= x1 and a1 + tol >= x0 and b0 - tol <= y1 and b1 + tol >= y0:
                d = min(abs(a0 - x0), abs(a1 - x1), abs(a0 - x1), abs(a1 - x0))
                cand = ([[a0, y0], [a1, y0], [a1, y1], [a0, y1]], d)
            else:
                continue
        if best is None or cand[1] < best[1]:
            best = cand
    return best[0] if best else None


def sheet_to_example(seed: int, split: str, image_dir: Path) -> TrainingExample:
    from ..synthetic import synthetic_sheet

    img, ann, png = synthetic_sheet(seed)
    image_dir.mkdir(parents=True, exist_ok=True)
    out = image_dir / f"synth-{seed}.png"
    out.write_bytes(png)
    sid = str(seed)
    objs: list[TrainingObject] = []
    warnings: list[str] = []
    walls = [o.geometry.points for o in ann.objects if o.label == "wall" and o.geometry.type == "polygon"]
    for o in ann.objects:
        g = o.geometry
        if g.type == "box":
            (bx0, by0), (bx1, by1) = g.points
            pts = [[bx0, by0], [bx1, by0], [bx1, by1], [bx0, by1]]
        else:
            pts = [list(map(float, p)) for p in g.points]
        kind = "polyline" if g.type == "polyline" else "polygon"
        attrs = {k: v for k, v in o.attributes.items() if v not in (None, "unknown")}
        if o.label == "door":
            op = door_opening(_rect_of(pts), walls)
            if op is None:
                warnings.append(f"{o.id}: door not next to a wall; kept as a source label")
                objs.append(TrainingObject(id=o.id, cls=None, sourceLabel="door_symbol", geometry=Geom(kind="polygon", points=pts), attributes=attrs, sourceDataset=DATASET, sourceId=sid))
                continue
            objs.append(TrainingObject(id=o.id, cls="door", sourceLabel="door", geometry=Geom(kind="polygon", points=op), attributes={**attrs, "symbolBox": pts}, sourceDataset=DATASET, sourceId=sid, derived=True))
            continue
        cls = o.label if o.label in ("wall", "room", "window", "stair", "column", "opening", "railing", "dimension", "text", "room_label") else None
        objs.append(TrainingObject(id=o.id, cls=cls, sourceLabel=o.label, geometry=Geom(kind=kind, points=pts), attributes=attrs, sourceDataset=DATASET, sourceId=sid))
    return TrainingExample(exampleId=f"ghai-synthetic-{seed}", dataset=DATASET, datasetGroup="synthetic", sourceId=sid, level="L0", split=split, splitSource="canonical",
                           frame="image", units="m", unitsBasis="generator scale", metresPerPixel=ann.metresPerPixel,
                           image=ImageInfo(file=str(out), width=img.width, height=img.height, rendered=True), objects=objs, metadata={"seed": seed}, warnings=warnings)


def adapt(work_dir: Path, counts: dict[str, int]) -> Iterable[TrainingExample]:
    for split, n in counts.items():
        for i in range(n):
            yield sheet_to_example(SEED_BASE[split] + i, split, work_dir / "source-images")
