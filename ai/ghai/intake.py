"""Intake: turn a set of files + an intake form into one registered house (HP-000001…).

Every step is checked and nothing is inferred:
- rights come from the form (explicitly) and may not exceed the source's agreement;
- files are identified by content (magic bytes), fully decoded to catch corruption, and copied
  byte-for-byte into houses/<id>/source/ (made read-only); the originals are not touched;
- duplicates: exact (sha256) against the whole registry and within the form; near-duplicates
  (perceptual hashes) are linked so the houses stay in the same split; same provider reference
  → refused;
- documents stay grouped under the house; each gets an id <houseId>-D01…;
- redaction status per document comes from the form (default: not reviewed);
- automatic quality checks run; the house is `ready_for_annotation` only without blockers.
"""

from __future__ import annotations

import os
import shutil
import stat
from dataclasses import dataclass, field
from pathlib import Path

from . import dedupe
from .dataset import house_dir
from .quality import check_document, house_issues
from .registry import Registry, now, write_inventory
from .schemas import GRANTED_PERMISSION, VERIFIED_PERMISSION, HousePlan, house_checksum

REQUIRED = ("sourceId", "permissionStatus", "license", "commercialUseAllowed", "trainingUseAllowed", "acquisitionDate", "country", "documents")
MAGIC = [(b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpg"), (b"II*\x00", "tif"), (b"MM\x00*", "tif"), (b"%PDF-", "pdf")]
EXT = {"png": ".png", "jpg": ".jpg", "tif": ".tif", "pdf": ".pdf", "svg": ".svg"}


class IntakeError(ValueError):
    pass


@dataclass
class IntakeResult:
    house: HousePlan
    blockers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return self.house.intakeStatus == "ready_for_annotation"

    def summary(self) -> str:
        h = self.house
        docs = "\n".join(f"  ✓ {d.documentId}  {d.kind}{' ' + d.level if d.level else ''}  ({d.originalFilename}, redaction: {d.redaction.status}, quality: {d.quality.status}, duplicates: {d.duplicate.status})" for d in h.documents)
        lines = [
            f"House ID:     {h.houseId}",
            f"Source:       {h.sourceId} ({h.sourceType})",
            f"Permission:   {h.permissionStatus}; training {'allowed' if h.trainingUseAllowed else 'NOT allowed'}; commercial {'allowed' if h.commercialUseAllowed else 'NOT allowed'}",
            f"Licence:      {h.license}",
            f"Country:      {h.country}   Region: {h.region}",
            f"Storeys:      {h.storeys if h.storeys is not None else 'unknown'}   Type: {h.buildingType}",
            f"Documents:    {h.documentCount}",
            docs,
            f"Personal information: {'reviewed on every document' if h.redaction_done else 'NOT yet reviewed/redacted'}",
            f"Ready for annotation? {'YES' if self.ready else 'NO'}",
        ]
        lines += [f"  blocker: {b}" for b in self.blockers]
        lines += [f"  warning: {w}" for w in self.warnings]
        return "\n".join(lines)


def sniff(path: Path) -> str:
    head = path.read_bytes()[:512]
    for magic, kind in MAGIC:
        if head.startswith(magic):
            return kind
    text = head.lstrip().lower()
    if text.startswith(b"<svg") or (text.startswith(b"<?xml") and b"<svg" in path.read_bytes()[:4096].lower()):
        return "svg"
    raise IntakeError(f"{path.name}: not a PNG, JPEG, TIFF, PDF or SVG file (by content)")


def integrity(path: Path, kind: str, page: int | None) -> tuple[int | None, int | None, float | None]:
    """Fully decode the file. Returns (width, height, dpi) when known."""
    data = path.read_bytes()
    if kind == "pdf":
        if b"%%EOF" not in data[-2048:]:
            raise IntakeError(f"{path.name}: PDF looks truncated (no %%EOF)")
        pages = data.count(b"/Type /Page") - data.count(b"/Type /Pages") or data.count(b"/Type/Page") - data.count(b"/Type/Pages")
        if page and pages and page > pages:
            raise IntakeError(f"{path.name}: page {page} requested but the PDF seems to have {pages}")
        return None, None, None
    if kind == "svg":
        low = data[:65536].lower()
        if b"<!entity" in low or b"<!doctype" in low:
            raise IntakeError(f"{path.name}: SVG with DOCTYPE/ENTITY declarations is refused")
        import xml.etree.ElementTree as ET

        try:
            ET.fromstring(data)
        except ET.ParseError as e:
            raise IntakeError(f"{path.name}: SVG is not valid XML ({e})") from e
        return None, None, None
    try:
        from PIL import Image
    except ImportError:
        return None, None, None  # decoded later by the quality check when Pillow is installed
    try:
        with Image.open(path) as im:
            im.load()
            dpi = im.info.get("dpi")
            return im.size[0], im.size[1], (float(dpi[0]) if dpi and dpi[0] and dpi[0] > 1 else None)
    except Exception as e:
        raise IntakeError(f"{path.name}: the image is corrupted or truncated ({type(e).__name__}: {e})") from e


def _hashes(path: Path, kind: str, page: int | None, permitted: bool) -> dict | None:
    try:
        from .quality import load_image

        img = load_image(path, page=page or 1, permitted=permitted)
    except Exception:
        return None
    try:
        return dedupe.perceptual_hashes(img)
    except ImportError:
        return None


def intake(reg: Registry, form: dict, files: list[str | Path] | None = None, by: str | None = None) -> IntakeResult:
    """Register one house. `form["documents"]` lists each document: {file, kind, level, page, dpi,
    defaultDimensionUnit, redaction:{status}}; `files` (optional) fills in missing `file` entries in order."""
    missing = [k for k in REQUIRED if k not in form or form[k] in (None, "")]
    if missing:
        raise IntakeError(f"intake form is missing {', '.join(missing)} — rights and origin are never assumed")
    sources = reg.sources()
    src = sources.get(form["sourceId"])
    if src is None:
        raise IntakeError(f"source {form['sourceId']} is not registered (python -m ghai source-add)")
    for flag in ("commercialUseAllowed", "trainingUseAllowed", "redistributionAllowed"):
        if form.get(flag) and not getattr(src, flag):
            raise IntakeError(f"{flag}=true exceeds what source {src.sourceId} allows")
    if not isinstance(form["commercialUseAllowed"], bool) or not isinstance(form["trainingUseAllowed"], bool):
        raise IntakeError("commercialUseAllowed and trainingUseAllowed must be true or false, stated explicitly")
    docs_in = list(form["documents"])
    files = list(files or [])
    for i, d in enumerate(docs_in):
        if not d.get("file") and i < len(files):
            d["file"] = str(files[i])
        if not d.get("file"):
            raise IntakeError(f"document {i + 1} has no file")
        if not d.get("kind"):
            raise IntakeError(f"document {i + 1} ({d['file']}) needs a kind (floor_plan, elevation, …)")
    houses = reg.houses()
    if form.get("sourceReference"):
        for h in houses.values():
            if h.sourceId == form["sourceId"] and h.sourceReference == form["sourceReference"]:
                raise IntakeError(f"{h.houseId} already has source reference {form['sourceReference']} from {form['sourceId']}")
    index = dedupe.build_index(houses.values())
    permitted = form["permissionStatus"] in GRANTED_PERMISSION
    prepared, seen = [], {}
    for i, d in enumerate(docs_in):
        p = Path(d["file"])
        if not p.is_file():
            raise IntakeError(f"{p}: file not found")
        kind = sniff(p)
        w, hgt, dpi = integrity(p, kind, d.get("page"))
        sha = dedupe.sha256_file(p)
        if sha in seen:
            raise IntakeError(f"{p.name} is the same file as {seen[sha]} (listed twice)")
        seen[sha] = p.name
        hashes = _hashes(p, kind, d.get("page"), permitted)
        matches = dedupe.find_matches(sha, hashes, index, original_filename=p.name, size=p.stat().st_size)
        if any(m.level == "exact_duplicate" for m in matches) and not form.get("allowDuplicate"):
            ex = [m for m in matches if m.level == "exact_duplicate"][0]
            raise IntakeError(f"{p.name} is already registered as {ex.documentId} — not added again")
        prepared.append((d, p, kind, w, hgt, dpi, sha, hashes, matches))

    hid = reg.claim_house_id()
    try:
        hd = house_dir(reg.root, hid)
        for sub in ("source", "processed", "annotations", "predictions"):
            (hd / sub).mkdir(parents=True, exist_ok=True)
        documents, related = [], {}
        for i, (d, p, kind, w, hgt, dpi, sha, hashes, matches) in enumerate(prepared, start=1):
            did = f"{hid}-D{i:02d}"
            dest = hd / "source" / f"{did}{EXT[kind]}"
            shutil.copyfile(p, dest)
            if dedupe.sha256_file(dest) != sha:
                raise IntakeError(f"{p.name}: copy does not match the original (disk problem?)")
            os.chmod(dest, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)  # the copy is the reference: read-only
            status = dedupe.worst(matches) if hashes else ("exact_duplicate" if matches and dedupe.worst(matches) == "exact_duplicate" else ("suspected_duplicate" if matches else "unchecked"))
            for m in matches:
                rel = {"exact_duplicate": "exact_duplicate_documents", "near_duplicate": "near_duplicate_documents"}.get(m.level)
                if rel:
                    related[m.houseId] = rel
            scale = d.get("scale") or {}
            documents.append({
                "documentId": did, "kind": d["kind"], "level": d.get("level"), "page": d.get("page"),
                "originalFilename": p.name, "sourceFile": dest.relative_to(reg.root).as_posix(), "fileType": kind,
                "sha256": sha, "bytes": p.stat().st_size, "widthPx": w, "heightPx": hgt, "dpi": d.get("dpi") or dpi,
                "perceptualHash": hashes, "scale": scale or {"status": "unknown", "basis": "none"},
                "defaultDimensionUnit": d.get("defaultDimensionUnit"),
                "redaction": d.get("redaction") or {"status": "not_reviewed"},
                "duplicate": {"status": status, "matches": [{"documentId": m.documentId, "method": m.method, "distance": m.distance} for m in matches],
                              "checkedAt": now(), "method": dedupe.METHOD if hashes else "sha256 + metadata only (Pillow/numpy not installed)"},
            })
        t = now()
        rec = {
            "houseId": hid, "sourceId": src.sourceId, "sourceType": src.sourceType,
            "sourceOwner": form.get("sourceOwner") or src.owner, "sourceReference": form.get("sourceReference"),
            "permissionStatus": form["permissionStatus"], "permissionEvidence": form.get("permissionEvidence") or src.permissionEvidence,
            "permissionVerified": form["permissionStatus"] in VERIFIED_PERMISSION, "license": form["license"],
            "commercialUseAllowed": form["commercialUseAllowed"], "trainingUseAllowed": form["trainingUseAllowed"],
            "redistributionAllowed": bool(form.get("redistributionAllowed", False)), "acquisitionDate": form["acquisitionDate"],
            "country": form["country"], "region": form.get("region") or "unknown", "buildingType": form.get("buildingType") or "unknown",
            "storeys": form.get("storeys"), "features": form.get("features") or [], "drawingStyle": form.get("drawingStyle") or [],
            "documents": documents, "documentCount": len(documents), "documentTypes": sorted({d["kind"] for d in documents}),
            "checksum": house_checksum([d["sha256"] for d in documents]), "intakeStatus": "draft",
            "relatedHouses": [{"houseId": k, "relation": v, "note": "found at intake"} for k, v in sorted(related.items())],
            "split": "excluded" if form.get("allowDuplicate") and any(dd["duplicate"]["status"] == "exact_duplicate" for dd in documents) else "unassigned",
            "notes": form.get("notes"), "createdAt": t, "updatedAt": t,
        }
        house = HousePlan.model_validate(rec)
        # Quality checks, then readiness.
        docs = [x.model_copy(update={"quality": check_document(reg.root, x, permitted, x.scale.metresPerPixel)}) for x in house.documents]
        house = house.model_copy(update={"documents": docs})
        blockers, warns = house_issues(reg.root, house)
        house = house.model_copy(update={"intakeStatus": "blocked" if blockers else "ready_for_annotation", "intakeIssues": blockers + warns})
        house = reg.save_house(house, touch=False)
    except Exception:
        # Leave no half-registered house behind (source copies are removed with it).
        reg.release_house_id(hid)
        hd = house_dir(reg.root, hid)
        if hd.exists() and not (reg.houses_dir / f"{hid}.json").exists():
            for p in hd.rglob("*"):
                if p.is_file():
                    os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
            shutil.rmtree(hd, ignore_errors=True)
        raise
    write_inventory(reg.root, house)
    return IntakeResult(house, blockers, warns)


# --- interactive form ------------------------------------------------------------------


def _ask(prompt: str, choices: list[str] | None = None, default: str | None = None, required: bool = True, inp=input) -> str | None:
    hint = f" [{'/'.join(choices)}]" if choices else ""
    hint += f" (default {default})" if default is not None else ""
    while True:
        v = inp(f"{prompt}{hint}: ").strip()
        if not v and default is not None:
            v = default
        if not v and not required:
            return None
        if choices and v not in choices:
            print(f"  choose one of: {', '.join(choices)}")
            continue
        if v or not required:
            return v


def _yes(prompt: str, inp=input) -> bool:
    return _ask(prompt, ["yes", "no"], inp=inp) == "yes"


def interactive_form(reg: Registry, inp=input) -> dict:
    from .schemas import GY_REGIONS
    from .taxonomy import load_taxonomy

    sources = reg.sources()
    if not sources:
        raise IntakeError("register a source first: python -m ghai source-add")
    print("Sources: " + ", ".join(f"{s.sourceId} ({s.name}, {s.license})" for s in sources.values()))
    form: dict = {"sourceId": _ask("Source id", list(sources), inp=inp)}
    s = sources[form["sourceId"]]
    form["sourceReference"] = _ask("Provider's reference for this plan (optional)", required=False, inp=inp)
    print("Rights for THIS plan (never assumed; cannot exceed the source agreement):")
    if s.sourceType == "own_work":
        form["permissionStatus"] = "not_needed_own_work"
    else:
        form["permissionStatus"] = _ask("Permission status", ["granted_written", "granted_verbal", "requested", "not_requested", "refused"], inp=inp)
    form["license"] = _ask("Licence / agreement", default=s.license, inp=inp)
    if form["permissionStatus"] in ("requested", "not_requested", "refused"):
        print("  Without granted permission this plan can't be used for training or commercially.")
        form["trainingUseAllowed"] = form["commercialUseAllowed"] = False
    else:
        form["trainingUseAllowed"] = _yes("Training use allowed?", inp=inp) if s.trainingUseAllowed else False
        if form["permissionStatus"] == "granted_verbal" or not s.commercialUseAllowed:
            why = "verbal permission can't cover commercial use" if form["permissionStatus"] == "granted_verbal" else f"source {s.sourceId} doesn't allow commercial use"
            print(f"  Commercial use recorded as NOT allowed ({why}).")
            form["commercialUseAllowed"] = False
        else:
            form["commercialUseAllowed"] = _yes("Commercial use allowed?", inp=inp)
    form["acquisitionDate"] = _ask("Acquisition date (YYYY-MM-DD)", default=now()[:10], inp=inp)
    form["country"] = _ask("Country (ISO code, e.g. GY)", default="GY", inp=inp).upper()
    if form["country"] == "GY":
        form["region"] = _ask("Region", list(GY_REGIONS), default="unknown", inp=inp)
    form["buildingType"] = _ask("Building type", ["detached_house", "semi_detached", "townhouse", "apartment", "mixed_use", "commercial", "other", "unknown"], default="detached_house", inp=inp)
    st = _ask("Storeys (number, or blank if unknown)", required=False, inp=inp)
    form["storeys"] = int(st) if st else None
    feats = load_taxonomy().plan_features
    print("Observable features (comma separated, blank for none): " + ", ".join(feats))
    fs = _ask("Features", required=False, inp=inp)
    form["features"] = [f.strip() for f in fs.split(",") if f.strip()] if fs else []
    docs = []
    print("Documents of this house, one at a time (blank file path to finish):")
    while True:
        f = _ask(f"Document {len(docs) + 1} file", required=False, inp=inp)
        if not f:
            break
        kind = _ask("  kind", ["floor_plan", "elevation", "section", "roof_plan", "site_plan", "fence_plan", "drainage_plan", "detail", "schedule", "other"], inp=inp)
        level = _ask("  level (L0 ground, L1 first…)", required=False, inp=inp) if kind == "floor_plan" else None
        red = _ask("  personal data on this sheet", ["not_reviewed", "none_found", "contains_personal_data"], default="not_reviewed", inp=inp)
        docs.append({"file": f.strip('"'), "kind": kind, "level": level, "redaction": {"status": red}})
    form["documents"] = docs
    form["notes"] = _ask("Notes (optional)", required=False, inp=inp)
    return form
