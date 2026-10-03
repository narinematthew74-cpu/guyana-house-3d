"""Prediction overlays for looking at what the model learned (numpy + opencv + Pillow).

One PNG per example, four panels side by side:
  1. the input drawing;
  2. GROUND TRUTH: class colours filled over the drawing;
  3. PREDICTION: predicted class colours filled, plus the extracted objects outlined
     (walls red, doors green, windows blue, rooms yellow) with confidences;
  4. ERRORS: correct walls/openings dark grey, correct rooms light grey, wrong class magenta,
     missed (predicted background) cyan.
Ground truth and prediction never share a panel, and the legend is printed on the image.
"""

from __future__ import annotations

import numpy as np

COLORS = {0: (255, 255, 255), 1: (220, 40, 40), 2: (30, 160, 60), 3: (40, 110, 235), 4: (250, 205, 70)}
OBJ = {"wall": (200, 0, 0), "door": (0, 140, 40), "window": (0, 70, 220), "room": (200, 140, 0)}


def colorize(gray: np.ndarray, mask: np.ndarray, alpha: float = 0.55) -> np.ndarray:
    rgb = np.repeat(gray[..., None], 3, axis=2).astype(np.float32)
    col = np.zeros_like(rgb)
    for k, c in COLORS.items():
        col[mask == k] = c
    fg = mask > 0
    rgb[fg] = rgb[fg] * (1 - alpha) + col[fg] * alpha
    return rgb.clip(0, 255).astype(np.uint8)


def errors(pred: np.ndarray, gt: np.ndarray) -> np.ndarray:
    out = np.full(pred.shape + (3,), 255, np.uint8)
    ok = (pred == gt) & (gt > 0)
    out[ok & (gt == 4)] = (228, 228, 228)
    out[ok & (gt != 4)] = (120, 120, 120)
    out[(pred > 0) & (pred != gt)] = (230, 0, 200)
    out[(gt > 0) & (pred != gt) & (pred == 0)] = (0, 200, 230)
    out[(gt > 0) & (pred > 0) & (pred != gt)] = (230, 0, 200)
    return out


def draw_objects(rgb: np.ndarray, ann, thickness: int = 1) -> np.ndarray:
    import cv2

    img = rgb.copy()
    for o in ann.objects if ann is not None else []:
        c = OBJ.get(o.label)
        if c is None:
            continue
        pts = o.geometry.points
        if o.geometry.type == "box":
            (x0, y0), (x1, y1) = pts
            cv2.rectangle(img, (int(x0), int(y0)), (int(x1), int(y1)), c, thickness)
        else:
            cv2.polylines(img, [np.round(np.asarray(pts)).astype(np.int32).reshape(-1, 1, 2)], o.geometry.type == "polygon", c, thickness)
    return img


def panel(gray: np.ndarray, gt_mask: np.ndarray, pred_mask: np.ndarray, pred_ann=None, title: str = "", metrics_line: str = "") -> np.ndarray:
    import cv2

    a = np.repeat(gray[..., None], 3, axis=2)
    b = colorize(gray, gt_mask)
    c = draw_objects(colorize(gray, pred_mask, 0.4), pred_ann)
    d = errors(pred_mask, gt_mask)
    H, W = gray.shape
    top = 34
    heads = ["input", "ground truth", "prediction (+ extracted objects)", "errors: magenta=wrong class, cyan=missed"]
    tiles = []
    for img, head in zip((a, b, c, d), heads):
        t = np.full((H + top, W, 3), 255, np.uint8)
        t[top:] = img
        cv2.putText(t, head, (4, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 0), 1, cv2.LINE_AA)
        tiles.append(t)
        tiles.append(np.full((H + top, 4, 3), 200, np.uint8))
    out = np.concatenate(tiles[:-1], axis=1)
    cv2.putText(out, (title + "   " + metrics_line)[:160], (4, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (60, 60, 60), 1, cv2.LINE_AA)
    legend = np.full((18, out.shape[1], 3), 255, np.uint8)
    x = 4
    for name, k in (("wall", 1), ("door", 2), ("window", 3), ("room", 4)):
        cv2.rectangle(legend, (x, 4), (x + 12, 14), COLORS[k], -1)
        cv2.putText(legend, name, (x + 16, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (0, 0, 0), 1, cv2.LINE_AA)
        x += 80
    return np.concatenate([out, legend], axis=0)


def save(path, arr: np.ndarray) -> None:
    from PIL import Image

    Image.fromarray(arr).save(path)
