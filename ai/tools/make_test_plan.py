"""Draw a realistic test floor plan (own work: no third-party rights) with known ground truth,
plus "scan" and "phone photo" versions of it, for trying the AI import end to end.

    python tools/make_test_plan.py OUT_DIR

The house: a 36 ft × 30 ft single-storey bungalow (3 bedrooms, bath, corridor, living/dining,
kitchen, enclosed gallery), drawn the way CAD prints usually look and NOT like the training
data: hollow double-line walls with hatching, door swings, three-line window symbols, room
names with sizes, dimension strings in feet-inches, furniture and a title block.
Ground truth (width, counts, rooms) is written to OUT_DIR/test-plan-truth.json.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

PX = 50  # pixels per foot (1/4" = 1'-0" at 200 dpi)
OX, OY = 330, 300  # where the house's top-left outside corner sits
EXT, INT = 0.5, 0.35  # wall thickness, ft
W_FT, D_FT = 36.0, 30.0
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def P(x, y):
    return (OX + x * PX, OY + y * PX)


def font(size, bold=False):
    try:
        return ImageFont.truetype(FONT_B if bold else FONT, size)
    except OSError:
        return ImageFont.load_default()


# walls as rectangles in feet: (x0, y0, x1, y1)
e = EXT
i2 = INT / 2
WALLS = [
    (0, 0, W_FT, e), (0, D_FT - e, W_FT, D_FT), (0, 0, e, D_FT), (W_FT - e, 0, W_FT, D_FT),  # exterior
    (13 - i2, e, 13 + i2, 12),            # bed1 | bath/corridor
    (19 - i2, e, 19 + i2, 12),            # bath/corridor | bed2
    (13, 8 - i2, 19, 8 + i2),             # bath | corridor
    (e, 12 - i2, 13, 12 + i2),            # bed1 | living
    (19, 12 - i2, W_FT - e, 12 + i2),     # bed2 | kitchen
    (20 - i2, 12, 20 + i2, D_FT - e),     # living | kitchen/gallery
    (20, 22 - i2, W_FT - e, 22 + i2),     # kitchen | gallery
]
# openings: (kind, wall-axis 'h'|'v', fixed coord, a, b, swing side +1/-1 (door), hinge at a/b)
DOORS = [
    ("front", "h", D_FT - e / 2, 6, 9, -1, "a"),
    ("bed1", "v", 13, 9, 11.5, -1, "b"),
    ("bath", "h", 8, 14.5, 17, -1, "a"),
    ("bed2", "v", 19, 9, 11.5, 1, "b"),
    ("kitchen", "v", 20, 14, 17, 1, "a"),
    ("gallery", "v", 20, 24, 27, 1, "a"),
    ("gallery-out", "h", D_FT - e / 2, 30, 33, -1, "b"),
]
OPENINGS = [("corridor-living", "h", 12, 13.2, 18.8)]  # open doorway, no door
WINDOWS = [
    ("v", e / 2, 3, 7), ("h", e / 2, 3, 7),          # bed1
    ("h", e / 2, 14.5, 17.5),                         # bath
    ("h", e / 2, 24, 30), ("v", W_FT - e / 2, 3, 8),  # bed2
    ("v", e / 2, 17, 23),                             # living
    ("v", W_FT - e / 2, 14, 18),                      # kitchen
    ("h", D_FT - e / 2, 23, 28), ("v", W_FT - e / 2, 24, 28),  # gallery
]
ROOMS = [
    ("BEDROOM 1", 6.5, 6, "12'-6\" x 11'-6\""),
    ("BATH", 16, 4, "6' x 7'-6\""),
    ("BEDROOM 2", 27.5, 6, "16'-6\" x 11'-6\""),
    ("LIVING / DINING", 10, 21, "19'-6\" x 17'-6\""),
    ("KITCHEN", 28, 17, "15'-6\" x 9'-6\""),
    ("GALLERY", 28, 26, "15'-6\" x 7'-6\""),
    ("HALL", 16, 10.2, ""),
]


def wall_mask(size):
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    for x0, y0, x1, y1 in WALLS:
        d.rectangle([P(x0, y0), P(x1, y1)], fill=255)
    return m, d


def cut(d, axis, c, a, b, thick):
    if axis == "h":
        d.rectangle([P(a, c - thick / 2 - 0.05), P(b, c + thick / 2 + 0.05)], fill=0)
    else:
        d.rectangle([P(c - thick / 2 - 0.05, a), P(c + thick / 2 + 0.05, b)], fill=0)


def thickness_at(axis, c):
    return EXT if (axis == "h" and c in (e / 2, D_FT - e / 2)) or (axis == "v" and c in (e / 2, W_FT - e / 2)) else INT


def draw(out: Path) -> Path:
    size = (OX * 2 + int(W_FT * PX) + 40, OY * 2 + int(D_FT * PX) + 160)
    img = Image.new("L", size, 255)
    m, md = wall_mask(size)
    for _, axis, c, a, b, *_ in DOORS:
        cut(md, axis, c, a, b, thickness_at(axis, c))
    for _, axis, c, a, b in OPENINGS:
        cut(md, axis, c, a, b, INT)
    for axis, c, a, b in WINDOWS:
        cut(md, axis, c, a, b, EXT)
    # hatched wall fill + outline (double-line walls)
    hatch = Image.new("L", size, 255)
    hd = ImageDraw.Draw(hatch)
    for k in range(-size[1], size[0], 12):
        hd.line([(k, 0), (k + size[1], size[1])], fill=150, width=1)
    img.paste(hatch, mask=m)
    edges = m.filter(ImageFilter.FIND_EDGES).point(lambda v: 255 if v > 0 else 0)
    edges = edges.filter(ImageFilter.MaxFilter(3))
    img.paste(0, mask=edges)
    d = ImageDraw.Draw(img)
    # windows: frame + glass lines
    for axis, c, a, b in WINDOWS:
        t = EXT
        if axis == "h":
            d.rectangle([P(a, c - t / 2), P(b, c + t / 2)], outline=0, width=2)
            for f in (-0.08, 0.08):
                d.line([P(a, c + f), P(b, c + f)], fill=0, width=1)
        else:
            d.rectangle([P(c - t / 2, a), P(c + t / 2, b)], outline=0, width=2)
            for f in (-0.08, 0.08):
                d.line([P(c + f, a), P(c + f, b)], fill=0, width=1)
    # doors: leaf + swing arc
    for _, axis, c, a, b, side, hinge in DOORS:
        L = b - a
        t = thickness_at(axis, c)
        if axis == "h":
            hx = a if hinge == "a" else b
            hy = c + side * t / 2
            lx, ly = hx, hy + side * L
            d.line([P(hx, hy), P(lx, ly)], fill=0, width=3)
            other = b if hinge == "a" else a
            r = L * PX
            cx, cy = P(hx, hy)
            a0 = math.degrees(math.atan2(side, 0))
            a1 = 0 if other > hx else 180
            lo, hi = sorted([a0, a1]) if abs(a0 - a1) <= 180 else (max(a0, a1), min(a0, a1) + 360)
            d.arc([cx - r, cy - r, cx + r, cy + r], lo, hi, fill=0, width=1)
        else:
            hy = a if hinge == "a" else b
            hx = c + side * t / 2
            lx, ly = hx + side * L, hy
            d.line([P(hx, hy), P(lx, ly)], fill=0, width=3)
            other = b if hinge == "a" else a
            r = L * PX
            cx, cy = P(hx, hy)
            a0 = 0 if side > 0 else 180
            a1 = 90 if other > hy else 270
            lo, hi = sorted([a0, a1])
            if hi - lo > 180:
                lo, hi = hi, lo + 360
            d.arc([cx - r, cy - r, cx + r, cy + r], lo, hi, fill=0, width=1)
    # furniture (thin, grey)
    g = 110
    d.rectangle([P(2, 2.5), P(7.5, 9)], outline=g, width=2)          # bed 1
    d.rectangle([P(2.3, 2.7), P(4.6, 3.8)], outline=g)
    d.rectangle([P(4.9, 2.7), P(7.2, 3.8)], outline=g)
    d.rectangle([P(25, 2.5), P(31, 9.5)], outline=g, width=2)        # bed 2
    d.ellipse([P(14, 1.5), P(15.6, 3.3)], outline=g, width=2)       # toilet
    d.rectangle([P(16.5, 1), P(18.3, 6.5)], outline=g, width=2)      # shower
    d.rectangle([P(2, 25), P(9, 28)], outline=g, width=2)            # sofa
    d.ellipse([P(11, 16), P(16, 20)], outline=g, width=2)            # dining table
    d.rectangle([P(21, 12.5), P(35.3, 14.5)], outline=g, width=2)    # counter
    d.ellipse([P(31, 12.8), P(32.6, 14.2)], outline=g)               # sink
    # room labels
    for name, x, y, dims in ROOMS:
        f1, f2 = font(30, True), font(22)
        cx, cy = P(x, y)
        w1 = d.textlength(name, font=f1)
        d.text((cx - w1 / 2, cy - 30), name, fill=0, font=f1)
        if dims:
            w2 = d.textlength(dims, font=f2)
            d.text((cx - w2 / 2, cy + 6), dims, fill=0, font=f2)
    # dimension strings (top: overall + parts; left: overall)
    fd = font(24)

    def dim_h(x0, x1, y, text):
        a, b = P(x0, y), P(x1, y)
        d.line([a, b], fill=0, width=1)
        for p in (a, b):
            d.line([(p[0] - 8, p[1] + 8), (p[0] + 8, p[1] - 8)], fill=0, width=2)
            d.line([(p[0], p[1] - 14), (p[0], p[1] + 14)], fill=0, width=1)
        tw = d.textlength(text, font=fd)
        d.text(((a[0] + b[0]) / 2 - tw / 2, a[1] - 34), text, fill=0, font=fd)

    def dim_v(y0, y1, x, text):
        a, b = P(x, y0), P(x, y1)
        d.line([a, b], fill=0, width=1)
        for p in (a, b):
            d.line([(p[0] - 8, p[1] + 8), (p[0] + 8, p[1] - 8)], fill=0, width=2)
            d.line([(p[0] - 14, p[1]), (p[0] + 14, p[1])], fill=0, width=1)
        t = Image.new("L", (int(d.textlength(text, font=fd)) + 4, 30), 255)
        ImageDraw.Draw(t).text((2, 0), text, fill=0, font=fd)
        t = t.rotate(90, expand=True)
        img.paste(t, (int(a[0] - 40), int((a[1] + b[1]) / 2 - t.size[1] / 2)))

    dim_h(0, W_FT, -3.2, "36'-0\"")
    dim_h(0, 13, -1.6, "13'-0\"")
    dim_h(13, 19, -1.6, "6'-0\"")
    dim_h(19, W_FT, -1.6, "17'-0\"")
    dim_v(0, D_FT, -2.4, "30'-0\"")
    # title block
    tb = (size[0] - 760, size[1] - 190, size[0] - 40, size[1] - 40)
    d.rectangle(tb, outline=0, width=3)
    d.text((tb[0] + 20, tb[1] + 18), "GROUND FLOOR PLAN", fill=0, font=font(40, True))
    d.text((tb[0] + 20, tb[1] + 78), "SCALE: 1/4\" = 1'-0\"     3-BEDROOM BUNGALOW", fill=0, font=font(24))
    d.text((tb[0] + 20, tb[1] + 112), "TEST DRAWING - GUYANA HOUSE 3D", fill=0, font=font(20))
    # north arrow
    nx, ny = size[0] - 160, 120
    d.polygon([(nx, ny - 50), (nx - 20, ny + 20), (nx, ny + 5), (nx + 20, ny + 20)], outline=0, fill=0)
    d.text((nx - 9, ny + 26), "N", fill=0, font=font(28, True))
    out.mkdir(parents=True, exist_ok=True)
    p = out / "test-plan-clean.png"
    img.save(p)
    return p


def scan(clean: Path, out: Path) -> Path:
    rng = np.random.default_rng(1)
    im = Image.open(clean).convert("L").rotate(1.4, expand=True, fillcolor=255, resample=Image.BICUBIC)
    a = np.asarray(im).astype(np.float32)
    a = 0.86 * a + 22  # paper tone, slightly faded ink
    yy, xx = np.mgrid[0 : a.shape[0], 0 : a.shape[1]]
    a -= 18 * (xx / a.shape[1])  # uneven scanner light
    a += rng.normal(0, 5, a.shape)
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))
    im = im.resize((im.width * 2 // 3, im.height * 2 // 3), Image.LANCZOS)  # ~133 dpi
    p = out / "test-plan-scan.jpg"
    im.save(p, quality=70)
    return p


def photo(clean: Path, out: Path) -> Path:
    import cv2

    rng = np.random.default_rng(2)
    sheet = np.asarray(Image.open(clean).convert("L")).astype(np.float32) * 0.92 + 8
    h, w = sheet.shape
    W, H = 2000, 1600
    src = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    # A real pinhole camera (phone, ~26 mm equivalent) tilted towards the sheet — corners from an
    # arbitrary warp can be ones no camera could produce, which hides proportion errors.
    R, _ = cv2.Rodrigues(np.array([0.32, -0.12, 0.04]))
    corners = np.array([[-w / 2, -h / 2, 0], [w / 2, -h / 2, 0], [w / 2, h / 2, 0], [-w / 2, h / 2, 0]], float)
    P = (R @ corners.T).T + [0, 0, 3300.0]
    fpx = 1750.0
    dst = np.float32(np.c_[fpx * P[:, 0] / P[:, 2] + W / 2, fpx * P[:, 1] / P[:, 2] + H / 2 + 20])
    M = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(sheet, M, (W, H), flags=cv2.INTER_AREA, borderValue=-1)
    table = np.full((H, W), 95, np.float32) + rng.normal(0, 6, (H, W))
    mask = cv2.warpPerspective(np.ones_like(sheet), M, (W, H), flags=cv2.INTER_NEAREST, borderValue=0) > 0.5
    a = np.where(mask, warped, table)
    yy, xx = np.mgrid[0:H, 0:W]
    a *= 1 - 0.28 * np.clip((xx - 0.55 * W) / (0.45 * W), 0, 1) * np.clip((yy - 0.3 * H) / (0.7 * H), 0, 1)  # hand/phone shadow
    a += rng.normal(0, 4, a.shape)
    rgb = np.stack([a * 1.0, a * 0.97, a * 0.9], -1)  # warm indoor light
    im = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.0))
    p = out / "test-plan-phone-photo.jpg"
    im.save(p, quality=80)
    return p


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    c = draw(out)
    files = [c, scan(c, out), photo(c, out)]
    truth = {
        "note": "Test drawings made by the GuyanaHouse 3D project (own work; not a real house). Ground truth below is exact.",
        "overallWidth": "36ft", "overallDepth": "30ft",
        "doors": len(DOORS), "windows": len(WINDOWS), "rooms": len(ROOMS), "openDoorways": len(OPENINGS),
        "roomNames": [r[0] for r in ROOMS],
        "files": [f.name for f in files],
    }
    (out / "test-plan-truth.json").write_text(json.dumps(truth, indent=2), encoding="utf-8")
    print(json.dumps(truth, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
