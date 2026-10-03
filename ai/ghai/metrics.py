"""Evaluation metrics: pixel, object and geometric-reconstruction.

- Pixel: per class precision / recall / IoU from class masks.
- Object: greedy one-to-one matching of predicted and ground-truth objects of a label at
  IoU ≥ threshold (boxes: box IoU; polygons: rasterized mask IoU) → precision, recall, F1,
  mean IoU of matches ("detection accuracy").
- Geometric reconstruction: both sides go through normalize → to_house, then walls are
  compared in metres (endpoint error of matched walls, total length ratio), plus opening
  and room counts and room-area error. This measures what the app actually receives.

Needs numpy + Pillow.
"""

from __future__ import annotations

import math

import numpy as np

from . import geometry as geo
from .schemas import SheetAnnotation


def pixel_metrics(pred: np.ndarray, gt: np.ndarray, classes: tuple[str, ...]) -> dict:
    out = {}
    for c, name in enumerate(classes):
        if c == 0:
            continue
        p, g = pred == c, gt == c
        tp = int((p & g).sum())
        fp = int((p & ~g).sum())
        fn = int((~p & g).sum())
        out[name] = {
            "precision": _ratio(tp, tp + fp),
            "recall": _ratio(tp, tp + fn),
            "iou": _ratio(tp, tp + fp + fn),
            "gtPixels": int(g.sum()),
        }
    return out


def _ratio(a: float, b: float) -> float | None:
    return round(a / b, 4) if b else None


def _mask(obj, box, W: int, H: int) -> np.ndarray:
    """Rasterise an object inside `box` (x0, y0, x1, y1) only — much cheaper than the full page."""
    from PIL import Image, ImageDraw

    x0, y0, x1, y1 = box
    w, h = max(1, int(np.ceil(x1 - x0)) + 1), max(1, int(np.ceil(y1 - y0)) + 1)
    img = Image.new("1", (w, h), 0)
    d = ImageDraw.Draw(img)
    p = [(x - x0, y - y0) for x, y in obj.geometry.points]
    if obj.geometry.type == "box":
        d.rectangle([p[0], p[1]], fill=1)
    elif obj.geometry.type == "polygon":
        d.polygon(p, fill=1)
    else:
        d.line(p, fill=1, width=3)
    return np.asarray(img, dtype=bool)


def object_iou(a, b, W: int, H: int) -> float:
    if a.geometry.type == "box" and b.geometry.type == "box":
        pa, pb = a.geometry.points, b.geometry.points
        return geo.iou_boxes([*pa[0], *pa[1]], [*pb[0], *pb[1]])
    ba, bb = _bbox(a), _bbox(b)
    if geo.iou_boxes(ba, bb) == 0:
        return 0.0
    box = (min(ba[0], bb[0]) - 2, min(ba[1], bb[1]) - 2, max(ba[2], bb[2]) + 2, max(ba[3], bb[3]) + 2)
    ma, mb = _mask(a, box, W, H), _mask(b, box, W, H)
    u = (ma | mb).sum()
    return float((ma & mb).sum() / u) if u else 0.0


def _bbox(o) -> list[float]:
    xs = [p[0] for p in o.geometry.points]
    ys = [p[1] for p in o.geometry.points]
    return [min(xs), min(ys), max(xs), max(ys)]


def object_metrics(pred: SheetAnnotation, gt: SheetAnnotation, labels=("wall", "door", "window", "room"), iou_threshold: float = 0.5) -> dict:
    W, H = gt.image.width, gt.image.height
    out = {}
    for label in labels:
        P = [o for o in pred.objects if o.label == label]
        G = [o for o in gt.objects if o.label == label and o.reviewStatus != "rejected"]
        pairs = []
        for i, p in enumerate(P):
            for j, g in enumerate(G):
                iou = object_iou(p, g, W, H)
                if iou >= iou_threshold:
                    pairs.append((iou, i, j))
        pairs.sort(reverse=True)
        used_p, used_g, ious = set(), set(), []
        for iou, i, j in pairs:
            if i in used_p or j in used_g:
                continue
            used_p.add(i)
            used_g.add(j)
            ious.append(iou)
        tp = len(ious)
        prec = _ratio(tp, len(P))
        rec = _ratio(tp, len(G))
        f1 = round(2 * prec * rec / (prec + rec), 4) if prec and rec else (0.0 if P or G else None)
        out[label] = {"predicted": len(P), "groundTruth": len(G), "matched": tp, "precision": prec, "recall": rec, "f1": f1, "meanMatchedIoU": round(float(np.mean(ious)), 4) if ious else None, "iouThreshold": iou_threshold}
    return out


def _seg_dist(a, b) -> float:
    """Endpoint distance between two segments (order-free)."""
    d1 = math.dist(a[0], b[0]) + math.dist(a[1], b[1])
    d2 = math.dist(a[0], b[1]) + math.dist(a[1], b[0])
    return min(d1, d2) / 2


def geometry_metrics(pred_house: dict | None, gt_house: dict | None, match_m: float = 0.3, pred_origin=(0.0, 0.0), gt_origin=(0.0, 0.0)) -> dict:
    """Compare two HouseModels (as dicts) in metres. to_house moves each house's origin to its
    own outer corner, so pass HouseResult.origin_m of both to compare in the sheet's frame."""
    if not pred_house or not gt_house:
        return {"available": False, "reason": "prediction or ground truth could not be converted to a HouseModel"}

    def segs(h):
        return [(tuple(w["start"]), tuple(w["end"])) for w in h["walls"]]

    P, G = segs(pred_house), segs(gt_house)
    op, og = (-pred_origin[0], -pred_origin[1]), (-gt_origin[0], -gt_origin[1])
    P = [((a[0] - op[0], a[1] - op[1]), (b[0] - op[0], b[1] - op[1])) for a, b in P]
    G = [((a[0] - og[0], a[1] - og[1]), (b[0] - og[0], b[1] - og[1])) for a, b in G]
    used, errs = set(), []
    for g in G:
        best, bi = None, None
        for i, p in enumerate(P):
            if i in used:
                continue
            d = _seg_dist(g, p)
            if d <= match_m and (best is None or d < best):
                best, bi = d, i
        if bi is not None:
            used.add(bi)
            errs.append(best)
    length = lambda ss: sum(math.dist(a, b) for a, b in ss)  # noqa: E731

    def room_area(h):
        return sum(geo.area([list(p) for p in r["polygon"]]) for r in h.get("rooms", []))

    def count(h, t):
        return sum(1 for o in h["openings"] if o["type"] == t)

    return {
        "available": True,
        "walls": {"predicted": len(P), "groundTruth": len(G), "matchedWithin_m": match_m, "matched": len(errs), "recall": _ratio(len(errs), len(G)), "precision": _ratio(len(errs), len(P)), "meanEndpointError_m": round(float(np.mean(errs)), 3) if errs else None, "lengthRatio": _ratio(length(P), length(G))},
        "doors": {"predicted": count(pred_house, "door"), "groundTruth": count(gt_house, "door")},
        "windows": {"predicted": count(pred_house, "window"), "groundTruth": count(gt_house, "window")},
        "rooms": {"predicted": len(pred_house.get("rooms", [])), "groundTruth": len(gt_house.get("rooms", [])), "areaRatio": _ratio(room_area(pred_house), room_area(gt_house))},
    }
