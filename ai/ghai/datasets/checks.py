"""Validation of TrainingExamples and duplicate/leakage control between splits.

validate(ex) → (errors, warnings). An example with errors is excluded from training with its
reasons recorded; warnings are kept in the prepared manifest.

Leakage: every prepared floor plan gets a fingerprint (perceptual hashes of its wall mask in all
8 orientations + room count + room-area share). A validation/test plan whose fingerprint
near-matches a training plan is moved to ``excluded`` (canonical splits are otherwise kept as
published). Datasets without splits get a duplicate-aware group split: near-duplicates are
joined into one group and a whole group goes to one split.
"""

from __future__ import annotations

import hashlib
import math

from . import geo
from .example import CLASSES, SEG, TrainingExample

MIN_ROOMS_FOR_SEGMENTATION = 1


def validate(ex: TrainingExample, for_segmentation: bool = True) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    ids = [o.id for o in ex.objects]
    if len(ids) != len(set(ids)):
        errors.append("duplicate object ids")
    for o in ex.objects:
        if o.cls is not None and o.cls not in CLASSES:
            errors.append(f"{o.id}: class '{o.cls}' is not in the taxonomy")
        pts = o.geometry.points
        if any(not (math.isfinite(p[0]) and math.isfinite(p[1])) for p in pts):
            errors.append(f"{o.id}: non-finite coordinate")
            continue
        if o.geometry.kind == "polygon":
            if len(pts) < 3:
                errors.append(f"{o.id}: polygon with {len(pts)} points")
            elif geo.area(pts) <= 1e-9:
                (errors if o.cls in ("room", "wall") else warnings).append(f"{o.id} ({o.sourceLabel}): zero-area polygon")
        elif o.geometry.kind in ("polyline", "box") and len(pts) < 2:
            errors.append(f"{o.id}: {o.geometry.kind} with {len(pts)} points")
    known = set(ids) | {"exterior"}
    for r in ex.relationships:
        for end in (r.source, r.target, r.via):
            if end is not None and end not in known:
                errors.append(f"relationship {r.type}: unknown object {end}")
    if ex.frame == "image" and ex.image:
        W, H = ex.image.width, ex.image.height
        tol = 0.02 * max(W, H) + 2
        out = [o.id for o in ex.objects if o.cls and any(p[0] < -tol or p[1] < -tol or p[0] > W + tol or p[1] > H + tol for p in o.geometry.points)]
        if out:
            warnings.append(f"{len(out)} objects extend outside the image ({', '.join(out[:5])})")
    if for_segmentation and ex.documentKind == "floor_plan":
        if not ex.walls:
            errors.append("no walls: not usable for wall segmentation")
        if len(ex.rooms) < MIN_ROOMS_FOR_SEGMENTATION:
            warnings.append("no rooms")
    unmapped = ex.unmapped()
    if unmapped:
        labels = sorted({o.sourceLabel for o in unmapped})
        warnings.append(f"{len(unmapped)} objects with source labels we have no class for yet: {', '.join(labels[:8])}{'…' if len(labels) > 8 else ''}")
    return errors, warnings


# --- fingerprints ---------------------------------------------------------------------------------


def fingerprint(mask) -> dict:
    """mask: class mask (H, W). Orientation-invariant: perceptual hashes of the wall layout (8
    orientations), number of rooms, room share, aspect ratio of the plan and the sorted
    room-area fractions. pHash alone normalises away proportions, so plans with the same
    topology but different room sizes would look alike; the other terms keep them apart."""
    import numpy as np
    from PIL import Image

    from ..dedupe import perceptual_hashes

    walls = np.where(mask == SEG["wall"], 0, 255).astype(np.uint8)
    hs = perceptual_hashes(Image.fromarray(walls))
    inside = (mask == SEG["room"]).sum()
    total = max(1, (mask != SEG["background"]).sum())
    areas = _room_areas(mask)
    ys, xs = np.nonzero(mask != SEG["background"])
    w, h = (xs.max() - xs.min() + 1, ys.max() - ys.min() + 1) if xs.size else (1, 1)
    fr = sorted((a / max(1, sum(areas)) for a in areas), reverse=True)[:12]
    return {"phash": hs["phash"], "dhash": hs["dhash"], "phashVariants": hs["phashVariants"], "rooms": len(areas),
            "roomShare": round(float(inside) / float(total), 4), "aspect": round(float(max(w, h) / max(1, min(w, h))), 4),
            "roomFractions": [round(float(f), 4) for f in fr]}


def _room_areas(mask) -> list[int]:
    import cv2
    import numpy as np

    n, _, stats, _ = cv2.connectedComponentsWithStats((mask == SEG["room"]).astype(np.uint8), connectivity=4)
    return [int(stats[i, cv2.CC_STAT_AREA]) for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] >= 30]


def _ints(hexes) -> "object":
    import numpy as np

    return np.array([int(h, 16) for h in hexes], dtype=np.uint64)


def _popcount(a):
    import numpy as np

    if hasattr(np, "bitwise_count"):
        return np.bitwise_count(a)
    b = a.view(np.uint8).reshape(*a.shape, 8)
    table = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)
    return table[b].sum(-1)


NEAR_PHASH = 6
AREA_TOL = 0.05
ASPECT_TOL = 0.03  # relative
FRACTIONS_TOL = 0.06  # L1 distance between sorted room-area fractions


class FingerprintIndex:
    def __init__(self, items: list[tuple[str, dict]]):
        import numpy as np

        self.ids = [i for i, _ in items]
        self.fps = [f for _, f in items]
        self.var = np.stack([_ints([f["phash"], *f["phashVariants"]]) for f in self.fps]) if items else np.zeros((0, 8), np.uint64)
        self.rooms = np.array([f["rooms"] for f in self.fps]) if items else np.zeros(0)
        self.share = np.array([f["roomShare"] for f in self.fps]) if items else np.zeros(0)

    def near(self, fp: dict) -> list[tuple[str, int]]:
        import numpy as np

        if not self.ids:
            return []
        q = np.uint64(int(fp["phash"], 16))
        d = _popcount(self.var ^ q).min(axis=1)
        ok = (d <= NEAR_PHASH) & (self.rooms == fp["rooms"]) & (np.abs(self.share - fp["roomShare"]) <= AREA_TOL)
        out = []
        for i in np.flatnonzero(ok):
            f = self.fps[i]
            if "aspect" in fp and "aspect" in f and abs(f["aspect"] - fp["aspect"]) > ASPECT_TOL * fp["aspect"]:
                continue
            a, b = fp.get("roomFractions"), f.get("roomFractions")
            if a is not None and b is not None and sum(abs(x - y) for x, y in zip(a, b)) + abs(len(a) - len(b)) > FRACTIONS_TOL:
                continue
            out.append((self.ids[i], int(d[i])))
        return out


def remove_cross_split_duplicates(examples: list[tuple[str, str, dict]]) -> dict[str, tuple[str, int]]:
    """examples: (exampleId, split, fingerprint). Returns {val/test exampleId: (train match, distance)}
    for the ones that must be excluded."""
    idx = FingerprintIndex([(i, f) for i, s, f in examples if s == "train"])
    out: dict[str, tuple[str, int]] = {}
    for i, s, f in examples:
        if s in ("validation", "test"):
            m = idx.near(f)
            if m:
                out[i] = min(m, key=lambda t: t[1])
    # validation vs test as well: a plan in both would let validation choices leak into the test score
    vidx = FingerprintIndex([(i, f) for i, s, f in examples if s == "validation" and i not in out])
    for i, s, f in examples:
        if s == "test" and i not in out:
            m = vidx.near(f)
            if m:
                out[i] = min(m, key=lambda t: t[1])
    return out


def group_split(examples: list[tuple[str, dict]], ratios=(0.8, 0.1, 0.1), salt: str = "ghai") -> dict[str, str]:
    """Duplicate-aware split for datasets that publish none: near-duplicates form one group
    (union-find); each group goes to one split by a hash of its smallest id."""
    parent = {i: i for i, _ in examples}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    idx = FingerprintIndex(examples)
    for i, f in examples:
        for j, _ in idx.near(f):
            if j != i:
                a, b = find(i), find(j)
                if a != b:
                    parent[max(a, b)] = min(a, b)
    groups: dict[str, list[str]] = {}
    for i, _ in examples:
        groups.setdefault(find(i), []).append(i)
    out: dict[str, str] = {}
    for g, members in groups.items():
        u = int(hashlib.sha1(f"{salt}:{min(members)}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
        s = "train" if u < ratios[0] else "validation" if u < ratios[0] + ratios[1] else "test"
        for m in members:
            out[m] = s
    return out
