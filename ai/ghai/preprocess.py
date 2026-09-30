"""Preprocessing: turn an original drawing into a normalized working image.

Rules
- Originals are never modified: the output always goes to a different file.
- Every step is recorded in a transform record so any pixel in the working image can be
  mapped back to the original (and annotations made on one can move to the other).
- Aspect ratio is always preserved (one uniform scale factor).
- Scale (metres per pixel) is carried through the resize: mpp_out = mpp_in / factor.
- PDFs are rasterized only when the manifest says we're allowed to use the file; the caller
  passes `permitted=True` after checking. Rasterizing uses poppler's `pdftoppm` if installed.

Needs Pillow (ai/requirements-cv.txt).
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

DEFAULT_MAX_SIDE = 2048
DEFAULT_PDF_DPI = 150


class PreprocessError(Exception):
    pass


@dataclass
class Transform:
    """working = (original - crop_offset) * scale  (per axis, same scale on both)."""

    sourceFile: str
    sourceSha256: str
    sourceWidth: int
    sourceHeight: int
    page: int | None = None
    rasterDpi: int | None = None
    cropOffset: tuple[int, int] = (0, 0)
    cropSize: tuple[int, int] | None = None
    scale: float = 1.0
    width: int = 0
    height: int = 0
    grayscale: bool = True
    steps: list[str] = field(default_factory=list)
    metresPerPixelIn: float | None = None
    metresPerPixelOut: float | None = None

    def to_working(self, x: float, y: float) -> tuple[float, float]:
        return ((x - self.cropOffset[0]) * self.scale, (y - self.cropOffset[1]) * self.scale)

    def to_source(self, x: float, y: float) -> tuple[float, float]:
        return (x / self.scale + self.cropOffset[0], y / self.scale + self.cropOffset[1])

    def as_dict(self) -> dict:
        return asdict(self)


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rasterize_pdf(path: str | Path, page: int = 1, dpi: int = DEFAULT_PDF_DPI, permitted: bool = False):
    """Rasterize one PDF page to a PIL image. Refuses unless `permitted`."""
    from PIL import Image

    if not permitted:
        raise PreprocessError("PDF rasterization refused: the manifest does not record permission to use this file")
    exe = shutil.which("pdftoppm")
    if not exe:
        raise PreprocessError("pdftoppm (poppler) is not installed; export the page as PNG manually instead")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "page"
        subprocess.run([exe, "-f", str(page), "-l", str(page), "-r", str(dpi), "-png", "-singlefile", str(path), str(out)], check=True, capture_output=True)
        img = Image.open(str(out) + ".png")
        img.load()
        return img


def content_bbox(gray, threshold: int = 240, pad: int = 8) -> tuple[int, int, int, int] | None:
    """Bounding box of non-white content (x0, y0, x1, y1), padded, or None for a blank image."""
    import numpy as np

    a = np.asarray(gray)
    ys, xs = np.nonzero(a < threshold)
    if xs.size == 0:
        return None
    h, w = a.shape
    return (max(0, int(xs.min()) - pad), max(0, int(ys.min()) - pad), min(w, int(xs.max()) + 1 + pad), min(h, int(ys.max()) + 1 + pad))


def preprocess(
    src: str | Path,
    dst: str | Path,
    *,
    max_side: int = DEFAULT_MAX_SIDE,
    crop_margins: bool = True,
    page: int = 1,
    dpi: int = DEFAULT_PDF_DPI,
    permitted: bool = False,
    metres_per_pixel: float | None = None,
) -> Transform:
    from PIL import Image

    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve():
        raise PreprocessError("refusing to overwrite the original drawing")
    t = Transform(sourceFile=src.name, sourceSha256=sha256_file(src), sourceWidth=0, sourceHeight=0, metresPerPixelIn=metres_per_pixel)
    if src.suffix.lower() == ".pdf":
        img = rasterize_pdf(src, page=page, dpi=dpi, permitted=permitted)
        t.page, t.rasterDpi = page, dpi
        t.steps.append(f"rasterized PDF page {page} at {dpi} dpi")
        if metres_per_pixel is not None:
            t.steps.append("note: metresPerPixel given for a PDF refers to the rasterized page")
    else:
        img = Image.open(src)
        img.load()
    t.sourceWidth, t.sourceHeight = img.size
    if img.mode in ("RGBA", "LA", "P"):
        bg = Image.new("RGB", img.size, "white")
        bg.paste(img.convert("RGBA"), mask=img.convert("RGBA").split()[-1])
        img = bg
        t.steps.append("flattened transparency onto white")
    gray = img.convert("L")
    t.steps.append("converted to 8-bit grayscale")
    if crop_margins:
        bb = content_bbox(gray)
        if bb and (bb[2] - bb[0], bb[3] - bb[1]) != gray.size:
            gray = gray.crop(bb)
            t.cropOffset = (bb[0], bb[1])
            t.steps.append(f"cropped blank margins to {bb}")
    t.cropSize = gray.size
    longest = max(gray.size)
    if longest > max_side:
        t.scale = max_side / longest
        size = (max(1, round(gray.size[0] * t.scale)), max(1, round(gray.size[1] * t.scale)))
        gray = gray.resize(size, Image.LANCZOS)
        t.steps.append(f"resized by {t.scale:.5f} (aspect preserved) to {size}")
    t.width, t.height = gray.size
    if metres_per_pixel is not None:
        t.metresPerPixelOut = metres_per_pixel / t.scale
    dst.parent.mkdir(parents=True, exist_ok=True)
    gray.save(dst)
    return t
