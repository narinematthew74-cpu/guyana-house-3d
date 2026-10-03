"""Train, save, load and run the pixel classifier."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import CLASSES, FEATURE_VERSION
from .features import gt_mask, pixel_features


@dataclass
class TrainedModel:
    clf: object
    meta: dict = field(default_factory=dict)

    def predict_proba(self, gray: np.ndarray) -> np.ndarray:
        f = pixel_features(gray)
        H, W, F = f.shape
        out = np.zeros((H * W, len(CLASSES)), np.float32)
        flat = f.reshape(-1, F)
        step = 200_000
        for i in range(0, flat.shape[0], step):
            out[i : i + step] = self.clf.predict_proba(flat[i : i + step])
        return out.reshape(H, W, len(CLASSES))


def sample_pixels(gray: np.ndarray, mask: np.ndarray, per_class: int, rng: np.random.Generator):
    import cv2

    f = pixel_features(gray)
    xs, ys = [], []
    # Hard negatives: half of the background samples come from a ring around objects, so the
    # classifier learns where a door or wall ends instead of bleeding into nearby white space.
    near = cv2.dilate((mask > 0).astype(np.uint8), np.ones((31, 31), np.uint8)).ravel().astype(bool)
    for c in range(len(CLASSES)):
        idx = np.flatnonzero(mask.ravel() == c)
        if idx.size == 0:
            continue
        if c == 0:
            ring = idx[near[idx]]
            far = idx[~near[idx]]
            k = min(per_class // 2, ring.size)
            take = np.concatenate([rng.choice(ring, size=k, replace=False), rng.choice(far, size=min(per_class - k, far.size), replace=False)])
        else:
            take = rng.choice(idx, size=min(per_class, idx.size), replace=False)
        xs.append(f.reshape(-1, f.shape[-1])[take])
        ys.append(np.full(take.size, c, np.int8))
    return np.concatenate(xs), np.concatenate(ys)


def canonicalize(gray: np.ndarray, ann, ref_stroke: float | None):
    """Resize an annotated training image to the canonical scale (annotation moves with it)."""
    from PIL import Image

    from .. import augment
    from ..resolution import CANONICAL_MPP, STROKE_OFFSET, stroke_px

    if ann.metresPerPixel:
        f = ann.metresPerPixel / CANONICAL_MPP
    elif ref_stroke and (s := stroke_px(gray)):
        f = (ref_stroke - STROKE_OFFSET) / max(s - STROKE_OFFSET, 0.5)
    else:
        return gray, ann
    img, a = augment.resize(Image.fromarray(gray), ann, f)
    if ann.metresPerPixel:
        a = a.model_copy(update={"metresPerPixel": CANONICAL_MPP})
    return np.asarray(img), a


def train(samples: list[tuple[np.ndarray, "object"]], *, per_class: int = 4000, seed: int = 0, data_description: dict | None = None,
          normalise: bool = True, augment_copies: int = 1) -> TrainedModel:
    """samples: [(gray image, SheetAnnotation)]. Returns a fitted model with metadata.

    normalise: bring every image to the canonical scale first (and record the reference stroke
    width so unknown-scale images can be normalised at prediction time).
    augment_copies: extra randomly degraded copies per image (scale jitter, blur, noise, JPEG,
    line weight, contrast, fading) — the annotation is transformed with the image."""
    import random

    from PIL import Image
    from sklearn.ensemble import HistGradientBoostingClassifier

    from .. import augment
    from ..resolution import CANONICAL_MPP, stroke_px

    rng = np.random.default_rng(seed)
    prng = random.Random(seed)
    ref = None
    prepared = list(samples)
    if normalise:
        known = [canonicalize(g, a, None) for g, a in prepared if a.metresPerPixel]
        strokes = [s for g, _ in known if (s := stroke_px(g))]
        ref = float(np.median(strokes)) if strokes else None
        prepared = known + [canonicalize(g, a, ref) for g, a in prepared if not a.metresPerPixel]
    expanded = list(prepared)
    for g, a in prepared:
        for _ in range(augment_copies):
            img, aa = augment.training_augment(Image.fromarray(g), a, prng)
            expanded.append((np.asarray(img.convert("L")), aa))
    X, y = [], []
    for gray, ann in expanded:
        a, b = sample_pixels(gray, gt_mask(ann), per_class, rng)
        X.append(a)
        y.append(b)
    X = np.concatenate(X)
    y = np.concatenate(y)
    t0 = time.time()
    clf = HistGradientBoostingClassifier(max_iter=150, learning_rate=0.1, max_leaf_nodes=31, random_state=seed)
    clf.fit(X, y)
    meta = {
        "model": "ghai-baseline-pixel-hgb",
        "featureVersion": FEATURE_VERSION,
        "classes": list(CLASSES),
        "trainedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "trainSeconds": round(time.time() - t0, 1),
        "trainPixels": int(y.size),
        "trainSheets": [ann.documentId for _, ann in samples],
        "canonicalMetresPerPixel": CANONICAL_MPP if normalise else None,
        "referenceStrokePx": ref,
        "augmentCopies": augment_copies,
        "data": data_description or {},
    }
    return TrainedModel(clf=clf, meta=meta)


def save(model: TrainedModel, path: str | Path) -> None:
    import joblib

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model.clf, path)
    path.with_suffix(".json").write_text(json.dumps(model.meta, indent=2) + "\n", encoding="utf-8")


def load(path: str | Path) -> TrainedModel:
    import joblib

    path = Path(path)
    meta = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    if meta.get("featureVersion") != FEATURE_VERSION:
        raise ValueError(f"model was trained with features {meta.get('featureVersion')}, this code computes {FEATURE_VERSION}")
    return TrainedModel(clf=joblib.load(path), meta=meta)
