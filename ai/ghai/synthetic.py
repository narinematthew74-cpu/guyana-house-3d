"""Synthetic floor plans — for testing the PIPELINE, never as a substitute for real plans.

Generates simple rectilinear single-storey plans (rectangles and L-shapes, rooms by
recursive splitting, doors, windows, room names, dimensions), renders them to a raster
image, and writes the exact ground-truth annotation. Every item is marked
sourceType="synthetic". Needs numpy + Pillow.

Real plans differ in almost every way (line weights, hatching, furniture, scans, hand
drawing, text styles); a model that does well here has NOT learned to read real plans.
"""

from __future__ import annotations

import hashlib
import io
import math
import random
from dataclasses import dataclass, field

from .schemas import AnnotationObject, Geometry, ImageRef, SheetAnnotation
from .taxonomy import load_taxonomy

ROOM_NAMES = [("BEDROOM", "bedroom"), ("BEDROOM", "bedroom"), ("BATH", "bathroom"), ("KITCHEN", "kitchen"), ("LIVING", "living"), ("DINING", "dining"), ("GALLERY", "gallery_veranda"), ("STORE", "storage"), ("LAUNDRY", "laundry"), ("OFFICE", "office")]


@dataclass
class Rect:
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def w(self):
        return self.x1 - self.x0

    @property
    def h(self):
        return self.y1 - self.y0


@dataclass
class SynthPlan:
    rooms: list[tuple[Rect, str, str]]
    walls: list[dict]  # {a, b, exterior, t} in metres (axis aligned)
    doors: list[dict]  # {wall index, u (centre along wall), width, swing side}
    windows: list[dict]
    footprint: list[Rect]
    extras: dict = field(default_factory=dict)


def _split(r: Rect, rng: random.Random, min_side: float, out: list[Rect], depth=0):
    can_v = r.w >= 2 * min_side
    can_h = r.h >= 2 * min_side
    if (not can_v and not can_h) or (depth >= 2 and rng.random() < 0.35) or len(out) > 8:
        out.append(r)
        return
    vertical = can_v and (not can_h or r.w >= r.h or rng.random() < 0.3)
    if vertical:
        x = round(rng.uniform(r.x0 + min_side, r.x1 - min_side) * 2) / 2
        _split(Rect(r.x0, r.y0, x, r.y1), rng, min_side, out, depth + 1)
        _split(Rect(x, r.y0, r.x1, r.y1), rng, min_side, out, depth + 1)
    else:
        y = round(rng.uniform(r.y0 + min_side, r.y1 - min_side) * 2) / 2
        _split(Rect(r.x0, r.y0, r.x1, y), rng, min_side, out, depth + 1)
        _split(Rect(r.x0, y, r.x1, r.y1), rng, min_side, out, depth + 1)


def _segments_of(rects: list[Rect]) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """All room edges merged into maximal axis-aligned wall segments."""
    horiz: dict[float, list[tuple[float, float]]] = {}
    vert: dict[float, list[tuple[float, float]]] = {}
    for r in rects:
        horiz.setdefault(r.y0, []).append((r.x0, r.x1))
        horiz.setdefault(r.y1, []).append((r.x0, r.x1))
        vert.setdefault(r.x0, []).append((r.y0, r.y1))
        vert.setdefault(r.x1, []).append((r.y0, r.y1))

    def merge(spans):
        spans = sorted(spans)
        out = [list(spans[0])]
        for a, b in spans[1:]:
            if a <= out[-1][1] + 1e-9:
                out[-1][1] = max(out[-1][1], b)
            else:
                out.append([a, b])
        return out

    segs = []
    for y, spans in horiz.items():
        segs += [((a, y), (b, y)) for a, b in merge(spans)]
    for x, spans in vert.items():
        segs += [((x, a), (x, b)) for a, b in merge(spans)]
    return segs


def _on_boundary(seg, footprint: list[Rect]) -> bool:
    """Is the segment's midpoint on the footprint outline (only one side inside)?"""
    (x0, y0), (x1, y1) = seg
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    nx, ny = (0.0, 0.05) if y0 == y1 else (0.05, 0.0)

    def inside(px, py):
        return any(r.x0 < px < r.x1 and r.y0 < py < r.y1 for r in footprint)

    return inside(mx + nx, my + ny) != inside(mx - nx, my - ny)


def make_plan(seed: int) -> SynthPlan:
    rng = random.Random(seed)
    W = round(rng.uniform(8, 14) * 2) / 2
    D = round(rng.uniform(7, 11) * 2) / 2
    footprint = [Rect(0, 0, W, D)]
    if rng.random() < 0.45:  # L-shape: a wing on one side
        ww = round(rng.uniform(3, W * 0.6) * 2) / 2
        wd = round(rng.uniform(2.5, 4.5) * 2) / 2
        x0 = 0 if rng.random() < 0.5 else W - ww
        footprint.append(Rect(x0, D, x0 + ww, D + wd))
    rects: list[Rect] = []
    for f in footprint:
        _split(f, rng, 2.5, rects)
    names = ROOM_NAMES[:]
    rng.shuffle(names)
    rooms = [(r, *names[i % len(names)]) for i, r in enumerate(rects)]
    segs = _segments_of(rects)
    walls = []
    for s in segs:
        ext = _on_boundary(s, footprint)
        walls.append({"a": s[0], "b": s[1], "exterior": ext, "t": 0.2 if ext else 0.12})
    doors, windows = [], []
    used: dict[int, list[tuple[float, float]]] = {}

    def free(i, u, w):
        return all(abs(u - c) > (w + cw) / 2 + 0.3 for c, cw in used.get(i, []))

    # A door on every interior wall segment long enough; the front door on the top exterior wall.
    for i, w in enumerate(walls):
        L = math.dist(w["a"], w["b"])
        if not w["exterior"] and L >= 1.4:
            u = rng.uniform(0.6, L - 0.6)
            doors.append({"wall": i, "u": u, "width": 0.8, "side": rng.choice([1, -1])})
            used.setdefault(i, []).append((u, 0.8))
    top = [i for i, w in enumerate(walls) if w["exterior"] and w["a"][1] == 0 and w["b"][1] == 0]
    if top:
        i = max(top, key=lambda k: math.dist(walls[k]["a"], walls[k]["b"]))
        L = math.dist(walls[i]["a"], walls[i]["b"])
        u = rng.uniform(1.0, L - 1.0)
        doors.append({"wall": i, "u": u, "width": 0.9, "side": 1})
        used.setdefault(i, []).append((u, 0.9))
    for i, w in enumerate(walls):
        L = math.dist(w["a"], w["b"])
        if w["exterior"] and L >= 2.4:
            for _ in range(2 if L > 6 else 1):
                width = rng.choice([1.0, 1.2, 1.5])
                u = rng.uniform(width / 2 + 0.4, L - width / 2 - 0.4)
                if free(i, u, width):
                    windows.append({"wall": i, "u": u, "width": width})
                    used.setdefault(i, []).append((u, width))
    return SynthPlan(rooms=rooms, walls=walls, doors=doors, windows=windows, footprint=footprint)


def _dir(w):
    (x0, y0), (x1, y1) = w["a"], w["b"]
    L = math.dist(w["a"], w["b"])
    return (x1 - x0) / L, (y1 - y0) / L, L


def render(plan: SynthPlan, seed: int, px_per_m: float = 40.0, margin_px: int = 90, style: int | None = None):
    """Render to a greyscale PIL image and return (image, annotation objects, metres-per-pixel)."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    rng = random.Random(seed * 7 + 1)
    style = rng.randint(0, 2) if style is None else style
    xs = [c for r in plan.footprint for c in (r.x0, r.x1)]
    ys = [c for r in plan.footprint for c in (r.y0, r.y1)]
    Wm, Hm = max(xs), max(ys)
    Wpx, Hpx = int(Wm * px_per_m + 2 * margin_px), int(Hm * px_per_m + 2 * margin_px)
    img = Image.new("L", (Wpx, Hpx), 255)
    d = ImageDraw.Draw(img)
    P = lambda x, y: (margin_px + x * px_per_m, margin_px + y * px_per_m)  # noqa: E731
    font = ImageFont.load_default()
    wall_fill = 0 if style != 1 else 70  # style 1 = grey hatched-look walls
    objs: list[AnnotationObject] = []
    n = 0

    def add(label, gtype, pts, **attrs):
        nonlocal n
        n += 1
        objs.append(AnnotationObject(id=f"{label}-{n}", label=label, geometry=Geometry(type=gtype, points=[[round(x, 2), round(y, 2)] for x, y in pts]), attributes=attrs))

    # Walls (full length, extended at the ends so corners close).
    for w in plan.walls:
        ux, uy, L = _dir(w)
        t = w["t"]
        nx, ny = -uy, ux
        a = (w["a"][0] - ux * t / 2, w["a"][1] - uy * t / 2)
        b = (w["b"][0] + ux * t / 2, w["b"][1] + uy * t / 2)
        ring = [(a[0] + nx * t / 2, a[1] + ny * t / 2), (b[0] + nx * t / 2, b[1] + ny * t / 2), (b[0] - nx * t / 2, b[1] - ny * t / 2), (a[0] - nx * t / 2, a[1] - ny * t / 2)]
        pr = [P(*p) for p in ring]
        d.polygon(pr, fill=wall_fill)
        if style == 1:
            d.polygon(pr, outline=0)
        add("wall", "polygon", pr, wallType="exterior" if w["exterior"] else "interior", thickness_mm=round(t * 1000))

    def cut(w, u, width):
        ux, uy, L = _dir(w)
        nx, ny = -uy, ux
        t = w["t"] + 0.02
        c = (w["a"][0] + ux * u, w["a"][1] + uy * u)
        a = (c[0] - ux * width / 2, c[1] - uy * width / 2)
        b = (c[0] + ux * width / 2, c[1] + uy * width / 2)
        ring = [(a[0] + nx * t / 2, a[1] + ny * t / 2), (b[0] + nx * t / 2, b[1] + ny * t / 2), (b[0] - nx * t / 2, b[1] - ny * t / 2), (a[0] - nx * t / 2, a[1] - ny * t / 2)]
        d.polygon([P(*p) for p in ring], fill=255)
        return a, b, (nx, ny), c

    for dr in plan.doors:
        w = plan.walls[dr["wall"]]
        a, b, (nx, ny), c = cut(w, dr["u"], dr["width"])
        s = dr["side"]
        leaf_end = (a[0] + nx * s * dr["width"], a[1] + ny * s * dr["width"])
        d.line([P(*a), P(*leaf_end)], fill=0, width=2)
        # Quarter arc from the leaf end to the far jamb.
        pts = []
        ux, uy, _ = _dir(w)
        for k in range(17):
            ang = (math.pi / 2) * k / 16
            v = (math.cos(ang) * ux + math.sin(ang) * nx * s, math.cos(ang) * uy + math.sin(ang) * ny * s)
            pts.append(P(a[0] + v[0] * dr["width"], a[1] + v[1] * dr["width"]))
        d.line(pts, fill=0, width=1)
        corners = [P(*a), P(*b), P(*leaf_end), P(b[0] + nx * s * dr["width"], b[1] + ny * s * dr["width"])]
        ext_t = w["t"] / 2
        corners += [P(a[0] - nx * s * ext_t, a[1] - ny * s * ext_t), P(b[0] - nx * s * ext_t, b[1] - ny * s * ext_t)]
        xs_, ys_ = [p[0] for p in corners], [p[1] for p in corners]
        add("door", "box", [(min(xs_), min(ys_)), (max(xs_), max(ys_))], doorType="single_swing", swingDirection="unknown", side="exterior" if w["exterior"] else "interior")
    for wi in plan.windows:
        w = plan.walls[wi["wall"]]
        a, b, (nx, ny), c = cut(w, wi["u"], wi["width"])
        t = w["t"] / 2
        for k in (-1, 0, 1):
            off = k * t * 0.75
            d.line([P(a[0] + nx * off, a[1] + ny * off), P(b[0] + nx * off, b[1] + ny * off)], fill=0, width=1)
        for e in (a, b):
            d.line([P(e[0] + nx * t, e[1] + ny * t), P(e[0] - nx * t, e[1] - ny * t)], fill=0, width=1)
        corners = [P(a[0] + nx * t, a[1] + ny * t), P(b[0] - nx * t, b[1] - ny * t), P(a[0] - nx * t, a[1] - ny * t), P(b[0] + nx * t, b[1] + ny * t)]
        xs_, ys_ = [p[0] for p in corners], [p[1] for p in corners]
        add("window", "box", [(min(xs_), min(ys_)), (max(xs_), max(ys_))], windowType="sliding", width_mm=round(wi["width"] * 1000))

    # Rooms (inner faces) and their labels.
    for r, label, rtype in plan.rooms:
        inset = 0.1
        ring = [P(r.x0 + inset, r.y0 + inset), P(r.x1 - inset, r.y0 + inset), P(r.x1 - inset, r.y1 - inset), P(r.x0 + inset, r.y1 - inset)]
        add("room", "polygon", ring, name=label.title(), roomType=rtype)
        cx, cy = P((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
        tw = d.textlength(label, font=font)
        d.text((cx - tw / 2, cy - 5), label, fill=0, font=font)
        add("room_label", "box", [(cx - tw / 2 - 2, cy - 7), (cx + tw / 2 + 2, cy + 7)], name=label.title())

    # Overall dimensions (top and left), in millimetres like most local drawings.
    y = margin_px - 45
    x0p, x1p = P(0, 0)[0], P(Wm, 0)[0]
    d.line([(x0p, y), (x1p, y)], fill=0, width=1)
    for xx in (x0p, x1p):
        d.line([(xx, y - 6), (xx, y + 6)], fill=0, width=1)
    txt = f"{round(Wm * 1000)}"
    d.text(((x0p + x1p) / 2 - d.textlength(txt, font=font) / 2, y - 14), txt, fill=0, font=font)
    add("dimension", "polyline", [(x0p, y), (x1p, y)], value_text=txt, value=float(round(Wm * 1000)), unit="mm")
    x = margin_px - 45
    y0p, y1p = P(0, 0)[1], P(0, Hm)[1]
    d.line([(x, y0p), (x, y1p)], fill=0, width=1)
    for yy in (y0p, y1p):
        d.line([(x - 6, yy), (x + 6, yy)], fill=0, width=1)
    txt = f"{round(Hm * 1000)}"
    d.text((x - 36, (y0p + y1p) / 2 - 5), txt, fill=0, font=font)
    add("dimension", "polyline", [(x, y0p), (x, y1p)], value_text=txt, value=float(round(Hm * 1000)), unit="mm")
    title = "GROUND FLOOR PLAN"
    tx, ty = margin_px, Hpx - 30
    d.text((tx, ty), title, fill=0, font=font)
    add("drawing_title", "box", [(tx - 2, ty - 2), (tx + d.textlength(title, font=font) + 2, ty + 12)], title=title.title(), sheetKind="floor_plan")

    if style == 2:  # a little blur + noise, like a scan
        img = img.filter(ImageFilter.GaussianBlur(0.8))
        import numpy as np

        arr = np.asarray(img, dtype=np.int16)
        arr = arr + np.random.default_rng(seed).normal(0, 6, arr.shape).astype(np.int16)
        img = Image.fromarray(np.clip(arr, 0, 255).astype("uint8"))
    return img, objs, 1.0 / px_per_m


def synthetic_sheet(seed: int, px_per_m: float = 40.0, style: int | None = None) -> tuple["object", SheetAnnotation, bytes]:
    """(PIL image, ground-truth annotation, PNG bytes) for one synthetic plan."""
    plan = make_plan(seed)
    img, objs, mpp = render(plan, seed, px_per_m=px_per_m, style=style)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    png = buf.getvalue()
    sha = hashlib.sha256(png).hexdigest()
    house_id = f"synth-{seed:04d}"
    ann = SheetAnnotation(
        houseId=house_id,
        documentId=f"{house_id}-L0",
        sheetKind="floor_plan",
        level="L0",
        image=ImageRef(file=f"raw/{house_id}/{house_id}-L0.png", width=img.width, height=img.height, sha256=sha),
        taxonomyVersion=load_taxonomy().version,
        producedBy={"kind": "human", "name": "synthetic-generator", "tool": "ghai.synthetic", "note": "exact ground truth from the generator"},
        objects=objs,
        metresPerPixel=mpp,
    )
    return img, ann, png


SYNTHETIC_SOURCE = {
    "sourceId": "SRC-0000", "sourceType": "synthetic", "name": "ghai.synthetic generator", "owner": "GuyanaHouse 3D project",
    "permissionStatus": "not_needed_synthetic", "license": "Own work (generated)", "commercialUseAllowed": True, "trainingUseAllowed": True,
    "redistributionAllowed": True, "scope": "Generated plans for pipeline testing and pre-training. Not real buildings.",
}


def register_synthetic(reg, seed: int, px_per_m: float = 40.0):
    """Generate one synthetic house into the SYNTHETIC registry (SYN-… ids), with its exact ground
    truth as an accepted annotation. Never used for the real-plan counts or real-world metrics."""
    import os
    import stat

    from .dataset import house_dir, write_annotation
    from .quality import annotation_quality
    from .registry import now
    from .schemas import AnnotationInfo, HousePlan, Source, house_checksum

    if not reg.synthetic:
        raise ValueError("synthetic plans go into the synthetic registry only")
    if not (reg.sources_dir / "SRC-0000.json").exists():
        reg.save_source(Source.model_validate(SYNTHETIC_SOURCE))
    img, ann, png = synthetic_sheet(seed, px_per_m=px_per_m)
    hid = reg.claim_house_id()
    did = f"{hid}-D01"
    hd = house_dir(reg.root, hid)
    (hd / "source").mkdir(parents=True, exist_ok=True)
    src = hd / "source" / f"{did}.png"
    src.write_bytes(png)
    os.chmod(src, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
    ann = ann.model_copy(update={"houseId": hid, "documentId": did, "image": ann.image.model_copy(update={"file": src.name})})
    ap = hd / "annotations" / f"{did}.ghx.json"
    write_annotation(ann, ap)
    t = now()
    sha = ann.image.sha256
    try:
        from .dedupe import perceptual_hashes

        ph = perceptual_hashes(img)
    except ImportError:
        ph = None
    rec = {
        "houseId": hid, "sourceId": "SRC-0000", "sourceType": "synthetic", "sourceOwner": "GuyanaHouse 3D project", "sourceReference": f"seed-{seed}",
        "permissionStatus": "not_needed_synthetic", "permissionVerified": True, "license": "Own work (generated)", "commercialUseAllowed": True,
        "trainingUseAllowed": True, "redistributionAllowed": True, "acquisitionDate": t[:10], "country": "unknown", "region": "unknown",
        "buildingType": "detached_house", "storeys": 1, "drawingStyle": ["synthetic"],
        "documents": [{"documentId": did, "kind": "floor_plan", "level": "L0", "originalFilename": f"synth-{seed:04d}.png", "sourceFile": src.relative_to(reg.root).as_posix(),
                       "fileType": "png", "sha256": sha, "bytes": len(png), "widthPx": img.width, "heightPx": img.height, "perceptualHash": ph,
                       "scale": {"metresPerPixel": ann.metresPerPixel, "status": "known", "basis": "synthetic"},
                       "redaction": {"status": "not_applicable"}, "annotationFile": ap.relative_to(reg.root).as_posix(),
                       "annotationSha256": hashlib.sha256(ap.read_bytes()).hexdigest(), "quality": {"status": "pass", "checkedAt": t},
                       "duplicate": {"status": "unique", "checkedAt": t, "method": "generated"}}],
        "documentCount": 1, "documentTypes": ["floor_plan"], "checksum": house_checksum([sha]), "intakeStatus": "ready_for_annotation",
        "notes": "Synthetic: generated drawing with exact labels. Not a real building.", "createdAt": t, "updatedAt": t,
    }
    h = HousePlan.model_validate(rec)
    q = annotation_quality(reg.root, h)
    info = AnnotationInfo.model_validate({"status": "accepted", "taxonomyVersion": ann.taxonomyVersion, "annotators": ["synthetic-generator"], "quality": q.model_dump(),
                                          "history": [{"status": "accepted", "at": t, "by": "synthetic-generator", "note": "exact ground truth by construction"}]})
    h = h.model_copy(update={"annotation": info})
    return reg.save_house(h, touch=False)
