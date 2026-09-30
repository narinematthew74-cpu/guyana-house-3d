"""Command line: python -m ghai <command> …  (run from the ai/ folder)

Dataset root: --root, else $GHAI_DATA, else ai/datasets.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import manifest as mf
from .dataset import annotation_path, read_annotation, sheets_for_split, working_image_path, write_annotation
from .schemas import SCHEMA_MODELS, Manifest
from .taxonomy import cvat_label_config, load_taxonomy, taxonomy_problems

AI_DIR = Path(__file__).resolve().parent.parent
TODAY = None


def _root(a) -> Path:
    return Path(a.root) if a.root else mf.data_root()


def _manifest_path(a) -> Path:
    return Path(a.manifest) if a.manifest else _root(a) / "manifests" / "real-plans.json"


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False))


# --- taxonomy / schemas -----------------------------------------------------


def cmd_taxonomy(a):
    raw = json.loads((AI_DIR / "taxonomy" / "labels.v1.json").read_text(encoding="utf-8"))
    probs = taxonomy_problems(raw)
    tax = load_taxonomy()
    print(f"taxonomy {tax.version}: {len(tax.labels)} labels")
    for l in tax.labels:
        req = [x.name for x in l.attributes if x.required]
        print(f"  {l.group:13s} {l.id:22s} {'/'.join(l.geometry):22s} required: {', '.join(req) or '—'}")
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
    for name, model in SCHEMA_MODELS.items():
        (out / f"{name}.schema.json").write_text(json.dumps(model.model_json_schema(by_alias=True), indent=2) + "\n", encoding="utf-8")
        print(f"wrote {out / (name + '.schema.json')}")
    return 0


# --- manifest -----------------------------------------------------------------


def cmd_validate_manifest(a):
    path = _manifest_path(a)
    rep = mf.validate_manifest(json.loads(path.read_text(encoding="utf-8")), root=_root(a), check_files=a.check_files)
    for w in rep.warnings:
        print("warning:", w)
    for e in rep.errors:
        print("ERROR:", e)
    print("manifest OK" if rep.ok else f"manifest has {len(rep.errors)} error(s)")
    return 0 if rep.ok else 1


def cmd_ingest(a):
    root = _root(a)
    path = _manifest_path(a)
    m = mf.load_manifest(path)
    intake = json.loads(Path(a.intake).read_text(encoding="utf-8"))
    if any(e.id == intake["id"] for e in m.entries):
        print(f"ERROR: {intake['id']} is already in {path}")
        return 1
    entry = mf.ingest(intake, a.files, root)
    m = Manifest.model_validate({**m.model_dump(by_alias=True), "entries": [*(e.model_dump() for e in m.entries), entry.model_dump()]})
    mf.save_manifest(m, path)
    print(f"ingested {entry.id}: {len(entry.sheets)} sheet(s) copied to {root / 'raw' / entry.id} (originals untouched)")
    print(f"split: {entry.split}. Rights: training={entry.provenance.trainingUseAllowed}, commercial={entry.commercialUseAllowed}, permission={entry.provenance.permissionStatus}")
    return 0


def cmd_split(a):
    path = _manifest_path(a)
    m, notes = mf.assign_splits(mf.load_manifest(path))
    for n in notes:
        print(n)
    if not a.dry_run:
        mf.save_manifest(m, path)
    return 0


def cmd_redact(a):
    path = _manifest_path(a)
    boxes = [tuple(int(v) for v in b.split(",")) for b in a.box]
    if any(len(b) != 4 for b in boxes):
        print("ERROR: --box takes x0,y0,x1,y1")
        return 1
    m = mf.redact(mf.load_manifest(path), a.plan, a.sheet, boxes, _root(a), a.all_removed)
    mf.save_manifest(m, path)
    print(f"{a.sheet}: redacted copy written; original kept unchanged." + (" Marked as redacted." if a.all_removed else " Run again with --all-removed once every sheet is clean."))
    return 0


def cmd_export_split(a):
    """Write <root>/<split>/index.json: the sheets of a split (image + annotation paths).
    No files are copied; the manifest stays the single record of which plan is in which split."""
    root = _root(a)
    m = mf.load_manifest(_manifest_path(a))
    for split in ("train", "validation", "test"):
        rows = [{"planId": s.plan_id, "sheetId": s.sheet_id, "image": s.image_path.relative_to(root).as_posix(), "annotation": (annotation_path(root, s.plan_id, s.sheet_id).relative_to(root).as_posix() if s.annotation else None)} for s in sheets_for_split(m, root, split, commercial_only=a.commercial_only)]
        out = root / split / "index.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"manifest": m.dataset, "split": split, "commercialOnly": a.commercial_only, "sheets": rows}, indent=1) + "\n", encoding="utf-8")
        print(f"{split}: {len(rows)} sheet(s) → {out}")
    return 0


def cmd_preprocess(a):
    from .preprocess import preprocess

    root = _root(a)
    m = mf.load_manifest(_manifest_path(a))
    done = 0
    for e in m.entries:
        if a.plan and e.id != a.plan:
            continue
        permitted = e.provenance.permissionStatus in ("granted_written", "granted_verbal", "not_needed_own_work", "not_needed_synthetic")
        for s in e.sheets:
            src = root / s.file
            dst = working_image_path(root, e.id, s.id)
            if s.fileType == "svg":
                print(f"{s.id}: SVG — use the app's SVG importer (deterministic) instead")
                continue
            try:
                t = preprocess(src, dst, max_side=a.max_side, page=s.page or 1, permitted=permitted, metres_per_pixel=s.metresPerPixel)
            except Exception as ex:
                print(f"{s.id}: skipped — {ex}")
                continue
            dst.with_suffix(".transform.json").write_text(json.dumps(t.as_dict(), indent=1) + "\n", encoding="utf-8")
            done += 1
            print(f"{s.id}: {t.sourceWidth}×{t.sourceHeight} → {t.width}×{t.height} (scale {t.scale:.4f})")
    print(f"{done} sheet(s) preprocessed. Note: annotate the preprocessed image, or map coordinates with the transform file.")
    return 0


# --- annotations ----------------------------------------------------------------


def cmd_import_cvat(a):
    from .cvat import convert_cvat_xml
    from .validate import validate_annotation

    root = _root(a)
    m = mf.load_manifest(_manifest_path(a))
    by_name = {}
    for e in m.entries:
        for s in e.sheets:
            meta = {"planId": e.id, "sheetId": s.id, "sheetKind": s.kind, "level": s.level or "L0", "metresPerPixel": s.metresPerPixel, "sha256": s.sha256}
            by_name[Path(s.file).name] = meta
            by_name[working_image_path(root, e.id, s.id).name] = meta
            by_name[f"{s.id}.png"] = meta
    conv = convert_cvat_xml(Path(a.xml).read_text(encoding="utf-8"), by_name, annotator=a.annotator)
    for p in conv.problems:
        print("problem:", p)
    bad = 0
    for ann in conv.annotations:
        if ann.planId not in {e.id for e in m.entries}:
            print(f"ERROR: image {ann.image.file} is not a sheet in the manifest — ingest it first")
            bad += 1
            continue
        rep = validate_annotation(ann)
        target = annotation_path(root, ann.planId, ann.sheetId)
        for e in rep.errors:
            print(f"ERROR {ann.sheetId}: {e}")
        for r in rep.needs_review:
            print(f"needs review {ann.sheetId}: {r}")
        if rep.errors and not a.force:
            bad += 1
            continue
        write_annotation(ann, target)
        print(f"{ann.sheetId}: {len(ann.objects)} objects → {target}")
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
        rep = validate_annotation(json.loads(Path(p).read_text(encoding="utf-8")))
        print(f"{p}: {'OK' if rep.ok else 'INVALID'} ({len(rep.errors)} errors, {len(rep.warnings)} warnings, {len(rep.needs_review)} need review)")
        for e in rep.errors:
            print("  ERROR:", e)
        for w in rep.warnings:
            print("  warning:", w)
        for r in rep.needs_review:
            print("  needs review:", r)
        rc |= 0 if rep.ok else 1
    return rc


def cmd_normalize(a):
    from .normalize import normalize

    root = _root(a)
    m = mf.load_manifest(_manifest_path(a))
    e = next((x for x in m.entries if x.id == a.plan), None)
    if e is None:
        print(f"ERROR: no plan {a.plan}")
        return 1
    anns = [read_annotation(annotation_path(root, e.id, s.id)) for s in e.sheets if annotation_path(root, e.id, s.id).exists()]
    if not anns:
        print("ERROR: no annotations for this plan yet")
        return 1
    plan = normalize(anns, e.id)
    out = Path(a.out or root / "annotations" / e.id / f"{e.id}.normalized-plan.json")
    out.write_text(json.dumps(plan.model_dump(by_alias=True), indent=1) + "\n", encoding="utf-8")
    print(f"wrote {out}: {len(plan.levels)} level(s), {len(plan.walls)} walls, {len(plan.rooms)} rooms, {len(plan.doors)} doors, {len(plan.windows)} windows")
    for w in plan.warnings:
        print("warning:", w)
    return 0


def cmd_to_house(a):
    from .schemas import NormalizedPlan
    from .to_house import project_document, to_house

    plan = NormalizedPlan.model_validate(json.loads(Path(a.plan).read_text(encoding="utf-8")))
    res = to_house(plan, level=a.level)
    for w in res.warnings:
        print("warning:", w)
    for e in res.errors:
        print("ERROR:", e)
    if res.errors and not a.force:
        return 1
    doc = project_document(res.house, project_id=f"ai-{plan.source.get('planId', 'plan')}", name=res.house["name"])
    Path(a.out).write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {a.out} — open it in the app with Open project")
    return 0


# --- synthetic / model --------------------------------------------------------------


def cmd_synth(a):
    from .synthetic import synthetic_manifest_entry, synthetic_sheet

    root = _root(a)
    entries = []
    for i in range(a.n):
        seed = a.first_seed + i
        img, ann, png = synthetic_sheet(seed)
        raw = root / ann.image.file
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_bytes(png)
        write_annotation(ann, annotation_path(root, ann.planId, ann.sheetId))
        split = "train" if i < a.n * 0.7 else ("validation" if i < a.n * 0.85 else "test")
        entries.append(synthetic_manifest_entry(ann.planId, ann.image.sha256, img.width, img.height, ann.metresPerPixel, split))
    m = Manifest.model_validate({"schema": "ghx.manifest/1", "dataset": "synthetic-dev", "description": "Generated plans for pipeline testing only. NOT real drawings; never report these metrics as real-world accuracy.", "taxonomyVersion": load_taxonomy().version, "entries": entries})
    path = root / "manifests" / "synthetic-dev.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    mf.save_manifest(m, path)
    print(f"wrote {a.n} synthetic plans under {root} and {path}")
    return 0


def cmd_train(a):
    from .baseline import model as bm
    from .evaluate import load_samples

    root = _root(a)
    m = mf.load_manifest(_manifest_path(a))
    samples = load_samples(sheets_for_split(m, root, "train", commercial_only=a.commercial_only))
    if not samples:
        print("ERROR: no annotated training sheets (split 'train' with trainingUseAllowed)")
        return 1
    kinds = sorted({e.sourceType for e in m.entries if e.split == "train"})
    model = bm.train(samples, per_class=a.per_class, data_description={"manifest": m.dataset, "sourceTypes": kinds, "commercialOnly": a.commercial_only, "description": f"{m.dataset} ({', '.join(kinds)})"})
    bm.save(model, a.out)
    print(f"trained on {len(samples)} sheets ({model.meta['trainPixels']} pixels) in {model.meta['trainSeconds']} s → {a.out}")
    return 0


def cmd_infer(a):
    from .baseline import model as bm
    from .baseline.features import load_gray
    from .evaluate import predict_sheet
    from .visualize import overlay

    model = bm.load(a.model)
    gray = load_gray(a.image)
    stem = Path(a.image).stem
    _, pred = predict_sheet(model, gray, plan_id=a.plan or stem, sheet_id=a.sheet or stem, image_file=Path(a.image).name, metres_per_pixel=a.mpp)
    write_annotation(pred, Path(a.out))
    print(f"wrote {a.out}: {len(pred.objects)} objects (unreviewed, with confidences)")
    if a.overlay:
        from PIL import Image

        overlay(Image.fromarray(gray), pred, title=f"prediction — {stem}").save(a.overlay)
        print(f"wrote {a.overlay}")
    return 0


def cmd_evaluate(a):
    from .baseline import model as bm
    from .evaluate import evaluate, load_samples, write_report

    root = _root(a)
    m = mf.load_manifest(_manifest_path(a))
    samples = load_samples(sheets_for_split(m, root, a.split))
    if not samples:
        print(f"ERROR: no annotated sheets in split {a.split}")
        return 1
    rep = evaluate(bm.load(a.model), samples, data_label=f"{m.dataset} / {a.split}", overlay_dir=Path(a.report_dir) / "overlays")
    j, md = write_report(rep, Path(a.report_dir), f"{m.dataset}-{a.split}")
    print(md.read_text(encoding="utf-8"))
    print(f"wrote {j} and {md}")
    return 0


def cmd_demo(a):
    """Synthetic end-to-end run: generate → train → evaluate → report. Proves the pipeline
    works; the numbers describe synthetic drawings only."""
    import tempfile

    root = Path(a.root) if a.root else Path(tempfile.mkdtemp(prefix="ghai-demo-"))
    ns = argparse.Namespace(root=str(root), manifest=None, n=a.n, first_seed=1)
    cmd_synth(ns)
    man = str(root / "manifests" / "synthetic-dev.json")
    model_path = str(root / "models" / "baseline.joblib")
    cmd_train(argparse.Namespace(root=str(root), manifest=man, out=model_path, per_class=3000, commercial_only=False))
    rc = cmd_evaluate(argparse.Namespace(root=str(root), manifest=man, model=model_path, split="test", report_dir=a.report_dir))
    if rc:
        return rc
    # Robustness check: the same generator drawn at other resolutions (pixels per metre).
    # Real drawings differ far more than this, so a drop here is a lower bound on the problem.
    from .baseline import model as bm
    from .baseline.features import load_gray
    from .evaluate import evaluate
    from .synthetic import synthetic_sheet

    model = bm.load(model_path)
    rows = []
    for ppm in (28, 40, 60):
        samples = []
        for seed in range(1001, 1007):
            img, ann, _ = synthetic_sheet(seed, px_per_m=ppm)
            samples.append((load_gray(img), ann))
        r = evaluate(model, samples, data_label=f"synthetic, {ppm} px/m")
        rows.append((ppm, r))
    rep_dir = Path(a.report_dir)
    md = rep_dir / "synthetic-dev-test.md"
    lines = ["", "## Resolution shift (unseen seeds; trained at 40 px/m)", "", "| px per metre | wall F1 | door F1 | window F1 | room F1 | walls within 0.3 m (recall) |", "|---|---|---|---|---|---|"]
    for ppm, r in rows:
        o = r["objects"]
        lines.append(f"| {ppm} | {o['wall']['f1']} | {o['door']['f1']} | {o['window']['f1']} | {o['room']['f1']} | {r['geometry']['wallRecallWithin_0_3m']} |")
    lines += ["", "The baseline's features are scale-dependent: preprocess real drawings to ~40 px/m, and expect", "much lower numbers on real plans than on synthetic ones. These results are NOT real-world accuracy.", ""]
    md.write_text(md.read_text(encoding="utf-8") + "\n".join(lines), encoding="utf-8")
    j = rep_dir / "synthetic-dev-test.json"
    data = json.loads(j.read_text(encoding="utf-8"))
    data["resolutionShift"] = {str(ppm): {"objects": r["objects"], "geometry": r["geometry"]} for ppm, r in rows}
    j.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


def main(argv=None) -> int:
    # Windows consoles/redirects may not be UTF-8: never crash on an arrow or a dash in a message.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(prog="python -m ghai", description="GuyanaHouse floor-plan dataset & annotation pipeline")
    p.add_argument("--root", help="dataset root (default $GHAI_DATA or ai/datasets)")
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
    s = add("validate-manifest", cmd_validate_manifest, "validate a manifest (schema + rights rules)")
    s.add_argument("--manifest")
    s.add_argument("--check-files", action="store_true", help="also check each sheet file exists and matches its sha256")
    s = add("ingest", cmd_ingest, "add a real plan from an intake form")
    s.add_argument("--manifest")
    s.add_argument("--intake", required=True)
    s.add_argument("files", nargs="+")
    s = add("split", cmd_split, "assign train/validation/test to eligible unassigned plans")
    s.add_argument("--manifest")
    s.add_argument("--dry-run", action="store_true")
    s = add("redact", cmd_redact, "black out personal data on a copy of a sheet image")
    s.add_argument("--manifest")
    s.add_argument("--plan", required=True)
    s.add_argument("--sheet", required=True)
    s.add_argument("--box", action="append", required=True, help="x0,y0,x1,y1 in image pixels (repeatable)")
    s.add_argument("--all-removed", action="store_true", help="confirm that no personal data remains on any sheet of this plan")
    s = add("export-split", cmd_export_split, "write train/validation/test index files from the manifest")
    s.add_argument("--manifest")
    s.add_argument("--commercial-only", action="store_true")
    s = add("preprocess", cmd_preprocess, "make normalized working images (originals untouched)")
    s.add_argument("--manifest")
    s.add_argument("--plan")
    s.add_argument("--max-side", type=int, default=2048)
    s = add("import-cvat", cmd_import_cvat, "convert a CVAT for images 1.1 export into ghx annotations")
    s.add_argument("xml")
    s.add_argument("--manifest")
    s.add_argument("--annotator", default="cvat")
    s.add_argument("--force", action="store_true", help="write annotations even if they have errors")
    s = add("to-cvat", cmd_to_cvat, "write ghx annotations/predictions as CVAT 1.1 XML (pre-annotation)")
    s.add_argument("annotations", nargs="+")
    s.add_argument("--out", required=True)
    s.add_argument("--task", default="ghai-review")
    s = add("validate-annotation", cmd_validate_annotation, "validate ghx annotation files")
    s.add_argument("files", nargs="+")
    s = add("normalize", cmd_normalize, "build a NormalizedPlan from a plan's sheet annotations")
    s.add_argument("--manifest")
    s.add_argument("--plan", required=True)
    s.add_argument("--out")
    s = add("to-house", cmd_to_house, "convert a NormalizedPlan into a project file for the app")
    s.add_argument("plan")
    s.add_argument("--out", required=True)
    s.add_argument("--level", default="L0")
    s.add_argument("--force", action="store_true")
    s = add("synth", cmd_synth, "generate synthetic plans (pipeline testing only)")
    s.add_argument("--n", type=int, default=24)
    s.add_argument("--first-seed", type=int, default=1)
    s = add("train", cmd_train, "train the baseline on a manifest's train split")
    s.add_argument("--manifest")
    s.add_argument("--out", required=True)
    s.add_argument("--per-class", type=int, default=3000)
    s.add_argument("--commercial-only", action="store_true")
    s = add("infer", cmd_infer, "run the baseline on one image")
    s.add_argument("image")
    s.add_argument("--model", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--mpp", type=float, help="metres per pixel, if known")
    s.add_argument("--plan")
    s.add_argument("--sheet")
    s.add_argument("--overlay")
    s = add("evaluate", cmd_evaluate, "evaluate a model on a split")
    s.add_argument("--manifest")
    s.add_argument("--model", required=True)
    s.add_argument("--split", default="test")
    s.add_argument("--report-dir", default=str(AI_DIR / "evaluation" / "reports"))
    s = add("demo", cmd_demo, "synthetic end-to-end run (generate, train, evaluate)")
    s.add_argument("--n", type=int, default=40)
    s.add_argument("--report-dir", default=str(AI_DIR / "evaluation" / "reports"))

    a = p.parse_args(argv)
    return a.fn(a) or 0


if __name__ == "__main__":
    sys.exit(main())
