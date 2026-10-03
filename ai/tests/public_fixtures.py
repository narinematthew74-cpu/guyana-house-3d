"""Small stand-ins for public dataset files, written to match the formats the adapters read.
(They are NOT samples of the real datasets — those are never committed.)"""

from __future__ import annotations

import json
import pickle
import random
from pathlib import Path


def P(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


def poly(*rings):
    return {"type": "Polygon", "coordinates": list(rings)}


def multipoly(*polys):
    return {"type": "MultiPolygon", "coordinates": [list(p) for p in polys]}


def resplan_plan(seed: int, pid=None) -> dict:
    """A ResPlan-shaped plan (GeoJSON dicts stand in for Shapely objects; both expose the same
    coordinates through __geo_interface__)."""
    r = random.Random(seed)
    W, H, t = r.choice([8.0, 9.0, 10.0, 11.0, 12.0]), r.choice([7.0, 8.0, 9.0, 10.0]), 0.2
    sx = round(r.uniform(0.35, 0.6) * W, 1)
    sy = round(r.uniform(0.35, 0.6) * H, 1)
    walls = multipoly([P(0, 0, W, H), P(t, t, W - t, H - t)], [P(sx - t / 2, t, sx + t / 2, H - t)], [P(sx + t / 2, sy - t / 2, W - t, sy + t / 2)])
    plan = {
        "id": pid if pid is not None else seed,
        "wall_depth": t,
        "wall": walls,
        "living": poly(P(t, t, sx - t / 2, H - t)),
        "bedroom": multipoly([P(sx + t / 2, t, W - t, sy - t / 2)]),
        "kitchen": poly(P(sx + t / 2, sy + t / 2, W - t, H - t)),
        "door": multipoly([P(sx - t / 2, 1.0, sx + t / 2, 1.9)], [P(sx + 0.6, sy - t / 2, sx + 1.5, sy + t / 2)]),
        "front_door": poly(P(1.0, 0, 1.9, t)),
        "window": multipoly([P(W - t, 1.0, W, 2.2)], [P(1.0, H - t, 2.4, H)]),
        "inner": poly(P(t, t, W - t, H - t)),
        "unitType": "2BR",
    }
    return plan


def write_resplan(raw: Path, n: int = 24, duplicate_into_test: bool = True) -> dict:
    """ResPlan.pkl + split.json. Plan ids 0..n-1; the last test plan is a copy of plan 0 (a
    near-duplicate leaking across splits) when duplicate_into_test."""
    raw.mkdir(parents=True, exist_ok=True)
    plans = [resplan_plan(i) for i in range(n)]
    if duplicate_into_test:
        dup = resplan_plan(0, pid=n)
        plans.append(dup)
    k = len(plans)
    split = {"train": list(range(0, int(n * 0.7))), "val": list(range(int(n * 0.7), int(n * 0.85))), "test": list(range(int(n * 0.85), n)), "augmented": []}
    if duplicate_into_test:
        split["test"].append(n)
    (raw / "ResPlan_unzipped").mkdir(exist_ok=True)
    (raw / "ResPlan_unzipped" / "ResPlan.pkl").write_bytes(pickle.dumps(plans))
    (raw / "split.json").write_text(json.dumps(split))
    return {"plans": k, "split": split}


def write_floorplanqa(raw: Path) -> None:
    for subset, n in (("bedroom", 3), ("hssd", 2)):
        d = raw / "layouts" / subset
        d.mkdir(parents=True, exist_ok=True)
        for i in range(n):
            pts = [{"x": x, "y": y} for x, y in ((0, 0), (2.8 + i, 0), (2.8 + i, 3.2), (0, 3.2), (0, 0))]
            rec = {"layout_id": i, "room_type": subset if subset != "hssd" else "living_room", "room_boundary": pts,
                   "walls": [{"start": pts[j], "end": pts[j + 1]} for j in range(4)],
                   "openings": {"windows": [{"label": "window", "points": [{"x": 0.4, "y": 0}, {"x": 1.6, "y": 0}, {"x": 1.6, "y": 0.04}, {"x": 0.4, "y": 0.04}]}],
                                "doors": [{"label": "door", "points": [{"x": 2.6 + i, "y": 0.5}, {"x": 2.8 + i, "y": 0.5}, {"x": 2.8 + i, "y": 1.3}, {"x": 2.6 + i, "y": 1.3}]}]},
                   "objects": [{"label": "bed", "points": [{"x": 0, "y": 1}, {"x": 1, "y": 1}, {"x": 1, "y": 3}, {"x": 0, "y": 3}]}],
                   "units": "meters"}
            (d / f"room_{i}.json").write_text(json.dumps(rec))


CUBICASA_SVG = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300">
 <g id="Model" class="Model">
  <g class="Floor">
   <g id="Wall" class="Wall External"><polygon points="20,20 380,20 380,30 20,30"/>
     <g id="Window" class="Window Regular"><polygon points="100,20 160,20 160,30 100,30"/></g>
   </g>
   <g id="Wall" class="Wall External"><polygon points="20,270 380,270 380,280 20,280"/>
     <g id="Door" class="Door Swing Beside"><polygon points="60,270 100,270 100,280 60,280"/></g>
   </g>
   <g id="Wall" class="Wall External"><polygon points="20,20 30,20 30,280 20,280"/></g>
   <g id="Wall" class="Wall External"><polygon points="370,20 380,20 380,280 370,280"/></g>
   <g id="Wall" class="Wall"><polygon points="195,30 205,30 205,270 195,270"/></g>
   <g class="Space Bedroom"><polygon points="30,30 195,30 195,270 30,270"/></g>
   <g class="Space Kitchen"><polygon points="205,30 370,30 370,270 205,270"/></g>
   <g class="FixedFurniture Toilet"><polygon points="300,200 320,200 320,230 300,230"/></g>
  </g>
 </g>
</svg>"""


def write_cubicasa(raw: Path) -> None:
    from PIL import Image, ImageDraw

    base = raw / "cubicasa5k_unzipped" / "cubicasa5k"
    ids = {"train.txt": ["/high_quality/1/", "/high_quality/2/"], "val.txt": ["/high_quality/3/"], "test.txt": ["/high_quality/4/"]}
    for f, lst in ids.items():
        base.mkdir(parents=True, exist_ok=True)
        (base / f).write_text("\n".join(lst) + "\n")
        for sid in lst:
            d = base / sid.strip("/")
            d.mkdir(parents=True, exist_ok=True)
            (d / "model.svg").write_text(CUBICASA_SVG)
            im = Image.new("L", (400, 300), 255)
            dr = ImageDraw.Draw(im)
            for x0, y0, x1, y1 in ((20, 20, 380, 30), (20, 270, 380, 280), (20, 20, 30, 280), (370, 20, 380, 280), (195, 30, 205, 270)):
                dr.rectangle((x0, y0, x1, y1), fill=0)
            im.save(d / "F1_scaled.png")
