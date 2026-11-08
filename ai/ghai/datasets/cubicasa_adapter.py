"""CubiCasa5K adapter (RESEARCH ONLY — CC BY-NC-SA 4.0).

Raw layout (cubicasa5k.zip, unzipped, never modified):
    cubicasa5k/<category>/<id>/F1_scaled.png, F1_original.png, model.svg
    cubicasa5k/train.txt, val.txt, test.txt   (lines like "/high_quality_architectural/2003/")

``model.svg`` coordinates match ``F1_scaled.png``. Each object is a ``<g>`` whose ``id`` (Wall,
Railing, Door, Window…) or ``class`` ("Space Bedroom", "FixedFurniture Toilet"…) names the
category, with the shape in its first ``<polygon>``. All categories are kept; ones we have no class
for keep ``cls=None`` and the source label.

Every example produced here has datasetGroup="research_only" and is stored under
public/research_only/; commercial training profiles cannot read it (registry.datasets_for).
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Iterable

from .example import Geom, ImageInfo, TrainingExample, TrainingObject

DATASET = "cubicasa5k"
ID_CLASSES = {"Wall": "wall", "Railing": "railing", "Door": "door", "Window": "window", "Column": "column", "Stairs": "stair", "Stair": "stair"}
SPACE_TYPES = {
    "Bedroom": "bedroom", "LivingRoom": "living", "Kitchen": "kitchen", "Bath": "bathroom", "Sauna": "other", "Toilet": "toilet",
    "Entry": "corridor", "Lobby": "corridor", "Hall": "corridor", "Corridor": "corridor", "Storage": "storage", "Closet": "storage",
    "Garage": "garage", "CarPort": "carport", "Utility": "utility", "Laundry": "laundry", "Outdoor": "gallery_veranda", "Balcony": "gallery_veranda",
    "Terrace": "gallery_veranda", "DiningRoom": "dining", "Dining": "dining", "Office": "office", "Library": "office", "Room": "other", "Undefined": "unknown",
}
SPLIT_FILES = {"train.txt": "train", "val.txt": "validation", "test.txt": "test"}


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _points(s: str) -> list[list[float]]:
    nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?(?:e-?\d+)?", s or "")]
    pts = [[nums[i], nums[i + 1]] for i in range(0, len(nums) - 1, 2)]
    if len(pts) > 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    return pts


def parse_svg(svg_text: str, sid: str, image_size=None) -> list[TrainingObject]:
    from .svg_frame import polygons
    if '<!DOCTYPE' in svg_text.upper() or '<!ENTITY' in svg_text.upper():
        raise ValueError('SVG external entities are not allowed')
    root = ET.fromstring(svg_text)
    objs: list[TrainingObject] = []
    for g, pts in polygons(root, image_size, ID_CLASSES):
        if g is None:
            raise ValueError('Annotation polygon has no source category group')
        gid, gcls = g.get("id") or "", (g.get("class") or "").strip()
        attrs: dict = {}
        if gid in ID_CLASSES:
            cls, label = ID_CLASSES[gid], gid
            if gcls:
                attrs["sourceClass"] = gcls
        elif gcls.startswith("Space"):
            sub = gcls.split()[1] if len(gcls.split()) > 1 else "Undefined"
            cls, label = "room", gcls
            attrs = {"roomType": SPACE_TYPES.get(sub, "other"), "name": sub}
        else:
            cls, label = None, gcls or gid or "unlabelled"
        objs.append(TrainingObject(id=f"o{len(objs) + 1}", cls=cls, sourceLabel=label, geometry=Geom(kind="polygon", points=pts), attributes=attrs, sourceDataset=DATASET, sourceId=sid))
    return objs


def read_splits(base: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for f, s in SPLIT_FILES.items():
        p = base / f
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    sid=line.strip().strip('/')
                    if '..' in Path(sid).parts or Path(sid).is_absolute() or ':' in sid or '\\' in sid:
                        raise ValueError('Unsafe source split path')
                    if sid in out:
                        raise ValueError('Source ID duplicated across canonical split files')
                    out[sid] = s
    return out


def find_base(raw: Path) -> Path:
    for p in [raw, *raw.rglob("cubicasa5k")]:
        if (p / "train.txt").exists():
            return p
    raise FileNotFoundError(f"cubicasa5k (with train.txt) not found under {raw}")


def adapt(raw: Path, limit_per_split: dict[str, int] | None = None) -> Iterable[TrainingExample]:
    from PIL import Image

    base = find_base(raw)
    splits = read_splits(base)
    counts: dict[str, int] = {}
    for sid, split in sorted(splits.items()):
        if limit_per_split and counts.get(split, 0) >= limit_per_split.get(split, 1 << 30):
            continue
        folder = base / sid
        svg, png = folder / "model.svg", folder / "F1_scaled.png"
        if not (svg.exists() and png.exists()):
            continue
        with Image.open(png) as im:
            w, h = im.size
        objs = parse_svg(svg.read_text(encoding="utf-8"), sid, (w,h))
        counts[split] = counts.get(split, 0) + 1
        yield TrainingExample(exampleId=f"cubicasa5k-{sid.replace('/', '-')}", dataset=DATASET, datasetGroup="research_only", sourceId=sid, documentKind="floor_plan",
                              level="L0", split=split, splitSource="canonical", frame="image", units="px", unitsBasis="SVG coordinates = F1_scaled.png pixels; real-world scale unknown",
                              image=ImageInfo(file=str(png), width=w, height=h, rendered=False), objects=objs, metadata={"category": sid.split("/")[0]})
