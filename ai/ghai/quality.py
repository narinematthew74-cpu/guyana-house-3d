"""Quality control: automatic document checks, house checks, annotation quality scores and the
annotation status workflow.

Document checks (need Pillow + numpy; otherwise the document stays `not_checked`, which blocks
intake — a plan nobody has looked at can't be ready):
  unreadable/corrupted file · blank page · resolution · extreme aspect ratio · blur ·
  excessive JPEG compression · faint/low-contrast scan
House checks: missing metadata · duplicate sheets inside the house · missing scale ·
  missing dimensions · annotation validity · rights and redaction.
Annotation quality (0–1 each): geometry, objects, text, dimensions, consistency (+ overall).
Only houses whose annotations pass the gate (overall ≥ 0.8, every part ≥ 0.5) can be accepted.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import dedupe
from .registry import Registry, now
from .schemas import MIN_QUALITY_COMPONENT, MIN_QUALITY_OVERALL, DocQuality, HousePlan, QualityScores, StatusEvent

# Document thresholds (pixels are of the original file).
MIN_SIDE_FAIL = 600
MIN_SIDE_WARN = 1200
MAX_ASPECT_WARN = 4.0
MIN_INK_FAIL = 0.001  # fraction of dark pixels: below this the page is blank
MIN_CONTRAST_WARN = 60  # grey levels between paper and ink
MIN_SHARPNESS_WARN = 15.0  # variance of the Laplacian on a 1024-px copy
MIN_JPEG_QUALITY_FAIL = 30
MIN_JPEG_QUALITY_WARN = 55
MIN_PX_PER_METRE_WARN = 20  # when the scale is known: thinner than ~1 px per 5 cm hides walls


def _jpeg_quality(img) -> int | None:
    """Estimate libjpeg quality (1–100) from the luminance quantisation table."""
    q = getattr(img, "quantization", None)
    if not q or 0 not in q:
        return None
    std = [16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56, 14, 17, 22, 29, 51, 87, 80, 62,
           18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92, 49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99]
    table = list(q[0])
    # Pillow gives the table in zig-zag order; compare sums, which are order-free.
    scale = sum(table) / sum(std) * 100
    quality = (200 - scale) / 2 if scale <= 100 else 5000 / scale
    return max(1, min(100, round(quality)))


def load_image(path: Path, page: int = 1, permitted: bool = False):
    """PIL image of a document (PDF pages rasterized only when permitted). Raises on failure."""
    from PIL import Image

    if path.suffix.lower() == ".pdf":
        from .preprocess import rasterize_pdf

        return rasterize_pdf(path, page=page, dpi=100, permitted=permitted)
    if path.suffix.lower() == ".svg":
        raise ValueError("SVG is vector: use the app's deterministic SVG importer; raster checks don't apply")
    img = Image.open(path)
    img.load()
    return img


def check_document(root: Path, doc, permitted: bool, metres_per_pixel: float | None = None) -> DocQuality:
    try:
        import numpy as np
        from PIL import Image
    except ImportError:
        return DocQuality(status="not_checked", issues=["install ai/requirements-cv.txt to run image checks"], checkedAt=now())
    path = root / (doc.redaction.redactedFile or doc.sourceFile)
    issues, fails, metrics = [], [], {}
    try:
        img = load_image(path, page=doc.page or 1, permitted=permitted)
    except Exception as e:  # corrupted, truncated, unsupported, PDF not permitted…
        if isinstance(e, ValueError) and "SVG" in str(e):
            return DocQuality(status="pass", issues=[str(e)], checkedAt=now())
        return DocQuality(status="fail", issues=[f"unreadable: {type(e).__name__}: {e}"], checkedAt=now())
    w, h = img.size
    metrics.update(width=w, height=h, mode=img.mode, format=img.format)
    jq = _jpeg_quality(img)
    if jq is not None:
        metrics["jpegQuality"] = jq
        if jq < MIN_JPEG_QUALITY_FAIL:
            fails.append(f"heavy JPEG compression (quality ≈ {jq})")
        elif jq < MIN_JPEG_QUALITY_WARN:
            issues.append(f"noticeable JPEG compression (quality ≈ {jq})")
    side = min(w, h)
    if side < MIN_SIDE_FAIL:
        fails.append(f"resolution too low ({w}×{h})")
    elif side < MIN_SIDE_WARN:
        issues.append(f"low resolution ({w}×{h}); ≥ {MIN_SIDE_WARN} px on the short side is better")
    aspect = max(w, h) / max(1, side)
    metrics["aspect"] = round(aspect, 2)
    if aspect > MAX_ASPECT_WARN:
        issues.append(f"unusual aspect ratio {aspect:.1f}:1 (strip, crop or several pages joined?)")
    g = img.convert("L")
    if max(g.size) > 1024:
        f = 1024 / max(g.size)
        g = g.resize((max(1, round(w * f)), max(1, round(h * f))), Image.BOX)
    a = np.asarray(g, dtype=np.float32)
    paper, dark = float(np.percentile(a, 90)), float(np.percentile(a, 1))
    contrast = paper - dark
    ink = float((a < paper - 0.5 * max(contrast, 1)).mean()) if contrast > 5 else 0.0
    lap = a[1:-1, 1:-1] * -4 + a[:-2, 1:-1] + a[2:, 1:-1] + a[1:-1, :-2] + a[1:-1, 2:]
    sharp = float(lap.var() / 100) if a.shape[0] > 2 and a.shape[1] > 2 else 0.0
    metrics.update(inkFraction=round(ink, 5), contrast=round(contrast, 1), sharpness=round(sharp, 2))
    if ink < MIN_INK_FAIL:
        fails.append("blank or nearly blank page")
    elif contrast < MIN_CONTRAST_WARN:
        issues.append(f"faint / low-contrast scan (contrast {contrast:.0f})")
    if ink >= MIN_INK_FAIL and sharp < MIN_SHARPNESS_WARN:
        issues.append(f"blurry (sharpness {sharp:.1f})")
    if metres_per_pixel:
        ppm = 1 / metres_per_pixel
        metrics["pxPerMetre"] = round(ppm, 1)
        if ppm < MIN_PX_PER_METRE_WARN:
            issues.append(f"only {ppm:.0f} px per metre at the stated scale")
    status = "fail" if fails else ("warn" if issues else "pass")
    return DocQuality(status=status, issues=fails + issues, metrics=metrics, checkedAt=now())


def house_issues(root: Path, h: HousePlan) -> tuple[list[str], list[str]]:
    """(blockers, warnings) for intake readiness and the quality report."""
    from .dataset import read_annotation
    from .validate import validate_annotation

    blockers, warns = [], []
    if not h.trainingUseAllowed:
        blockers.append("no training permission recorded")
    for d in h.documents:
        if d.redaction.status not in ("redacted", "none_found", "not_applicable"):
            blockers.append(f"{d.documentId}: personal data not reviewed/redacted ({d.redaction.status})")
        if d.quality.status == "fail":
            blockers.append(f"{d.documentId}: failed quality checks ({'; '.join(d.quality.issues)})")
        elif d.quality.status == "not_checked":
            blockers.append(f"{d.documentId}: quality not checked")
        elif d.quality.status == "warn":
            warns += [f"{d.documentId}: {i}" for i in d.quality.issues]
        if d.duplicate.status == "exact_duplicate":
            blockers.append(f"{d.documentId}: exact duplicate of {', '.join(m.documentId for m in d.duplicate.matches)}")
        elif d.duplicate.status in ("near_duplicate", "suspected_duplicate"):
            warns.append(f"{d.documentId}: {d.duplicate.status.replace('_', ' ')} of {', '.join(m.documentId for m in d.duplicate.matches)} (kept in the same split; confirm same/different design)")
        elif d.duplicate.status == "unchecked":
            warns.append(f"{d.documentId}: perceptual duplicate check not run (sha256 only)")
        if d.kind == "floor_plan" and not d.level:
            warns.append(f"{d.documentId}: floor plan without a level (L0, L1…)")
        if d.kind == "floor_plan" and d.scale.status == "unknown":
            warns.append(f"{d.documentId}: scale unknown — annotate dimension lines (or record a stated scale)")
        if d.annotationFile:
            p = root / d.annotationFile
            if p.exists():
                ann = read_annotation(p)
                rep = validate_annotation(ann)
                blockers += [f"{d.documentId}: annotation error: {e}" for e in rep.errors[:10]]
                if d.kind == "floor_plan" and not any(o.label == "dimension" for o in ann.objects):
                    warns.append(f"{d.documentId}: no dimensions annotated")
    if not any(d.kind == "floor_plan" for d in h.documents):
        warns.append("no floor plan among the documents")
    if h.storeys is None:
        warns.append("storeys unknown")
    if h.buildingType == "unknown":
        warns.append("building type unknown")
    if h.country == "unknown":
        warns.append("country unknown")
    floors = {d.level for d in h.documents if d.kind == "floor_plan" and d.level and d.level.startswith("L")}
    if h.storeys and floors and len(floors) < h.storeys:
        warns.append(f"{h.storeys} storeys but floor plans for only {', '.join(sorted(floors))}")
    # Duplicate sheets inside the house (same drawing scanned twice).
    docs = [d for d in h.documents if d.perceptualHash]
    for i, a in enumerate(docs):
        for b in docs[i + 1 :]:
            near, dist = dedupe.is_near(a.perceptualHash.model_dump(), b.perceptualHash.model_dump())
            if near:
                warns.append(f"{a.documentId} and {b.documentId} look like the same sheet (pHash distance {dist})")
    return blockers, warns


def annotation_quality(root: Path, h: HousePlan) -> QualityScores:
    """Automatic scores from the annotations themselves (a reviewer still has to look)."""
    from .dataset import read_annotation
    from .normalize import normalize
    from .to_house import ConversionError, to_house
    from .validate import validate_annotation

    anns, details = [], []
    for d in h.documents:
        if d.annotationFile and (root / d.annotationFile).exists():
            anns.append(read_annotation(root / d.annotationFile))
    floor_docs = [d for d in h.documents if d.kind == "floor_plan"]
    if not anns or not floor_docs:
        return QualityScores(details=["no annotations"], computedAt=now(), method="auto-v1")
    errors = sum(len(validate_annotation(a).errors) for a in anns)
    n_obj = sum(len(a.objects) for a in anns) or 1
    plan = normalize(anns, h.houseId)
    # geometry: straight wall bands with a centre-line, openings sitting in a wall, few invalid shapes
    walls = plan.walls
    wall_ok = sum(1 for w in walls if w.centerline) / len(walls) if walls else 0.0
    openings = plan.doors + plan.windows
    located = {r.source for r in plan.relationships if r.type == "located_on"}
    open_ok = sum(1 for o in openings if o.id in located) / len(openings) if openings else 1.0
    geometry = round(max(0.0, (0.6 * wall_ok + 0.4 * open_ok) - errors / n_obj), 3)
    if not walls:
        details.append("no walls annotated")
    # objects: required attributes known
    objs = walls + plan.rooms + plan.doors + plan.windows + plan.stairs
    known = sum(1 for o in objs if not o.unknown) / len(objs) if objs else 0.0
    objects = round(known, 3)
    # text: rooms with a name or a type
    rooms = plan.rooms
    text = round(sum(1 for r in rooms if r.name or r.roomType not in ("unknown", "other")) / len(rooms), 3) if rooms else 0.0
    if not rooms:
        details.append("no rooms annotated")
    # dimensions: floor plans with a scale, dimension values readable
    dims = plan.dimensions
    with_value = sum(1 for d in dims if d.valueM is not None) / len(dims) if dims else 0.0
    scaled = sum(1 for s in plan.sheets if s.kind == "floor_plan" and s.scale.status != "unknown") / max(1, sum(1 for s in plan.sheets if s.kind == "floor_plan"))
    dimensions = round(0.5 * scaled + 0.5 * with_value, 3)
    if not dims:
        details.append("no dimensions annotated")
    # consistency: every annotated floor level converts to a valid HouseModel without surprises
    conv_scores = []
    for lvl in sorted({s.level for s in plan.sheets if s.kind == "floor_plan" and s.level}):
        try:
            res = to_house(plan, level=lvl)
            n = max(1, len(res.house["walls"]) + len(res.house["openings"]))
            conv_scores.append(0.0 if res.errors else max(0.0, 1 - len([w for w in res.warnings if "skipped" in w]) / n))
            details += [f"{lvl}: {e}" for e in res.errors]
        except ConversionError as e:
            conv_scores.append(0.0)
            details.append(f"{lvl}: {e}")
    consistency = round(sum(conv_scores) / len(conv_scores), 3) if conv_scores else 0.0
    parts = [geometry, objects, text, dimensions, consistency]
    overall = round(0.3 * geometry + 0.2 * objects + 0.15 * text + 0.15 * dimensions + 0.2 * consistency, 3)
    q = QualityScores(geometry=geometry, objects=objects, text=text, dimensions=dimensions, consistency=consistency, overall=overall, computedAt=now(), method="auto-v1", details=details)
    ok, why = q.passes()
    if not ok:
        q.details.extend(why)
    assert all(0 <= p <= 1 for p in parts)
    return q


# --- annotation status workflow ------------------------------------------------------

TRANSITIONS = {
    "unannotated": {"annotating", "rejected"},
    "annotating": {"self_reviewed", "rejected"},
    "self_reviewed": {"expert_reviewed", "annotating", "rejected"},
    "expert_reviewed": {"accepted", "annotating", "rejected"},
    "accepted": {"annotating", "rejected"},  # re-opened for corrections
    "rejected": {"annotating"},
}


class StatusError(ValueError):
    pass


def set_status(reg: Registry, house_id: str, new: str, by: str, note: str | None = None) -> HousePlan:
    """Move a house's annotation through the workflow, with the checks each step needs."""
    root = reg.root
    h = reg.house(house_id)
    a = h.annotation
    if new not in TRANSITIONS.get(a.status, set()):
        raise StatusError(f"{house_id}: cannot go from {a.status} to {new} (allowed: {', '.join(sorted(TRANSITIONS[a.status])) or 'none'})")
    if not by or not by.strip():
        raise StatusError("say who made the change (--by initials)")
    upd = a.model_dump()
    if new == "annotating":
        if h.intakeStatus != "ready_for_annotation":
            raise StatusError(f"{house_id}: intake is {h.intakeStatus}; fix the intake issues first")
        if by not in upd["annotators"]:
            upd["annotators"].append(by)
    if new == "self_reviewed":
        missing = [d.documentId for d in h.documents if d.kind == "floor_plan" and not d.annotationFile]
        if missing:
            raise StatusError(f"{house_id}: floor plans not annotated yet: {', '.join(missing)}")
        blockers, _ = house_issues(root, h)
        errs = [b for b in blockers if "annotation error" in b]
        if errs:
            raise StatusError(f"{house_id}: fix annotation errors first: " + "; ".join(errs[:5]))
    if new == "expert_reviewed":
        if by in upd["annotators"]:
            raise StatusError("the expert review must be done by someone other than the annotator")
        if by not in upd["reviewers"]:
            upd["reviewers"].append(by)
    if new == "accepted":
        q = annotation_quality(root, h)
        upd["quality"] = q.model_dump()
        ok, why = q.passes()
        if not ok:
            raise StatusError(f"{house_id}: quality gate not met: {'; '.join(why)} (overall ≥ {MIN_QUALITY_OVERALL}, each ≥ {MIN_QUALITY_COMPONENT})")
        if not upd.get("taxonomyVersion"):
            from .taxonomy import load_taxonomy

            upd["taxonomyVersion"] = load_taxonomy().version
    if new == "rejected":
        if not note:
            raise StatusError("say why it is rejected (--note)")
        upd["rejectedReason"] = note
    upd["status"] = new
    upd["history"].append(StatusEvent(status=new, at=now(), by=by, note=note).model_dump())
    return reg.save_house(h.model_copy(update={"annotation": type(a).model_validate(upd)}))


def quality_report(reg: Registry, house_ids: list[str] | None = None, recheck_images: bool = True) -> dict:
    """Run document checks, house checks and annotation scores; update the registry; return a report."""
    rows = []
    for hid, h in sorted(reg.houses().items()):
        if house_ids and hid not in house_ids:
            continue
        permitted = h.permissionStatus in ("granted_written", "granted_verbal", "not_needed_own_work", "not_needed_synthetic")
        docs = []
        for d in h.documents:
            if recheck_images or d.quality.status == "not_checked":
                d = d.model_copy(update={"quality": check_document(reg.root, d, permitted, d.scale.metresPerPixel)})
            docs.append(d)
        h = h.model_copy(update={"documents": docs})
        blockers, warns = house_issues(reg.root, h)
        upd = {"documents": docs, "intakeIssues": blockers + warns}
        if h.intakeStatus in ("draft", "blocked", "ready_for_annotation"):
            upd["intakeStatus"] = "blocked" if blockers else "ready_for_annotation"
            if h.split in ("train", "validation", "test") and blockers:
                upd["intakeStatus"] = h.intakeStatus  # never un-ready a house already in a split; report it
        if any(d.annotationFile for d in docs):
            upd["annotation"] = h.annotation.model_copy(update={"quality": annotation_quality(reg.root, h)}) if h.annotation.status != "accepted" else h.annotation
        h = reg.save_house(h.model_copy(update=upd))
        rows.append({"houseId": hid, "intakeStatus": h.intakeStatus, "annotationStatus": h.annotation.status, "blockers": blockers, "warnings": warns,
                     "documents": {d.documentId: {"status": d.quality.status, "issues": d.quality.issues, "metrics": d.quality.metrics} for d in h.documents},
                     "annotationQuality": h.annotation.quality.model_dump(exclude={"details"})})
    return {"generatedAt": now(), "houses": rows, "summary": {
        "houses": len(rows),
        "ready": sum(1 for r in rows if r["intakeStatus"] == "ready_for_annotation"),
        "blocked": sum(1 for r in rows if r["intakeStatus"] == "blocked"),
        "documentsFailed": sum(1 for r in rows for d in r["documents"].values() if d["status"] == "fail"),
        "documentsWarn": sum(1 for r in rows for d in r["documents"].values() if d["status"] == "warn"),
    }}


def quality_markdown(rep: dict) -> str:
    s = rep["summary"]
    out = [f"# Quality report ({rep['generatedAt']})", "", f"Houses: {s['houses']} · ready for annotation: {s['ready']} · blocked: {s['blocked']} · documents failed: {s['documentsFailed']} · with warnings: {s['documentsWarn']}", ""]
    for r in rep["houses"]:
        out.append(f"## {r['houseId']} — {r['intakeStatus']}, annotation {r['annotationStatus']}")
        for b in r["blockers"]:
            out.append(f"- **blocker:** {b}")
        for w in r["warnings"]:
            out.append(f"- warning: {w}")
        q = r["annotationQuality"]
        if q.get("overall") is not None:
            out.append(f"- annotation quality: overall {q['overall']} (geometry {q['geometry']}, objects {q['objects']}, text {q['text']}, dimensions {q['dimensions']}, consistency {q['consistency']})")
        out.append("")
    return "\n".join(out)


def write_report(path: Path, rep: dict, markdown: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.with_suffix(".json").write_text(json.dumps(rep, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    path.with_suffix(".md").write_text(markdown, encoding="utf-8")
