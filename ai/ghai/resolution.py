"""Resolution normalisation: bring every drawing to the scale the model was trained at.

The baseline's features are measured in pixels (blur radii, line openings, wall thickness), so a
drawing at 2× the resolution looks like a different kind of drawing. Before training and before
prediction each image is resized to the canonical scale:

1. scale known (metresPerPixel from a stated scale, scale bar or dimensions) → exact factor;
2. scale unknown → estimate from the drawing itself: the typical thickness of solid strokes
   (walls), compared with the same measurement on the training images.

The factor is recorded; predictions are mapped back to the original pixels. Method 2 is an
estimate for model input only — it is never written into the dataset as a scale.
"""

from __future__ import annotations

CANONICAL_MPP = 0.025  # 40 px per metre
MIN_FACTOR, MAX_FACTOR = 0.2, 5.0
STROKE_OFFSET = 1.5  # the opening test over-reads thickness by ~1.5 px at every scale (measured)


def stroke_px(gray) -> float | None:
    """Typical thickness (px) of the thick strokes on a page: the opening size at which most of
    the ink that survives a 3×3 opening has disappeared. None for pages without solid strokes."""
    import cv2
    import numpy as np

    a = np.asarray(gray, dtype=np.uint8)
    paper, dark = np.percentile(a, 95), np.percentile(a, 0.5)
    if paper - dark < 30:
        return None
    ink = (a < (paper + dark) / 2).astype(np.uint8)
    # Ignore solid blocks far thicker than any wall (toolbars, black borders, filled areas).
    big = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((41, 41), np.uint8))
    if big.any():
        ink = ink & (1 - cv2.dilate(big, np.ones((5, 5), np.uint8)))
    base = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)).sum()
    if base < 200:
        return None
    prev_k, prev_s = 3, float(base)
    for k in range(4, 80):
        s = float(cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((k, k), np.uint8)).sum())
        if s < 0.3 * base:
            # interpolate where the surviving ink crossed 30 %
            frac = (prev_s - 0.3 * base) / max(prev_s - s, 1e-6)
            return round(prev_k + frac * (k - prev_k), 2)
        prev_k, prev_s = k, s
    return None


def canonical_factor(gray, metres_per_pixel: float | None, meta: dict | None) -> tuple[float, str]:
    """(factor, method): multiply the image size by `factor` to reach the model's canonical scale."""
    meta = meta or {}
    target = meta.get("canonicalMetresPerPixel")
    if not target:
        return 1.0, "none (model trained without normalisation)"
    if metres_per_pixel:
        f = metres_per_pixel / target
        return max(MIN_FACTOR, min(MAX_FACTOR, f)), "known scale"
    ref = meta.get("referenceStrokePx")
    s = stroke_px(gray) if ref else None
    if s:
        f = (ref - STROKE_OFFSET) / max(s - STROKE_OFFSET, 0.5)
        return max(MIN_FACTOR, min(MAX_FACTOR, f)), f"estimated from stroke width ({s:.1f}px vs {ref:.1f}px)"
    return 1.0, "unknown (no solid strokes found)"


def resize_gray(gray, factor: float):
    """numpy uint8 image resized by factor (area averaging when shrinking)."""
    import cv2

    if abs(factor - 1) < 1e-3:
        return gray
    h, w = gray.shape[:2]
    size = (max(8, round(w * factor)), max(8, round(h * factor)))
    return cv2.resize(gray, size, interpolation=cv2.INTER_AREA if factor < 1 else cv2.INTER_CUBIC)


def flatten_background(gray):
    """Even out paper tone, shadows and fading: divide by a local paper estimate (a large grey
    closing), then stretch so paper ≈ 255 and the darkest ink ≈ 0. Keeps line shapes; removes
    most lighting differences between scans, photos and faded prints."""
    import cv2
    import numpy as np

    g = np.asarray(gray, dtype=np.uint8)
    k = max(15, (min(g.shape[:2]) // 40) | 1)
    bg = cv2.morphologyEx(g, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    bg = cv2.GaussianBlur(bg, (0, 0), k / 2).astype(np.float32)
    flat = np.clip(g.astype(np.float32) / np.maximum(bg, 1) * 255.0, 0, 255)
    lo = np.percentile(flat, 0.5)
    hi = np.percentile(flat, 60)  # most of a plan is paper
    if hi - lo < 10:
        return g
    return np.clip((flat - lo) / (hi - lo) * 255.0, 0, 255).astype(np.uint8)
