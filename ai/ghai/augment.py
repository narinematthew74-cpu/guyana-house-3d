"""Image augmentations that keep annotations aligned (for training and robustness tests).

Real uploads are not clean exports: they are scans at odd DPI, JPEG screenshots, faded prints,
phone photos taken at an angle in bad light. Every function here takes a greyscale PIL image and,
optionally, its SheetAnnotation, and returns new objects — nothing on disk is modified.

Geometric augmentations (resize, DPI change, rotation, perspective/skew, screenshot padding) move
the annotation points with the same 3×3 transform. metresPerPixel follows uniform scaling; after a
perspective warp it is no longer uniform, so it is set to None (never kept as a wrong number).

Needs Pillow + numpy (+ OpenCV for line weight / perspective).
"""

from __future__ import annotations

import io
import math
import random

from .schemas import SheetAnnotation

WHITE = 255


# --- annotation transforms -----------------------------------------------------------------


def _apply(H, x, y):
    X = H[0][0] * x + H[0][1] * y + H[0][2]
    Y = H[1][0] * x + H[1][1] * y + H[1][2]
    W = H[2][0] * x + H[2][1] * y + H[2][2]
    return X / W, Y / W


def transform_annotation(ann: SheetAnnotation | None, H, size: tuple[int, int], scale: float | None, note: str) -> SheetAnnotation | None:
    """Move every point with homography H. `scale` = uniform scale factor (None if not uniform)."""
    if ann is None:
        return None
    objs = []
    for o in ann.objects:
        pts = o.geometry.points
        if o.geometry.type == "box":
            (x0, y0), (x1, y1) = pts
            corners = [_apply(H, x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
            xs, ys = [c[0] for c in corners], [c[1] for c in corners]
            new = [[round(min(xs), 2), round(min(ys), 2)], [round(max(xs), 2), round(max(ys), 2)]]
        else:
            new = [[round(a, 2) for a in _apply(H, x, y)] for x, y in pts]
        objs.append(o.model_copy(update={"geometry": o.geometry.model_copy(update={"points": new})}))
    mpp = ann.metresPerPixel / scale if (ann.metresPerPixel and scale) else None
    return ann.model_copy(update={"objects": objs, "image": ann.image.model_copy(update={"width": size[0], "height": size[1], "sha256": None}),
                                  "metresPerPixel": mpp, "warnings": [*ann.warnings, f"augmented: {note}"]})


def _scale_H(fx, fy):
    return [[fx, 0, 0], [0, fy, 0], [0, 0, 1]]


# --- geometric -------------------------------------------------------------------------------


def resize(img, ann=None, factor: float = 1.0):
    from PIL import Image

    w, h = img.size
    nw, nh = max(1, round(w * factor)), max(1, round(h * factor))
    out = img.resize((nw, nh), Image.LANCZOS if factor < 1 else Image.BICUBIC)
    fx, fy = nw / w, nh / h
    return out, transform_annotation(ann, _scale_H(fx, fy), out.size, (fx + fy) / 2, f"resize ×{factor:.3f}")


def to_long_side(img, ann=None, long_side: int = 1024):
    return resize(img, ann, long_side / max(img.size))


def change_dpi(img, ann=None, from_dpi: float = 300, to_dpi: float = 150):
    """The same paper scanned at another resolution."""
    return resize(img, ann, to_dpi / from_dpi)


def rotate(img, ann=None, degrees: float = 0.0):
    """Counter-clockwise rotation with the page expanded (white corners), like a crooked scan."""
    w, h = img.size
    out = img.rotate(degrees, resample=3, expand=True, fillcolor=WHITE)
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    # PIL rotates about the centre; expanded canvas re-centres.
    cx, cy, ncx, ncy = w / 2, h / 2, out.size[0] / 2, out.size[1] / 2
    H = [[c, s, ncx - c * cx - s * cy], [-s, c, ncy + s * cx - c * cy], [0, 0, 1]]
    return out, transform_annotation(ann, H, out.size, 1.0, f"rotate {degrees:.1f}°")


def perspective(img, ann=None, strength: float = 0.04, rng: random.Random | None = None):
    """Phone-camera style keystone/skew: each corner moves by up to `strength` × size."""
    import cv2
    import numpy as np
    from PIL import Image

    rng = rng or random.Random(0)
    w, h = img.size
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    jit = lambda s: rng.uniform(-strength, strength) * s  # noqa: E731
    dst = np.float32([[jit(w), jit(h)], [w + jit(w), jit(h)], [w + jit(w), h + jit(h)], [jit(w), h + jit(h)]])
    dst -= dst.min(axis=0)
    size = (int(math.ceil(dst[:, 0].max())), int(math.ceil(dst[:, 1].max())))
    M = cv2.getPerspectiveTransform(src, dst)
    arr = cv2.warpPerspective(np.asarray(img), M, size, flags=cv2.INTER_LINEAR, borderValue=WHITE)
    return Image.fromarray(arr), transform_annotation(ann, M.tolist(), size, None, f"perspective {strength:.3f}")


def screenshot(img, ann=None, pad: int = 60, bar: int = 40, scale: float = 0.8):
    """Page shown inside an app window: grey margins, a toolbar, then downscaled."""
    from PIL import Image, ImageDraw

    w, h = img.size
    canvas = Image.new("L", (w + 2 * pad, h + 2 * pad + bar), 225)
    d = ImageDraw.Draw(canvas)
    d.rectangle([0, 0, canvas.size[0], bar], fill=60)
    for i in range(5):
        d.rectangle([12 + i * 40, 10, 40 + i * 40, bar - 10], fill=170)
    canvas.paste(img, (pad, pad + bar))
    H = [[1, 0, pad], [0, 1, pad + bar], [0, 0, 1]]
    moved = transform_annotation(ann, H, canvas.size, 1.0, "screenshot frame")
    return resize(canvas, moved, scale)


# --- photometric (annotations unchanged) ------------------------------------------------------


def _same(ann, img, note):
    if ann is None:
        return None
    return ann.model_copy(update={"image": ann.image.model_copy(update={"width": img.size[0], "height": img.size[1], "sha256": None}), "warnings": [*ann.warnings, f"augmented: {note}"]})


def jpeg(img, ann=None, quality: int = 40):
    from PIL import Image

    buf = io.BytesIO()
    img.convert("L").save(buf, "JPEG", quality=quality)
    out = Image.open(io.BytesIO(buf.getvalue())).convert("L")
    return out, _same(ann, out, f"jpeg q{quality}")


def blur(img, ann=None, sigma: float = 1.2):
    from PIL import ImageFilter

    out = img.filter(ImageFilter.GaussianBlur(sigma))
    return out, _same(ann, out, f"blur {sigma}")


def noise(img, ann=None, std: float = 10.0, seed: int = 0):
    import numpy as np
    from PIL import Image

    a = np.asarray(img, dtype=np.float32) + np.random.default_rng(seed).normal(0, std, (img.size[1], img.size[0]))
    out = Image.fromarray(np.clip(a, 0, 255).astype("uint8"))
    return out, _same(ann, out, f"noise {std}")


def line_weight(img, ann=None, change: int = 1):
    """Thicker (+) or thinner (−) pen: grey-level erosion/dilation of the ink."""
    from PIL import ImageFilter

    out = img
    for _ in range(abs(change)):
        out = out.filter(ImageFilter.MinFilter(3) if change > 0 else ImageFilter.MaxFilter(3))
    return out, _same(ann, out, f"line weight {change:+d}")


def contrast(img, ann=None, low: int = 40, high: int = 235, gamma: float = 1.0):
    """Map black→low and white→high (and apply gamma): washed-out or dark prints."""
    import numpy as np
    from PIL import Image

    a = (np.asarray(img, dtype=np.float32) / 255.0) ** gamma
    out = Image.fromarray(np.clip(low + a * (high - low), 0, 255).astype("uint8"))
    return out, _same(ann, out, f"contrast {low}-{high} γ{gamma}")


def faded(img, ann=None, amount: float = 0.55, seed: int = 0):
    """An old print or photocopy: ink faded towards the paper, uneven paper tone."""
    import numpy as np
    from PIL import Image

    rng = np.random.default_rng(seed)
    a = np.asarray(img, dtype=np.float32)
    a = 255 - (255 - a) * (1 - amount)
    h, w = a.shape
    low = rng.normal(0, 1, (max(2, h // 64), max(2, w // 64)))
    tone = np.asarray(Image.fromarray(((low - low.min()) / (np.ptp(low) + 1e-6) * 255).astype("uint8")).resize((w, h), Image.BICUBIC), dtype=np.float32) / 255
    a = a - tone * 25
    out = Image.fromarray(np.clip(a, 0, 255).astype("uint8"))
    return out, _same(ann, out, f"faded {amount}")


def shadow(img, ann=None, strength: float = 0.45, seed: int = 0):
    """A soft shadow across part of the page (hand or phone over a print)."""
    import numpy as np
    from PIL import Image

    rng = np.random.default_rng(seed)
    h, w = img.size[1], img.size[0]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ang = rng.uniform(0, 2 * np.pi)
    d = (xx - w / 2) * np.cos(ang) + (yy - h / 2) * np.sin(ang)
    mask = 1 / (1 + np.exp(-d / (0.08 * max(w, h))))
    a = np.asarray(img, dtype=np.float32) * (1 - strength * mask)
    out = Image.fromarray(np.clip(a, 0, 255).astype("uint8"))
    return out, _same(ann, out, f"shadow {strength}")


def phone_capture(img, ann=None, seed: int = 0):
    """A photo of a printed plan: slight perspective and rotation, uneven light, softness, noise, JPEG."""
    rng = random.Random(seed)
    img, ann = perspective(img, ann, strength=0.03, rng=rng)
    img, ann = rotate(img, ann, rng.uniform(-3, 3))
    img, ann = shadow(img, ann, strength=0.35, seed=seed)
    img, ann = blur(img, ann, sigma=0.8)
    img, ann = noise(img, ann, std=6, seed=seed)
    img, ann = jpeg(img, ann, quality=70)
    return img, ann


# --- suites -------------------------------------------------------------------------------------

RESOLUTIONS = (512, 768, 1024, 1536, 2048)


def robustness_suite() -> list[tuple[str, callable]]:
    """Named conditions for robustness evaluation (each: (img, ann) → (img, ann))."""
    s = [(f"long side {n}px", (lambda n: lambda i, a: to_long_side(i, a, n))(n)) for n in RESOLUTIONS]
    s += [
        ("150 dpi scan of a 300 dpi drawing", lambda i, a: change_dpi(i, a, 300, 150)),
        ("JPEG quality 35", lambda i, a: jpeg(i, a, 35)),
        ("blur σ1.5", lambda i, a: blur(i, a, 1.5)),
        ("noise σ12", lambda i, a: noise(i, a, 12)),
        ("thicker lines", lambda i, a: line_weight(i, a, 1)),
        ("thinner lines", lambda i, a: line_weight(i, a, -1)),
        ("low contrast", lambda i, a: contrast(i, a, 90, 225)),
        ("faded print", lambda i, a: faded(i, a, 0.55)),
        ("rotated 4°", lambda i, a: rotate(i, a, 4)),
        ("perspective skew", lambda i, a: perspective(i, a, 0.04)),
        ("shadow", lambda i, a: shadow(i, a, 0.45)),
        ("screenshot", lambda i, a: screenshot(i, a)),
        ("phone photo", lambda i, a: phone_capture(i, a)),
    ]
    return s


def training_augment(img, ann, rng: random.Random):
    """One random mixture used while training: scale jitter plus some of the photometric effects."""
    img, ann = resize(img, ann, rng.uniform(0.85, 1.18))
    for fn, p in ((lambda i, a: blur(i, a, rng.uniform(0.4, 1.3)), 0.35), (lambda i, a: noise(i, a, rng.uniform(3, 12), rng.randrange(1 << 30)), 0.35),
                  (lambda i, a: jpeg(i, a, rng.randrange(35, 90)), 0.35), (lambda i, a: line_weight(i, a, rng.choice([-1, 1])), 0.25),
                  (lambda i, a: contrast(i, a, rng.randrange(0, 80), rng.randrange(200, 256)), 0.3), (lambda i, a: faded(i, a, rng.uniform(0.2, 0.5), rng.randrange(1 << 30)), 0.15)):
        if rng.random() < p:
            img, ann = fn(img, ann)
    return img, ann
