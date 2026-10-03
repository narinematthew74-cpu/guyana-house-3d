"""Per-pixel features and ground-truth masks."""

from __future__ import annotations

import numpy as np

from ..schemas import SheetAnnotation

CLASS_INDEX = {"background": 0, "wall": 1, "door": 2, "window": 3}


def load_gray(path_or_image) -> np.ndarray:
    from PIL import Image

    img = path_or_image if hasattr(path_or_image, "convert") else Image.open(path_or_image)
    return np.asarray(img.convert("L"), dtype=np.uint8)


def pixel_features(gray: np.ndarray) -> np.ndarray:
    """(H, W, F) float32 features. Scale-dependent: images should be preprocessed to a similar
    resolution (pixels per metre) as the training data."""
    import cv2

    from ..resolution import flatten_background

    gray = flatten_background(gray)
    ink = (255 - gray.astype(np.float32)) / 255.0
    binary = (ink > 0.5).astype(np.uint8)
    feats = [ink]
    for s in (1, 2, 4, 8):
        feats.append(cv2.GaussianBlur(ink, (0, 0), s))
    for k in (9, 21, 41):
        h = cv2.morphologyEx(binary, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, 1)))
        v = cv2.morphologyEx(binary, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, k)))
        feats.append(cv2.GaussianBlur(np.maximum(h, v).astype(np.float32), (0, 0), 1))
    for k in (3, 5, 9):  # solid fill of at least k×k (thick walls vs thin lines)
        feats.append(cv2.morphologyEx(binary, cv2.MORPH_OPEN, np.ones((k, k), np.uint8)).astype(np.float32))
    dist_in = cv2.distanceTransform(binary, cv2.DIST_L2, 3)
    dist_out = cv2.distanceTransform(1 - binary, cv2.DIST_L2, 3)
    feats += [np.minimum(dist_in, 20) / 20, np.minimum(dist_out, 40) / 40]
    for s in (2, 6):
        m = cv2.GaussianBlur(ink, (0, 0), s)
        sq = cv2.GaussianBlur(ink * ink, (0, 0), s)
        feats.append(np.sqrt(np.maximum(sq - m * m, 0)))
    # Thin-line density (door arcs, window glazing lines are thin; walls are thick).
    thin = binary - cv2.morphologyEx(binary, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    for s in (3, 8):
        feats.append(cv2.GaussianBlur(thin.astype(np.float32), (0, 0), s))
    return np.stack(feats, axis=-1).astype(np.float32)


def gt_mask(ann: SheetAnnotation) -> np.ndarray:
    """Class index per pixel from an annotation. Doors/windows are drawn over walls."""
    from PIL import Image, ImageDraw

    W, H = ann.image.width, ann.image.height
    img = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(img)
    order = ["wall", "door", "window"]
    for label in order:
        c = CLASS_INDEX[label]
        for o in ann.objects:
            if o.label != label or o.reviewStatus == "rejected":
                continue
            p = o.geometry.points
            if o.geometry.type == "box":
                d.rectangle([p[0][0], p[0][1], p[1][0], p[1][1]], fill=c)
            elif o.geometry.type == "polygon" and len(p) >= 3:
                d.polygon([tuple(q) for q in p], fill=c)
            elif o.geometry.type == "polyline" and len(p) >= 2:
                w = o.attributes.get("thickness_mm")
                mpp = ann.metresPerPixel
                width = max(1, round((w / 1000) / mpp)) if isinstance(w, (int, float)) and mpp else 3
                d.line([tuple(q) for q in p], fill=c, width=width)
    return np.asarray(img, dtype=np.uint8)
