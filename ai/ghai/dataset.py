"""Dataset root layout. One folder per house; the registry records are the metadata.

    <root>/registry/sources/SRC-0001.json        who provides plans, under what agreement
    <root>/registry/houses/HP-000001.json        the house record (metadata, rights, status, split)
    <root>/registry/splits.lock.json             assigned splits — never change once written
    <root>/registry/manifests/TM-….json          frozen training / final-evaluation manifests
    <root>/registry/test-evaluations.json        every look at the test set, logged
    <root>/registry/external-datasets.json       licence register of third-party datasets
    <root>/houses/HP-000001/source/              byte-for-byte copies of the originals (never edited)
    <root>/houses/HP-000001/processed/           redacted copies, working images + transform records
    <root>/houses/HP-000001/annotations/         ghx annotations (source of truth), CVAT exports, OCR, NormalizedPlan
    <root>/houses/HP-000001/predictions/         model output awaiting review
    <root>/houses/HP-000001/manifest.json        file inventory with sha256 (written by intake / refresh)
    <root>/reports/                              quality, dataset and robustness reports
    <root>/synthetic/                            the same layout for SYN- houses (never mixed with real ones)

The registry folder of the default root (ai/datasets) is committed to Git; everything else is
git-ignored. GHAI_DATA moves the whole root elsewhere (e.g. an encrypted drive).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from .schemas import SheetAnnotation

AI_DIR = Path(__file__).resolve().parent.parent


def data_root() -> Path:
    return Path(os.environ.get("GHAI_DATA") or AI_DIR / "datasets")


def synthetic_root(root: Path) -> Path:
    return root / "synthetic"


def house_dir(root: Path, house_id: str) -> Path:
    return root / "houses" / house_id


def annotation_path(root: Path, house_id: str, document_id: str) -> Path:
    return house_dir(root, house_id) / "annotations" / f"{document_id}.ghx.json"


def processed_path(root: Path, house_id: str, document_id: str, suffix: str = ".png") -> Path:
    return house_dir(root, house_id) / "processed" / f"{document_id}{suffix}"


def prediction_path(root: Path, house_id: str, model_name: str, document_id: str) -> Path:
    return house_dir(root, house_id) / "predictions" / model_name / f"{document_id}.ghx.json"


def rel(root: Path, p: Path) -> str:
    return p.resolve().relative_to(root.resolve()).as_posix()


def write_json(path: Path, data) -> None:
    """Atomic write (temp file + replace), so an interrupted run never leaves half a record."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def write_annotation(ann: SheetAnnotation, path: Path) -> None:
    write_json(path, ann.model_dump(by_alias=True))


def read_annotation(path: Path) -> SheetAnnotation:
    return SheetAnnotation.model_validate(json.loads(path.read_text(encoding="utf-8")))
