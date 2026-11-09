"""Commands for public datasets and the PyTorch model (registered into ghai.cli).

    python -m ghai datasets list | inspect ID | download ID | prepare ID | validate [ID]
    python -m ghai train [--dataset commercial_compatible|all-allowed|research_only] [--preset quick|standard]
    python -m ghai evaluate [--run RUN] [--split validation | --split test --final --by NAME]
    python -m ghai infer --input PLAN [--run RUN] [--mpp M]
    python -m ghai visualize --input PLAN [--run RUN]
    python -m ghai release-check [--run RUN]
    python -m ghai train-selftest
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def _registry():
    from .datasets import registry as R

    return R, R.load()


def _status(root: Path, d) -> str:
    from .datasets.registry import prepared_dir, raw_dir

    p = prepared_dir(root, d) / "prepared.json"
    if p.exists():
        rec = json.loads(p.read_text(encoding="utf-8"))
        return f"prepared: {rec['examples']} examples {rec['bySplit']}"
    raw = raw_dir(root, d)
    if raw.exists() and any(raw.iterdir()):
        return "downloaded (not prepared)"
    if d.adapter == "ghai-synthetic":
        return "not prepared (generated on demand by 'datasets prepare')"
    return "not downloaded" if d.ingested else "registry only (no adapter yet)"


def cmd_datasets(a, root: Path) -> int:
    R, reg = _registry()
    act = a.action
    if act == "list":
        print(f"{'id':26} {'group':22} {'commercial':11} status")
        for d in reg.datasets:
            flag = " [review flags]" if d.reviewFlags else ""
            print(f"{d.id:26} {d.group:22} {d.commercialUse:11} {_status(root, d)}{flag}")
        print("\nTraining profiles: " + "; ".join(f"{k} = {v['description']}" for k, v in R.PROFILES.items()) + f". Default: {R.DEFAULT_PROFILE}.")
        return 0
    if act in ("inspect", "download", "prepare") and not a.id:
        print(f"ERROR: datasets {act} needs a dataset id (see: python -m ghai datasets list)")
        return 2
    if act == "inspect":
        from .datasets.download import plan

        d = reg.get(a.id)
        print(json.dumps(d.model_dump(exclude_none=True), indent=2))
        print("\nDownload plan:\n" + plan(d))
        print(f"\nLocal: {_status(root, d)}")
        print(f"Shippable licence: {'yes' if d.shippable else 'NO'}{' (with review flags)' if d.reviewFlags else ''}")
        return 0
    if act == "download":
        from .datasets.download import DownloadRefused, download, plan

        d = reg.get(a.id)
        print(plan(d))
        try:
            raw = download(d, root, accept_research_only=a.accept_research_only, force=a.force, all_files=a.all_files)
        except DownloadRefused as e:
            print(f"REFUSED: {e}")
            return 1
        print(f"downloaded to {raw} (log: {raw / 'downloads.json'})")
        return 0
    if act == "prepare":
        from .datasets.prepare import prepare

        d = reg.get(a.id)
        if not d.shippable and not a.accept_research_only:
            print(f"REFUSED: {d.id} is {d.group}; pass --accept-research-only to prepare it for research use.")
            return 1
        limits = {k: v for k, v in (("train", a.limit_train), ("validation", a.limit_val), ("test", a.limit_test)) if v}
        try:
            rec = prepare(d, root, size=a.size, limits=limits or None)
        except FileNotFoundError as e:
            print(f"ERROR: {e}\nDownload first: python -m ghai datasets download {d.id}")
            return 1
        print(json.dumps({k: rec[k] for k in ("dataset", "group", "examples", "bySplit", "splitPolicy", "nearDuplicatesRemovedFromEval", "excluded", "excludedReasons", "seconds")}, indent=2))
        return 0
    if act == "validate":
        return _validate(root, reg, a.id)
    print(f"unknown action {act}")
    return 2


def _validate(root: Path, reg, only: str | None) -> int:
    from .datasets import checks
    from .datasets.example import read_jsonl
    from .datasets.registry import prepared_dir

    bad = 0
    any_prepared = False
    for d in reg.datasets:
        if only and d.id != only:
            continue
        base = prepared_dir(root, d)
        if not (base / "prepared.json").exists():
            if only:
                print(f"{d.id}: not prepared")
                return 1
            continue
        any_prepared = True
        rec = json.loads((base / "prepared.json").read_text(encoding="utf-8"))
        errors, missing, wrong_group, n = 0, 0, 0, 0
        splits: dict[str, int] = {}
        fps = []
        for ex in read_jsonl(base / "examples.jsonl"):
            n += 1
            e, _ = checks.validate(ex, for_segmentation=ex.documentKind == "floor_plan")
            errors += bool(e)
            if ex.datasetGroup != d.group:
                wrong_group += 1
            splits[ex.split] = splits.get(ex.split, 0) + 1
            if ex.documentKind == "floor_plan" and ex.image:
                img = base / ex.image.file if not Path(ex.image.file).is_absolute() else Path(ex.image.file)
                if not img.exists() or not (base / "masks" / f"{ex.exampleId}.png").exists():
                    missing += 1
                fp = ex.metadata.get("fingerprint")
                if fp and ex.split in ("train", "validation", "test"):
                    fps.append((ex.exampleId, ex.split, fp))
        leaks = checks.remove_cross_split_duplicates(fps) if fps else {}
        import hashlib

        sha_ok = hashlib.sha256((base / "examples.jsonl").read_bytes()).hexdigest() == rec.get("examplesSha256")
        ok = not (errors or missing or wrong_group or leaks) and sha_ok
        bad += not ok
        print(f"{d.id} [{d.group}]: {n} examples {splits}; invalid {errors}; missing image/mask {missing}; wrong group {wrong_group}; "
              f"cross-split near-duplicates {len(leaks)}; checksum {'OK' if sha_ok else 'CHANGED since prepare'} -> {'OK' if ok else 'PROBLEMS'}")
    if not any_prepared:
        print("no prepared datasets yet (python -m ghai datasets prepare <id>)")
    return 1 if bad else 0


def _profile_guard(a) -> str | None:
    if a.dataset == "research_only" and not a.accept_research_only:
        return "REFUSED: --dataset research_only trains on non-commercial data. Add --accept-research-only; the model will be marked research-only and cannot ship."
    return None


def cmd_train_nn(a, root: Path) -> int:
    from .nn.train import train

    msg = _profile_guard(a)
    if msg:
        print(msg)
        return 1
    only = [s for s in (a.only or "").split(",") if s] or None
    try:
        run_dir = train(root=root, profile=a.dataset, only=only, preset=a.preset, seed=a.seed, max_minutes=a.max_minutes, workers=a.workers,
                        overrides={"epochs": a.epochs, "size": a.size, "base": a.base, "batch": a.batch, "trainLimit": a.train_limit, "lr": a.lr},
                        evaluate_after=not a.no_eval, initialize_from=Path(a.initialize_from) if a.initialize_from else None, threads=a.threads,
                        feedback_batch=Path(a.feedback_batch) if a.feedback_batch else None,
                        feedback_intakes=Path(a.feedback_intakes) if a.feedback_intakes else None)
    except ValueError as e:
        print(f"REFUSED: {e}")
        return 1
    print(f"run folder: {run_dir}")
    return 0


def cmd_evaluate_nn(a, root: Path) -> int:
    from .nn import runs
    from .nn.evaluate import evaluate_run

    run_dir = runs.resolve(a.run)
    evaluate_run(run_dir, root=root, split=a.split, final=a.final, by=a.by, max_examples=a.max_examples, overlays=a.overlays)
    return 0


def cmd_infer_nn(a, image: str) -> int:
    from .nn import runs
    from .nn.infer import run

    run_dir = runs.resolve_inference(a.run)
    out = Path(a.out) if a.out else run_dir / "inference"
    res = run(Path(image), run_dir, out, mpp=a.mpp, width=getattr(a, "width", None), adapt=not getattr(a, "no_adapt", False))
    print(json.dumps(res, indent=1))
    if not res.get("house", {}).get("ok"):
        print("note: no HouseModel yet —", "; ".join(res.get("house", {}).get("errors", [])) or "see warnings")
    return 0


def cmd_visualize(a, root: Path) -> int:
    if not a.input:
        print("ERROR: --input PLAN (an image). For validation-set overlays run: python -m ghai evaluate")
        return 2
    a.out = a.out or None
    rc = cmd_infer_nn(a, a.input)
    return rc


def cmd_release_check(a, root: Path) -> int:
    from .nn import runs

    run_dir = runs.resolve(a.run)
    rec = runs.read(run_dir)
    lin = rec["lineage"]
    print(f"run {rec['runId']}: datasets {', '.join(lin['datasets'])}")
    problems = []
    if lin["licenceClass"] != "commercial_compatible":
        problems.append(f"trained on research-only data ({', '.join(lin['researchOnlyBecause'])}): this model can never ship")
    if lin["reviewFlags"] and not a.acknowledge_flags:
        problems += [f"open review flag — {f}" for f in lin["reviewFlags"]]
    if rec.get("git", {}).get("dirty"):
        problems.append("trained from uncommitted code (git tree was dirty)")
    if lin.get("attribution"):
        print("attribution required in the product credits:")
        for k, v in lin["attribution"].items():
            print(f"  - {v}")
    if problems:
        print("NOT RELEASABLE:")
        for p in problems:
            print("  -", p)
        return 1
    print("releasable under the recorded licences (attribution above).")
    return 0


def cmd_selftest(a, root: Path) -> int:
    """Seconds-to-minutes check of the whole torch chain on generated plans (no downloads)."""
    import tempfile

    from .datasets import registry as R
    from .datasets.prepare import prepare
    from .nn.train import train

    tmp = Path(tempfile.mkdtemp(prefix="ghai-selftest-"))
    reg = R.load()
    d = reg.get("ghai-synthetic")
    print("1/4 preparing 32 generated plans …")
    prepare(d, tmp, size=128, limits={"train": 24, "validation": 6, "test": 2})
    print("2/4 training a tiny model (smoke preset) …")
    run_dir = train(root=tmp, profile="all-allowed", only=["ghai-synthetic"], preset="smoke", runs_dir=tmp / "runs", evaluate_after=False)
    print("3/4 evaluating on the validation split …")
    from .nn.evaluate import evaluate_run

    evaluate_run(run_dir, root=tmp, split="validation", overlays=2, log=lambda m: None)
    print("4/4 inference on one image → NormalizedPlan → HouseModel …")
    from .nn.infer import run

    img = next((tmp / "public" / "synthetic" / "ghai-synthetic" / "prepared" / "images").glob("*.png"))
    res = run(img, run_dir, run_dir / "inference", mpp=None)
    ok = (run_dir / "model.pt").exists() and (run_dir / "eval-validation.json").exists() and res.get("annotationValid")
    print(f"SELFTEST {'PASSED' if ok else 'FAILED'} (files in {tmp}). A smoke model is not meant to be accurate.")
    return 0 if ok else 1


class _Tee:
    def __init__(self, stream, path: Path):
        self.stream, self.f = stream, path.open("a", encoding="utf-8")

    def write(self, s):
        self.stream.write(s)
        self.f.write(s)
        self.f.flush()

    def flush(self):
        self.stream.flush()

    def reconfigure(self, **kw):
        if hasattr(self.stream, "reconfigure"):
            self.stream.reconfigure(**kw)


def cmd_first_run(a, root: Path) -> int:
    """The first real training run, start to finish, logged to ai/runs/first-run.log:
    self-test → download ResPlan → prepare (quick subset unless --full) → train (quick on CPU,
    standard on a GPU) → validation report → one logged test-set report → inference on unseen
    test plans → NormalizedPlan → HouseModel → SUMMARY.md."""
    import time

    from .nn import runs

    runs.RUNS_DIR.mkdir(parents=True, exist_ok=True)
    log_path = runs.RUNS_DIR / "first-run.log"
    old = sys.stdout
    sys.stdout = _Tee(old, log_path)
    t0 = time.time()
    try:
        print(f"\n===== first run {runs.now()} =====")
        try:
            import torch
        except ImportError:
            print("PyTorch is not installed yet: choose 'Install training tools' first.")
            return 1
        gpu = torch.cuda.is_available()
        preset = a.preset or ("standard" if gpu else "quick")
        print(f"device: {'GPU ' + torch.cuda.get_device_name(0) if gpu else 'CPU'}; preset {preset}")
        if not a.skip_selftest:
            print("\n--- 1. self-test (generated plans, no downloads) ---")
            if cmd_selftest(a, root) != 0:
                print("Self-test failed: stopping here (send me ai/runs/first-run.log).")
                return 1
        R, reg = _registry()
        d = reg.get("resplan")
        print("\n--- 2. download ResPlan (cached after the first time) ---")
        from .datasets.download import DownloadRefused, download, plan

        print(plan(d))
        try:
            download(d, root)
        except DownloadRefused as e:
            print(f"DOWNLOAD FAILED: {e}")
            return 1
        print("\n--- 3. prepare: adapter → validation → drawings + masks → duplicate/leakage check ---")
        from .datasets.prepare import prepare

        full = preset == "standard" or a.full
        limits = None if full else {"train": 1500, "validation": 300, "test": 300}
        rec = prepare(d, root, size=512, limits=limits)
        print(json.dumps({k: rec[k] for k in ("examples", "bySplit", "nearDuplicatesRemovedFromEval", "excluded", "excludedReasons", "seconds")}, indent=1))
        print("\n--- 4. train (model selection on validation only) ---")
        from .nn.train import train

        max_min = a.max_minutes if a.max_minutes is not None else (None if gpu else 60)
        if max_min:
            print(f"training time limit: {max_min} min (the best checkpoint so far is kept)")
        run_dir = train(root=root, profile="commercial_compatible", only=["resplan"], preset=preset, max_minutes=max_min, seed=0)
        _report(run_dir, root, d, t0, by="first-run")
        return 0
    finally:
        sys.stdout = old


def _report(run_dir: Path, root: Path, d, t0: float, by: str, validation: bool = False) -> None:
    import time

    from .nn.evaluate import evaluate_run
    from .nn.infer import run as infer_run
    from .nn.train import collect

    if validation:
        print("\n--- validation report ---")
        evaluate_run(run_dir, root=root, split="validation")
    print("\n--- final report on the held-out TEST split (logged) ---")
    test = evaluate_run(run_dir, root=root, split="test", final=True, by=by, max_examples=None, overlays=16)
    print("\n--- inference on unseen test plans → NormalizedPlan → HouseModel ---")
    rows, _ = collect(root, [d], "test", 5, seed=1)
    inf = []
    for img, _, ex in rows:
        r = infer_run(img, run_dir, run_dir / "inference", mpp=ex.metresPerPixel, house_id=ex.exampleId)
        inf.append(r)
        h = r.get("house", {})
        print(f"  {ex.exampleId}: objects {r['objects']}; HouseModel {'OK' if h.get('ok') else 'no: ' + '; '.join(h.get('errors', []))[:160]}")
    _summary(run_dir, test, inf, time.time() - t0)
    print(f"\nDONE in {(time.time() - t0) / 60:.1f} min. Summary: {run_dir / 'SUMMARY.md'}")
    print(f"Pictures: {run_dir / 'visualizations'}")


def cmd_rescale_report(a, root: Path) -> int:
    """After the ResPlan scale fix: refresh the prepared metadata (same images/masks/splits) and
    re-report the latest run with geometry in metres + HouseModels. The model is not retrained
    or re-selected; the extra test evaluation is logged."""
    import time

    from .datasets.prepare import refresh_metadata
    from .nn import runs

    runs.RUNS_DIR.mkdir(parents=True, exist_ok=True)
    old = sys.stdout
    sys.stdout = _Tee(old, runs.RUNS_DIR / "first-run.log")
    t0 = time.time()
    try:
        print(f"\n===== rescale + re-report {runs.now()} =====")
        _, reg = _registry()
        d = reg.get("resplan")
        refresh_metadata(d, root)
        _report(runs.resolve(a.run), root, d, t0, by="rescale-report", validation=True)
        return 0
    finally:
        sys.stdout = old


def _summary(run_dir: Path, test: dict, inf: list[dict], seconds: float) -> None:
    from .nn import runs

    rec = runs.read(run_dir)
    s = test["summary"]
    v = rec.get("evaluations", {}).get("validation", {})
    L = [f"# First training run — {rec['runId']}", "",
         f"- Data: {', '.join(rec['lineage']['datasets'])} — licence class {rec['lineage']['licenceClass']}; review flags: {len(rec['lineage']['reviewFlags'])}",
         f"- Examples: train {rec['counts']['train']}, validation {rec['counts']['validation']}, test {s['examples']}",
         f"- Model: {rec['config']['arch']} base {rec['config']['base']} ({rec['parameters'] / 1e6:.2f} M parameters), input {rec['config']['inputSize']} px, seed {rec['config']['seed']}",
         f"- Hardware: {rec['hardware'].get('device')} {rec['hardware'].get('gpu', rec['hardware'].get('processor'))}; training {rec.get('trainingSeconds', 0) / 60:.1f} min ({rec.get('stopped')}); whole run {seconds / 60:.1f} min",
         f"- Code: commit {rec['git'].get('commit')} (dirty: {rec['git'].get('dirty')})", "",
         "| split | wall IoU | door IoU | window IoU | room IoU | mean IoU | door AP50 | window AP50 | HouseModel built |", "|---|---|---|---|---|---|---|---|---|",
         f"| validation | {v.get('iou', {}).get('wall')} | {v.get('iou', {}).get('door')} | {v.get('iou', {}).get('window')} | {v.get('iou', {}).get('room')} | {v.get('pixelMeanIoU')} | {v.get('doorAP50')} | {v.get('windowAP50')} | {v.get('houseModelBuilt')} |",
         f"| test (final) | {s['pixel']['wall']['iou']} | {s['pixel']['door']['iou']} | {s['pixel']['window']['iou']} | {s['pixel']['room']['iou']} | {s['pixel']['mean']['iou']} | {s['apAt50']['door']['ap']} | {s['apAt50']['window']['ap']} | {s['structured']['houseModelBuilt']} |",
         "", "Scores are on ResPlan plans rendered as drawings. They are not accuracy on scanned, photographed or Guyanese plans.", "",
         "## Inference on unseen test plans", ""]
    for r in inf:
        L.append(f"- {Path(r['image']).name}: {r['objects']}; HouseModel {'built' if r.get('house', {}).get('ok') else 'not built'}; overlay {r['files'].get('overlay')}")
    L += ["", f"Reports: {run_dir / 'eval-validation.md'}, {run_dir / 'eval-test.md'}", f"Overlays: {run_dir / 'visualizations'}"]
    (run_dir / "SUMMARY.md").write_text("\n".join(L) + "\n", encoding="utf-8")


def _ask(prompt: str, default: str | None = None) -> str:
    v = input(f"{prompt}{f' [{default}]' if default else ''}: ").strip().strip('"')
    return v or (default or "")


def cmd_realplan(a, root: Path) -> int:
    from .nn import realeval as RE

    if a.action == "list":
        data = RE.load_set(root)
        if not data["plans"]:
            print(f"no real plans yet (folder {RE.set_dir(root)}); add one: python -m ghai realplan add")
        for p in data["plans"]:
            exp = p.get("expected") or {}
            known = " ".join(f"{k} {v}" for k, v in exp.items()) or "no counts"
            print(f"{p['id']}  {p['category']:13} {'GY ' if p.get('guyanese') else '   '}width {p.get('width') or '-':8} depth {p.get('depth') or '-':8} "
                  f"{known:30} rights {p['rights']:16} {p['originalName']}")
        return 0
    if a.action == "add":
        image = a.image or _ask("Drag the plan image here and press Enter")
        cat = a.category
        if not cat:
            print("What kind of drawing is it?  " + "  ".join(f"{i}={c}" for i, c in enumerate(RE.CATEGORIES, 1)))
            c = _ask("Number", "1")
            cat = RE.CATEGORIES[int(c) - 1] if c.isdigit() and 1 <= int(c) <= len(RE.CATEGORIES) else c
        rights = a.rights
        if not rights:
            print("Rights:  1=own (you drew it / your house)  2=permission (the owner said yes)  3=evaluation_only (found online etc.; never trained on)")
            r = _ask("Number", "3")
            rights = RE.RIGHTS[int(r) - 1] if r.isdigit() and 1 <= int(r) <= 3 else r
        width = a.width if a.width is not None else _ask("Overall house width, outside wall to outside wall, e.g. 40ft or 12.2m (Enter if unknown)")
        depth = a.depth if (a.depth is not None or a.image is not None) else _ask("Overall house depth (front to back), e.g. 30ft (Enter if unknown)")
        gy = a.guyanese or (a.image is None and _ask("Is it a Guyanese plan? y/n", "n").lower().startswith("y"))

        def num(v, q):
            if v is not None or a.image is not None:
                return v
            t = _ask(f"How many {q} are on the plan? (Enter to skip)")
            return int(t) if t.isdigit() else None

        doors, windows, rooms = num(a.doors, "doors"), num(a.windows, "windows"), num(a.rooms, "rooms")
        try:
            e = RE.add_plan(root, Path(image), category=cat, rights=rights, width=width or None, guyanese=gy, doors=doors, windows=windows, rooms=rooms, notes=a.notes, depth=depth or None)
        except (ValueError, FileNotFoundError) as err:
            print(f"NOT ADDED: {err}")
            return 1
        print(f"added {e['id']} ({e['category']}, rights {e['rights']}, width {e['width'] or 'unknown'}) — copied to {RE.set_dir(root) / e['file']}")
        return 0
    if a.action == "set":
        if not a.id:
            print("give the plan with --id RP-###")
            return 1
        try:
            e = RE.update_plan(root, a.id, width=a.width, depth=a.depth, doors=a.doors, windows=a.windows, rooms=a.rooms, notes=a.notes)
        except ValueError as err:
            print(f"NOT CHANGED: {err}")
            return 1
        print(f"{e['id']}: width {e.get('width') or '-'}, depth {e.get('depth') or '-'}, expected {e.get('expected') or '-'}")
        return 0
    if a.action == "eval":
        from .nn import runs

        run_dir = runs.resolve(a.run)
        if a.replay:  # re-score from an earlier evaluation's saved model outputs (no torch needed)
            src = Path(a.replay)
            RE.evaluate(root, run_dir, infer=RE.replay_infer(src), out_root=src.parent.parent / "real-eval-replay",
                        history=runs.RUNS_DIR / "real-eval-replay-history.json")  # replays never mix into the real history
        else:
            RE.evaluate(root, run_dir)
        return 0
    return 2


def cmd_plan_to_house(a, root: Path) -> int:
    """Used by the website's "Import plan with AI": one image (+ overall width) -> one JSON file
    (a.out/ai-plan.json) with the HouseModel when one could be built, and plain-language reasons
    when not. Exit code 0 whenever the JSON was written."""
    from .nn import runs
    from .nn.infer import run

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    inputs = a.input if isinstance(a.input, list) else [a.input]
    widths = a.width if isinstance(a.width, list) else [a.width]
    if len(inputs) > 1:
        return _plan_to_house_floors(inputs, widths, out, a.run)
    a.input, a.width = inputs[0], (widths[0] if widths else None)
    reply: dict = {"ok": False}
    try:
        run_dir = runs.resolve_inference(a.run)
        rec = runs.read(run_dir)
        res = run(Path(a.input), run_dir, out, width=a.width or None)
        house = res.get("houseModel")
        reply = {
            "ok": house is not None,
            "house": house,
            "objects": res.get("objects", {}),
            "reviewSheets": [res.get("review")] if res.get("review") else [],
            "scale": res.get("scale"),
            "inputPreparation": res.get("inputPreparation"),
            "warnings": res.get("warnings", []) + res.get("houseWarnings", []),
            "problems": [] if house else (res.get("house", {}).get("errors") or ["no house could be built"]),
            "overlay": res.get("files", {}).get("overlay"),
            "model": {"run": rec.get("runId"), "licenceClass": rec.get("lineage", {}).get("licenceClass"), "datasets": rec.get("lineage", {}).get("datasets")},
        }
        if "recognitionTrace" in res:
            reply["recognitionTrace"] = res["recognitionTrace"]
        if "recognitionTraceError" in res:
            reply["recognitionTraceError"] = res["recognitionTraceError"]
        if not house and not (a.width or "").strip():
            reply["problems"].insert(0, "No overall width was given, so the real size is unknown. Enter the house's width (outside wall to outside wall), e.g. 40ft or 12.2m.")
    except FileNotFoundError as e:
        reply = {"ok": False, "problems": [f"The AI model isn't set up on this computer yet ({e}). Run 'Train AI.cmd' option 1 once."]}
    except Exception as e:  # noqa: BLE001 - always answer the website with something readable
        reply = {"ok": False, "problems": [f"The AI could not read this image ({type(e).__name__}: {e})."]}
    (out / "ai-plan.json").write_text(json.dumps(reply), encoding="utf-8")
    print(json.dumps({k: v for k, v in reply.items() if k != "house"}))
    return 0


FLOOR_NAMES = ["Ground floor", "First floor", "Second floor", "Third floor"]


def _floor_names(text: str) -> str:
    """The converter names levels L0, L1…; the website shows floor names."""
    import re

    return re.sub(r"\bL(\d)\b", lambda m: FLOOR_NAMES[int(m.group(1))].lower() if m.start() else FLOOR_NAMES[int(m.group(1))], text)


def _plan_to_house_floors(inputs: list[str], widths: list[str | None], out: Path, run_name: str | None) -> int:
    """Several plan images, ground floor first → ONE HouseModel. Each image goes through the same
    perception as a single plan; the sheets become levels L0, L1… of one NormalizedPlan, and the
    deterministic bridge (to_house_levels) places the floors and joins them only with stairs the
    drawings settle. Same reply format as one image, plus per-floor details."""
    from .nn import runs
    from .nn.infer import run
    from .normalize import normalize
    from .schemas import SheetAnnotation
    from .to_house import ConversionError, to_house_levels, validate_house
    from .recognition_trace import retarget_trace

    reply: dict = {"ok": False}
    if len(inputs) > len(FLOOR_NAMES):
        reply = {"ok": False, "problems": [f"At most {len(FLOOR_NAMES)} floor plans at a time."]}
        (out / "ai-plan.json").write_text(json.dumps(reply), encoding="utf-8")
        print(json.dumps(reply))
        return 0
    try:
        run_dir = runs.resolve_inference(run_name)
        rec = runs.read(run_dir)
        anns, floors, warnings, problems = [], [], [], []
        widths = list(widths or []) + [None] * len(inputs)
        ground_mpp = ground_size = None
        for i, img in enumerate(inputs):
            level = f"L{i}"
            res = run(Path(img), run_dir, out / level, width=widths[i] or None, house_id=f"plan-{level}")
            ann = SheetAnnotation.model_validate_json(Path(res["files"]["prediction"]).read_text(encoding="utf-8"))
            size = (ann.image.width, ann.image.height)
            mpp = ann.metresPerPixel
            if i == 0:
                ground_mpp, ground_size = mpp, size
            elif mpp is None and ground_mpp is not None and size == ground_size:
                mpp = ground_mpp
                warnings.append(f"{FLOOR_NAMES[i]}: no width given; same page size as the ground floor, so its scale is taken to be the same — check")
            elif mpp is None:
                problems.append(f"{FLOOR_NAMES[i]} ({Path(img).name}): enter its overall width too, so its size is known.")
            ann = ann.model_copy(update={"houseId": "plan", "documentId": f"plan-{level}", "level": level, "metresPerPixel": mpp})
            if res.get("review"):
                res["review"]["annotation"] = ann.model_dump(by_alias=True, exclude_none=False)
            anns.append(ann)
            floors.append({"level": level, "name": FLOOR_NAMES[i], "image": Path(img).name, "review": res.get("review"), "objects": res.get("objects", {}), "scale": res.get("scale"),
                           "inputPreparation": res.get("inputPreparation"), "overlay": res.get("files", {}).get("overlay")})
            warnings += [f"{FLOOR_NAMES[i]}: {w}" for w in res.get("warnings", [])]
        house = plan = hr = None
        room_decisions = []
        if not problems:
            plan = normalize(anns, "plan", scale_basis="user-stated overall width")
            try:
                hr = to_house_levels(plan, name="AI plan", room_trace=room_decisions)
                for f in floors:
                    if f.get("review"):
                        f["review"]["reconstruction"] = next((frame for frame in hr.review_frames if frame["documentId"] == f["review"]["annotation"]["documentId"]), None)
                errs = validate_house(hr.house)
                warnings += hr.warnings
                if errs:
                    problems += errs
                else:
                    house = hr.house
            except ConversionError as e:
                problems.append(str(e))
        for floor in floors:
            review = floor.get("review")
            if not review or "recognitionTrace" not in review:
                continue
            document_id = review["annotation"]["documentId"]
            reconstructed = house is not None and hr is not None and any(frame["documentId"] == document_id for frame in hr.review_frames)
            try:
                review["recognitionTrace"] = retarget_trace(review["recognitionTrace"], plan, document_id, room_decisions, reconstructed=reconstructed)
                floor["recognitionTrace"] = review["recognitionTrace"]
            except Exception:  # Keep a successful baseline conversion if optional diagnostics fail.
                del review["recognitionTrace"]
                warnings.append(f"{floor['name']}: recognition diagnostics could not be produced. The draft geometry was not changed.")
        reply = {
            "ok": house is not None,
            "house": house,
            "floors": floors,
            "reviewSheets": [f["review"] for f in floors if f.get("review")],
            "objects": {k: sum(f["objects"].get(k, 0) for f in floors) for k in {k for f in floors for k in f["objects"]}},
            "scale": floors[0]["scale"] if floors else None,
            "inputPreparation": floors[0]["inputPreparation"] if floors else None,
            "warnings": [_floor_names(w) for w in warnings],
            "problems": [_floor_names(p) for p in problems] if not house else [],
            "overlay": floors[0]["overlay"] if floors else None,
            "model": {"run": rec.get("runId"), "licenceClass": rec.get("lineage", {}).get("licenceClass"), "datasets": rec.get("lineage", {}).get("datasets")},
        }
    except FileNotFoundError as e:
        reply = {"ok": False, "problems": [f"The AI model isn't set up on this computer yet ({e}). Run 'Train AI.cmd' option 1 once."]}
    except Exception as e:  # noqa: BLE001 - always answer the website with something readable
        reply = {"ok": False, "problems": [f"The AI could not read these images ({type(e).__name__}: {e})."]}
    (out / "ai-plan.json").write_text(json.dumps(reply), encoding="utf-8")
    print(json.dumps({k: v for k, v in reply.items() if k != "house"}))
    return 0


def cmd_select_model(a, root: Path) -> int:
    from .nn.runs import select_model

    try:
        print(json.dumps(select_model(a.run), indent=2))
    except (ValueError, FileNotFoundError) as error:
        print(f"REFUSED: {error}")
        return 1
    return 0


def register(add) -> None:
    s = add("select-model", None, "pin a completed checkpoint for inference; this does not approve a commercial release")
    s.add_argument("--run", required=True)
    s = add("datasets", None, "public datasets: list, inspect, download, prepare, validate")
    s.add_argument("action", choices=["list", "inspect", "download", "prepare", "validate"])
    s.add_argument("id", nargs="?")
    s.add_argument("--accept-research-only", action="store_true", help="allow non-commercial/restricted datasets (kept separate; models become research-only)")
    s.add_argument("--force", action="store_true", help="download again even if cached")
    s.add_argument("--all-files", action="store_true", help="download every file (e.g. all parquet shards), not just the smallest useful subset")
    s.add_argument("--size", type=int, default=512, help="prepared image size (square)")
    s.add_argument("--limit-train", type=int)
    s.add_argument("--limit-val", type=int)
    s.add_argument("--limit-test", type=int)
    s = add("release-check", None, "can this trained model ship? (licences, review flags, code state)")
    s.add_argument("--run")
    s.add_argument("--acknowledge-flags", action="store_true", help="the dataset review flags were checked by a person")
    add("train-selftest", None, "tiny end-to-end PyTorch check on generated plans (no downloads)")
    s = add("plan-to-house", None, "plan image(s) (+ overall width) -> HouseModel JSON for the website; several --input = floors, ground first")
    s.add_argument("--input", required=True, action="append", help="a floor plan image; repeat for each floor, ground floor first")
    s.add_argument("--width", action="append", help="overall width per --input, in the same order (e.g. 36ft); an upper floor may leave it out if its page matches the ground floor's")
    s.add_argument("--out", required=True)
    s.add_argument("--run")
    s = add("realplan", None, "real-plan evaluation set: add / list / eval (never used for training)")
    s.add_argument("action", choices=["add", "list", "set", "eval"])
    s.add_argument("--id", help="for set: the plan to update, e.g. RP-003")
    s.add_argument("--replay", help="for eval: an earlier evaluation folder; re-runs everything after the model from its saved outputs")
    s.add_argument("--depth", help="overall house depth, front to back, e.g. 30ft (checks the built house's proportions)")
    s.add_argument("--image")
    s.add_argument("--category")
    s.add_argument("--rights")
    s.add_argument("--width")
    s.add_argument("--guyanese", action="store_true")
    s.add_argument("--doors", type=int)
    s.add_argument("--windows", type=int)
    s.add_argument("--rooms", type=int)
    s.add_argument("--notes")
    s.add_argument("--run")
    s = add("first-run", None, "the first real training run, start to finish (self-test, download, prepare, train, evaluate, infer)")
    s.add_argument("--preset", choices=["quick", "standard"], help="default: standard on a GPU, quick on a CPU")
    s.add_argument("--full", action="store_true", help="prepare all of ResPlan even for the quick preset")
    s.add_argument("--max-minutes", type=float)
    s.add_argument("--skip-selftest", action="store_true")
    s = add("rescale-report", None, "refresh ResPlan scale metadata (no re-render) and re-report a run (validation, logged test, inference)")
    s.add_argument("--run")
    s = add("visualize", None, "run the model on a plan image and save an overlay")
    s.add_argument("--input")
    s.add_argument("--run")
    s.add_argument("--mpp", type=float)
    s.add_argument("--width", help="overall house width, outside to outside, e.g. 40ft or 12.2m (sets the scale)")
    s.add_argument("--no-adapt", action="store_true", help="skip input preparation (paper flattening, stroke thickening)")
    s.add_argument("--out")


DISPATCH = {"select-model": cmd_select_model, "plan-to-house": cmd_plan_to_house, "realplan": cmd_realplan, "rescale-report": cmd_rescale_report, "first-run": cmd_first_run, "datasets": cmd_datasets, "release-check": cmd_release_check, "train-selftest": cmd_selftest, "visualize": cmd_visualize}


def add_train_args(s) -> None:
    s.add_argument("--feedback-batch", help="verified, independently pixel-annotated community training batch")
    s.add_argument("--feedback-intakes", help="current trusted intake export for consent/withdrawal rechecks")
    s.add_argument("--initialize-from", help="checkpoint weights to fine-tune; inherited dataset licences are retained")
    s.add_argument("--lr", type=float, help="maximum learning rate")
    s.add_argument("--threads", type=int, help="CPU compute threads (default at most 4)")
    s.add_argument("--dataset", default="commercial_compatible", choices=["commercial_compatible", "all-allowed", "research_only"], help="training profile (default commercial_compatible)")
    s.add_argument("--only", help="comma-separated dataset ids inside the profile")
    s.add_argument("--preset", default="quick", choices=["quick", "standard", "smoke"])
    s.add_argument("--accept-research-only", action="store_true")
    s.add_argument("--epochs", type=int)
    s.add_argument("--size", type=int)
    s.add_argument("--base", type=int)
    s.add_argument("--batch", type=int)
    s.add_argument("--train-limit", type=int)
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--max-minutes", type=float, help="stop training after this long (the best checkpoint so far is kept)")
    s.add_argument("--workers", type=int)
    s.add_argument("--no-eval", action="store_true")


def add_eval_args(s) -> None:
    s.add_argument("--run", help="run id or folder (default: newest run)")
    s.add_argument("--split", default="validation", choices=["validation", "test"])
    s.add_argument("--max-examples", type=int)
    s.add_argument("--overlays", type=int, default=16)


if __name__ == "__main__":  # pragma: no cover
    sys.exit("use: python -m ghai …")
