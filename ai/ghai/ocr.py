"""OCR foundation (Model B's slot): read text on a document, classify it, hand it to review.

- `TesseractEngine` runs the `tesseract` command if it is installed (optional; not bundled). It
  reads the page upright and turned 90° (vertical dimension text is common on plans).
- `classify` labels each text block: dimension / room_label / scale / title / level / note.
- `ocr_to_annotation` turns blocks into ordinary annotation objects (text, room_label,
  scale_indicator, drawing_title) with producedBy.kind = "ocr" and a confidence each, so they are
  validated, reviewed in CVAT and normalised like human labels. Nothing becomes a room name,
  dimension or scale without that path.
- Linking a dimension text to its dimension line happens in the geometry engine (normalize),
  not here.
"""

from __future__ import annotations

import csv
import io
import shutil
import subprocess
import tempfile
from pathlib import Path

from .dimensions import classify_text, room_type_from_name
from .registry import now
from .schemas import AnnotationObject, Geometry, ImageRef, OcrBlock, OcrResult, SheetAnnotation


class OcrUnavailable(RuntimeError):
    pass


class TesseractEngine:
    name = "tesseract"

    def __init__(self, exe: str | None = None, psm: int = 11, lang: str = "eng", rotations=(0, 90)):
        self.exe = exe or shutil.which("tesseract")
        if not self.exe:
            raise OcrUnavailable("tesseract is not installed (optional): install it, or annotate text by hand in CVAT")
        self.psm, self.lang, self.rotations = psm, lang, rotations

    def version(self) -> str:
        out = subprocess.run([self.exe, "--version"], capture_output=True, text=True)
        return (out.stdout or out.stderr).splitlines()[0] if (out.stdout or out.stderr) else "unknown"

    def _run(self, img) -> list[tuple[list[float], str, float]]:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "page.png"
            img.save(p)
            out = subprocess.run([self.exe, str(p), "stdout", "--psm", str(self.psm), "-l", self.lang, "tsv"], capture_output=True, text=True, timeout=300)
        if out.returncode != 0:
            raise RuntimeError(f"tesseract failed: {out.stderr.strip()[:300]}")
        lines: dict[tuple, list] = {}
        for row in csv.DictReader(io.StringIO(out.stdout), delimiter="\t", quoting=csv.QUOTE_NONE):
            txt = (row.get("text") or "").strip()
            try:
                conf = float(row.get("conf", -1))
            except ValueError:
                continue
            if not txt or conf < 0:
                continue
            key = (row["block_num"], row["par_num"], row["line_num"])
            x, y, w, h = (int(row[k]) for k in ("left", "top", "width", "height"))
            lines.setdefault(key, []).append((x, y, x + w, y + h, txt, conf / 100))
        blocks = []
        for words in lines.values():
            x0 = min(w[0] for w in words)
            y0 = min(w[1] for w in words)
            x1 = max(w[2] for w in words)
            y1 = max(w[3] for w in words)
            blocks.append(([x0, y0, x1, y1], " ".join(w[4] for w in words), sum(w[5] for w in words) / len(words)))
        return blocks

    def read(self, image) -> list[tuple[list[float], str, float]]:
        g = image.convert("L")
        W, H = g.size
        out = []
        for rot in self.rotations:
            if rot == 0:
                out += self._run(g)
            elif rot == 90:
                # PIL rotates counter-clockwise; map boxes back: rotated (u, v) → original (W - v, u).
                for (u0, v0, u1, v1), txt, c in self._run(g.rotate(90, expand=True)):
                    out.append(([W - v1, u0, W - v0, u1], txt, c))
        return _dedupe(out)


def _dedupe(blocks):
    """Drop a block when a higher-confidence block covers the same place (read in both rotations)."""
    from .geometry import iou_boxes

    keep = []
    for b in sorted(blocks, key=lambda b: -b[2]):
        if all(iou_boxes(b[0], k[0]) < 0.5 for k in keep):
            keep.append(b)
    return keep


def run_ocr(image, house_id: str, document_id: str, file: str, engine=None) -> OcrResult:
    engine = engine or TesseractEngine()
    blocks = []
    for i, (box, text, conf) in enumerate(engine.read(image), start=1):
        cls, parsed = classify_text(text)
        blocks.append(OcrBlock(id=f"ocr-{i}", box=[round(v, 1) for v in box], text=text, confidence=round(max(0.0, min(1.0, conf)), 3), classification=cls, parsed=parsed))
    return OcrResult(houseId=house_id, documentId=document_id, image=ImageRef(file=file, width=image.size[0], height=image.size[1]),
                     engine={"name": getattr(engine, "name", "custom"), "version": engine.version() if hasattr(engine, "version") else None}, blocks=blocks, createdAt=now())


def ocr_to_annotation(ocr: OcrResult, min_confidence: float = 0.5, level: str | None = "L0", metres_per_pixel: float | None = None) -> SheetAnnotation:
    """OCR blocks → annotation objects for review. Low-confidence and unclassified blocks are dropped."""
    from .taxonomy import load_taxonomy

    objs = []
    for b in ocr.blocks:
        if b.confidence < min_confidence or b.classification == "unknown":
            continue
        x0, y0, x1, y1 = b.box
        if x1 <= x0 or y1 <= y0:
            continue
        box = Geometry(type="box", points=[[x0, y0], [x1, y1]])
        if b.classification == "room_label":
            attrs = {"name": b.text.strip()}
            label = "room_label"
        elif b.classification == "scale":
            attrs, label = {"scale_text": b.text.strip()}, "scale_indicator"
        elif b.classification == "title":
            attrs, label = {"title": b.text.strip()}, "drawing_title"
        else:  # dimension text, level text, notes: plain text; the geometry engine links dimensions
            attrs, label = {"content": b.text.strip()}, "text"
        objs.append(AnnotationObject(id=f"{label}-{b.id}", label=label, geometry=box, attributes=attrs, confidence=b.confidence, note=f"ocr:{b.classification}"))
    return SheetAnnotation(houseId=ocr.houseId, documentId=ocr.documentId, level=level, image=ocr.image, taxonomyVersion=load_taxonomy().version,
                           producedBy={"kind": "ocr", "name": ocr.engine.get("name"), "version": ocr.engine.get("version")}, objects=objs, metresPerPixel=metres_per_pixel,
                           warnings=["OCR output: review in CVAT before use. Room types are only suggested from room words."])


def suggested_room_types(ann: SheetAnnotation) -> dict[str, str]:
    """room_label object id → roomType suggested from its printed name (for reviewers)."""
    out = {}
    for o in ann.objects:
        if o.label == "room_label":
            rt = room_type_from_name(o.attributes.get("name"))
            if rt:
                out[o.id] = rt
    return out
