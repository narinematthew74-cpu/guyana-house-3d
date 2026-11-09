"""Inference: an image of a plan → probabilities → prediction annotation → NormalizedPlan →
validation → HouseModel. This is the "AIInference → NormalizedPlan" input source, next to the
SVG importer; both meet at NormalizedPlan.

The model saw whole plans fitted into its input square, so an upload is treated the same way:
content-cropped, fitted (aspect kept) into the input size, predicted, and mapped back to the
original pixels. The real-world scale is NOT estimated by the model: give ``mpp`` (metres per
pixel of the input image) if known; otherwise the plan is produced with an unknown scale and the
HouseModel step reports that it needs one.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np


def predict_probs(model, gray: np.ndarray, input_size: int, device="cpu") -> np.ndarray:
    """(H, W, C) softmax probabilities at the resolution of ``gray`` (any size). The image is
    padded to a square with white, resized to input_size, predicted, and mapped back."""
    return probs_from_small(small_probs(model, gray, input_size, device), *gray.shape)


def small_probs(model, gray: np.ndarray, input_size: int, device="cpu") -> np.ndarray:
    """The model's own output: (input_size, input_size, C) softmax for ``gray`` padded square."""
    import cv2
    import torch

    H, W = gray.shape
    S = max(H, W)
    canvas = np.full((S, S), 255, np.uint8)
    oy, ox = (S - H) // 2, (S - W) // 2
    canvas[oy : oy + H, ox : ox + W] = gray
    small = cv2.resize(canvas, (input_size, input_size), interpolation=cv2.INTER_AREA if S > input_size else cv2.INTER_LINEAR)
    x = torch.from_numpy(small.astype(np.float32) / 255.0)[None, None].to(device)
    with torch.no_grad():
        return torch.softmax(model(x), 1)[0].cpu().numpy().transpose(1, 2, 0)


def probs_from_small(p: np.ndarray, H: int, W: int) -> np.ndarray:
    """Map small_probs output back to an (H, W) image's pixels (no torch needed)."""
    import cv2

    p = np.asarray(p, np.float32)
    S = max(H, W)
    oy, ox = (S - H) // 2, (S - W) // 2
    big = np.stack([cv2.resize(np.ascontiguousarray(p[..., c]), (S, S), interpolation=cv2.INTER_LINEAR) for c in range(p.shape[-1])], -1)
    big = big[oy : oy + H, ox : ox + W]
    return big / np.maximum(big.sum(-1, keepdims=True), 1e-6)


def content_crop(gray: np.ndarray, pad_frac: float = 0.04):
    """Crop to the drawn content (ink) with a small margin. Returns (crop, (x0, y0))."""
    ink = gray < 200
    ys, xs = np.nonzero(ink)
    if xs.size < 50:
        return gray, (0, 0)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    p = int(max(x1 - x0, y1 - y0) * pad_frac)
    x0, y0 = max(0, x0 - p), max(0, y0 - p)
    x1, y1 = min(gray.shape[1], x1 + p), min(gray.shape[0], y1 + p)
    return gray[y0:y1, x0:x1], (int(x0), int(y0))


TRAIN_WALL_PX_AT_256 = 4.0  # median wall thickness of the rendered ResPlan training images at a 256 px input


def heavy_strokes(flat: np.ndarray):
    """Mask of the page's heavy strokes (walls are usually drawn heavier than furniture, arcs and
    text) and their typical width in pixels."""
    import cv2

    from .extract import wall_thickness_px

    ink = (flat < 170).astype(np.uint8)
    heavy = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    if heavy.sum() < 100:
        return heavy, None
    return heavy, wall_thickness_px(heavy.astype(bool))


def _order_quad(q: np.ndarray) -> np.ndarray:
    s, d = q.sum(1), np.diff(q, axis=1).ravel()
    return np.array([q[s.argmin()], q[d.argmin()], q[s.argmax()], q[d.argmax()]], dtype=np.float32)  # tl, tr, br, bl


def rectify_page(gray: np.ndarray) -> tuple[np.ndarray, dict | None]:
    """Phone photo of a paper plan: find the sheet (bright quadrilateral clearly lighter than what
    surrounds it, 20–97% of the frame) and warp it flat and straight. Screenshots, scans and photos
    that are already square on are returned unchanged (None)."""
    import cv2

    H, W = gray.shape
    f = 800 / max(H, W) if max(H, W) > 800 else 1.0
    small = cv2.resize(gray, (round(W * f), round(H * f)), interpolation=cv2.INTER_AREA) if f != 1.0 else gray
    blur = cv2.GaussianBlur(small, (5, 5), 0)
    _, bright = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    k = max(5, (min(small.shape) // 40) | 1)
    bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    cs, _ = cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cs:
        return gray, None
    c = max(cs, key=cv2.contourArea)
    frac = cv2.contourArea(c) / float(small.shape[0] * small.shape[1])
    if not 0.2 <= frac <= 0.97:
        return gray, None
    q = cv2.approxPolyDP(cv2.convexHull(c), 0.02 * cv2.arcLength(c, True), True).reshape(-1, 2)
    if len(q) != 4:
        return gray, None
    inside = np.zeros(small.shape, np.uint8)
    cv2.fillConvexPoly(inside, q.astype(np.int32), 1)
    if inside.all() or blur[inside == 1].mean() - blur[inside == 0].mean() < 35:
        return gray, None  # no darker surroundings: not a photographed sheet
    q = _order_quad(q.astype(np.float32) / f)
    x, y, w, h = cv2.boundingRect(q.astype(np.int32))
    skew = max(np.hypot(*(q[i] - np.array(p, np.float32))) for i, p in enumerate([(x, y), (x + w, y), (x + w, y + h), (x, y + h)]))
    if skew < 0.02 * np.hypot(W, H):  # already square on: just crop to the sheet
        return gray[y : y + h, x : x + w], {"action": "cropped to the sheet", "sheet": [int(x), int(y), int(x + w), int(y + h)],
                                           "sourceToPrepared": [[1., 0., -float(x)], [0., 1., -float(y)], [0., 0., 1.]]}
    ratio, how = sheet_aspect(q, W, H)
    tw = int(round(max(np.hypot(*(q[1] - q[0])), np.hypot(*(q[2] - q[3])))))
    th = int(round(tw / ratio))
    M = cv2.getPerspectiveTransform(q, np.array([[0, 0], [tw - 1, 0], [tw - 1, th - 1], [0, th - 1]], np.float32))
    flat = cv2.warpPerspective(gray, M, (tw, th), flags=cv2.INTER_CUBIC, borderValue=255)
    return flat, {"action": "perspective-corrected photo of a sheet", "corners": [[round(float(a), 1), round(float(b), 1)] for a, b in q], "size": [tw, th],
                  "aspect": round(float(ratio), 4), "aspectFrom": how, "sourceToPrepared": M.tolist()}


def deskew(gray: np.ndarray) -> tuple[np.ndarray, dict | None]:
    """Straighten a slightly crooked scan or photo (0.15–8°): the dominant angle of the long
    heavy lines (walls), taken modulo 90°. Wall extraction and window/door detection work along
    the image axes, so even 1–2° breaks long lines into steps. Larger angles are left alone
    (a plan drawn at an angle on purpose, or not enough evidence). None when nothing was done."""
    import cv2

    H, W = gray.shape
    f = 1600 / max(H, W) if max(H, W) > 1600 else 1.0
    small = cv2.resize(gray, (round(W * f), round(H * f)), interpolation=cv2.INTER_AREA) if f != 1.0 else gray
    ink = (small < 140).astype(np.uint8) * 255
    segs = cv2.HoughLinesP(ink, 1, np.pi / 720, threshold=80, minLineLength=int(0.08 * max(small.shape)), maxLineGap=4)
    if segs is None:
        return gray, None
    segs = np.asarray(segs, dtype=np.float64).reshape(-1, 4)  # (N,1,4) or (N,4) depending on the OpenCV build
    ang, wt = [], []
    for x1, y1, x2, y2 in segs:
        a = np.degrees(np.arctan2(y2 - y1, x2 - x1))
        a = (a + 45) % 90 - 45  # horizontal and vertical walls agree
        ang.append(a)
        wt.append(np.hypot(x2 - x1, y2 - y1))
    ang, wt = np.array(ang), np.array(wt)
    order = np.argsort(ang)
    cum = np.cumsum(wt[order])
    a = float(ang[order][np.searchsorted(cum, cum[-1] / 2)])  # length-weighted median
    agree = wt[np.abs(ang - a) < 0.5].sum() / wt.sum()
    if not (0.15 <= abs(a) <= 8) or agree < 0.6 or len(segs) < 4:
        return gray, None
    M = cv2.getRotationMatrix2D((W / 2, H / 2), a, 1.0)
    c, s = abs(M[0, 0]), abs(M[0, 1])
    nw, nh = int(round(H * s + W * c)), int(round(H * c + W * s))
    M[0, 2] += nw / 2 - W / 2
    M[1, 2] += nh / 2 - H / 2
    out = cv2.warpAffine(gray, M, (nw, nh), flags=cv2.INTER_CUBIC, borderValue=255)
    return out, {"action": f"straightened by {a:+.2f}°", "angle": round(a, 3), "agreement": round(float(agree), 2),
                 "sourceToPrepared": np.vstack([M, [0., 0., 1.]]).tolist()}


def sheet_aspect(q: np.ndarray, W: int, H: int) -> tuple[float, str]:
    """True width/height of a photographed rectangle from its four corners (tl, tr, br, bl).

    Edge lengths alone are wrong under perspective (the far edge looks short, so the sheet comes
    out squashed — 10–30% on ordinary phone angles, which goes straight into the house's depth).
    Zhang & He (2007, "Whiteboard scanning and image enhancement"): with the principal point at
    the image centre, the corners determine the camera's focal length and from it the real ratio.
    When the focal length is not recoverable (near-parallel edges, or corners no real camera could
    produce) it falls back to the edge-length ratio and says so."""
    c = np.array([W / 2.0, H / 2.0])
    m1, m2, m4, m3 = (np.array([*(np.asarray(p, float) - c), 1.0]) for p in q)  # tl, tr, br, bl
    naive = max(np.hypot(*(q[1] - q[0])), np.hypot(*(q[2] - q[3]))) / max(np.hypot(*(q[3] - q[0])), np.hypot(*(q[2] - q[1])))
    try:
        k2 = np.dot(np.cross(m1, m4), m3) / np.dot(np.cross(m2, m4), m3)
        k3 = np.dot(np.cross(m1, m4), m2) / np.dot(np.cross(m3, m4), m2)
    except FloatingPointError:
        return float(naive), "edge lengths"
    n2, n3 = k2 * m2 - m1, k3 * m3 - m1
    den = n2[2] * n3[2]
    diag = float(np.hypot(W, H))
    if abs(den) > 1e-12:
        f2 = -(n2[0] * n3[0] + n2[1] * n3[1]) / den
        if (0.25 * diag) ** 2 <= f2 <= (8 * diag) ** 2:  # a plausible phone/camera focal length
            r = np.sqrt((n2[0] ** 2 + n2[1] ** 2 + f2 * n2[2] ** 2) / (n3[0] ** 2 + n3[1] ** 2 + f2 * n3[2] ** 2))
            if np.isfinite(r) and 0.2 < r < 5:
                return float(r), "camera geometry"
    if abs(n2[2]) < 1e-3 * np.hypot(*n2[:2]) and abs(n3[2]) < 1e-3 * np.hypot(*n3[:2]):
        return float(np.hypot(*n2[:2]) / np.hypot(*n3[:2])), "parallel edges"  # square-on: affine ratio is exact
    return float(naive), "edge lengths"


def fill_double_walls(crop: np.ndarray, stroke: float | None = None, want: float | None = None, soft: np.ndarray | None = None):
    """CAD-style plans draw walls as two parallel lines (often hatched between). The model was
    trained on solid walls, so fill the space between such line pairs. Text and symbols are left
    out of the estimate (small separate shapes); the gap is the smallest closing that at least
    1.7x the heavy-line area (two lines -> one band). Returns (image, gap px) or (None, None).

    ``want``: the wall width (px, this image) that matches the training drawings once the plan
    is fitted to the model input. Thin walls (typically interior ones) are thickened towards it:
    the training drawings show every wall at roughly one width, and the model misses walls that
    end up ~1 px wide at its input (rooms then leak into each other)."""
    import cv2

    ink = (crop < 170).astype(np.uint8)
    heavy = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(heavy, connectivity=8)
    small = 0.03 * max(crop.shape)
    keep = np.zeros(n, bool)
    keep[1:] = np.maximum(st[1:, cv2.CC_STAT_WIDTH], st[1:, cv2.CC_STAT_HEIGHT]) >= small
    # Wall drawings contain long straight horizontal/vertical strokes; text, symbols and blurred
    # bold labels (which can join into one shape in a photo) do not.
    Ls = max(9, int(0.05 * max(crop.shape)))
    straight = (cv2.morphologyEx(heavy, cv2.MORPH_OPEN, np.ones((1, Ls), np.uint8)) | cv2.morphologyEx(heavy, cv2.MORPH_OPEN, np.ones((Ls, 1), np.uint8))) > 0
    has_line = np.zeros(n, bool)
    has_line[np.unique(lab[straight])] = True
    keep &= has_line
    big = keep[lab].astype(np.uint8)
    base = int(big.sum())
    if base < 200:
        return None, None
    for k in range(3, max(4, int(0.05 * max(crop.shape))) + 1, 2):
        closed = cv2.morphologyEx(big, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8), borderType=cv2.BORDER_CONSTANT, borderValue=0)
        if closed.sum() >= 1.7 * base:
            # Interior walls are usually thinner than exterior ones: allow up to ~2x this gap so
            # both are filled (still far smaller than any room).
            k2 = min(2 * k + 1, max(k, int(0.05 * max(crop.shape))))
            if k2 > k:
                closed = cv2.morphologyEx(big, cv2.MORPH_CLOSE, np.ones((k2, k2), np.uint8), borderType=cv2.BORDER_CONSTANT, borderValue=0)
            fill = (closed > 0) & (big == 0)
            win = window_spans(crop, fill, closed > 0, k, stroke, heavy=big, soft=soft)
            fill &= ~win
            out = crop.copy()
            out[fill] = 60
            if want:
                # only wall bands (filled between two lines, plus their outline strokes): furniture,
                # fixtures and text are single outlines with nothing filled beside them
                r = max(2, int(np.ceil(stroke or 2)) + 1)
                wallish = (closed > 0) & ~win & (cv2.dilate(fill.astype(np.uint8), np.ones((2 * r + 1, 2 * r + 1), np.uint8)) > 0)
                grow = thicken_thin_walls(wallish, want)
                out[grow & ~win & (out > 60)] = 60
            return out, k
    return None, None


def thicken_thin_walls(walls: np.ndarray, want: float) -> np.ndarray:
    """Pixels to add so walls thinner than ~0.75*want grow (evenly on both sides) towards it.
    Only the thin walls grow; thick ones and their ends are left as drawn. Returns a mask."""
    import cv2

    m = int(round(0.75 * want))
    w8 = walls.astype(np.uint8)
    if m < 3 or not w8.any():
        return np.zeros(walls.shape, bool)
    thick = cv2.morphologyEx(w8, cv2.MORPH_OPEN, np.ones((m, m), np.uint8)) > 0
    thin = walls & ~thick
    if not thin.any():
        return np.zeros(walls.shape, bool)
    dt = cv2.distanceTransform(w8, cv2.DIST_L2, 3)
    ridge = thin & (dt >= cv2.dilate(dt, np.ones((3, 3), np.uint8)) - 0.5)  # medial pixels of thin walls
    t_thin = float(np.median(2 * dt[ridge])) if ridge.any() else 1.0
    r = int(np.ceil((m - t_thin) / 2))
    if r < 1:
        return np.zeros(walls.shape, bool)
    grown = cv2.dilate(thin.astype(np.uint8), np.ones((2 * r + 1, 2 * r + 1), np.uint8)) > 0
    return grown & ~walls


def window_spans(crop: np.ndarray, fill: np.ndarray, band: np.ndarray, k: int, stroke: float | None = None, heavy: np.ndarray | None = None,
                 soft: np.ndarray | None = None) -> np.ndarray:
    """Parts of a double-line wall that are windows, to be left open when the wall is filled.

    A CAD window is drawn in the wall band as glass line(s) running ALONG the wall, near the
    middle of the band; wall hatching runs diagonally (or the band is empty). So: long
    axis-parallel lines in the core of the band (away from its two outline strokes), kept only
    where the band across them is wall-thick and the line sits near its middle. A line along a
    merged wall+furniture blob (bath, counter, door leaf against a wall) fails that test: the
    blob is several walls thick. Geometry only, no ink-darkness thresholds, so it carries over
    to blurred scans and photos. Returns a boolean mask (empty when lines cover so much of the
    walls that they are a hatch style, not windows)."""
    import cv2

    b8 = band.astype(np.uint8)
    r = max(2, int(np.ceil(stroke)) + 1) if stroke else max(2, int(round(0.4 * k)))
    core = cv2.erode(b8, np.ones((2 * r + 1, 2 * r + 1), np.uint8), borderType=cv2.BORDER_CONSTANT, borderValue=0) > 0
    src = soft if soft is not None else crop  # before pale grey was whitened: faint (blurred) glass lines survive
    thin = ((src < 215) & core).astype(np.uint8)
    L = max(9, 2 * k)
    wall_t = _wall_thickness(b8)
    if wall_t is None:
        return np.zeros(crop.shape, bool)
    across = int(round(wall_t * 1.6)) | 1
    outside = ~_footprint(b8)
    solid = (src < 200).astype(np.uint8)
    keep = np.zeros(crop.shape, np.uint8)
    for horizontal in (True, False):
        kern = np.ones((1, L) if horizontal else (L, 1), np.uint8)
        lines = cv2.morphologyEx(cv2.morphologyEx(thin, cv2.MORPH_CLOSE, np.ones((1, 3) if horizontal else (3, 1), np.uint8)), cv2.MORPH_OPEN, kern)
        n, lab, st, _ = cv2.connectedComponentsWithStats(lines, connectivity=8)
        for i in range(1, n):
            x, y, w, h = st[i, :4]
            ys, xs = np.nonzero(lab[y : y + h, x : x + w] == i)
            # A wall's own outline runs on past this stretch (it was only caught here because
            # something drawn against the wall widened the band); glass lines stop at the frame.
            if _continues(solid, lab == i, horizontal, int(round(1.5 * wall_t))):
                continue
            ok = 0
            idx = np.linspace(0, len(xs) - 1, 7).astype(int)
            for j in idx:
                py, px = y + ys[j], x + xs[j]
                a, b = _run(b8, py, px, horizontal)
                # the band edge nearest the line, within one exterior wall, faces the outside
                for d, sign in ((a, -1), (b, 1)):
                    qy, qx = (py + sign * (d + 2), px) if horizontal else (py, px + sign * (d + 2))
                    if d <= 1.2 * wall_t and 0 <= qy < b8.shape[0] and 0 <= qx < b8.shape[1] and outside[qy, qx]:
                        # Inside a window only its frame lies between the glass and the outside;
                        # an edge drawn against the wall from inside (counter, cupboard) has the
                        # wall's two outline strokes beyond it.
                        if heavy is None or _strokes_crossed(heavy, py, px, horizontal, sign, d + 2) <= 1:
                            ok += 1
                        break
            if ok >= 5:
                keep[lab == i] = 1
    if not keep.any():
        return np.zeros(crop.shape, bool)
    win = np.zeros(crop.shape, bool)  # a horizontal line opens only its own (horizontal) wall
    for horizontal in (True, False):
        kern = np.ones((1, L) if horizontal else (L, 1), np.uint8)
        part = cv2.morphologyEx(keep, cv2.MORPH_OPEN, kern)
        part = cv2.morphologyEx(part, cv2.MORPH_CLOSE, kern)  # rejoin a line broken by scan noise
        n, lab, st, _ = cv2.connectedComponentsWithStats(part, connectivity=8)
        long_enough = np.zeros(n, bool)  # a window is several wall-thicknesses long; slivers at junctions are not
        long_enough[1:] = st[1:, cv2.CC_STAT_WIDTH if horizontal else cv2.CC_STAT_HEIGHT] >= 4 * wall_t
        part = long_enough[lab].astype(np.uint8)
        if part.any():
            win |= cv2.dilate(part, np.ones((across, 1) if horizontal else (1, across), np.uint8)) > 0
    win &= fill
    if win.sum() > 0.35 * fill.sum():
        return np.zeros(crop.shape, bool)
    return win


def _continues(solid: np.ndarray, line: np.ndarray, horizontal: bool, reach: int) -> bool:
    """Does solid ink carry on along the line's own row/column beyond either end (past a frame
    stroke of a few px) for most of ``reach`` px?"""
    ys, xs = np.nonzero(line)
    if not len(ys):
        return False
    H, W = solid.shape
    if horizontal:
        row = int(np.median(ys))
        a, b = int(xs.min()), int(xs.max())
        seg_l = solid[max(0, row - 1) : row + 2, max(0, a - 4 - reach) : max(0, a - 4)].any(0)
        seg_r = solid[max(0, row - 1) : row + 2, min(W, b + 5) : min(W, b + 5 + reach)].any(0)
    else:
        col = int(np.median(xs))
        a, b = int(ys.min()), int(ys.max())
        seg_l = solid[max(0, a - 4 - reach) : max(0, a - 4), max(0, col - 1) : col + 2].any(1)
        seg_r = solid[min(H, b + 5) : min(H, b + 5 + reach), max(0, col - 1) : col + 2].any(1)
    return any(len(sg) >= 0.5 * reach and sg.mean() > 0.8 for sg in (seg_l, seg_r))


def _strokes_crossed(heavy: np.ndarray, py: int, px: int, horizontal: bool, sign: int, n: int) -> int:
    """Separate heavy strokes met walking n px from (py, px) across the wall (sign -1/+1)."""
    if horizontal:
        a, b = sorted((py + sign, py + sign * n))
        path = heavy[max(0, a) : b + 1, px]
    else:
        a, b = sorted((px + sign, px + sign * n))
        path = heavy[py, max(0, a) : b + 1]
    path = (path > 0).astype(np.int8)
    if sign < 0:
        path = path[::-1]
    return int(((path[1:] == 1) & (path[:-1] == 0)).sum() + (path[:1] == 1).sum())


def _footprint(b8: np.ndarray) -> np.ndarray:
    """The building's area: wall bands with door-sized gaps bridged and the inside filled."""
    import cv2

    k = max(15, int(0.12 * max(b8.shape))) | 1
    pad = k
    big = cv2.copyMakeBorder(b8, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
    closed = cv2.morphologyEx(big, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    flood = closed.copy()
    mask = np.zeros((flood.shape[0] + 2, flood.shape[1] + 2), np.uint8)
    cv2.floodFill(flood, mask, (0, 0), 2)
    inside = flood != 2
    return inside[pad:-pad, pad:-pad]


def _run(b8: np.ndarray, py: int, px: int, horizontal: bool) -> tuple[int, int]:
    """Extent of the band either side of (py, px), across a horizontal (or vertical) wall."""
    H, W = b8.shape
    a = b = 0
    if horizontal:
        while py - a - 1 >= 0 and b8[py - a - 1, px]:
            a += 1
        while py + b + 1 < H and b8[py + b + 1, px]:
            b += 1
    else:
        while px - a - 1 >= 0 and b8[py, px - a - 1]:
            a += 1
        while px + b + 1 < W and b8[py, px + b + 1]:
            b += 1
    return a, b


def _wall_thickness(b8: np.ndarray) -> float | None:
    """Typical exterior-wall thickness of the filled bands (px): at sampled band pixels the
    shorter of the horizontal and vertical runs is the local wall thickness; exterior walls are
    the thicker ones, so take a high percentile."""
    ys, xs = np.nonzero(b8)
    if len(ys) < 50:
        return None
    rng = np.random.default_rng(0)
    pick = rng.choice(len(ys), size=min(1500, len(ys)), replace=False)
    t = []
    for j in pick:
        a, b = _run(b8, ys[j], xs[j], True)
        c, d = _run(b8, ys[j], xs[j], False)
        t.append(min(a + b, c + d) + 1)
    return float(np.median(t))


def building_box(flat: np.ndarray, margin: float = 0.015):
    """Bounding box of the house on a sheet: the largest connected group of heavy strokes
    (walls are drawn connected; title blocks, notes and dimension strings are separate).
    None when that group is small (then the whole drawing is used)."""
    import cv2

    ink = (flat < 170).astype(np.uint8)
    heavy = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    if heavy.sum() < 200:
        return None
    k = max(3, int(round(max(flat.shape) / 300)))
    joined = cv2.dilate(heavy, np.ones((k, k), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    if n < 2:
        return None
    areas = st[1:, cv2.CC_STAT_WIDTH] * st[1:, cv2.CC_STAT_HEIGHT]
    i = 1 + int(np.argmax(areas))
    x, y, w, h = (int(v) for v in st[i, :4])
    H, W = flat.shape
    if w * h < 0.15 * W * H or (w * h > 0.9 * W * H):
        return None
    m = int(round(margin * max(w, h)))
    return int(max(0, x - m)), int(max(0, y - m)), int(min(W, x + w + m)), int(min(H, y + h + m))


def prepare_input(gray: np.ndarray, input_size: int, adapt: bool = True):
    """Make an uploaded drawing look like what the model was trained on, and say what was done:
    1. flatten the paper (grey or textured paper, shadows, scan tone → white);
    2. crop to the drawn content;
    3. if the heavy strokes would be much thinner than training walls once the plan is fitted to
       the model input (line-drawn plans), thicken ONLY those heavy strokes to the training width.
    Returns (adapted image, (x0, y0) crop offset, diagnostics)."""
    import cv2

    from ..resolution import flatten_background

    diag: dict = {"paperLevelBefore": float(np.percentile(gray, 60))}
    soft0 = flatten_background(gray)
    flat = np.where(soft0 > 200, 255, soft0).astype(np.uint8)  # paper texture → white
    crop, off = content_crop(flat)
    b = building_box(crop)
    if b is not None:  # drop title blocks, notes, north arrows and far dimension text around the house
        x0, y0, x1, y1 = b
        crop = crop[y0:y1, x0:x1]
        off = (off[0] + x0, off[1] + y0)
        diag["cropTo"] = "building (largest connected wall drawing)"
    diag["crop"] = [off[0], off[1], off[0] + crop.shape[1], off[1] + crop.shape[0]]
    fit = input_size / max(crop.shape)
    heavy, w = heavy_strokes(crop)
    target = TRAIN_WALL_PX_AT_256 * input_size / 256
    diag.update({"heavyStrokePx": round(w, 2) if w else None, "fitScale": round(fit, 4), "targetWallPxAtInput": target})
    if adapt and w and w * fit < 0.6 * target:
        need = target / fit  # wall width wanted in this image's pixels
        soft = soft0[off[1] : off[1] + crop.shape[0], off[0] : off[0] + crop.shape[1]]
        filled, gap = fill_double_walls(crop, stroke=w, want=need, soft=soft)
        if filled is not None:  # CAD-style double-line walls: fill them solid
            crop = filled
            diag["filledDoubleWalls"] = f"double-line walls filled solid (lines ~{gap}px apart), as in the training drawings"
        else:
            k = int(round(need - w))
            if k > 2.5 * w + 2:
                diag["notThickened"] = f"heavy strokes {w:.1f}px vs ~{need:.0f}px needed: too far apart to thicken safely, left as drawn"
            elif k >= 1:  # single-line walls: thicken only the heavy strokes
                grown = cv2.dilate(heavy, np.ones((k + 1, k + 1), np.uint8))
                crop = crop.copy()
                crop[grown > 0] = 0
                diag["thickened"] = f"heavy strokes {w:.1f}px -> ~{need:.1f}px (would be {w * fit:.1f}px at the model input; training walls are ~{target:.0f}px)"
    return crop, off, diag


def load_gray(path) -> np.ndarray:
    from PIL import Image, ImageOps

    with Image.open(path) as im:
        if im.width * im.height > 32_000_000:
            raise ValueError("The plan exceeds 32 megapixels. Resize the drawing before importing it.")
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
            bg.alpha_composite(im.convert("RGBA"))
            im = bg
        return np.asarray(im.convert("L"))


def scale_from_width(ann, width_text: str) -> tuple[float | None, str]:
    """metres per pixel from the house's overall width (outside wall to outside wall) as the user
    states it, e.g. "40'", "40ft 6in", "12.2 m". The width is measured on the PREDICTED walls,
    so a missed outer wall makes the scale wrong — the basis is recorded."""
    from ..dimensions import parse_length

    ln = parse_length(width_text)
    if ln.metres is None:
        return None, f"could not read a length with a unit from {width_text!r} (write e.g. 40ft, 40'-6\", 12.2 m)"
    xs = [p[0] for o in ann.objects if o.label == "wall" for p in o.geometry.points]
    if not xs or max(xs) - min(xs) < 10:
        return None, "no walls predicted to measure the width on"
    px = max(xs) - min(xs)
    return ln.metres / px, f"user-stated overall width {width_text} = {ln.metres:.2f} m over {px:.0f} px of predicted walls"


def run(image_path: Path, run_dir: Path, out_dir: Path, *, mpp: float | None = None, width: str | None = None, max_side: int = 2048,
        house_id: str | None = None, adapt: bool = True, log=print) -> dict:
    """Full chain for one image. Writes prediction / normalized plan / house / overlay to out_dir."""
    import json

    import cv2

    from .model import load_checkpoint

    model, ck = load_checkpoint(run_dir / "model.pt")
    cfg = ck["config"]
    gray0 = load_gray(image_path)
    source_size = [int(gray0.shape[1]), int(gray0.shape[0])]
    source_to_prepared = np.eye(3)
    rect = skew = None
    if adapt:  # outputs are then in the straightened sheet's pixels (the overlay shows it)
        gray0, rect = rectify_page(gray0)
        if rect:
            source_to_prepared = np.asarray(rect["sourceToPrepared"]) @ source_to_prepared
        gray0, skew = deskew(gray0)
        if skew:
            source_to_prepared = np.asarray(skew["sourceToPrepared"]) @ source_to_prepared
    gray, (cx, cy), diag = prepare_input(gray0, cfg["inputSize"], adapt=adapt)
    if rect:
        diag["rectified"] = rect
    if adapt and skew:
        diag["deskewed"] = skew
    model_input = gray.copy()
    f = 1.0
    if max(gray.shape) > max_side:
        f = max_side / max(gray.shape)
        gray = cv2.resize(gray, (round(gray.shape[1] * f), round(gray.shape[0] * f)), interpolation=cv2.INTER_AREA)
    p_small = small_probs(model, gray, cfg["inputSize"])
    from ..dedupe import sha256_file

    meta = {"runId": ck.get("runId"), "lineage": ck.get("lineage", {}), "imageName": Path(image_path).name, "imagePath": str(image_path),
            "imageSha256": sha256_file(image_path), "diag": diag, "rect": rect, "cx": int(cx), "cy": int(cy), "f": float(f),
            "sourceSize": source_size, "sourceToPrepared": source_to_prepared.tolist()}
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(image_path).stem
    # Everything after the model, saved so the rest of the chain can be replayed without torch
    # (python -m ghai realplan eval --replay ...). Small: the model output is input-size square.
    np.savez_compressed(out_dir / f"{stem}.replay.npz", p_small=p_small.astype(np.float16), gray0=gray0, model_input=model_input, gray=gray,
                        meta=np.array(json.dumps(meta)))
    return finish(p_small, gray0, model_input, gray, meta, out_dir, stem, mpp=mpp, width=width, house_id=house_id)


def replay(npz_path: Path, out_dir: Path, *, mpp: float | None = None, width: str | None = None, house_id: str | None = None) -> dict:
    """Re-run everything after the model from a saved .replay.npz (no torch, no checkpoint)."""
    import json

    z = np.load(npz_path, allow_pickle=False)
    meta = json.loads(str(z["meta"]))
    stem = Path(npz_path).name[: -len(".replay.npz")]
    return finish(z["p_small"], z["gray0"], z["model_input"], z["gray"], meta, Path(out_dir), stem, mpp=mpp, width=width, house_id=house_id)


def finish(p_small, gray0, model_input, gray, meta: dict, out_dir: Path, stem: str, *, mpp=None, width=None, house_id=None) -> dict:
    import json

    from ..dataset import write_annotation
    from ..normalize import normalize
    from ..schemas import Geometry
    from ..to_house import ConversionError, project_document, to_house, validate_house
    from ..validate import validate_annotation
    from . import viz
    from .extract import extract
    from ..recognition_trace import build_trace, extraction_trace

    out_dir.mkdir(parents=True, exist_ok=True)
    cx, cy, f, diag, rect = meta["cx"], meta["cy"], meta["f"], meta["diag"], meta.get("rect")
    ck = {"runId": meta.get("runId"), "lineage": meta.get("lineage", {})}
    image_path = Path(meta.get("imagePath") or meta["imageName"])
    probs = probs_from_small(p_small, *gray.shape)
    hid = house_id or stem
    work_mpp = (mpp / f) if mpp else None
    trace = extraction_trace()
    ann = extract(probs, house_id=hid, document_id=f"{hid}-L0", image_file=Path(image_path).name, metres_per_pixel=work_mpp,
                  model_meta={"model": "ghai-unet", "runId": ck.get("runId")}, gray=gray, diagnostics=trace)
    # back to the original image's pixels (undo crop + resize)
    if f != 1.0 or cx or cy:
        objs = []
        for o in ann.objects:
            pts = [[round(p[0] / f + cx, 1), round(p[1] / f + cy, 1)] for p in o.geometry.points]
            objs.append(o.model_copy(update={"geometry": Geometry(type=o.geometry.type, points=pts)}))
        ann = ann.model_copy(update={"objects": objs, "metresPerPixel": mpp, "image": ann.image.model_copy(update={"width": gray0.shape[1], "height": gray0.shape[0]})})
    ann = ann.model_copy(update={"image": ann.image.model_copy(update={"sha256": meta["imageSha256"]})})
    scale_note = "user-supplied metres per pixel" if mpp else None
    if not mpp and width:
        mpp, scale_note = scale_from_width(ann, width)
        if mpp:
            ann = ann.model_copy(update={"metresPerPixel": mpp})
        else:
            ann = ann.model_copy(update={"warnings": ann.warnings + [f"scale not set: {scale_note}"]})
    if rect and rect.get("aspectFrom") == "edge lengths":
        ann = ann.model_copy(update={"warnings": ann.warnings + ["photo taken at an angle the sheet's proportions could not be recovered from: "
                                                                 "the house depth may be off — check it against the plan, or photograph the plan square-on"]})
    lin = ck.get("lineage", {})
    ann = ann.model_copy(update={"warnings": ann.warnings + [f"model {ck.get('runId')} (licence class: {lin.get('licenceClass', 'unknown')}) trained on {', '.join(lin.get('datasets', []))}"]})
    write_annotation(ann, out_dir / f"{stem}.prediction.json")
    rep = validate_annotation(ann)
    result = {"image": str(image_path), "run": ck.get("runId"), "inputPreparation": diag, "scale": {"metresPerPixel": mpp, "basis": scale_note},
              "objects": {}, "annotationValid": rep.ok, "files": {"prediction": str(out_dir / f"{stem}.prediction.json")}}
    for o in ann.objects:
        result["objects"][o.label] = result["objects"].get(o.label, 0) + 1
    result["warnings"] = list(ann.warnings)
    plan = normalize([ann], house_id=hid, scale_basis=scale_note if mpp else None)
    (out_dir / f"{stem}.normalized-plan.json").write_text(plan.model_dump_json(by_alias=True, indent=1, exclude_none=True), encoding="utf-8")
    result["files"]["normalizedPlan"] = str(out_dir / f"{stem}.normalized-plan.json")
    result["relationships"] = {}
    for r in plan.relationships:
        result["relationships"][r.type] = result["relationships"].get(r.type, 0) + 1
    h = None
    room_decisions = []
    try:
        h = to_house(plan, room_trace=room_decisions)
        errs = validate_house(h.house)
        xs = [p[0] for w in h.house["walls"] for p in (w["start"], w["end"])]
        zs = [p[1] for w in h.house["walls"] for p in (w["start"], w["end"])]
        th = sorted(w.get("thickness", 0) for w in h.house["walls"])
        result["house"] = {"ok": not errs, "errors": errs, "walls": len(h.house["walls"]), "openings": len(h.house.get("openings", [])), "rooms": len(h.house.get("rooms", [])), "warnings": len(h.warnings),
                           "footprintM": [round(max(xs) - min(xs), 2), round(max(zs) - min(zs), 2)] if xs else None,
                           "wallThicknessMedianM": th[len(th) // 2] if th else None}
        if not errs:
            result["houseModel"] = h.house
            result["reconstructionFrames"] = h.review_frames
            result["houseWarnings"] = h.warnings
            doc = project_document(h.house, f"ai-{stem}", f"AI draft — {stem}")
            (out_dir / f"{stem}.project.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
            result["files"]["project"] = str(out_dir / f"{stem}.project.json")
    except ConversionError as e:
        result["house"] = {"ok": False, "errors": [str(e)]}
    try:
        result["recognitionTrace"] = build_trace(trace, ann, plan, room_decisions, meta=meta, prepared_shape=gray0.shape,
                                                   crop_shape=model_input.shape, reconstructed_count=len(result["houseModel"]["rooms"]) if "houseModel" in result else None)
    except Exception:  # An optional explanation cannot invalidate baseline geometry.
        result["recognitionTraceError"] = "Recognition diagnostics could not be produced. The draft geometry was not changed."
        result["warnings"].append(result["recognitionTraceError"])
    # overlay: original | what the model saw (after preparation) | prediction on the original
    full = predict_full_mask(probs, f, (cx, cy), gray0.shape)
    seen = np.full(gray0.shape, 255, np.uint8)
    seen[cy : cy + model_input.shape[0], cx : cx + model_input.shape[1]] = model_input[: gray0.shape[0] - cy, : gray0.shape[1] - cx]
    pred_rgb = viz.draw_objects(viz.colorize(gray0, full, 0.4), ann, max(1, int(max(gray0.shape) / 800)))
    # Review coordinates use this prepared sheet, including rectification/deskew.
    # Never overlay these coordinates on the untransformed upload.
    viz.save(out_dir / f"{stem}.review-sheet.png", np.repeat(gray0[..., None], 3, 2))
    result["review"] = {"annotation": ann.model_dump(by_alias=True, exclude_none=False),
                        "reconstruction": next(iter(result.get("reconstructionFrames", [])), None),
                        "image": str(out_dir / f"{stem}.review-sheet.png"),
                        "coordinateFrame": "prepared-sheet-pixels", "pipelineVersion": "ghai-review/1"}
    if "recognitionTrace" in result:
        result["review"]["recognitionTrace"] = result["recognitionTrace"]
    sep = np.full((gray0.shape[0], 6, 3), 200, np.uint8)
    viz.save(out_dir / f"{stem}.overlay.png", np.concatenate([np.repeat(gray0[..., None], 3, 2), sep, np.repeat(seen[..., None], 3, 2), sep, pred_rgb], 1))
    result["files"]["overlay"] = str(out_dir / f"{stem}.overlay.png")
    (out_dir / f"{stem}.result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result


def predict_full_mask(probs: np.ndarray, f: float, offset: tuple[int, int], shape) -> np.ndarray:
    import cv2

    cls = probs.argmax(-1).astype(np.uint8)
    if f != 1.0:
        cls = cv2.resize(cls, (round(cls.shape[1] / f), round(cls.shape[0] / f)), interpolation=cv2.INTER_NEAREST)
    out = np.zeros(shape, np.uint8)
    x0, y0 = offset
    h, w = min(cls.shape[0], shape[0] - y0), min(cls.shape[1], shape[1] - x0)
    out[y0 : y0 + h, x0 : x0 + w] = cls[:h, :w]
    return out
