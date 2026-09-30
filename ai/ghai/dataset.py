"""Where things live inside a dataset root, and loading sheets for a split.

    <root>/raw/<planId>/<sheetId>.<ext>                 originals (never edited)
    <root>/normalized/<planId>/<sheetId>.png            preprocessed working images
    <root>/normalized/<planId>/<sheetId>.transform.json how working pixels map to the original
    <root>/annotations/<planId>/<sheetId>.ghx.json      reviewed ghx.annotation/1 (source of truth)
    <root>/annotations/<planId>/cvat/…                  raw CVAT exports (kept for audit)
    <root>/predictions/<model>/<sheetId>.ghx.json       model output (needs review)
    <root>/previews/…                                   overlay PNGs
    <root>/manifests/*.json                             manifests (these ARE committed)
    <root>/external/                                    third-party datasets (never committed)
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .schemas import Manifest, SheetAnnotation


def annotation_path(root: Path, plan_id: str, sheet_id: str) -> Path:
    return root / "annotations" / plan_id / f"{sheet_id}.ghx.json"


def working_image_path(root: Path, plan_id: str, sheet_id: str) -> Path:
    return root / "normalized" / plan_id / f"{sheet_id}.png"


def prediction_path(root: Path, model_name: str, sheet_id: str) -> Path:
    return root / "predictions" / model_name / f"{sheet_id}.ghx.json"


def write_annotation(ann: SheetAnnotation, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ann.model_dump(by_alias=True), indent=1) + "\n", encoding="utf-8")


def read_annotation(path: Path) -> SheetAnnotation:
    return SheetAnnotation.model_validate(json.loads(path.read_text(encoding="utf-8")))


@dataclass
class SheetSample:
    plan_id: str
    sheet_id: str
    image_path: Path
    annotation: SheetAnnotation | None


def sheets_for_split(m: Manifest, root: Path, split: str, commercial_only: bool = False, kinds=("floor_plan",)) -> list[SheetSample]:
    """Annotated floor-plan sheets of a split, from entries that allow training use.
    The image is the preprocessed working image when it exists, else the raw file."""
    out = []
    for e in m.entries:
        if e.split != split or not e.provenance.trainingUseAllowed:
            continue
        if commercial_only and not e.commercialUseAllowed:
            continue
        if e.annotationStatus not in ("annotated", "reviewed"):
            continue
        for s in e.sheets:
            if s.kind not in kinds:
                continue
            ap = annotation_path(root, e.id, s.id)
            wp = working_image_path(root, e.id, s.id)
            img = wp if wp.exists() else root / s.file
            out.append(SheetSample(e.id, s.id, img, read_annotation(ap) if ap.exists() else None))
    return out
