"""Turn examples into model inputs: drawing images from vector data, and class masks.

- ``to_image_frame``: fit a source-frame example into an S×S pixel canvas (y flipped for metric
  sources so north stays up), recording the transform and metres-per-pixel when units are metres.
- ``rasterize_mask``: class mask (SEG_CLASSES) from image-frame objects. The same function serves
  rendered (vector) datasets and real raster drawings, so a "door" pixel means the same thing in
  every dataset: the door OPENING in the wall (not the swing arc).
- ``draw_plan``: a floor-plan drawing of a vector example in one of several drafting styles
  (solid/grey/hatched walls, door leaves and swings, window symbols, room names, dimension
  strings, scan noise). The style is seeded by the example id, so preparing twice gives the same
  pictures.

Needs numpy + opencv (ai/requirements-cv.txt).
"""

from __future__ import annotations

import hashlib
import math

from . import geo
from .example import SEG, Geom, ImageInfo, TrainingExample

ROOM_NAMES = {"living": "LIVING", "kitchen": "KITCHEN", "bedroom": "BEDROOM", "bathroom": "BATH", "toilet": "WC", "storage": "STORE", "dining": "DINING",
              "corridor": "HALL", "laundry": "LAUNDRY", "office": "OFFICE", "garage": "GARAGE", "gallery_veranda": "GALLERY", "other": ""}


def _rng(key: str):
    import numpy as np

    return np.random.default_rng(int(hashlib.sha1(key.encode()).hexdigest()[:12], 16))


def to_image_frame(ex: TrainingExample, size: int = 512, margin: int = 24, flip_y: bool | None = None) -> TrainingExample:
    if ex.frame == "image":
        return ex
    pts = [p for o in ex.objects if o.cls in ("wall", "room", "door", "window", "stair") for p in o.geometry.points]
    if not pts:
        pts = [p for o in ex.objects for p in o.geometry.points]
    if not pts:
        raise ValueError(f"{ex.exampleId}: no geometry")
    x0, y0, x1, y1 = geo.bounds(pts)
    w, h = max(x1 - x0, 1e-9), max(y1 - y0, 1e-9)
    s = (size - 2 * margin) / max(w, h)
    ox, oy = (size - w * s) / 2, (size - h * s) / 2
    flip = (ex.units == "m") if flip_y is None else flip_y

    def T(p):
        return [round((p[0] - x0) * s + ox, 2), round(((y1 - p[1]) if flip else (p[1] - y0)) * s + oy, 2)]

    objs = []
    for o in ex.objects:
        g = o.geometry
        objs.append(o.model_copy(update={"geometry": Geom(kind=g.kind, points=[T(p) for p in g.points], holes=[[T(p) for p in r] for r in g.holes])}))
    md = dict(ex.metadata)
    md["transform"] = {"scale": s, "offset": [ox, oy], "sourceMin": [x0, y0], "sourceMaxY": y1, "flipY": flip, "size": size}
    if md.get("wallDepth") is not None:
        try:
            md["wallDepthPx"] = float(md["wallDepth"]) * s
        except (TypeError, ValueError):
            pass
    return ex.model_copy(update={"frame": "image", "objects": objs, "metadata": md, "metresPerPixel": (1.0 / s) if ex.units == "m" else None,
                                 "image": ImageInfo(file=f"images/{ex.exampleId}.png", width=size, height=size, rendered=True)})


def _poly(points):
    import numpy as np

    return np.round(np.asarray(points, dtype=np.float64)).astype(np.int32).reshape(-1, 1, 2)


def _opening_rect(o, wall_px: float | None):
    """Rectangle (4 pts) of a door/window in image pixels, and its frame (cx,cy,ux,uy,L,T)."""
    pts = o.geometry.points
    if len(pts) < 2:
        return None, None
    wall_px = o.attributes.get("thicknessPx") or wall_px
    cx, cy, ux, uy, L, T = geo.oriented(pts, wall_px)
    T = max(T, wall_px or 0.0, 2.0)
    if o.geometry.kind == "polyline" or T < 1:
        T = max(wall_px or 0.0, L * 0.12, 2.0)
    return geo.rect(cx, cy, ux, uy, L, T), (cx, cy, ux, uy, L, T)


def _rings(o):
    return [_poly(o.geometry.points)] + [_poly(h) for h in o.geometry.holes]


def rasterize_mask(ex: TrainingExample, width: int | None = None, height: int | None = None):
    """cv2.fillPoly with the exterior and holes of one polygon fills by the even-odd rule, so
    holes keep whatever was underneath (rooms inside a wall ring stay rooms)."""
    import cv2
    import numpy as np

    W = width or ex.image.width
    H = height or ex.image.height
    m = np.zeros((H, W), np.uint8)
    wall_px = ex.metadata.get("wallDepthPx")
    for o in ex.rooms:
        cv2.fillPoly(m, _rings(o), SEG["room"])
    for o in ex.walls:
        if o.geometry.kind == "polygon":
            cv2.fillPoly(m, _rings(o), SEG["wall"])
        elif o.geometry.kind == "polyline":
            t = int(round(o.attributes.get("thicknessPx") or wall_px or 3))
            cv2.polylines(m, [_poly(o.geometry.points)], False, SEG["wall"], max(1, t))
    for cls in ("window", "door"):
        for o in ex.of(cls):
            r, _ = _opening_rect(o, wall_px)
            if r is not None:
                cv2.fillPoly(m, [_poly(r)], SEG[cls])
    return m


def _space_side(ex, cx, cy, nx, ny, reach):
    """+1 if the point on the +normal side is inside a room, -1 if the other side is, else +1."""
    def in_room(p):
        return any(geo.in_polygon(p, [r.geometry.points, *r.geometry.holes]) for r in ex.rooms)

    if in_room((cx + nx * reach, cy + ny * reach)):
        return 1
    if in_room((cx - nx * reach, cy - ny * reach)):
        return -1
    return 1


def _fmt_len(m: float, imperial: bool) -> str:
    if imperial:
        inches = round(m / 0.0254)
        return f"{inches // 12}'-{inches % 12}\""
    return f"{m:.2f}" if m < 10 else f"{m:.1f}"


def draw_plan(ex: TrainingExample, style: dict | None = None):
    """Grayscale uint8 drawing of an image-frame example. Returns (image, style)."""
    import cv2
    import numpy as np

    rng = _rng(ex.exampleId)
    W, H = ex.image.width, ex.image.height
    st = {
        "walls": rng.choice(["solid", "solid", "grey", "hatched"]),
        "wallTone": int(rng.integers(0, 60)),
        "roomTint": bool(rng.random() < 0.25),
        "labels": bool(rng.random() < 0.65),
        "dimensions": bool(rng.random() < 0.4 and ex.metresPerPixel),
        "imperial": bool(rng.random() < 0.5),
        "noise": float(rng.choice([0, 0, 0, 3, 6])),
        "blur": bool(rng.random() < 0.25),
        "line": int(rng.integers(1, 3)),
    }
    if style:
        st.update(style)
    img = np.full((H, W), 255, np.uint8)
    wall_px = ex.metadata.get("wallDepthPx")
    if st["roomTint"]:
        for o in ex.rooms:
            cv2.fillPoly(img, _rings(o), int(rng.integers(232, 248)))
    wall_mask = np.zeros((H, W), np.uint8)
    for o in ex.walls:
        if o.geometry.kind == "polygon":
            one = np.zeros_like(wall_mask)
            cv2.fillPoly(one, _rings(o), 1)
            wall_mask |= one
        else:
            cv2.polylines(wall_mask, [_poly(o.geometry.points)], False, 1, max(1, int(round(wall_px or 3))))
    tone = st["wallTone"] if st["walls"] == "solid" else int(rng.integers(90, 150))
    if st["walls"] in ("solid", "grey"):
        img[wall_mask == 1] = tone
    else:  # hatched: outline + diagonal hatch
        hatch = np.full((H, W), 255, np.uint8)
        for k in range(-H, W, 5):
            cv2.line(hatch, (k, 0), (k + H, H), 60, 1)
        img[wall_mask == 1] = hatch[wall_mask == 1]
        cs, _ = cv2.findContours(wall_mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(img, cs, -1, 0, st["line"])
    ink = 0
    for o in ex.windows:
        r, f = _opening_rect(o, wall_px)
        if r is None:
            continue
        cv2.fillPoly(img, [_poly(r)], 255)
        cv2.polylines(img, [_poly(r)], True, ink, 1)
        cx, cy, ux, uy, L, T = f
        cv2.line(img, (int(round(cx - ux * L / 2)), int(round(cy - uy * L / 2))), (int(round(cx + ux * L / 2)), int(round(cy + uy * L / 2))), ink, 1)
    for o in ex.doors:
        r, f = _opening_rect(o, wall_px)
        if r is None:
            continue
        cv2.fillPoly(img, [_poly(r)], 255)
        cx, cy, ux, uy, L, T = f
        nx, ny = -uy, ux
        side = _space_side(ex, cx, cy, nx, ny, max(T, 2) * 1.5)
        hinge_end = 1 if rng.random() < 0.5 else -1
        hx, hy = cx + hinge_end * ux * L / 2 + side * nx * T / 2, cy + hinge_end * uy * L / 2 + side * ny * T / 2
        lx, ly = hx + side * nx * L, hy + side * ny * L
        cv2.line(img, (int(round(hx)), int(round(hy))), (int(round(lx)), int(round(ly))), ink, st["line"])
        a_leaf = math.degrees(math.atan2(ly - hy, lx - hx))
        a_close = math.degrees(math.atan2(-hinge_end * uy, -hinge_end * ux))
        d = (a_close - a_leaf + 540) % 360 - 180
        cv2.ellipse(img, (int(round(hx)), int(round(hy))), (int(round(L)), int(round(L))), 0, a_leaf, a_leaf + d, ink, 1)
    for o in ex.stairs:
        pts = o.geometry.points
        cv2.polylines(img, [_poly(pts)], True, ink, 1)
        cx, cy, ux, uy, L, T = geo.oriented(pts)
        step = max(3.0, L / 12)
        k = -L / 2 + step
        while k < L / 2:
            px, py = cx + ux * k, cy + uy * k
            cv2.line(img, (int(px - uy * T / 2), int(py + ux * T / 2)), (int(px + uy * T / 2), int(py - ux * T / 2)), ink, 1)
            k += step
    if st["labels"]:
        for o in ex.rooms:
            name = ROOM_NAMES.get(o.attributes.get("roomType", "other"), "") or str(o.attributes.get("name", "")).upper()
            if not name:
                continue
            x0, y0, x1, y1 = geo.bounds(o.geometry.points)
            cx, cy = geo.centroid(o.geometry.points)
            fs = max(0.25, min(0.5, (x1 - x0) / (len(name) * 22)))
            (tw, th), _ = cv2.getTextSize(name, cv2.FONT_HERSHEY_SIMPLEX, fs, 1)
            if tw < (x1 - x0) * 0.9 and th < (y1 - y0) * 0.5:
                cv2.putText(img, name, (int(cx - tw / 2), int(cy + th / 2)), cv2.FONT_HERSHEY_SIMPLEX, fs, ink, 1, cv2.LINE_AA)
    if st["dimensions"]:
        pts = [p for o in ex.walls for p in o.geometry.points]
        if pts:
            x0, y0, x1, y1 = geo.bounds(pts)
            mpp = ex.metresPerPixel
            yd = int(max(4, y0 - 12))
            cv2.line(img, (int(x0), yd), (int(x1), yd), ink, 1)
            for x in (x0, x1):
                cv2.line(img, (int(x), yd - 4), (int(x), yd + 4), ink, 1)
            t = _fmt_len((x1 - x0) * mpp, st["imperial"])
            (tw, th), _ = cv2.getTextSize(t, cv2.FONT_HERSHEY_SIMPLEX, 0.35, 1)
            cv2.putText(img, t, (int((x0 + x1) / 2 - tw / 2), max(th + 1, yd - 3)), cv2.FONT_HERSHEY_SIMPLEX, 0.35, ink, 1, cv2.LINE_AA)
    if st["blur"]:
        img = cv2.GaussianBlur(img, (3, 3), 0.8)
    if st["noise"]:
        img = np.clip(img.astype(np.float32) + rng.normal(0, st["noise"], img.shape), 0, 255).astype(np.uint8)
    return img, {k: (v.item() if hasattr(v, "item") else v) for k, v in st.items()}


def scale_example(ex: TrainingExample, fx: float, fy: float, width: int, height: int, file: str) -> TrainingExample:
    """Image-frame example resized (raster datasets scaled to the prepared size)."""
    objs = []
    for o in ex.objects:
        g = o.geometry
        objs.append(o.model_copy(update={"geometry": Geom(kind=g.kind, points=[[p[0] * fx, p[1] * fy] for p in g.points], holes=[[[p[0] * fx, p[1] * fy] for p in r] for r in g.holes])}))
    md = dict(ex.metadata)
    if md.get("wallDepthPx"):
        md["wallDepthPx"] = md["wallDepthPx"] * (fx + fy) / 2
    md["resized"] = {"fx": fx, "fy": fy}
    mpp = ex.metresPerPixel / ((fx + fy) / 2) if ex.metresPerPixel else None
    return ex.model_copy(update={"objects": objs, "metadata": md, "metresPerPixel": mpp,
                                 "image": ImageInfo(file=file, width=width, height=height, rendered=ex.image.rendered if ex.image else False)})
