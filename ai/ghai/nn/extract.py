"""Segmentation probabilities → reviewable prediction annotation (ghx.annotation/1).

Deterministic, inspectable rules only — no geometry is invented:
- the wall thickness t (pixels) is measured from the wall mask (distance transform), and every
  size rule is in units of t, so the rules work at any drawing scale without guessing one;
- walls: axis-aligned bands of structural pixels (shared with the Phase 2 baseline);
- doors / windows: connected components of their class that touch a wall band → boxes;
- rooms: connected regions of the ``room`` class → simplified polygons (types stay unknown).

The same function run on a one-hot ground-truth mask gives the "oracle" extraction used in
evaluation: comparing prediction vs oracle measures what the network gets wrong, separately
from what the rules can't express (e.g. diagonal walls).

numpy + opencv only (no torch), so it is tested everywhere.
"""

from __future__ import annotations

import numpy as np

from ..datasets.example import SEG

MODEL_NAME = "ghai-unet"


def wall_thickness_px(wall: np.ndarray) -> float | None:
    import cv2

    m = wall.astype(np.uint8)
    if m.sum() < 20:
        return None
    dt = cv2.distanceTransform(m, cv2.DIST_L2, 3)
    # local maxima of the distance transform ≈ half thickness along the wall's centre line
    mx = cv2.dilate(dt, np.ones((3, 3), np.uint8))
    ridge = dt[(dt >= mx - 1e-6) & (dt >= 1)]
    if ridge.size < 5:
        return None
    return float(np.median(ridge) * 2)


def one_hot(mask: np.ndarray, n: int = 5) -> np.ndarray:
    return np.eye(n, dtype=np.float32)[mask]


def extract(probs: np.ndarray, *, house_id: str, document_id: str, image_file: str, metres_per_pixel: float | None,
            level: str = "L0", model_meta: dict | None = None):
    import cv2

    from .. import geometry as geo
    from ..baseline import postprocess as pp
    from ..schemas import AnnotationObject, Geometry, ImageRef, SheetAnnotation
    from ..taxonomy import load_taxonomy

    H, W, C = probs.shape
    cls = probs.argmax(-1)
    wall, door, window, room = (cls == SEG["wall"]), (cls == SEG["door"]), (cls == SEG["window"]), (cls == SEG["room"])
    t = wall_thickness_px(wall) or 3.0
    t = max(2.0, t)
    struct = (wall | door | window).astype(np.uint8)
    struct = cv2.morphologyEx(struct, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    p_struct = probs[..., SEG["wall"]] + probs[..., SEG["door"]] + probs[..., SEG["window"]]
    objects: list = []
    n = 0
    warnings = [f"wall thickness measured as {t:.1f} px; size rules scale with it"]

    def add(label, gtype, pts, conf, attrs=None):
        nonlocal n
        n += 1
        a = pp._required_unknown(label)
        a.update(attrs or {})
        objects.append(AnnotationObject(id=f"{label}-{n}", label=label, geometry=Geometry(type=gtype, points=pts), attributes=a, confidence=round(min(1.0, max(0.0, conf)), 3)))

    min_len = int(max(6, round(2.5 * t)))
    max_thick = int(round(2.5 * t + 3))
    walls = pp._bands(struct, wall, True, min_len, max_thick) + pp._bands(struct, wall, False, min_len, max_thick)
    band = np.zeros((H, W), np.uint8)
    for x0, y0, x1, y1 in walls:
        band[y0:y1, x0:x1] = 1
        add("wall", "polygon", [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], float(p_struct[y0:y1, x0:x1].mean()))
    near_wall = cv2.dilate(band, np.ones((5, 5), np.uint8)).astype(bool)
    if wall.sum() and band.sum() < 0.5 * wall.sum():
        warnings.append("less than half of the wall pixels became axis-aligned walls (diagonal/curved walls are not extracted yet)")
    for label in ("door", "window"):
        c = SEG[label]
        m = (cls == c).astype(np.uint8)
        found = []
        for (x0, y0, x1, y1), conf in pp._components(m, probs[..., c], int(max(4, 0.5 * t * t))):
            if max(x1 - x0, y1 - y0) < 1.5 * t or not near_wall[y0:y1, x0:x1].any():
                continue
            found.append(([x0, y0, x1, y1], conf))
        for box, conf in pp._merge_overlapping(found):
            add(label, "box", [[box[0], box[1]], [box[2], box[3]]], conf)
    rm = cv2.morphologyEx(room.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    nlab, lab, stats, _ = cv2.connectedComponentsWithStats(rm, connectivity=4)
    sums = np.bincount(lab.ravel(), weights=probs[..., SEG["room"]].ravel(), minlength=nlab)
    min_room = max(50.0, 8 * t * t)
    for i in range(1, nlab):
        x, y, w, h, area = stats[i]
        if area < min_room:
            continue
        pad = 2
        sub = np.pad((lab[y : y + h, x : x + w] == i).astype(np.uint8), pad)
        cs, _ = cv2.findContours(sub, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE, offset=(int(x) - pad, int(y) - pad))
        if not cs:
            continue
        c = max(cs, key=cv2.contourArea)
        poly = None
        for eps in (max(1.0, t / 3), max(1.5, t / 2), t, 2 * t):
            cand = cv2.approxPolyDP(c, eps, True).reshape(-1, 2).tolist()
            if len(cand) >= 3 and not geo.self_intersects(cand):
                poly = cand
                break
        if poly is None:
            continue
        add("room", "polygon", [[int(a), int(b)] for a, b in poly], float(sums[i] / area))
    meta = model_meta or {}
    return SheetAnnotation(
        houseId=house_id, documentId=document_id, level=level, image=ImageRef(file=image_file, width=W, height=H),
        taxonomyVersion=load_taxonomy().version,
        producedBy={"kind": "model", "name": meta.get("model", MODEL_NAME), "runId": meta.get("runId"), "classes": list(SEG.keys())},
        objects=objects, metresPerPixel=metres_per_pixel,
        warnings=["Segmentation model + geometric rules. Room names/types, wall/door/window types are not predicted (unknown). Review before use.", *warnings],
    )
