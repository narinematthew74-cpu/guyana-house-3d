"""FloorplanVLM SFT dataset adapter (RESEARCH ONLY: derived from CubiCasa5K).

Parquet columns: ``image`` ({bytes, path}), ``instruction``, ``json_string``. The JSON has
``walls`` [{id, start, end, thickness, curvature, openings: [{type, center, width}]}] and
``rooms`` [{type, area, points}], in image pixels. An opening's ``center`` is its distance from
the wall's start along the wall.

Provenance: sourceDataset is recorded as "floorplan-vlm" with upstream "CubiCasa5K" on every
example; the downstream CC BY 4.0 label does not override CubiCasa's non-commercial licence, so
examples are research_only. Images are written to the prepared folder as PNG (the parquet is
left untouched). Needs pyarrow.
"""

from __future__ import annotations

import io
import json
import math
from pathlib import Path
from typing import Iterable

from .example import Geom, ImageInfo, TrainingExample, TrainingObject

DATASET = "floorplan-vlm"
ROOM_TYPES = {"living_room": "living", "livingroom": "living", "kitchen": "kitchen", "bedroom": "bedroom", "bathroom": "bathroom", "bath": "bathroom", "toilet": "toilet",
              "storage": "storage", "closet": "storage", "corridor": "corridor", "hall": "corridor", "entry": "corridor", "garage": "garage", "balcony": "gallery_veranda",
              "outdoor": "gallery_veranda", "dining_room": "dining", "dining": "dining", "laundry": "laundry", "utility": "utility", "sauna": "other", "office": "office"}
SPLITS = {"train": "train", "validation": "validation", "val": "validation", "test": "test"}


def record_to_objects(rec: dict, sid: str) -> tuple[list[TrainingObject], list[str]]:
    objs: list[TrainingObject] = []
    warnings: list[str] = []

    def add(cls, label, kind, pts, attrs=None):
        objs.append(TrainingObject(id=f"o{len(objs) + 1}", cls=cls, sourceLabel=label, geometry=Geom(kind=kind, points=pts), attributes=attrs or {}, sourceDataset=DATASET, sourceId=sid))

    for w in rec.get("walls") or []:
        try:
            (x0, y0), (x1, y1) = w["start"], w["end"]
        except (KeyError, ValueError, TypeError):
            warnings.append(f"wall {w.get('id')}: no start/end")
            continue
        t = float(w.get("thickness") or 0) or None
        add("wall", "wall", "polyline", [[float(x0), float(y0)], [float(x1), float(y1)]], {"thicknessPx": t, "curvature": w.get("curvature"), "sourceWallId": w.get("id")})
        L = math.hypot(x1 - x0, y1 - y0)
        if L <= 0:
            continue
        ux, uy = (x1 - x0) / L, (y1 - y0) / L
        for op in w.get("openings") or []:
            typ = str(op.get("type", "opening"))
            c, wd = float(op.get("center", 0)), float(op.get("width", 0))
            if wd <= 0:
                continue
            a, b = c - wd / 2, c + wd / 2
            pts = [[x0 + ux * a, y0 + uy * a], [x0 + ux * b, y0 + uy * b]]
            cls = typ if typ in ("door", "window") else "opening"
            add(cls, typ, "polyline", pts, {"onWall": w.get("id"), "thicknessPx": t})
    for r in rec.get("rooms") or []:
        pts = [[float(p[0]), float(p[1])] for p in r.get("points") or []]
        if len(pts) < 3:
            continue
        rt = str(r.get("type", "unknown"))
        add("room", rt, "polygon", pts, {"roomType": ROOM_TYPES.get(rt.lower(), "other"), "name": rt, "areaStated": r.get("area")})
    for k, v in rec.items():
        if k not in ("walls", "rooms") and isinstance(v, list):
            for item in v:
                pts = item.get("points") if isinstance(item, dict) else None
                if pts and len(pts) >= 2:
                    add(None, str(item.get("type", k)), "polygon" if len(pts) >= 3 else "polyline", [[float(p[0]), float(p[1])] for p in pts])
    return objs, warnings


def adapt(raw: Path, image_dir: Path, limit_per_split: dict[str, int] | None = None) -> Iterable[TrainingExample]:
    import pyarrow.parquet as pq
    from PIL import Image

    image_dir.mkdir(parents=True, exist_ok=True)
    for f in sorted(raw.rglob("*.parquet")):
        split = SPLITS.get(f.name.split("-")[0], "unassigned")
        taken = 0
        table = pq.ParquetFile(f)
        row = 0
        for batch in table.iter_batches(batch_size=32, columns=["image", "json_string"]):
            for img, js in zip(batch.column("image").to_pylist(), batch.column("json_string").to_pylist()):
                sid = f"{f.stem}#{row}"
                row += 1
                if limit_per_split and taken >= limit_per_split.get(split, 1 << 30):
                    break
                try:
                    rec = json.loads(js)
                except (TypeError, json.JSONDecodeError):
                    continue
                data = img.get("bytes") if isinstance(img, dict) else img
                if not data:
                    continue
                im = Image.open(io.BytesIO(data)).convert("L")
                out = image_dir / f"{f.stem}-{row - 1}.png"
                if not out.exists():
                    im.save(out)
                objs, warnings = record_to_objects(rec, sid)
                taken += 1
                yield TrainingExample(exampleId=f"floorplan-vlm-{f.stem}-{row - 1}", dataset=DATASET, datasetGroup="research_only", sourceId=sid, level="L0",
                                      split=split, splitSource="canonical", frame="image", units="px", unitsBasis="JSON in image pixels; real-world scale unknown",
                                      image=ImageInfo(file=str(out), width=im.width, height=im.height, rendered=False), objects=objs,
                                      metadata={"upstreamDataset": "CubiCasa5K", "sourceFile": f.name}, warnings=warnings)
            if limit_per_split and taken >= limit_per_split.get(split, 1 << 30):
                break
