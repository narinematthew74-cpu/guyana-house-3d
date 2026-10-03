"""Deterministic post-processing: pixel probabilities → prediction annotation.

Only simple, inspectable geometry rules live here (no learned or invented geometry):
- walls: axis-aligned bands of structural pixels (wall ∪ door ∪ window) found with long
  horizontal / vertical morphological openings → rectangles;
- doors / windows: connected components of their class → boxes;
- rooms: enclosed free-space regions (not touching the image border) → simplified polygons.

Limitations (documented in docs/AI_ROADMAP.md): walls must be (near) axis-aligned; curved or
diagonal walls are missed. Room names/types are never guessed (no OCR) — they stay unknown.
"""

from __future__ import annotations

import numpy as np

from .. import geometry as geo
from ..schemas import AnnotationObject, Geometry, ImageRef, SheetAnnotation
from ..taxonomy import UNKNOWN, load_taxonomy
from . import CLASSES, FEATURE_VERSION


def _required_unknown(label: str) -> dict:
    lab = load_taxonomy().label(label)
    return {a.name: (UNKNOWN if a.type == "enum" else None) for a in lab.attributes if a.required}


def _core_run(prof: np.ndarray) -> tuple[int, int]:
    """The contiguous run of rows (or columns) around the fullest one whose count stays
    ≥ half of it: the wall's thickness, not door symbols hanging off it."""
    peak = int(prof.argmax())
    lim = 0.5 * prof[peak]
    a = peak
    while a > 0 and prof[a - 1] >= lim:
        a -= 1
    b = peak + 1
    while b < len(prof) and prof[b] >= lim:
        b += 1
    return a, b


def _bands(struct: np.ndarray, wall: np.ndarray, horizontal: bool, min_len: int, max_thick: int):
    import cv2

    k = cv2.getStructuringElement(cv2.MORPH_RECT, (min_len, 1) if horizontal else (1, min_len))
    band = cv2.morphologyEx(struct, cv2.MORPH_OPEN, k)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(band, connectivity=4)
    out = []
    for i in range(1, n):
        x, y, w, h, _ = stats[i]
        comp = lab[y : y + h, x : x + w] == i
        if horizontal:
            prof = comp.sum(axis=1)
            r0, r1 = _core_run(prof)
            y0, y1 = y + r0, y + r1
            x0, x1 = x, x + w
            thick = y1 - y0
            length = x1 - x0
        else:
            prof = comp.sum(axis=0)
            c0, c1 = _core_run(prof)
            x0, x1 = x + c0, x + c1
            y0, y1 = y, y + h
            thick = x1 - x0
            length = y1 - y0
        if thick < 2 or thick > max_thick or length < 1.5 * thick:
            continue
        # Mostly wall-class pixels: rejects stubs made only of door/window symbol ink.
        if wall[y0:y1, x0:x1].mean() < 0.5:
            continue
        out.append((int(x0), int(y0), int(x1), int(y1)))
    return out


def _components(mask: np.ndarray, prob: np.ndarray, min_area: int):
    import cv2

    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    # Mean probability per component in one pass (not one full-image mask per component).
    sums = np.bincount(lab.ravel(), weights=prob.ravel(), minlength=n)
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area < min_area:
            continue
        yield (int(x), int(y), int(x + w), int(y + h)), float(sums[i] / area)


def _refine_door(ink: np.ndarray, band_mask: np.ndarray, walls, box):
    """Shrink a door component to its drawn symbol: the bounding box of the leaf/arc ink that
    is not wall, grown across the wall it sits in. Pixel classes bleed a few pixels into the
    white space around a symbol; the ink doesn't."""
    x0, y0, x1, y1 = box
    sub = ink[y0:y1, x0:x1] & ~band_mask[y0:y1, x0:x1].astype(bool)
    ys, xs = np.nonzero(sub)
    if xs.size < 10:
        return box
    r = [x0 + int(xs.min()), y0 + int(ys.min()), x0 + int(xs.max()) + 1, y0 + int(ys.max()) + 1]
    for bx0, by0, bx1, by1 in walls:
        horiz = (bx1 - bx0) >= (by1 - by0)
        if horiz and bx0 < r[2] and bx1 > r[0] and by0 <= r[3] + 2 and by1 >= r[1] - 2:
            r[1], r[3] = min(r[1], by0), max(r[3], by1)
        elif not horiz and by0 < r[3] and by1 > r[1] and bx0 <= r[2] + 2 and bx1 >= r[0] - 2:
            r[0], r[2] = min(r[0], bx0), max(r[2], bx1)
    return tuple(r)


def _merge_overlapping(items, min_iou: float = 0.25):
    """One symbol split into several components gives overlapping boxes: merge them."""
    items = [(list(b), c) for b, c in items]
    merged = True
    while merged:
        merged = False
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a, b = items[i][0], items[j][0]
                inter = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
                small = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])) or 1
                if geo.iou_boxes(a, b) >= min_iou or inter / small >= 0.6:
                    box = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    items[i] = (box, max(items[i][1], items[j][1]))
                    del items[j]
                    merged = True
                    break
            if merged:
                break
    return items


def postprocess(
    probs: np.ndarray,
    *,
    house_id: str,
    document_id: str,
    image_file: str,
    metres_per_pixel: float | None,
    model_meta: dict,
    level: str = "L0",
    gray: np.ndarray | None = None,
) -> SheetAnnotation:
    import cv2

    H, W, _ = probs.shape
    cls = probs.argmax(axis=-1)
    ink = (gray < 128) if gray is not None else None
    mpp = metres_per_pixel or 0.025
    px = lambda m: max(1, int(round(m / mpp)))  # noqa: E731
    wall, door, window = (cls == 1), (cls == 2), (cls == 3)
    struct = (wall | door | window).astype(np.uint8)
    struct = cv2.morphologyEx(struct, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    p_struct = probs[..., 1] + probs[..., 2] + probs[..., 3]

    objects: list[AnnotationObject] = []
    n = 0

    def add(label, gtype, pts, conf, attrs=None):
        nonlocal n
        n += 1
        a = _required_unknown(label)
        a.update(attrs or {})
        objects.append(AnnotationObject(id=f"{label}-{n}", label=label, geometry=Geometry(type=gtype, points=pts), attributes=a, confidence=round(min(1.0, max(0.0, conf)), 3)))

    walls = _bands(struct, wall, True, px(0.6), px(0.45)) + _bands(struct, wall, False, px(0.6), px(0.45))
    band_mask = np.zeros_like(struct)
    for x0, y0, x1, y1 in walls:
        band_mask[y0:y1, x0:x1] = 1
    near_wall = cv2.dilate(band_mask, np.ones((5, 5), np.uint8)).astype(bool)
    for x0, y0, x1, y1 in walls:
        conf = float(p_struct[y0:y1, x0:x1].mean())
        add("wall", "polygon", [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], conf)

    # Doors / windows: confident pixels, symbol-sized components that touch a wall band.
    # Door boxes cover the leaf and swing (≈ door width both ways); windows are thin along the wall.
    for label, c, min_long, min_short in (("door", 2, 0.55, 0.5), ("window", 3, 0.5, 0.05)):
        m = cv2.morphologyEx((probs[..., c] > 0.5).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        found = []
        for (x0, y0, x1, y1), conf in _components(m, probs[..., c], px(0.2) ** 2):
            w, h = x1 - x0, y1 - y0
            if max(w, h) < px(min_long) or min(w, h) < px(min_short) or not near_wall[y0:y1, x0:x1].any():
                continue
            if label == "door" and ink is not None:
                x0, y0, x1, y1 = _refine_door(ink, band_mask, walls, (x0, y0, x1, y1))
                if max(x1 - x0, y1 - y0) < px(min_long) or min(x1 - x0, y1 - y0) < px(min_short):
                    continue  # after refinement it is too small to be a door symbol (e.g. a window jamb)
            found.append(([x0, y0, x1, y1], conf))
        kept = _merge_overlapping(found)
        if label == "window":
            # A door candidate lying mostly on a window is part of the window symbol.
            doors = [o for o in objects if o.label == "door"]
            for o in doors:
                (a0, b0), (a1, b1) = o.geometry.points
                area = max(1, (a1 - a0) * (b1 - b0))
                for box, _ in kept:
                    inter = max(0, min(a1, box[2]) - max(a0, box[0])) * max(0, min(b1, box[3]) - max(b0, box[1]))
                    if inter / area > 0.3:
                        objects.remove(o)
                        break
        for box, conf in kept:
            add(label, "box", [[box[0], box[1]], [box[2], box[3]]], conf)

    # Rooms: free space enclosed by walls (door leaves/arcs are ignored: door pixels count as wall).
    free = (1 - cv2.dilate(struct, np.ones((3, 3), np.uint8))).astype(np.uint8)
    nlab, lab, stats, _ = cv2.connectedComponentsWithStats(free, connectivity=4)
    bg_sums = np.bincount(lab.ravel(), weights=probs[..., 0].ravel(), minlength=nlab)
    min_room = (1.5 / mpp) ** 2
    for i in range(1, nlab):
        x, y, w, h, area = stats[i]
        if area < min_room or x == 0 or y == 0 or x + w >= W or y + h >= H:
            continue
        pad = 4
        m = np.pad((lab[y : y + h, x : x + w] == i).astype(np.uint8), pad)
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE, offset=(x - pad, y - pad))
        if not cs:
            continue
        c = max(cs, key=cv2.contourArea)
        poly = None
        for eps in (2.5, 4, 6, 10):
            cand = cv2.approxPolyDP(c, eps, True).reshape(-1, 2).tolist()
            if len(cand) >= 3 and not geo.self_intersects(cand):
                poly = cand
                break
        if poly is None:
            continue
        conf = float(bg_sums[i] / area)
        add("room", "polygon", [[int(a), int(b)] for a, b in poly], conf)

    return SheetAnnotation(
        houseId=house_id,
        documentId=document_id,
        level=level,
        image=ImageRef(file=image_file, width=W, height=H),
        taxonomyVersion=load_taxonomy().version,
        producedBy={"kind": "model", "name": model_meta.get("model", "ghai-baseline"), "featureVersion": FEATURE_VERSION, "trainedAt": model_meta.get("trainedAt"), "classes": list(CLASSES)},
        objects=objects,
        metresPerPixel=metres_per_pixel,
        warnings=["Baseline prediction: pixel segmentation + geometric rules. Room names/types, wall types and door/window types are not predicted (unknown). Review before use."],
    )
