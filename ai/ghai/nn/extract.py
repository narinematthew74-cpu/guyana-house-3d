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
    # A uniform prediction has no internal background; OpenCV otherwise emits
    # enormous sentinel distances and the median can overflow to infinity.
    dt = cv2.distanceTransform(np.pad(m, 1), cv2.DIST_L2, 3)[1:-1, 1:-1]
    # local maxima of the distance transform ≈ half thickness along the wall's centre line
    mx = cv2.dilate(dt, np.ones((3, 3), np.uint8))
    ridge = dt[(dt >= mx - 1e-6) & (dt >= 1)]
    if ridge.size < 5:
        return None
    return float(np.median(ridge) * 2)


def one_hot(mask: np.ndarray, n: int = 5) -> np.ndarray:
    return np.eye(n, dtype=np.float32)[mask]


GAP_MIN_T, GAP_MAX_T = 2.5, 12.0  # doorway width in wall thicknesses (≈0.5–2.4 m for 0.2 m walls; wide = open passage)
DOOR_MIN_T = 2.0  # a model "door" shorter than this along its wall is a fragment, not a doorway


def door_swing(ink: np.ndarray, box, axis: str) -> float:
    """How much of a door swing is drawn at a doorway: the best fraction of a quarter arc (radius =
    doorway width, from either jamb, to either side; or two half-width arcs for double doors) that
    lies on ink. Text or furniture near a doorway does not trace an arc; an open passage has none."""
    x0, y0, x1, y1 = box
    H, W = ink.shape
    if axis == "h":
        g, (a0, a1), c, th = x1 - x0, (x0, x1), (y0 + y1) / 2, y1 - y0
    else:
        g, (a0, a1), c, th = y1 - y0, (y0, y1), (x0 + x1) / 2, x1 - x0
    if g < 4:
        return 0.0
    ang = np.radians(np.linspace(12, 78, 23))

    def frac(hinge, direction, side, radius):
        # the hinge sits on the wall's face (or its centre line, depending on the drawing)
        return max(_arc(hinge, direction, side, radius, c + side * off) for off in (0.0, th / 2, 0.75 * th, th))

    def _pts(hinge, direction, side, radius, cc):
        al = hinge + direction * radius * np.cos(ang)
        ac = cc + side * radius * np.sin(ang)
        xs, ys = (al, ac) if axis == "h" else (ac, al)
        return np.round(xs).astype(int), np.round(ys).astype(int)

    def _arc(hinge, direction, side, radius, cc):
        # on the arc there is ink, and just inside and just outside it there is paper: a thin
        # curved line, not a word or a blob that happens to cover the same spot
        xs, ys = _pts(hinge, direction, side, radius, cc)
        ok = (xs >= 0) & (xs < W) & (ys >= 0) & (ys < H)
        if ok.sum() < 0.7 * len(xs) or radius < 6:
            return 0.0
        d = max(5.0, 0.08 * radius)
        xi, yi = _pts(hinge, direction, side, radius - d, cc)
        xo, yo = _pts(hinge, direction, side, radius + d, cc)
        ok &= (xi >= 0) & (xi < W) & (yi >= 0) & (yi < H) & (xo >= 0) & (xo < W) & (yo >= 0) & (yo < H)
        if ok.sum() < 0.7 * len(xs):
            return 0.0
        thin_line = ink[ys[ok], xs[ok]] & ~ink[yi[ok], xi[ok]] & ~ink[yo[ok], xo[ok]]
        return float(thin_line.mean() * ok.mean())

    # The model's box only roughly marks the doorway: search the hinge near either end and the
    # radius around the box length (an arc of the wrong size or place scores low).
    best = 0.0
    shifts = (-0.2, -0.1, 0.0, 0.1, 0.2)
    radii = (0.7, 0.8, 0.9, 1.0, 1.1, 1.2)
    for side in (-1, 1):
        for sh in shifts:
            for f in radii:
                best = max(best, frac(a0 + sh * g, 1, side, f * g), frac(a1 - sh * g, -1, side, f * g))
                best = max(best, (frac(a0 + sh * g, 1, side, f * g / 2) + frac(a1 - sh * g, -1, side, f * g / 2)) / 2)  # double door
    return best


def _merge_collinear(found: list, t: float) -> list:
    """Pieces of one doorway (split by a stray wall pixel) become one: same orientation, overlapping
    across the wall, at most ~t apart along it."""
    out = [list(b) + [c] for b, c in found]
    changed = True
    while changed:
        changed = False
        for i in range(len(out)):
            for j in range(i + 1, len(out)):
                a, b = out[i], out[j]
                ha, hb = (a[2] - a[0]) >= (a[3] - a[1]), (b[2] - b[0]) >= (b[3] - b[1])
                if ha != hb:
                    continue
                if ha:
                    across = min(a[3], b[3]) - max(a[1], b[1]) > 0.5 * min(a[3] - a[1], b[3] - b[1])
                    along_gap = max(a[0], b[0]) - min(a[2], b[2])
                else:
                    across = min(a[2], b[2]) - max(a[0], b[0]) > 0.5 * min(a[2] - a[0], b[2] - b[0])
                    along_gap = max(a[1], b[1]) - min(a[3], b[3])
                if across and along_gap <= t:
                    out[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]), max(a[4], b[4])]
                    del out[j]
                    changed = True
                    break
            if changed:
                break
    return [((o[0], o[1], o[2], o[3]), o[4]) for o in out]


def _drop_floating(walls: list, t: float, max_len_t: float = 8.0) -> list:
    """Walls join other walls (corners, T-junctions, the stub beside a doorway). A short piece that
    touches no other wall at all is a bold room label or a symbol the model took for wall; left in,
    the doorway rule would also read the space between it and the room's walls as doorways and
    slice the room up. Long free-standing walls are kept."""
    r = max(2, int(round(t)))
    keep = []
    for i, (x0, y0, x1, y1) in enumerate(walls):
        if max(x1 - x0, y1 - y0) >= max_len_t * t:
            keep.append(walls[i])
            continue
        touches = any(
            j != i and min(x1 + r, b[2]) > max(x0 - r, b[0]) and min(y1 + r, b[3]) > max(y0 - r, b[1])
            for j, b in enumerate(walls)
        )
        if touches:
            keep.append(walls[i])
    return keep


def _cut_walls(walls: list, box, axis: str) -> list:
    """Remove the stretch of wall over an open doorway (it is a gap in the 3D house, not a wall)."""
    x0, y0, x1, y1 = box
    out = []
    for w in walls:
        wx0, wy0, wx1, wy1 = w
        horizontal = (wx1 - wx0) >= (wy1 - wy0)
        overlap = min(wx1, x1) > max(wx0, x0) and min(wy1, y1) > max(wy0, y0)
        if not overlap or horizontal != (axis == "h"):
            out.append(w)
            continue
        if horizontal:
            if x0 - wx0 >= 2:
                out.append((wx0, wy0, int(x0), wy1))
            if wx1 - x1 >= 2:
                out.append((int(x1), wy0, wx1, wy1))
        else:
            if y0 - wy0 >= 2:
                out.append((wx0, wy0, wx1, int(y0)))
            if wy1 - y1 >= 2:
                out.append((wx0, int(y1), wx1, wy1))
    return out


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
            level: str = "L0", model_meta: dict | None = None, gray: np.ndarray | None = None, diagnostics: dict | None = None):
    """``gray`` (the prepared drawing, same size as probs) enables the drawing-based rules used for
    uploads: doorway gaps between wall ends become doors (swing ink next to the gap) or plain
    openings, and close rooms off at those gaps. Rendered training-style evaluation passes no
    gray, so its results are unchanged."""
    import cv2

    from .. import geometry as geo
    from ..baseline import postprocess as pp
    from ..schemas import AnnotationObject, Geometry, ImageRef, SheetAnnotation
    from ..taxonomy import load_taxonomy
    from ..recognition_trace import record_candidate, record_removed_components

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
    if gray is not None and walls:
        before = len(walls)
        walls = _drop_floating(walls, t)
        if len(walls) < before:
            warnings.append(f"{before - len(walls)} short wall piece(s) touching no other wall ignored (labels, symbols)")
    band = np.zeros((H, W), np.uint8)
    for x0, y0, x1, y1 in walls:
        band[y0:y1, x0:x1] = 1
    near_wall = cv2.dilate(band, np.ones((5, 5), np.uint8)).astype(bool)
    if wall.sum() and band.sum() < 0.5 * wall.sum():
        warnings.append("less than half of the wall pixels became axis-aligned walls (diagonal/curved walls are not extracted yet)")
    # Uploads: the drawing tells a door (its swing arc is drawn) from an open passage (no arc).
    swing_ink = None
    if gray is not None:
        swing_ink = cv2.dilate(((gray < 230) & ~cv2.dilate(band, np.ones((5, 5), np.uint8)).astype(bool)).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    openings: list = []  # (box, axis, confidence)
    for label in ("door", "window"):
        c = SEG[label]
        m = (cls == c).astype(np.uint8)
        found = []
        min_along = (DOOR_MIN_T if (label == "door" and gray is not None) else 1.5) * t
        for (x0, y0, x1, y1), conf in pp._components(m, probs[..., c], int(max(4, 0.5 * t * t))):
            if max(x1 - x0, y1 - y0) < min_along or not near_wall[y0:y1, x0:x1].any():
                continue
            found.append(([x0, y0, x1, y1], conf))
        merged = pp._merge_overlapping(found)
        if label == "door" and gray is not None:
            merged = _merge_collinear(merged, t)
        for box, conf in merged:
            if label == "door" and swing_ink is not None:
                axis = "h" if (box[2] - box[0]) >= (box[3] - box[1]) else "v"
                if door_swing(swing_ink, box, axis) < 0.5:
                    openings.append(([int(v) for v in box], axis, conf))
                    continue
            add(label, "box", [[int(box[0]), int(box[1])], [int(box[2]), int(box[3])]], conf)
    closures = np.zeros((H, W), np.uint8)
    rule_walls: list = []
    if gray is not None and walls:
        taken = [tuple(v for p in o.geometry.points for v in p) for o in objects if o.label in ("door", "window")] + [tuple(b) for b, _, _ in openings]
        added = 0
        for (gx0, gy0, gx1, gy1), ax in wall_gaps(walls, band, t):
            closures[gy0:gy1, gx0:gx1] = 1
            covered = False
            for a0, b0, a1, b1 in taken:
                inter = max(0, min(a1, gx1) - max(a0, gx0)) * max(0, min(b1, gy1) - max(b0, gy0))
                if inter > 0.3 * max(1, (gx1 - gx0) * (gy1 - gy0)):
                    covered = True
                    break
            if covered:
                continue
            box = [int(gx0), int(gy0), int(gx1), int(gy1)]
            if door_swing(swing_ink, box, ax) >= 0.5:
                rule_walls.append(tuple(box))  # the door hangs in a wall: the wall continues over the doorway (as in the training data)
                add("door", "box", [[box[0], box[1]], [box[2], box[3]]], 0.5)
            else:
                openings.append((box, ax, 0.4))
            added += 1
        if added:
            warnings.append(f"{added} doorway gap(s) between wall ends turned into doors (swing arc drawn) or openings by rule (confidence 0.4–0.5)")
    for box, ax, conf in openings:
        walls = _cut_walls(walls, box, ax)
        add("opening", "box", [[box[0], box[1]], [box[2], box[3]]], conf)
    n_open = sum(1 for _, _, cf in openings if cf > 0.45)
    if n_open:
        warnings.append(f"{n_open} model 'door'(s) without a drawn swing arc kept as open passages (no door)")
    for x0, y0, x1, y1 in walls:
        add("wall", "polygon", [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], float(p_struct[y0:y1, x0:x1].mean()))
    for x0, y0, x1, y1 in rule_walls:
        add("wall", "polygon", [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], 0.5)
    rm = cv2.morphologyEx(room.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    if diagnostics is not None:
        record_removed_components(diagnostics, room, rm, "morphology")
        opened_room = rm.copy()
    for o in objects:  # doors/windows and doorway gaps separate rooms
        if o.label in ("door", "opening"):
            (a0, b0), (a1, b1) = o.geometry.points
            closures[int(b0):int(b1), int(a0):int(a1)] = 1
    if gray is not None:  # seal rooms along wall bands and across doorways (bands are ±1 px of the mask)
        rm[cv2.dilate((closures | band).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0] = 0
    if diagnostics is not None:
        record_removed_components(diagnostics, opened_room, rm, "closure")
    nlab, lab, stats, _ = cv2.connectedComponentsWithStats(rm, connectivity=4)
    if diagnostics is not None:
        diagnostics["afterClosure"] = int(nlab - 1)
    sums = np.bincount(lab.ravel(), weights=probs[..., SEG["room"]].ravel(), minlength=nlab)
    min_room = max(50.0, 8 * t * t)
    for i in range(1, nlab):
        x, y, w, h, area = stats[i]
        if area < min_room:
            record_candidate(diagnostics, i, (x, y, w, h), stage="extraction", reason="below-extraction-area-limit")
            continue
        pad = 2
        sub = np.pad((lab[y : y + h, x : x + w] == i).astype(np.uint8), pad)
        cs, _ = cv2.findContours(sub, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE, offset=(int(x) - pad, int(y) - pad))
        if not cs:
            record_candidate(diagnostics, i, (x, y, w, h), stage="extraction", reason="no-external-contour")
            continue
        c = max(cs, key=cv2.contourArea)
        poly = None
        for eps in (max(1.0, t / 3), max(1.5, t / 2), t, 2 * t):
            cand = cv2.approxPolyDP(c, eps, True).reshape(-1, 2).tolist()
            if len(cand) >= 3 and not geo.self_intersects(cand):
                poly = cand
                break
        if poly is None:
            record_candidate(diagnostics, i, (x, y, w, h), stage="extraction", reason="no-valid-simplified-contour")
            continue
        add("room", "polygon", [[int(a), int(b)] for a, b in poly], float(sums[i] / area))
        record_candidate(diagnostics, i, (x, y, w, h), stage="extraction", reason="extracted",
                         points=objects[-1].geometry.points, source_object_id=objects[-1].id)
    meta = model_meta or {}
    return SheetAnnotation(
        houseId=house_id, documentId=document_id, level=level, image=ImageRef(file=image_file, width=W, height=H),
        taxonomyVersion=load_taxonomy().version,
        producedBy={"kind": "model", "name": meta.get("model", MODEL_NAME), "runId": meta.get("runId"), "classes": list(SEG.keys())},
        objects=objects, metresPerPixel=metres_per_pixel,
        warnings=["Segmentation model + geometric rules. Room names/types, wall/door/window types are not predicted (unknown). Review before use.", *warnings],
    )
