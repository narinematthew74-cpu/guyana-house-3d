"""Duplicate and near-duplicate detection.

Layers (cheapest first):
1. **sha256** of the file bytes — exact copies, whatever their name.
2. **Perceptual hashes** of the drawing content (needs Pillow + numpy): margins are cropped, the
   page is reduced to grey levels, then a 64-bit dHash (gradient) and pHash (DCT) are computed.
   Resized, recompressed, re-saved or screenshotted copies of the same drawing land within a few
   bits of each other. pHash is also stored for the other 7 orientations (rotations and mirror image) so rotated
   scans and mirrored versions of a design match.
3. **Metadata**: the same provider reference, or the same original file name and size.

Thresholds were checked on synthetic plans (`tests/test_dedupe.py`): copies after resize, JPEG,
blur, noise, small rotation and screenshot-style padding stay ≤ NEAR_PHASH bits; different plans
stay above SUSPECT_PHASH. Real drawings will need re-checking once there are enough of them —
suspected matches always go to a person, they are never merged automatically.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

NEAR_PHASH = 8  # ≤ → near_duplicate (with dHash ≤ NEAR_DHASH)
NEAR_DHASH = 14
SUSPECT_PHASH = 14  # ≤ → suspected_duplicate (a person decides)
CANONICAL = 512  # long side of the page before hashing
METHOD = "sha256 + dHash/pHash (content-cropped, 8 orientations) + metadata"


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


# --- perceptual hashing (Pillow + numpy) ----------------------------------------


def _content(gray):
    """Crop to the drawn content so borders, screenshot chrome and page margins don't matter.
    Works on the page already reduced to a fixed size, so thin lines look the same whatever the
    original resolution was."""
    import numpy as np

    from PIL import ImageFilter

    # Always soften first: a sharp and a blurred copy of a page then look alike here.
    a = np.asarray(gray.filter(ImageFilter.GaussianBlur(2)), dtype=np.float32)
    paper, dark = np.percentile(a, 90), np.percentile(a, 0.2)
    if paper - dark < 10:
        return gray
    ink = a < paper - 0.2 * (paper - dark)
    rows = np.flatnonzero(ink.sum(axis=1) >= 2)
    cols = np.flatnonzero(ink.sum(axis=0) >= 2)
    if rows.size == 0 or cols.size == 0:
        return gray
    return gray.crop((int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1))


def _dct_matrix(n: int):
    import numpy as np

    k = np.arange(n)
    m = np.cos(np.pi * (2 * k[None, :] + 1) * k[:, None] / (2 * n)) * np.sqrt(2 / n)
    m[0] /= np.sqrt(2)
    return m


def _bits_to_hex(bits) -> str:
    v = 0
    for b in bits:
        v = (v << 1) | int(bool(b))
    return f"{v:016x}"


def _phash(img) -> str:
    import numpy as np
    from PIL import Image

    a = np.asarray(img.resize((32, 32), Image.LANCZOS), dtype=np.float64)
    d = _dct_matrix(32)
    c = d @ a @ d.T
    low = c[:8, :8].flatten()[1:]  # drop DC
    med = np.median(low)
    return _bits_to_hex(np.concatenate([[c[0, 0] > 0], low > med])[:64])


def _dhash(img) -> str:
    import numpy as np
    from PIL import Image

    a = np.asarray(img.resize((9, 8), Image.LANCZOS), dtype=np.int16)
    return _bits_to_hex((a[:, 1:] > a[:, :-1]).flatten())


def perceptual_hashes(image) -> dict:
    """{dhash, phash, phashRotations} of a PIL image (any mode)."""
    from PIL import Image

    from PIL import ImageOps

    g = ImageOps.autocontrast(image.convert("L"), cutoff=0.5)
    # Every page is reduced to the same size (area averaging) before anything else, so the
    # hash sees the layout, not the resolution, JPEG artefacts or line weight.
    f = CANONICAL / max(g.size)
    g = g.resize((max(1, round(g.size[0] * f)), max(1, round(g.size[1] * f))), Image.BOX if f < 1 else Image.BILINEAR)
    c = _content(g)
    return {
        "dhash": _dhash(c),
        "phash": _phash(c),
        "phashVariants": [_phash(v) for v in _variants(c)],
    }


def _variants(c):
    """The other 7 orientations: rotated 90/180/270, and the mirror image in 4 orientations
    (a mirrored plan of the same house is the same design)."""
    from PIL import Image

    m = c.transpose(Image.FLIP_LEFT_RIGHT)
    return [c.rotate(90, expand=True), c.rotate(180, expand=True), c.rotate(270, expand=True), m, m.rotate(90, expand=True), m.rotate(180, expand=True), m.rotate(270, expand=True)]


def phash_distance(a: dict, b: dict) -> int:
    """Smallest pHash distance over b's eight orientations."""
    return min(hamming(a["phash"], p) for p in [b["phash"], *b.get("phashVariants", [])])


def is_near(a: dict, b: dict) -> tuple[bool, int]:
    """Near-duplicate: pHash within NEAR_PHASH; when the best match is the same orientation the
    dHash must agree too (dHash is orientation-dependent, so it can't confirm a rotated copy)."""
    direct = hamming(a["phash"], b["phash"])
    best = phash_distance(a, b)
    if best > NEAR_PHASH:
        return False, best
    if direct == best:
        return hamming(a["dhash"], b["dhash"]) <= NEAR_DHASH, best
    return True, best


# --- matching against the registry ---------------------------------------------------


@dataclass
class Match:
    documentId: str
    houseId: str
    method: str
    distance: int | None
    level: str  # exact_duplicate | near_duplicate | suspected_duplicate


def build_index(houses) -> list[tuple[str, str, str, dict | None, str | None, str, int]]:
    """(houseId, documentId, sha256, hashes, sourceRef, originalFilename, bytes) for every document."""
    out = []
    for h in houses:
        for d in h.documents:
            hashes = d.perceptualHash.model_dump() if d.perceptualHash else None
            out.append((h.houseId, d.documentId, d.sha256, hashes, h.sourceId + "|" + (h.sourceReference or ""), d.originalFilename, d.bytes))
    return out


def find_matches(sha: str, hashes: dict | None, index, original_filename: str | None = None, size: int | None = None, exclude_house: str | None = None) -> list[Match]:
    out: list[Match] = []
    for house_id, doc_id, dsha, dh, _ref, fname, dbytes in index:
        if house_id == exclude_house:
            continue
        if dsha == sha:
            out.append(Match(doc_id, house_id, "sha256", 0, "exact_duplicate"))
            continue
        if hashes and dh:
            near, p = is_near(hashes, dh)
            if near:
                out.append(Match(doc_id, house_id, "phash", p, "near_duplicate"))
                continue
            if p <= SUSPECT_PHASH:
                out.append(Match(doc_id, house_id, "phash", p, "suspected_duplicate"))
                continue
        if original_filename and size and fname == original_filename and dbytes == size:
            out.append(Match(doc_id, house_id, "metadata", None, "suspected_duplicate"))
    return out


def worst(matches: list[Match]) -> str:
    order = ["exact_duplicate", "near_duplicate", "suspected_duplicate"]
    for lvl in order:
        if any(m.level == lvl for m in matches):
            return lvl
    return "unique"


# --- leakage groups -------------------------------------------------------------------


def leakage_groups(houses) -> dict[str, str]:
    """houseId → group id. Houses that share a design, a document, or a (near-)duplicate
    document are one group: the whole group must sit in one split."""
    parent: dict[str, str] = {h.houseId: h.houseId for h in houses}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        if a in parent and b in parent:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[max(ra, rb)] = min(ra, rb)

    doc_house = {d.documentId: h.houseId for h in houses for d in h.documents}
    for h in houses:
        for r in h.relatedHouses:
            union(h.houseId, r.houseId)
        for d in h.documents:
            if d.duplicate.status in ("exact_duplicate", "near_duplicate", "suspected_duplicate"):
                for m in d.duplicate.matches:
                    if m.documentId in doc_house:
                        union(h.houseId, doc_house[m.documentId])
    return {h: find(h) for h in parent}
