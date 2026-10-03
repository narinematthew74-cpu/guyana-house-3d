"""Frozen training / final-evaluation manifests.

`build(reg)` writes two files to registry/manifests/:
- TM-<date>-<hash>.json  purpose "training": the train + validation houses (model fitting and
  model selection). The test split is NOT in it.
- FE-<date>-<hash>.json  purpose "final_evaluation": the test houses only. Using it is logged in
  registry/test-evaluations.json, so every look at the test set is visible.

Only ACCEPTED houses with training permission are included (for real data); `commercial_only`
drops houses whose rights don't allow commercial use. Each entry pins the annotation file's
sha256, so a model's metadata says exactly which annotation versions it learned from.
"""

from __future__ import annotations

import hashlib

from .dataset import write_json
from .registry import Registry, now
from .schemas import TrainingManifest


def _entries(reg: Registry, split: str, commercial_only: bool, min_quality: float | None, excluded: list):
    out = []
    for hid, h in sorted(reg.houses().items()):
        if h.split != split:
            continue
        why = None
        if not h.trainingUseAllowed:
            why = "no training permission"
        elif h.annotation.status != "accepted":
            why = f"annotation {h.annotation.status} (only accepted houses train)"
        elif commercial_only and not h.commercialUseAllowed:
            why = "not commercially usable"
        elif min_quality is not None and (h.annotation.quality.overall or 0) < min_quality:
            why = f"quality {h.annotation.quality.overall} < {min_quality}"
        docs = []
        if why is None:
            for d in h.documents:
                if not d.annotationFile or not d.annotationSha256:
                    continue
                docs.append({"documentId": d.documentId, "kind": d.kind, "level": d.level, "image": d.training_image(),
                             "imageSha256": d.training_image_sha256(),
                             "annotation": d.annotationFile, "annotationSha256": d.annotationSha256})
            if not docs:
                why = "no annotated documents"
        if why:
            excluded.append({"houseId": hid, "split": split, "reason": why})
            continue
        out.append({"houseId": hid, "checksum": h.checksum, "qualityOverall": h.annotation.quality.overall, "commercialUseAllowed": h.commercialUseAllowed, "documents": docs})
    return out


def _checksum(splits: dict) -> str:
    lines = sorted(f"{s}:{h['houseId']}:{h['checksum']}:{d['annotationSha256']}" for s, hs in splits.items() for h in hs for d in h["documents"])
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def build(reg: Registry, commercial_only: bool = False, min_quality: float | None = None, write: bool = True) -> tuple[TrainingManifest, TrainingManifest]:
    from .taxonomy import load_taxonomy

    t = now()
    excluded: list = []
    train = {s: _entries(reg, s, commercial_only, min_quality, excluded) for s in ("train", "validation")}
    test = {"test": _entries(reg, "test", commercial_only, min_quality, excluded)}
    common = dict(createdAt=t, registry="synthetic" if reg.synthetic else "real", taxonomyVersion=load_taxonomy().version,
                  filters={"annotationStatus": "accepted", "commercialOnly": commercial_only, "minQuality": min_quality})
    c1, c2 = _checksum(train), _checksum(test)
    stamp = t[:10].replace("-", "")
    tm = TrainingManifest.model_validate({"manifestId": f"TM-{stamp}-{c1[:8]}", "purpose": "training", "splits": train,
                                          "counts": {s: len(v) for s, v in train.items()}, "excluded": [e for e in excluded if e["split"] != "test"], "checksum": c1, **common})
    fe = TrainingManifest.model_validate({"manifestId": f"FE-{stamp}-{c2[:8]}", "purpose": "final_evaluation", "splits": test,
                                          "counts": {"test": len(test["test"])}, "excluded": [e for e in excluded if e["split"] == "test"], "checksum": c2, **common})
    if write:
        for m in (tm, fe):
            write_json(reg.manifests_dir / f"{m.manifestId}.json", m.model_dump(by_alias=True))
    return tm, fe
