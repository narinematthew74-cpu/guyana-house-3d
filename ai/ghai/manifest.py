"""Dataset manifests: loading, validation, ingestion of real plans, and split assignment.

The dataset root (images, annotations, previews) lives OUTSIDE Git. By default it is
`ai/datasets/`, whose contents are git-ignored except the manifests and READMEs; set
GHAI_DATA to keep the data somewhere else (e.g. an encrypted drive).

Ingestion never edits the original file: it is copied byte-for-byte to raw/<planId>/ and
identified by its SHA-256.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError

from .schemas import Manifest, ManifestEntry

AI_DIR = Path(__file__).resolve().parent.parent
FILE_TYPES = {".png": "png", ".jpg": "jpg", ".jpeg": "jpg", ".pdf": "pdf", ".svg": "svg"}
SPLIT_RATIOS = (("train", 0.7), ("validation", 0.15), ("test", 0.15))


def data_root() -> Path:
    return Path(os.environ.get("GHAI_DATA") or AI_DIR / "datasets")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class ManifestReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def load_manifest(path: str | Path) -> Manifest:
    return Manifest.model_validate(json.loads(Path(path).read_text(encoding="utf-8")))


def save_manifest(m: Manifest, path: str | Path) -> None:
    Path(path).write_text(json.dumps(m.model_dump(by_alias=True, exclude_none=False), indent=2) + "\n", encoding="utf-8")


def validate_manifest(raw: dict, root: Path | None = None, check_files: bool = False) -> ManifestReport:
    """Schema + rights rules (in the pydantic model) plus dataset-level checks."""
    rep = ManifestReport()
    try:
        m = Manifest.model_validate(raw)
    except ValidationError as e:
        for err in e.errors():
            loc = ".".join(str(x) for x in err["loc"])
            if loc.startswith("entries.") and isinstance(raw.get("entries"), list):
                i = err["loc"][1]
                if isinstance(i, int) and i < len(raw["entries"]) and isinstance(raw["entries"][i], dict):
                    loc = f"{raw['entries'][i].get('id', i)}: {loc}"
            rep.errors.append(f"{loc}: {err['msg']}")
        return rep
    seen_sha: dict[str, str] = {}
    for e in m.entries:
        if e.sourceType != "synthetic" and not e.sheets:
            rep.warnings.append(f"{e.id}: no sheets recorded")
        if e.sourceType == "public" and e.provenance.permissionStatus == "not_requested":
            rep.warnings.append(f"{e.id}: public ≠ licensed — record the licence you checked, or keep it excluded")
        if e.annotationStatus in ("annotated", "reviewed") and e.annotationVersion is None:
            rep.errors.append(f"{e.id}: annotated plans must record annotationVersion")
        if e.hasFloorPlan and not any(s.kind == "floor_plan" for s in e.sheets) and e.sheets:
            rep.warnings.append(f"{e.id}: hasFloorPlan is true but no floor_plan sheet is listed")
        for s in e.sheets:
            if s.sha256 in seen_sha and seen_sha[s.sha256] != e.id:
                rep.errors.append(f"{e.id}: sheet {s.id} is the same file as a sheet of {seen_sha[s.sha256]} (leaks between splits)")
            seen_sha[s.sha256] = e.id
            if check_files and root is not None:
                f = root / s.file
                if not f.exists():
                    rep.errors.append(f"{e.id}: {s.file} is missing under {root}")
                elif sha256_file(f) != s.sha256:
                    rep.errors.append(f"{e.id}: {s.file} does not match its sha256 (the original was modified or replaced)")
    return rep


def ingest(intake: dict, files: list[str | Path], root: Path | None = None) -> ManifestEntry:
    """Copy original sheet files into raw/<id>/ and build a manifest entry from an intake form.

    `intake` is the entry without `sheets`/`fileType` plus `sheets` metadata in the same order
    as `files` (kind, level, page, metresPerPixel, scaleBasis). Split is always 'unassigned'
    on ingest — use assign_splits once rights and anonymization are confirmed.
    """
    root = root or data_root()
    plan_id = intake["id"]
    sheet_meta = intake.get("sheets") or [{} for _ in files]
    if len(sheet_meta) != len(files):
        raise ValueError("intake.sheets must describe each file, in order")
    dest = root / "raw" / plan_id
    sheets = []
    used: set[str] = set()
    for i, (src, meta) in enumerate(zip(files, sheet_meta)):
        src = Path(src)
        ft = FILE_TYPES.get(src.suffix.lower())
        if ft is None:
            raise ValueError(f"{src.name}: unsupported file type (use PNG, JPG, PDF or SVG)")
        sha = sha256_file(src)
        sid = meta.get("id") or f"{plan_id}-{meta.get('level') or meta.get('kind', 'sheet')}"
        if sid in used:
            sid = f"{sid}-{i + 1}"
        used.add(sid)
        target = dest / f"{sid}{src.suffix.lower()}"
        dest.mkdir(parents=True, exist_ok=True)
        if target.exists() and sha256_file(target) != sha:
            raise ValueError(f"{target} already exists with different content")
        shutil.copyfile(src, target)
        w = h = None
        if ft in ("png", "jpg"):
            try:
                from PIL import Image, UnidentifiedImageError
            except ImportError:  # sizes are optional; the core pipeline doesn't need Pillow
                Image = None
            if Image is not None:
                try:
                    with Image.open(target) as im:
                        w, h = im.size
                except (UnidentifiedImageError, OSError) as ex:
                    target.unlink()
                    raise ValueError(f"{src.name}: not a readable {ft.upper()} image") from ex
        sheets.append({
            "id": sid,
            "kind": meta.get("kind", "other"),
            "level": meta.get("level"),
            "file": target.relative_to(root).as_posix(),
            "fileType": ft,
            "sha256": sha,
            "page": meta.get("page"),
            "widthPx": w,
            "heightPx": h,
            "metresPerPixel": meta.get("metresPerPixel"),
            "scaleBasis": meta.get("scaleBasis"),
        })
    entry = {k: v for k, v in intake.items() if k not in ("sheets",)}
    entry["provenance"] = {**intake["provenance"], "originalFilename": intake["provenance"].get("originalFilename") or Path(files[0]).name}
    entry["sheets"] = sheets
    entry["fileType"] = sheets[0]["fileType"]
    entry.setdefault("annotationStatus", "unannotated")
    entry["split"] = "unassigned" if intake.get("split") not in ("excluded",) else "excluded"
    entry.setdefault("license", entry["provenance"]["license"])
    entry.setdefault("commercialUseAllowed", entry["provenance"]["commercialUseAllowed"])
    entry.setdefault("permissionVerified", entry["provenance"]["permissionStatus"] in ("granted_written", "not_needed_own_work", "not_needed_synthetic"))
    for k in ("hasFloorPlan", "hasElevation", "hasSection", "hasRoofPlan", "hasSitePlan"):
        kind = {"hasFloorPlan": "floor_plan", "hasElevation": "elevation", "hasSection": "section", "hasRoofPlan": "roof_plan", "hasSitePlan": "site_plan"}[k]
        entry.setdefault(k, any(s["kind"] == kind for s in sheets))
    return ManifestEntry.model_validate(entry)


def split_for(plan_id: str, salt: str = "ghai-v1") -> str:
    """Deterministic split from a hash of the id, so re-running never moves a plan."""
    u = int(hashlib.sha256(f"{salt}:{plan_id}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    acc = 0.0
    for name, ratio in SPLIT_RATIOS:
        acc += ratio
        if u < acc:
            return name
    return SPLIT_RATIOS[-1][0]


def assign_splits(m: Manifest) -> tuple[Manifest, list[str]]:
    """Give eligible 'unassigned' plans a split. Plans already in a split never move."""
    notes = []
    entries = []
    for e in m.entries:
        d = e.model_dump()
        if e.split == "unassigned":
            p = e.provenance
            if not p.trainingUseAllowed:
                notes.append(f"{e.id}: stays unassigned (no training permission)")
            elif p.anonymizationStatus in ("not_reviewed", "contains_personal_data"):
                notes.append(f"{e.id}: stays unassigned (personal data not reviewed/redacted)")
            else:
                d["split"] = split_for(e.id)
                notes.append(f"{e.id}: → {d['split']}")
        entries.append(d)
    return Manifest.model_validate({**m.model_dump(by_alias=True), "entries": entries}), notes


def training_entries(m: Manifest, split: str, commercial: bool = False) -> list[ManifestEntry]:
    """Entries usable for a split. commercial=True keeps only commercially-usable data."""
    out = [e for e in m.entries if e.split == split and e.provenance.trainingUseAllowed]
    if commercial:
        out = [e for e in out if e.commercialUseAllowed]
    return out


def redact(m: Manifest, plan_id: str, sheet_id: str, boxes: list[tuple[int, int, int, int]], root: Path, all_personal_data_removed: bool) -> Manifest:
    """Black out boxes (names, addresses, signatures, stamps) on a copy of a sheet image and
    point the manifest at the copy. The original file is kept, unchanged, next to it."""
    from PIL import Image, ImageDraw

    entries = []
    for e in m.entries:
        d = e.model_dump()
        if e.id == plan_id:
            for s in d["sheets"]:
                if s["id"] != sheet_id:
                    continue
                if s["fileType"] not in ("png", "jpg"):
                    raise ValueError("redact PNG/JPG sheets (rasterize PDFs first with `preprocess`)")
                src = root / s["file"]
                img = Image.open(src)
                img.load()
                img = img.convert("RGB")
                dr = ImageDraw.Draw(img)
                for b in boxes:
                    dr.rectangle(list(b), fill="black")
                dst = src.with_name(f"{sheet_id}.redacted.png")
                img.save(dst)
                note = f"redacted copy of {Path(s['file']).name} (sha256 {s['sha256'][:12]}…), {len(boxes)} box(es)"
                s["file"] = dst.relative_to(root).as_posix()
                s["fileType"] = "png"
                s["sha256"] = sha256_file(dst)
                prov = d["provenance"]
                prov["notes"] = ((prov.get("notes") or "") + f" | {note}").strip(" |")
                if all_personal_data_removed:
                    prov["anonymizationStatus"] = "redacted"
                    prov["personalDataRemoved"] = True
        entries.append(d)
    return Manifest.model_validate({**m.model_dump(by_alias=True), "entries": entries})
