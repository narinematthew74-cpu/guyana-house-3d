"""Metrics for the segmentation model (numpy only).

- pixel: confusion matrix → per-class IoU, Dice/F1, precision, recall (+ means over the
  foreground classes wall/door/window/room);
- objects: precision/recall/F1 at IoU ≥ 0.5 (ghai.metrics.object_metrics) and AP@0.5 for
  doors/windows from the confidence ranking;
- localisation: centre distance of matched doors/windows (pixels, and metres when the scale is known);
- rooms: mean IoU of each ground-truth room with its best predicted room.
"""

from __future__ import annotations

import numpy as np

from ..datasets.example import SEG_CLASSES

FG = tuple(range(1, len(SEG_CLASSES)))


def confusion(pred: np.ndarray, gt: np.ndarray, n: int = len(SEG_CLASSES)) -> np.ndarray:
    k = (gt.astype(np.int64) * n + pred.astype(np.int64)).ravel()
    return np.bincount(k, minlength=n * n).reshape(n, n)


def from_confusion(cm: np.ndarray) -> dict:
    tp = np.diag(cm).astype(float)
    fp = cm.sum(0) - tp
    fn = cm.sum(1) - tp
    out = {}
    for i, c in enumerate(SEG_CLASSES):
        if c == "background":
            continue
        d_iou = tp[i] + fp[i] + fn[i]
        out[c] = {
            "iou": _r(tp[i] / d_iou) if d_iou else None,
            "dice": _r(2 * tp[i] / (2 * tp[i] + fp[i] + fn[i])) if d_iou else None,
            "precision": _r(tp[i] / (tp[i] + fp[i])) if tp[i] + fp[i] else None,
            "recall": _r(tp[i] / (tp[i] + fn[i])) if tp[i] + fn[i] else None,
            "gtPixels": int(cm[i].sum()),
        }
    vals = [out[c]["iou"] for c in out if out[c]["iou"] is not None]
    dice = [out[c]["dice"] for c in out if out[c]["dice"] is not None]
    out["mean"] = {"iou": _r(float(np.mean(vals))) if vals else None, "dice": _r(float(np.mean(dice))) if dice else None,
                   "pixelAccuracy": _r(float(tp.sum() / cm.sum())) if cm.sum() else None}
    return out


def _r(v):
    return None if v is None else round(float(v), 4)


def _box(o):
    xs = [p[0] for p in o.geometry.points]
    ys = [p[1] for p in o.geometry.points]
    return min(xs), min(ys), max(xs), max(ys)


def _iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


class APAccumulator:
    """AP@IoU for boxes accumulated over many sheets (VOC-style, all-point interpolation)."""

    def __init__(self, iou: float = 0.5):
        self.iou = iou
        self.scores: list[float] = []
        self.hits: list[int] = []
        self.n_gt = 0
        self.dist_px: list[float] = []
        self.dist_m: list[float] = []

    def add(self, preds, gts, mpp: float | None = None):
        gt_boxes = [_box(g) for g in gts]
        used = [False] * len(gt_boxes)
        self.n_gt += len(gt_boxes)
        for p in sorted(preds, key=lambda o: -(o.confidence or 0)):
            pb = _box(p)
            best, bj = 0.0, -1
            for j, gb in enumerate(gt_boxes):
                if not used[j]:
                    v = _iou(pb, gb)
                    if v > best:
                        best, bj = v, j
            self.scores.append(p.confidence or 0.0)
            if best >= self.iou:
                used[bj] = True
                self.hits.append(1)
                gb = gt_boxes[bj]
                d = float(np.hypot((pb[0] + pb[2] - gb[0] - gb[2]) / 2, (pb[1] + pb[3] - gb[1] - gb[3]) / 2))
                self.dist_px.append(d)
                if mpp:
                    self.dist_m.append(d * mpp)
            else:
                self.hits.append(0)

    def result(self) -> dict:
        if not self.n_gt:
            return {"ap": None, "gt": 0, "predicted": len(self.hits)}
        order = np.argsort(-np.asarray(self.scores)) if self.scores else np.array([], int)
        hits = np.asarray(self.hits)[order] if self.hits else np.zeros(0)
        tp = np.cumsum(hits)
        fp = np.cumsum(1 - hits)
        rec = tp / self.n_gt if hits.size else np.zeros(0)
        prec = tp / np.maximum(tp + fp, 1e-9) if hits.size else np.zeros(0)
        mrec = np.concatenate([[0], rec, [1]])
        mpre = np.concatenate([[0], prec, [0]])
        for i in range(len(mpre) - 2, -1, -1):
            mpre[i] = max(mpre[i], mpre[i + 1])
        idx = np.flatnonzero(mrec[1:] != mrec[:-1])
        ap = float(np.sum((mrec[idx + 1] - mrec[idx]) * mpre[idx + 1]))
        tp_n = int(hits.sum()) if hits.size else 0
        return {"ap": round(ap, 4), "gt": self.n_gt, "predicted": len(self.hits), "matched": tp_n,
                "precision": round(tp_n / len(self.hits), 4) if self.hits else None, "recall": round(tp_n / self.n_gt, 4),
                "f1": round(2 * tp_n / (len(self.hits) + self.n_gt), 4),
                "centreErrorPx": round(float(np.mean(self.dist_px)), 2) if self.dist_px else None,
                "centreErrorM": round(float(np.mean(self.dist_m)), 3) if self.dist_m else None}


def room_iou(pred_rooms, gt_polys, W: int, H: int) -> list[float]:
    """For each ground-truth room polygon (pixels), the best IoU with any predicted room."""
    import cv2

    def mask(pts):
        m = np.zeros((H, W), np.uint8)
        cv2.fillPoly(m, [np.round(np.asarray(pts)).astype(np.int32).reshape(-1, 1, 2)], 1)
        return m.astype(bool)

    pm = [mask(o.geometry.points) for o in pred_rooms]
    out = []
    for g in gt_polys:
        gm = mask(g)
        best = 0.0
        for m in pm:
            inter = (gm & m).sum()
            if inter:
                best = max(best, inter / (gm | m).sum())
        out.append(float(best))
    return out
