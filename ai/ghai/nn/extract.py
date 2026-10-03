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


GAP_MIN_T, GAP_MAX_T = 2.5, 8.0  # doorway width in wall thicknesses (≈0.5–1.6 m for 0.2 m walls)


def wall_gaps(walls: list, band: np.ndarray, t: float) -> list[tuple[list[int], str]]:
    """Doorway-sized gaps at wall ends: from each end of an axis-aligned wall band, look along its
    axis for the next wall band. A gap of GAP_MIN_T..GAP_MAX_T wall thicknesses is a candidate
    opening. Returns [(box [x0,y0,x1,y1], axis 'h'|'v')], de-duplicated."""
    H, W = band.shape
    lo, hi = int(round(GAP_MIN_T * t)), int(round(GAP_MAX_T * t))
    out: list[tuple[list[int], str]] = []

    def hit_h(x, y0, y1):
        return 0 <= x < W and band[y0:y1, x].mean() > 0.5

    def hit_v(y, x0, x1):
        return 0 <= y < H and band[y, x0:x1].mean() > 0.5

    for x0, y0, x1, y1 in walls:
        if (x1 - x0) >= (y1 - y0):  # horizontal: look right from x1, left from x0
            for d in range(1, hi + 1):
                if hit_h(x1 - 1 + d, y0, y1):
                    if d - 1 >= lo:
                        out.append(([x1, y0, x1 + d - 1, y1], "h"))
                    break
            for d in range(1, hi + 1):
                if hit_h(x0 - d, y0, y1):
                    if d - 1 >= lo:
                        out.append(([x0 - d + 1, y0, x0, y1], "h"))
                    break
        else:
            for d in range(1, hi + 1):
                if hit_v(y1 - 1 + d, x0, x1):
                    if d - 1 >= lo:
                        out.append(([x0, y1, x1, y1 + d - 1], "v"))
                    break
            for d in range(1, hi + 1):
                if hit_v(y0 - d, x0, x1):
                    if d - 1 >= lo:
                        out.append(([x0, y0 - d + 1, x1, y0], "v"))
                    break
    uniq: list[tuple[list[int], str]] = []
    for box, ax in out:
        if not any(ax == a2 and box[0] < b2[2] and b2[0] < box[2] and box[1] < b2[3] and b2[1] < box[3] for b2, a2 in uniq):
            uniq.append((box, ax))
    return uniq


def extract(probs: np.ndarray, *, house_id: str, document_id: str, image_file: str, metres_per_pixel: float | None,
            level: str = "L0", model_meta: dict | None = None, gray: np.ndarray | None = None):
    """``gray`` (the prepared drawing, same size as probs) enables the drawing-based rules used for
    uploads: doorway gaps between wall ends become doors (swing ink next to the gap) or plain
    openings, and close rooms off at those gaps. Rendered training-style evaluation passes no
    gray, so its results are unchanged."""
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
    if gray is not None and walls:
        # Uploads: keep only walls of the building itself. Dimension lines, title-block frames and
        # notes drawn around a plan are separate from it; the building is the largest connected
        # region of walls + rooms (+ openings), bridged over doorway-sized gaps.
        body = (wall | door | window | room).astype(np.uint8)
        kc = int(max(3, round(2 * t))) | 1
        body = cv2.morphologyEx(body, cv2.MORPH_CLOSE, np.ones((kc, kc), np.uint8))
        nb, lb, sb, _ = cv2.connectedComponentsWithStats(body, connectivity=8)
        main = 1 + int(np.argmax(sb[1:, cv2.CC_STAT_AREA])) if nb > 1 else 0
        room_in = np.bincount(lb[room], minlength=nb) if nb > 1 else np.zeros(1, int)
        # Conservative: only when the main region really is a building (it contains rooms), and only
        # drop small separate pieces with no room inside them.
        drop = [i for i in range(1, nb) if i != main and room_in[i] == 0 and sb[i, cv2.CC_STAT_AREA] < 0.2 * sb[main, cv2.CC_STAT_AREA]]
        if main and room_in[main] > 0 and drop:
            building = cv2.dilate((~np.isin(lb, drop) & (lb > 0)).astype(np.uint8), np.ones((kc, kc), np.uint8)).astype(bool)
            before = len(walls)
            walls = [b for b in walls if building[b[1] : b[3], b[0] : b[2]].mean() > 0.5]
            if len(walls) < before:
                warnings.append(f"{before - len(walls)} wall-like line(s) outside the building ignored (dimension lines, frames, notes)")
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
    closures = np.zeros((H, W), np.uint8)
    if gray is not None and walls:
        taken = [o for o in objects if o.label in ("door", "window")]
        ink = (gray < 200) & ~cv2.dilate(band, np.ones((3, 3), np.uint8)).astype(bool)
        added = 0
        for (gx0, gy0, gx1, gy1), ax in wall_gaps(walls, band, t):
            closures[gy0:gy1, gx0:gx1] = 1
            covered = False
            for o in taken:
                (a0, b0), (a1, b1) = o.geometry.points
                inter = max(0, min(a1, gx1) - max(a0, gx0)) * max(0, min(b1, gy1) - max(b0, gy0))
                if inter > 0.3 * max(1, (gx1 - gx0) * (gy1 - gy0)):
                    covered = True
                    break
            if covered:
                continue
            g = (gx1 - gx0) if ax == "h" else (gy1 - gy0)
            if ax == "h":
                region = ink[max(0, gy0 - g) : min(H, gy1 + g), gx0:gx1]
            else:
                region = ink[gy0:gy1, max(0, gx0 - g) : min(W, gx1 + g)]
            swing = int(region.sum())
            label = "door" if swing >= 0.6 * g else "opening"
            if label == "door":  # the door hangs in a wall: the wall continues over the doorway (as in the training data)
                add("wall", "polygon", [[int(gx0), int(gy0)], [int(gx1), int(gy0)], [int(gx1), int(gy1)], [int(gx0), int(gy1)]], 0.5)
            add(label, "box", [[int(gx0), int(gy0)], [int(gx1), int(gy1)]], 0.5 if label == "door" else 0.4)
            added += 1
        if added:
            warnings.append(f"{added} doorway gap(s) between wall ends turned into doors/openings by rule (confidence 0.4–0.5)")
    rm = cv2.morphologyEx(room.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    for o in objects:  # doors/windows and doorway gaps separate rooms
        if o.label in ("door", "opening"):
            (a0, b0), (a1, b1) = o.geometry.points
            closures[int(b0):int(b1), int(a0):int(a1)] = 1
    if gray is not None:  # seal rooms along wall bands and across doorways (bands are ±1 px of the mask)
        rm[cv2.dilate((closures | band).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0] = 0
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
