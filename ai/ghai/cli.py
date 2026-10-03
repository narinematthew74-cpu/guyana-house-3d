"""Command line: python -m ghai <command> …  (run from the ai/ folder)

Dataset root: --root, else $GHAI_DATA, else ai/datasets. `--synthetic` works on the separate
synthetic registry (<root>/synthetic) instead of the real one.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from .dataset import data_root, house_dir, processed_path, read_annotation, rel, write_annotation, write_json
from .registry import Registry, now, write_inventory
from .schemas import SCHEMA_MODELS, Source
from .taxonomy import cvat_label_config, load_taxonomy, taxonomy_problems

AI_DIR = Path(__file__).resolve().parent.parent


def _root(a) -> Path:
    return Path(a.root) if a.root else data_root()


def _reg(a) -> Registry:
    return Registry(_root(a), synthetic=getattr(a, "synthetic", False))


def _json(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _form(path) -> dict:
    """A filled-in form: JSON with optional "$comment" keys (dropped)."""
    return {k: v for k, v in _json(path).items() if not k.startswith("$")}


# --- taxonomy / schemas ----------------------------------------------------------------


def cmd_taxonomy(a):
    raw = _json(AI_DIR / "taxonomy" / "labels.v1.json")
    probs = taxonomy_problems(raw)
    tax = load_taxonomy()
    print(f"taxonomy {tax.version}: {len(tax.labels)} labels, {len(tax.plan_features)} plan features")
    for l in tax.labels:
        req = [x.name for x in l.attributes if x.required]
        print(f"  {l.group:13s} {l.id:22s} {'/'.join(l.geometry):22s} required: {', '.join(req) or '-'}")
    for p in probs:
        print("PROBLEM:", p)
    if a.markdown and not probs:
        from .taxonomy import taxonomy_markdown

        Path(a.markdown).write_text(taxonomy_markdown(tax), encoding="utf-8")
        print(f"wrote {a.markdown}")
    return 1 if probs else 0


def cmd_cvat_labels(a):
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cvat_label_config(load_taxonomy()), indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out} — paste it into CVAT: Project → Constructor → Raw")
    return 0


def cmd_schemas(a):
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.schema.json"):
        if old.name.split(".")[0] not in SCHEMA_MODELS:
            old.unlink()
    for name, model in SCHEMA_MODELS.items():
        (out / f"{name}.schema.json").write_text(json.dumps(model.model_json_schema(by_alias=True), indent=2) + "\n", encoding="utf-8")
        print(f"wrote {out / (name + '.schema.json')}")
    return 0


# --- sources, intake, registry ----------------------------------------------------------------


def _why(e) -> list[str]:
    """Plain reasons from a pydantic ValidationError (no traceback)."""
    out = []
    for err in e.errors():
        msg = err.get("msg", "")
        msg = msg[len("Value error, "):] if msg.startswith("Value error, ") else msg
        loc = ".".join(str(x) for x in err.get("loc", ()))
        out.append(f"{loc}: {msg}" if loc else msg)
    return out


def _rights_questions(permission: str) -> dict:
    """Ask only the rights questions the permission can support, and explain the rest."""
    from .intake import _yes

    if permission in ("requested", "not_requested", "refused"):
        print("  Without granted permission these plans can't be used for training or commercially.")
        print("  (You can still register them; update the source once permission is granted.)")
        return {"trainingUseAllowed": False, "commercialUseAllowed": False, "redistributionAllowed": False}
    out = {"trainingUseAllowed": _yes("Training use allowed?")}
    if permission == "granted_verbal":
        print("  Commercial use needs WRITTEN permission (a signed note, email or WhatsApp message you keep).")
        print("  Recorded as: commercial use NOT allowed. Get it in writing and register a new source to allow it.")
        out["commercialUseAllowed"] = False
    else:
        out["commercialUseAllowed"] = _yes("Commercial use allowed?")
    out["redistributionAllowed"] = _yes("Redistribution allowed (sharing their plans with others)?")
    return out


def cmd_source_add(a):
    reg = _reg(a)
    if a.form:
        data = _form(a.form)
    else:
        from .intake import _ask

        print("A source is whoever provides plans, with the agreement that covers them.")
        st = _ask("Source type", ["user_provided", "licensed_private", "public", "own_work"])
        data = {
            "sourceType": st,
            "name": _ask("Short name (initials/role, no contact details)"),
            "owner": _ask("Rights holder (initials/role/organisation)"),
        }
        if st == "own_work":
            data["permissionStatus"] = "not_needed_own_work"
            print("  Own work: no permission needed.")
        else:
            data["permissionStatus"] = _ask("Permission", ["granted_written", "granted_verbal", "requested", "not_requested", "refused"])
        data["permissionEvidence"] = _ask("Where the signed agreement is kept (optional)", required=False)
        data["license"] = _ask("Licence / agreement name (what they agreed to, in plain words)")
        data.update(_rights_questions(data["permissionStatus"]))
        data["agreementDate"] = _ask("Agreement date (YYYY-MM-DD, optional)", required=False)
        data["scope"] = _ask("Which plans it covers (optional)", required=False)
    data.setdefault("sourceId", reg.next_source_id())
    try:
        s = Source.model_validate(data)
    except ValidationError as e:
        print("NOT SAVED: " + "; ".join(_why(e)))
        return 1
    if (reg.sources_dir / f"{s.sourceId}.json").exists():
        print(f"ERROR: {s.sourceId} already exists")
        return 1
    reg.save_source(s)
    print(f"registered {s.sourceId}: {s.name} — training {'yes' if s.trainingUseAllowed else 'no'}, commercial {'yes' if s.commercialUseAllowed else 'no'}")
    return 0


def cmd_intake(a):
    from .intake import IntakeError, intake, interactive_form

    reg = _reg(a)
    try:
        form = _form(a.form) if a.form else interactive_form(reg)
        res = intake(reg, form, a.files)
    except IntakeError as e:
        print(f"REFUSED: {e}")
        return 1
    except ValidationError as e:
        print("REFUSED: " + "; ".join(_why(e)))
        return 1
    print(res.summary())
    return 0


def cmd_list(a):
    reg = _reg(a)
    for hid, h in reg.houses().items():
        print(f"{hid}  {h.intakeStatus:21s} {h.annotation.status:16s} {h.split:10s} {h.country}/{h.region:20s} storeys {h.storeys or '?'}  docs {h.documentCount} ({', '.join(h.documentTypes)})")
    return 0


def cmd_verify(a):
    rep = _reg(a).validate(check_files=a.check_files)
    for w in rep.warnings:
        print("warning:", w)
    for e in rep.errors:
        print("ERROR:", e)
    print("registry OK" if rep.ok else f"registry has {len(rep.errors)} error(s)")
    return 0 if rep.ok else 1


def _doc(h, doc_id):
    for d in h.documents:
        if d.documentId == doc_id:
            return d
    raise SystemExit(f"ERROR: {doc_id} is not a document of {h.houseId}")


def _replace_doc(h, d):
    return h.model_copy(update={"documents": [d if x.documentId == d.documentId else x for x in h.documents]})


def cmd_redact(a):
    """Black out personal data on a copy; or record that a sheet has none."""
    from .dedupe import sha256_file

    reg = _reg(a)
    h = reg.house(a.house)
    d = _doc(h, a.doc)
    if a.none_found:
        red = d.redaction.model_copy(update={"status": "none_found", "by": a.by, "at": now()})
    else:
        from PIL import Image, ImageDraw

        boxes = [[int(v) for v in b.split(",")] for b in a.box or []]
        if not boxes or any(len(b) != 4 for b in boxes):
            print("ERROR: give --box x0,y0,x1,y1 (repeatable), or --none-found")
            return 1
        if d.fileType not in ("png", "jpg", "tif"):
            print("ERROR: redact raster sheets; export PDF pages as PNG first (preprocess) and ingest those")
            return 1
        img = Image.open(reg.root / d.sourceFile)
        img.load()
        img = img.convert("RGB")
        dr = ImageDraw.Draw(img)
        for b in d.redaction.boxes + boxes:
            dr.rectangle(b, fill="black")
        out = house_dir(reg.root, h.houseId) / "processed" / f"{d.documentId}.redacted.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        img.save(out)
        red = d.redaction.model_copy(update={"status": "redacted" if a.all_removed else "contains_personal_data", "redactedFile": rel(reg.root, out),
                                             "redactedSha256": sha256_file(out), "boxes": d.redaction.boxes + boxes, "by": a.by, "at": now()})
    # A new redaction invalidates older working images.
    d = d.model_copy(update={"redaction": red, "processedFile": None, "processedSha256": None, "transformFile": None})
    h = reg.save_house(_replace_doc(h, d))
    write_inventory(reg.root, h)
    print(f"{d.documentId}: redaction {red.status}" + ("" if red.status != "contains_personal_data" else " — add --all-removed when nothing personal remains"))
    print("run `quality-check` to refresh the intake status")
    return 0


def cmd_set_scale(a):
    """Record a drawing's scale explicitly (never inferred silently)."""
    from .dimensions import metres_per_pixel, parse_length, parse_scale

    reg = _reg(a)
    h = reg.house(a.house)
    d = _doc(h, a.doc)
    if a.mpp:
        scale = {"metresPerPixel": a.mpp, "status": "known", "basis": a.basis or "stated_scale", "note": a.note}
    elif a.stated:
        ratio = parse_scale(a.stated)
        dpi = a.dpi or d.dpi
        if not ratio or not dpi:
            print("ERROR: need a readable scale (e.g. '1:100') and the scan DPI (--dpi, or recorded in the file)")
            return 1
        scale = {"metresPerPixel": metres_per_pixel(ratio, dpi), "status": "known", "basis": "stated_scale", "note": f"{a.stated} at {dpi:g} dpi"}
    elif a.dimension and a.pixels:
        ln = parse_length(a.dimension)
        if ln.metres is None:
            print(f"ERROR: '{a.dimension}' has no unit — write it with its unit (e.g. 3600mm or 12'-0\")")
            return 1
        scale = {"metresPerPixel": ln.metres / a.pixels, "status": "known", "basis": "dimension", "note": f"{a.dimension} over {a.pixels:g} px"}
    else:
        print("ERROR: give --mpp, or --stated 1:100 [--dpi], or --dimension 12'-0\" --pixels 480")
        return 1
    d = d.model_copy(update={"scale": d.scale.model_validate(scale), **({"defaultDimensionUnit": a.unit} if a.unit else {})})
    reg.save_house(_replace_doc(h, d))
    print(f"{d.documentId}: {scale['metresPerPixel']:.6f} m/px ({scale['basis']}: {scale.get('note') or ''})")
    return 0


def cmd_quality_check(a):
    from .quality import quality_markdown, quality_report, write_report

    reg = _reg(a)
    rep = quality_report(reg, a.houses or None, recheck_images=not a.keep_image_checks)
    md = quality_markdown(rep)
    out = reg.root / "reports" / f"quality-{now()[:10]}"
    write_report(out, rep, md)
    print(md)
    print(f"wrote {out}.md / .json")
    return 0


def cmd_status(a):
    from .quality import StatusError, set_status

    try:
        h = set_status(_reg(a), a.house, a.status, a.by, a.note)
    except StatusError as e:
        print(f"REFUSED: {e}")
        return 1
    q = h.annotation.quality
    print(f"{h.houseId}: annotation {h.annotation.status}" + (f" (quality {q.overall})" if q.overall is not None else ""))
    return 0


def cmd_split(a):
    from .splits import assign_splits

    for n in assign_splits(_reg(a), dry_run=a.dry_run):
        print(n)
    return 0


def cmd_build_manifest(a):
    from .manifests import build

    reg = _reg(a)
    rep = reg.validate()
    if not rep.ok:
        for e in rep.errors:
            print("ERROR:", e)
        print("fix the registry before building a training manifest")
        return 1
    tm, fe = build(reg, commercial_only=a.commercial_only, min_quality=a.min_quality)
    print(f"{tm.manifestId}: training {tm.counts} (test split not included)")
    print(f"{fe.manifestId}: final evaluation {fe.counts} — use only for the final report; every use is logged")
    for e in (tm.excluded + fe.excluded)[:50]:
        print(f"  not included: {e['houseId']} ({e['split']}): {e['reason']}")
    return 0


def cmd_dataset_report(a):
    from .report import dataset_report, report_markdown

    root = _root(a)
    rep = dataset_report(root)
    md = report_markdown(rep)
    out = root / "reports" / "dataset-report"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".md").write_text(md, encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps(rep, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(rep, indent=1, ensure_ascii=False) if a.json else md)
    return 0


# --- documents and annotations -----------------------------------------------------------------------


def cmd_preprocess(a):
    from .dedupe import sha256_file
    from .preprocess import preprocess
    from .schemas import REDACTION_DONE

    reg = _reg(a)
    h = reg.house(a.house)
    permitted = h.permissionStatus in ("granted_written", "granted_verbal", "not_needed_own_work", "not_needed_synthetic")
    for d in h.documents:
        if d.redaction.status not in REDACTION_DONE:
            print(f"{d.documentId}: skipped — review/redact personal data first ({d.redaction.status})")
            continue
        if d.fileType == "svg":
            print(f"{d.documentId}: SVG — use the app's deterministic SVG importer")
            continue
        src = reg.root / (d.redaction.redactedFile or d.sourceFile)
        dst = processed_path(reg.root, h.houseId, d.documentId)
        try:
            t = preprocess(src, dst, max_side=a.max_side, page=d.page or 1, permitted=permitted, metres_per_pixel=d.scale.metresPerPixel)
        except Exception as e:
            print(f"{d.documentId}: skipped — {e}")
            continue
        tf = dst.with_suffix(".transform.json")
        write_json(tf, t.as_dict())
        d = d.model_copy(update={"processedFile": rel(reg.root, dst), "processedSha256": sha256_file(dst), "transformFile": rel(reg.root, tf)})
        h = _replace_doc(h, d)
        print(f"{d.documentId}: {t.sourceWidth}×{t.sourceHeight} → {t.width}×{t.height} (scale ×{t.scale:.4f}) → {d.processedFile}")
    h = reg.save_house(h)
    write_inventory(reg.root, h)
    return 0


def _image_scale(root: Path, d, image_name: str) -> float | None:
    """metres per pixel of the image that was annotated (original, redacted copy or processed image)."""
    mpp = d.scale.metresPerPixel
    if mpp and d.processedFile and Path(d.processedFile).name == image_name and d.transformFile:
        t = _json(root / d.transformFile)
        return mpp / t["scale"]
    return mpp


def cmd_import_cvat(a):
    from .cvat import convert_cvat_xml
    from .dedupe import sha256_file
    from .validate import validate_annotation

    reg = _reg(a)
    houses = reg.houses()
    meta, where = {}, {}
    for h in houses.values():
        for d in h.documents:
            names = {Path(d.sourceFile).name, d.originalFilename}
            if d.processedFile:
                names.add(Path(d.processedFile).name)
            if d.redaction.redactedFile:
                names.add(Path(d.redaction.redactedFile).name)
            for n in names:
                meta[n] = {"houseId": h.houseId, "documentId": d.documentId, "sheetKind": d.kind if d.kind in ("floor_plan", "elevation", "section", "roof_plan", "site_plan", "fence_plan", "drainage_plan") else "other",
                           "level": d.level or "L0", "metresPerPixel": _image_scale(reg.root, d, n), "sha256": None}
                where[n] = (h.houseId, d.documentId)
    conv = convert_cvat_xml(Path(a.xml).read_text(encoding="utf-8"), meta, annotator=a.annotator)
    for p in conv.problems:
        print("problem:", p)
    bad = 0
    for ann in conv.annotations:
        key = Path(ann.image.file).name
        if key not in where:
            print(f"ERROR: image {ann.image.file} is not a registered document — run intake first")
            bad += 1
            continue
        hid, did = where[key]
        h = reg.house(hid)
        d = _doc(h, did)
        ann = ann.model_copy(update={"defaultDimensionUnit": d.defaultDimensionUnit})
        rep = validate_annotation(ann)
        for e in rep.errors:
            print(f"ERROR {did}: {e}")
        for r in rep.needs_review:
            print(f"needs review {did}: {r}")
        if rep.errors and not a.force:
            bad += 1
            continue
        target = house_dir(reg.root, hid) / "annotations" / f"{did}.ghx.json"
        write_annotation(ann, target)
        raw_dir = house_dir(reg.root, hid) / "annotations" / "cvat"
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / f"{now()[:19].replace(':', '')}-{Path(a.xml).name}").write_bytes(Path(a.xml).read_bytes())
        d = d.model_copy(update={"annotationFile": rel(reg.root, target), "annotationSha256": sha256_file(target)})
        h = _replace_doc(h, d)
        if h.annotation.status == "unannotated" and h.intakeStatus == "ready_for_annotation":
            from .schemas import StatusEvent

            ai = h.annotation.model_copy(update={"status": "annotating", "annotators": sorted(set(h.annotation.annotators) | {a.annotator}),
                                                 "history": [*h.annotation.history, StatusEvent(status="annotating", at=now(), by=a.annotator, note="CVAT import")]})
            h = h.model_copy(update={"annotation": ai})
        elif h.annotation.status in ("self_reviewed", "expert_reviewed", "accepted"):
            print(f"note {hid}: annotations changed after {h.annotation.status} — move it back to 'annotating' and review again")
        reg.save_house(h)
        print(f"{did}: {len(ann.objects)} objects → {rel(reg.root, target)}")
    return 1 if bad else 0


def cmd_to_cvat(a):
    from .cvat import to_cvat_xml

    anns = [read_annotation(Path(p)) for p in a.annotations]
    Path(a.out).write_text(to_cvat_xml(anns, task_name=a.task), encoding="utf-8")
    print(f"wrote {a.out} — import into CVAT as 'CVAT 1.1' to review/correct")
    return 0


def cmd_validate_annotation(a):
    from .validate import validate_annotation

    rc = 0
    for p in a.files:
        rep = validate_annotation(_json(p))
        print(f"{p}: {'OK' if rep.ok else 'INVALID'} ({len(rep.errors)} errors, {len(rep.warnings)} warnings, {len(rep.needs_review)} need review)")
        for e in rep.errors:
            print("  ERROR:", e)
        for w in rep.warnings:
            print("  warning:", w)
        for r in rep.needs_review:
            print("  needs review:", r)
        rc |= 0 if rep.ok else 1
    return rc


def cmd_ocr(a):
    from PIL import Image

    from .ocr import OcrUnavailable, TesseractEngine, ocr_to_annotation, run_ocr

    reg = _reg(a)
    h = reg.house(a.house)
    d = _doc(h, a.doc)
    try:
        engine = TesseractEngine()
    except OcrUnavailable as e:
        print(f"ERROR: {e}")
        return 1
    img_rel = d.training_image()
    img = Image.open(reg.root / img_rel)
    res = run_ocr(img, h.houseId, d.documentId, img_rel, engine)
    out_dir = house_dir(reg.root, h.houseId) / "annotations"
    write_json(out_dir / f"{d.documentId}.ocr.json", res.model_dump(by_alias=True))
    ann = ocr_to_annotation(res, min_confidence=a.min_confidence, level=d.level or "L0", metres_per_pixel=_image_scale(reg.root, d, Path(img_rel).name))
    ann = ann.model_copy(update={"defaultDimensionUnit": d.defaultDimensionUnit})
    write_annotation(ann, out_dir / f"{d.documentId}.ocr.ghx.json")
    from collections import Counter

    print(f"{d.documentId}: {len(res.blocks)} text blocks ({dict(Counter(b.classification for b in res.blocks))}); {len(ann.objects)} objects for review → {d.documentId}.ocr.ghx.json")
    print("Review them in CVAT (python -m ghai to-cvat … ) before they become part of the annotation.")
    return 0


def _house_annotations(reg, h, with_ocr=False):
    anns = []
    for d in h.documents:
        if d.annotationFile and (reg.root / d.annotationFile).exists():
            ann = read_annotation(reg.root / d.annotationFile)
            if with_ocr:
                o = house_dir(reg.root, h.houseId) / "annotations" / f"{d.documentId}.ocr.ghx.json"
                if o.exists():
                    extra = read_annotation(o)
                    ann = ann.model_copy(update={"objects": ann.objects + [x.model_copy(update={"id": f"ocr:{x.id}"}) for x in extra.objects]})
            anns.append(ann)
    return anns


def cmd_normalize(a):
    from .graph import Graph
    from .normalize import normalize

    reg = _reg(a)
    h = reg.house(a.house)
    anns = _house_annotations(reg, h, a.with_ocr)
    if not anns:
        print("ERROR: no annotations for this house yet")
        return 1
    plan = normalize(anns, h.houseId)
    out = Path(a.out) if a.out else house_dir(reg.root, h.houseId) / "annotations" / f"{h.houseId}.normalized-plan.json"
    write_json(out, plan.model_dump(by_alias=True))
    print(f"wrote {out}: {len(plan.levels)} level(s), {len(plan.walls)} walls, {len(plan.rooms)} rooms, {len(plan.doors)} doors, {len(plan.windows)} windows, {len(plan.stairs)} stairs")
    print("relationships:", Graph(plan).summary())
    for w in plan.warnings:
        print("warning:", w)
    return 0


def cmd_to_house(a):
    from .schemas import NormalizedPlan
    from .to_house import project_document, to_house

    plan = NormalizedPlan.model_validate(_json(a.plan))
    res = to_house(plan, level=a.level)
    for w in res.warnings:
        print("warning:", w)
    for e in res.errors:
        print("ERROR:", e)
    if res.errors and not a.force:
        return 1
    doc = project_document(res.house, project_id=f"ai-{plan.source.get('houseId', 'plan')}", name=res.house["name"])
    Path(a.out).write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {a.out} — open it in the app with Open project")
    return 0


# --- synthetic data and models ------------------------------------------------------------------------


def cmd_synth(a):
    from .synthetic import register_synthetic

    reg = Registry(_root(a), synthetic=True)
    ids = [register_synthetic(reg, a.first_seed + i).houseId for i in range(a.n)]
    from .splits import assign_splits

    assign_splits(reg)
    print(f"registered {len(ids)} synthetic houses ({ids[0]} … {ids[-1]}) under {reg.root} — pipeline testing only")
    return 0


def _load_manifest(path):
    from .schemas import TrainingManifest

    return TrainingManifest.model_validate(_json(path))


def _samples(reg_root: Path, m, split: str):
    from .baseline.features import load_gray

    out = []
    for h in m.splits.get(split, []):
        for d in h.documents:
            if d.kind != "floor_plan":
                continue
            out.append((load_gray(reg_root / d.image), read_annotation(reg_root / d.annotation)))
    return out


def _manifest_root(a, m) -> Path:
    root = _root(a)
    return root / "synthetic" if m.registry == "synthetic" else root


def cmd_train(a):
    if not a.manifest:  # public datasets → PyTorch U-Net
        from .cli_public import cmd_train_nn

        return cmd_train_nn(a, _root(a))
    from .baseline import model as bm

    if not a.out:
        print("ERROR: --out is required with --manifest (Phase 2 baseline)")
        return 2
    m = _load_manifest(a.manifest)
    if m.purpose != "training":
        print("REFUSED: that is a final-evaluation manifest; the test set is never used for training")
        return 1
    root = _manifest_root(a, m)
    samples = _samples(root, m, "train")
    if not samples:
        print("ERROR: no training sheets in this manifest (only ACCEPTED houses are included)")
        return 1
    model = bm.train(samples, per_class=a.per_class, augment_copies=a.augment_copies,
                     data_description={"manifestId": m.manifestId, "manifestChecksum": m.checksum, "registry": m.registry, "filters": m.filters,
                                       "houses": len(m.splits.get("train", [])), "description": f"{m.manifestId} ({m.registry} data, {len(m.splits.get('train', []))} houses)"})
    bm.save(model, a.out)
    print(f"trained on {len(samples)} sheets ({model.meta['trainPixels']} pixels) in {model.meta['trainSeconds']} s → {a.out}")
    return 0


def cmd_infer(a):
    image = a.input or a.image
    if not image:
        print("ERROR: give the plan image: --input PLAN")
        return 2
    if not (a.model and str(a.model).endswith(".joblib")):  # PyTorch run (default: newest)
        from .cli_public import cmd_infer_nn

        return cmd_infer_nn(a, image)
    a.image = image
    if not a.out:
        print("ERROR: --out is required for the Phase 2 baseline model")
        return 2
    from .baseline import model as bm
    from .baseline.features import load_gray
    from .evaluate import predict_sheet
    from .visualize import overlay

    model = bm.load(a.model)
    gray = load_gray(a.image)
    stem = Path(a.image).stem
    _, pred = predict_sheet(model, gray, house_id=a.house or stem, document_id=a.doc or stem, image_file=Path(a.image).name, metres_per_pixel=a.mpp)
    write_annotation(pred, Path(a.out))
    print(f"wrote {a.out}: {len(pred.objects)} objects (unreviewed, with confidences)")
    for w in pred.warnings:
        print("note:", w)
    if a.overlay:
        from PIL import Image

        overlay(Image.fromarray(gray), pred, title=f"prediction — {stem}").save(a.overlay)
        print(f"wrote {a.overlay}")
    return 0


def cmd_evaluate(a):
    if not a.manifest:  # PyTorch run on public datasets
        from .cli_public import cmd_evaluate_nn

        return cmd_evaluate_nn(a, _root(a))
    if not a.model:
        print("ERROR: --model is required with --manifest")
        return 2
    from .baseline import model as bm
    from .evaluate import evaluate, write_report

    m = _load_manifest(a.manifest)
    root = _manifest_root(a, m)
    model = bm.load(a.model)
    if m.purpose == "final_evaluation":
        if not a.final:
            print("REFUSED: this is the held-out test set. It is for the final report only, never for choosing models or settings.")
            print("Re-run with --final to evaluate on it; the evaluation is logged.")
            return 1
        split = "test"
        reg = Registry(_root(a), synthetic=m.registry == "synthetic")
        n = reg.log_test_evaluation({"at": now(), "manifestId": m.manifestId, "model": str(a.model), "modelTrainedAt": model.meta.get("trainedAt"), "by": a.by or "unknown"})
        print(f"(test-set evaluation #{n} logged in {reg.test_log_path})")
    else:
        split = "validation"
    samples = _samples(root, m, split)
    if not samples:
        print(f"ERROR: no sheets in split {split}")
        return 1
    label = f"{m.registry} data — {m.manifestId} / {split}"
    rep = evaluate(model, samples, data_label=label, overlay_dir=Path(a.report_dir) / "overlays", hide_scale=a.hide_scale)
    j, md = write_report(rep, Path(a.report_dir), f"{m.registry}-{split}")
    print(md.read_text(encoding="utf-8"))
    print(f"wrote {j} and {md}")
    return 0


def cmd_robustness(a):
    from .baseline import model as bm
    from .robustness import markdown, run

    m = _load_manifest(a.manifest)
    if m.purpose != "training":
        print("REFUSED: robustness studies use the validation split of a training manifest, not the test set")
        return 1
    samples = _samples(_manifest_root(a, m), m, "validation")[: a.max_sheets]
    rows = run(bm.load(a.model), samples, label=m.manifestId)
    md = markdown(rows, f"Robustness — {m.registry} data, {m.manifestId} validation ({len(samples)} sheets), scale hidden")
    out = Path(a.report_dir) / f"robustness-{m.registry}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(md)
    print(f"wrote {out}")
    return 0


def cmd_demo(a):
    """Synthetic end-to-end run in a scratch root: register → split → manifest → train →
    validation report → robustness report → one logged final test report. Numbers describe
    synthetic drawings only."""
    import tempfile

    root = Path(a.root) if a.root else Path(tempfile.mkdtemp(prefix="ghai-demo-"))
    R = ["--root", str(root), "--synthetic"]
    rc = main([*R, "synth", "--n", str(a.n)]) or main([*R, "build-manifest"])
    if rc:
        return rc
    mdir = root / "synthetic" / "registry" / "manifests"
    tm = sorted(mdir.glob("TM-*.json"))[-1]
    fe = sorted(mdir.glob("FE-*.json"))[-1]
    model = root / "models" / "baseline.joblib"
    rc = (main([*R, "train", "--manifest", str(tm), "--out", str(model)])
          or main([*R, "evaluate", "--manifest", str(tm), "--model", str(model), "--report-dir", a.report_dir])
          or main([*R, "evaluate", "--manifest", str(tm), "--model", str(model), "--report-dir", str(Path(a.report_dir) / "scale-hidden"), "--hide-scale"])
          or main([*R, "robustness", "--manifest", str(tm), "--model", str(model), "--report-dir", a.report_dir, "--max-sheets", str(a.robustness_sheets)])
          or main([*R, "evaluate", "--manifest", str(fe), "--model", str(model), "--report-dir", a.report_dir, "--final", "--by", "demo"]))
    print(f"demo data left in {root}")
    return rc


def main(argv=None) -> int:
    # Windows consoles/redirects may not be UTF-8: never crash on an arrow or a dash in a message.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(prog="python -m ghai", description="GuyanaHouse floor-plan dataset, annotation and training pipeline")
    p.add_argument("--root", help="dataset root (default $GHAI_DATA or ai/datasets)")
    p.add_argument("--synthetic", action="store_true", help="use the synthetic registry (<root>/synthetic) instead of the real one")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_):
        s = sub.add_parser(name, help=help_)
        s.set_defaults(fn=fn)
        return s

    s = add("taxonomy", cmd_taxonomy, "check and list the label taxonomy")
    s.add_argument("--markdown", help="also write the generated taxonomy document here")
    s = add("cvat-labels", cmd_cvat_labels, "write the CVAT project label config")
    s.add_argument("--out", default=str(AI_DIR / "cvat" / "labels.json"))
    s = add("schemas", cmd_schemas, "export JSON Schemas")
    s.add_argument("--out", default=str(AI_DIR / "schemas"))

    s = add("source-add", cmd_source_add, "register a provider of plans and its agreement")
    s.add_argument("--form", help="source JSON (otherwise asked interactively)")
    s = add("intake", cmd_intake, "register one house: documents, rights, checks (interactive without --form)")
    s.add_argument("--form", help="intake form JSON (see templates/intake.example.json)")
    s.add_argument("files", nargs="*", help="document files, in the order of the form's documents")
    add("list", cmd_list, "list houses")
    s = add("verify", cmd_verify, "validate the registry: rights, duplicates, split lock, leakage")
    s.add_argument("--check-files", action="store_true", help="also re-hash every file")
    s = add("redact", cmd_redact, "black out personal data on a copy of a document, or record none found")
    s.add_argument("house")
    s.add_argument("--doc", required=True)
    s.add_argument("--box", action="append", help="x0,y0,x1,y1 in original pixels (repeatable)")
    s.add_argument("--all-removed", action="store_true", help="confirm nothing personal remains on this document")
    s.add_argument("--none-found", action="store_true", help="the document has no personal data")
    s.add_argument("--by", required=True, help="your initials")
    s = add("set-scale", cmd_set_scale, "record a document's scale explicitly")
    s.add_argument("house")
    s.add_argument("--doc", required=True)
    s.add_argument("--mpp", type=float, help="metres per pixel of the original image")
    s.add_argument("--basis", choices=["stated_scale", "scale_bar", "dimension"])
    s.add_argument("--stated", help="scale printed on the drawing, e.g. '1:100' or '1/4\" = 1'-0\"'")
    s.add_argument("--dpi", type=float, help="scan resolution (for --stated)")
    s.add_argument("--dimension", help="a dimension as written, e.g. 12'-0\" or 3600mm")
    s.add_argument("--pixels", type=float, help="its length in original pixels")
    s.add_argument("--unit", choices=["mm", "cm", "m", "in", "ft"], help="the unit the drawing states for bare numbers")
    s.add_argument("--note")
    s = add("quality-check", cmd_quality_check, "run document/house/annotation checks and write a quality report")
    s.add_argument("houses", nargs="*")
    s.add_argument("--keep-image-checks", action="store_true", help="don't re-run image checks already done")
    s = add("status", cmd_status, "move a house through unannotated → annotating → self_reviewed → expert_reviewed → accepted (or rejected)")
    s.add_argument("house")
    s.add_argument("status", choices=["annotating", "self_reviewed", "expert_reviewed", "accepted", "rejected"])
    s.add_argument("--by", required=True)
    s.add_argument("--note")
    s = add("split", cmd_split, "assign house-level train/validation/test to eligible houses (locked forever)")
    s.add_argument("--dry-run", action="store_true")
    s = add("build-manifest", cmd_build_manifest, "freeze accepted houses into training + final-evaluation manifests")
    s.add_argument("--commercial-only", action="store_true")
    s.add_argument("--min-quality", type=float)
    s = add("dataset-report", cmd_dataset_report, "counts and breakdowns against the 1,000-house target")
    s.add_argument("--json", action="store_true")

    s = add("preprocess", cmd_preprocess, "make working images for a house (originals untouched)")
    s.add_argument("house")
    s.add_argument("--max-side", type=int, default=2048)
    s = add("import-cvat", cmd_import_cvat, "convert a CVAT for images 1.1 export into ghx annotations")
    s.add_argument("xml")
    s.add_argument("--annotator", required=True, help="initials of the annotator")
    s.add_argument("--force", action="store_true", help="write annotations even if they have errors")
    s = add("to-cvat", cmd_to_cvat, "write ghx annotations/predictions as CVAT 1.1 XML (pre-annotation)")
    s.add_argument("annotations", nargs="+")
    s.add_argument("--out", required=True)
    s.add_argument("--task", default="ghai-review")
    s = add("validate-annotation", cmd_validate_annotation, "validate ghx annotation files")
    s.add_argument("files", nargs="+")
    s = add("ocr", cmd_ocr, "read text on a document with tesseract (optional) → objects for review")
    s.add_argument("house")
    s.add_argument("--doc", required=True)
    s.add_argument("--min-confidence", type=float, default=0.5)
    s = add("normalize", cmd_normalize, "build a house's NormalizedPlan (objects + relationship graph)")
    s.add_argument("house")
    s.add_argument("--out")
    s.add_argument("--with-ocr", action="store_true", help="include reviewed OCR objects")
    s = add("to-house", cmd_to_house, "convert a NormalizedPlan into a project file for the app")
    s.add_argument("plan")
    s.add_argument("--out", required=True)
    s.add_argument("--level", default="L0")
    s.add_argument("--force", action="store_true")

    s = add("synth", cmd_synth, "register synthetic houses (pipeline testing / pre-training only)")
    s.add_argument("--n", type=int, default=40)
    s.add_argument("--first-seed", type=int, default=1)
    from . import cli_public

    s = add("train", cmd_train, "train the PyTorch model on public datasets (or, with --manifest, the Phase 2 baseline)")
    cli_public.add_train_args(s)
    s.add_argument("--manifest", help="Phase 2 baseline: training manifest of the house registry")
    s.add_argument("--out", help="Phase 2 baseline: model file")
    s.add_argument("--per-class", type=int, default=3000)
    s.add_argument("--augment-copies", type=int, default=1)
    s = add("infer", cmd_infer, "run a trained model on one plan image → prediction, NormalizedPlan, HouseModel, overlay")
    s.add_argument("image", nargs="?")
    s.add_argument("--input", help="plan image")
    s.add_argument("--run", help="PyTorch run id/folder (default: newest)")
    s.add_argument("--model", help="Phase 2 baseline .joblib instead of a PyTorch run")
    s.add_argument("--out", help="output folder (PyTorch) or annotation file (baseline)")
    s.add_argument("--mpp", type=float, help="metres per pixel of the image, if known")
    s.add_argument("--width", help="PyTorch: overall house width, outside wall to outside wall, e.g. 40ft or 12.2m (sets the scale)")
    s.add_argument("--no-adapt", action="store_true", help="PyTorch: skip input preparation (paper flattening, stroke thickening)")
    s.add_argument("--house")
    s.add_argument("--doc")
    s.add_argument("--overlay")
    s = add("evaluate", cmd_evaluate, "evaluate a run on validation (or, with --split test --final, the logged test set)")
    cli_public.add_eval_args(s)
    s.add_argument("--manifest", help="Phase 2 baseline: manifest to evaluate on")
    s.add_argument("--model", help="Phase 2 baseline .joblib")
    s.add_argument("--final", action="store_true")
    s.add_argument("--by")
    s.add_argument("--hide-scale", action="store_true", help="predict without the known scale, like an upload")
    s.add_argument("--report-dir", default=str(AI_DIR / "evaluation" / "reports"))
    cli_public.register(lambda name, fn, help_: add(name, (lambda a, _n=name: cli_public.DISPATCH[_n](a, _root(a))), help_))
    s = add("robustness", cmd_robustness, "evaluate under resolution/scan/photo conditions (validation split)")
    s.add_argument("--manifest", required=True)
    s.add_argument("--model", required=True)
    s.add_argument("--max-sheets", type=int, default=6)
    s.add_argument("--report-dir", default=str(AI_DIR / "evaluation" / "reports"))

    s = add("demo", cmd_demo, "synthetic end-to-end run (register, split, train, evaluate, robustness)")
    s.add_argument("--n", type=int, default=64)
    s.add_argument("--robustness-sheets", type=int, default=4)
    s.add_argument("--report-dir", default=str(AI_DIR / "evaluation" / "reports"))

    a = p.parse_args(argv)
    return a.fn(a) or 0


if __name__ == "__main__":
    sys.exit(main())
