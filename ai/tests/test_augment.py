"""Augmentations keep annotations aligned; resolution normalisation; originals untouched."""

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("PIL")
pytest.importorskip("cv2")

from PIL import Image, ImageDraw  # noqa: E402

from ghai import augment as A  # noqa: E402
from ghai import resolution as R  # noqa: E402
from ghai.schemas import SheetAnnotation  # noqa: E402
from ghai.synthetic import synthetic_sheet  # noqa: E402


@pytest.fixture
def marked():
    img = Image.new("L", (400, 300), 255)
    ImageDraw.Draw(img).rectangle([100, 50, 110, 60], fill=0)
    ann = SheetAnnotation(houseId="h", documentId="d", image={"file": "x", "width": 400, "height": 300}, taxonomyVersion="1.1.0", producedBy={"kind": "human"},
                          objects=[{"id": "b", "label": "text", "geometry": {"type": "box", "points": [[100, 50], [111, 61]]}, "attributes": {}}], metresPerPixel=0.02)
    return img, ann


def _ink_box(img):
    a = np.asarray(img.convert("L"))
    ys, xs = np.nonzero(a < 128)
    return xs.min(), ys.min(), xs.max() + 1, ys.max() + 1


@pytest.mark.parametrize("name,fn", [
    ("resize", lambda i, a: A.resize(i, a, 2.5)),
    ("long side 512", lambda i, a: A.to_long_side(i, a, 512)),
    ("dpi", lambda i, a: A.change_dpi(i, a, 300, 150)),
    ("rotate", lambda i, a: A.rotate(i, a, 30)),
    ("perspective", lambda i, a: A.perspective(i, a, 0.05)),
])
def test_geometric_augmentations_move_annotations_with_the_image(marked, name, fn):
    img, ann = marked
    out, a2 = fn(img, ann)
    (x0, y0), (x1, y1) = a2.objects[0].geometry.points
    ix0, iy0, ix1, iy1 = _ink_box(out)
    tol = 3
    assert abs(x0 - ix0) <= tol and abs(y0 - iy0) <= tol and abs(x1 - ix1) <= tol and abs(y1 - iy1) <= tol, (name, (x0, y0, x1, y1), (ix0, iy0, ix1, iy1))
    assert (a2.image.width, a2.image.height) == out.size
    assert img.size == (400, 300) and ann.objects[0].geometry.points == [[100, 50], [111, 61]]  # input untouched


def test_scale_follows_uniform_resizing_only(marked):
    img, ann = marked
    assert A.resize(img, ann, 2)[1].metresPerPixel == pytest.approx(0.01)
    assert A.rotate(img, ann, 10)[1].metresPerPixel == pytest.approx(0.02)
    assert A.perspective(img, ann, 0.05)[1].metresPerPixel is None  # not a uniform scale any more


def test_photometric_augmentations_keep_geometry(marked):
    img, ann = marked
    for fn in (lambda i, a: A.jpeg(i, a, 30), lambda i, a: A.blur(i, a, 1.5), lambda i, a: A.noise(i, a, 10), lambda i, a: A.line_weight(i, a, 1),
               lambda i, a: A.contrast(i, a, 80, 220), lambda i, a: A.faded(i, a), lambda i, a: A.shadow(i, a)):
        out, a2 = fn(img, ann)
        assert out.size == img.size and a2.objects[0].geometry.points == ann.objects[0].geometry.points


def test_phone_capture_and_screenshot_stay_aligned():
    img, ann, _ = synthetic_sheet(4)
    for fn in (A.phone_capture, A.screenshot):
        out, a2 = fn(img, ann)
        walls = [o for o in a2.objects if o.label == "wall"]
        a = np.asarray(out.convert("L"))
        # the centre of each transformed wall polygon should still be on dark (wall) pixels
        dark = 0
        for w in walls:
            xs = [p[0] for p in w.geometry.points]
            ys = [p[1] for p in w.geometry.points]
            cx, cy = int(sum(xs) / len(xs)), int(sum(ys) / len(ys))
            win = a[max(0, cy - 2):cy + 3, max(0, cx - 2):cx + 3]
            dark += win.min() < 120
        assert dark >= 0.7 * len(walls)


def test_suite_covers_the_required_conditions():
    names = [n for n, _ in A.robustness_suite()]
    for n in (512, 768, 1024, 1536, 2048):
        assert f"long side {n}px" in names
    for needle in ("dpi", "JPEG", "blur", "noise", "thicker", "thinner", "contrast", "faded", "rotated", "perspective", "shadow", "screenshot", "phone"):
        assert any(needle in n for n in names), needle


def test_stroke_width_tracks_resolution():
    s20, s40, s80 = (R.stroke_px(np.asarray(synthetic_sheet(2, px_per_m=p)[0])) for p in (20, 40, 80))
    off = R.STROKE_OFFSET
    assert (s40 - off) / (s20 - off) == pytest.approx(2, rel=0.12)
    assert (s80 - off) / (s40 - off) == pytest.approx(2, rel=0.12)
    assert R.stroke_px(np.full((200, 200), 255, np.uint8)) is None


def test_canonical_factor():
    meta = {"canonicalMetresPerPixel": 0.025, "referenceStrokePx": 9.5}
    g80 = np.asarray(synthetic_sheet(2, px_per_m=80)[0])
    assert R.canonical_factor(g80, 0.0125, meta) == (0.5, "known scale")
    f, how = R.canonical_factor(g80, None, meta)
    assert f == pytest.approx(0.5, rel=0.12) and "stroke" in how
    assert R.canonical_factor(g80, None, {})[0] == 1.0
