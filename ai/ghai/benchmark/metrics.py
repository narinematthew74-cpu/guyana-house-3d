"""Independent source-polygon matching; no ground-truth geometry extraction.

Polygon IoU uses original annotation holes. Greedy one-to-one IoU >= .5 is
deliberately consistent with the existing evaluator. Missing classes have null
recall, rather than fabricated perfect scores.
"""
from __future__ import annotations

import math
import numpy as np
from shapely.geometry import Polygon, box


def shape(points, kind="polygon", holes=None):
    if kind == "box":
        return box(*points[0], *points[1])
    if kind != "polygon" or len(points) < 3:
        raise ValueError("Independent instance scoring needs polygons or boxes")
    p = Polygon(points, holes or [])
    return p if p.is_valid else p.buffer(0)


def match_instances(predicted, truth, threshold=.5):
    """Inputs: [(id, shapely polygon)]. Return auditable matches and error ids."""
    candidates = []
    for pi, (_, p) in enumerate(predicted):
        for gi, (_, g) in enumerate(truth):
            union = p.union(g).area
            iou = p.intersection(g).area / union if union else 0
            if iou >= threshold:
                candidates.append((iou, pi, gi))
    used_p, used_g, matches = set(), set(), []
    for iou, pi, gi in sorted(candidates, key=lambda v: (-v[0], v[1], v[2])):
        if pi in used_p or gi in used_g:
            continue
        used_p.add(pi)
        used_g.add(gi)
        p, g = predicted[pi][1], truth[gi][1]
        matches.append({"prediction": predicted[pi][0], "truth": truth[gi][0],
                        "iou": iou, "centreErrorPx": p.centroid.distance(g.centroid)})
    tp, npred, ngt = len(matches), len(predicted), len(truth)
    return {"predicted": npred, "groundTruth": ngt, "matched": tp,
            "precision": tp / npred if npred else None,
            "recall": tp / ngt if ngt else None,
            "f1": 2 * tp / (npred + ngt) if npred + ngt else None,
            "falsePositiveIds": [v[0] for i, v in enumerate(predicted) if i not in used_p],
            "missedIds": [v[0] for i, v in enumerate(truth) if i not in used_g], "matches": matches}


def source_instances(ann, example):
    return {c: match_instances(
        [(o.id, shape(o.geometry.points, o.geometry.type)) for o in ann.objects if o.label == c],
        [(o.id, shape(o.geometry.points, o.geometry.kind, o.geometry.holes)) for o in example.of(c)])
        for c in ("door", "window", "room")}


def boundary_metrics(pred, truth, tolerance=2):
    """Pixel boundary agreement, symmetric mean distance. No topology claim."""
    import cv2
    def edge(m):
        a = m.astype(np.uint8)
        return a - cv2.erode(a, np.ones((3, 3), np.uint8))
    p, g = edge(pred).astype(bool), edge(truth).astype(bool)
    if not p.any() or not g.any():
        return {"precisionWithin2Px": None if not p.any() else 0.,
                "recallWithin2Px": None if not g.any() else 0., "meanDistancePx": None}
    dp = cv2.distanceTransform((~p).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    dg = cv2.distanceTransform((~g).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    return {"precisionWithin2Px": float((dg[p] <= tolerance).mean()),
            "recallWithin2Px": float((dp[g] <= tolerance).mean()),
            "meanDistancePx": float((dg[p].mean() + dp[g].mean()) / 2)}


def reconstructed_wall_mask(house, origin, mpp, image_shape):
    """Back-project actual HouseModel wall bands, including opening cuts at plan level.

    At plan level windows cut the wall too, to match segmentation annotations.
    This is wall occupancy fidelity, not structural connectivity or footprint IoU.
    """
    import cv2
    out = np.zeros(image_shape, np.uint8)
    for w in house["walls"]:
        a, b = np.asarray(w["start"], float), np.asarray(w["end"], float)
        delta = b - a
        length = float(np.linalg.norm(delta))
        if length == 0:
            continue
        unit = delta / length
        normal = np.array([-unit[1], unit[0]]) * w["thickness"] / 2
        cuts = sorted((max(0., o["offset"] - o["width"] / 2), min(length, o["offset"] + o["width"] / 2))
                      for o in house.get("openings", []) if o["wallId"] == w["id"])
        start = 0.
        spans = []
        for low, high in cuts:
            if low > start:
                spans.append((start, low))
            start = max(start, high)
        if start < length:
            spans.append((start, length))
        for low, high in spans:
            x, y = a + unit * low, a + unit * high
            pts = (np.array([x + normal, y + normal, y - normal, x - normal]) + origin) / mpp
            cv2.fillPoly(out, [np.round(pts).astype(np.int32)], 1)
    return out.astype(bool)


def occupancy(pred, truth):
    tp, fp, fn = int((pred & truth).sum()), int((pred & ~truth).sum()), int((~pred & truth).sum())
    return {"iou": tp / (tp + fp + fn) if tp + fp + fn else None,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None,
            "missingPixels": fn, "extraPixels": fp}
