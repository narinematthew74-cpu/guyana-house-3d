"""Train the U-Net on prepared public datasets (PyTorch).

    python -m ghai train                       # profile commercial_compatible (default), quick settings
    python -m ghai train --dataset all-allowed --preset standard
    python -m ghai train --dataset research_only --accept-research-only

Model selection uses the VALIDATION split only (best mean IoU over wall/door/window/room). The
test split is never touched here; ``python -m ghai evaluate --final`` reads it once, logged.
Every run writes ai/runs/<run_id>/: model.pt (best), last.pt, train.log, run.json.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

PRESETS = {
    # CPU-friendly first run: a deterministic subset, small input, small network.
    "quick": {"size": 256, "base": 16, "epochs": 10, "batch": 8, "lr": 2e-3, "trainLimit": 1500, "valLimit": 300, "patience": 4},
    # Full data, larger input; meant for a GPU (works on CPU, slowly).
    "standard": {"size": 384, "base": 24, "epochs": 40, "batch": 12, "lr": 1.5e-3, "trainLimit": None, "valLimit": 800, "patience": 8},
    # Seconds-long check that the whole loop works (used by the self-test).
    "smoke": {"size": 64, "base": 8, "epochs": 2, "batch": 4, "lr": 3e-3, "trainLimit": 24, "valLimit": 8, "patience": 2},
}


class Logger:
    def __init__(self, path: Path | None):
        self.path = path

    def __call__(self, msg: str):
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        print(line, flush=True)
        if self.path:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")


def collect(root: Path, datasets, split: str, limit: int | None, seed: int = 0):
    """[(image, mask, example)] of segmentation examples in one split, deterministic subset."""
    import hashlib

    from ..datasets.prepare import load_prepared
    from ..datasets.registry import prepared_dir

    rows, records = [], []
    for d in datasets:
        rec, exs = load_prepared(root, d)
        records.append(rec)
        base = prepared_dir(root, d)
        for e in exs:
            if e.split != split or e.image is None or e.documentKind != "floor_plan":
                continue
            img = base / e.image.file if not Path(e.image.file).is_absolute() else Path(e.image.file)
            rows.append((img, base / "masks" / f"{e.exampleId}.png", e))
    if split == "train":
        from ..benchmark.manifest import assert_training_disjoint
        assert_training_disjoint(rows)
    if limit and len(rows) > limit:
        rows.sort(key=lambda r: hashlib.sha1(f"{seed}:{r[2].exampleId}".encode()).hexdigest())
        rows = rows[:limit]
    return rows, records


def class_weights(rows, n: int):
    import numpy as np

    counts = np.zeros(n)
    for _, _, e in rows:
        pc = e.metadata.get("pixelCounts")
        if pc:
            counts += np.asarray(pc[:n], dtype=float)
    if counts.sum() == 0:
        return np.ones(n)
    freq = counts / counts.sum()
    w = 1.0 / np.sqrt(np.maximum(freq, 1e-4))
    return w / w.mean()


def guard_feedback_leakage(root: Path, datasets, feedback_rows):
    """Compare full-mask layout fingerprints with held-out metadata, never test pixels."""
    from ..datasets.checks import FingerprintIndex
    from ..datasets.prepare import load_prepared

    held_out = []
    for dataset in datasets:
        _, examples = load_prepared(root, dataset)
        for example in examples:
            if example.split not in ("validation", "test") or example.documentKind != "floor_plan":
                continue
            fp = example.metadata.get("fingerprint")
            if not fp:
                raise ValueError("Held-out fingerprint metadata is required before adding community feedback")
            held_out.append((example.exampleId, fp))
    index = FingerprintIndex(held_out)
    for _, _, example in feedback_rows:
        fp = example.metadata.get("fingerprint")
        if not fp:
            raise ValueError("Feedback drawing lacks a verified full-mask fingerprint")
        if index.near(fp):
            raise ValueError("Community feedback layout overlaps a held-out public evaluation house; exclude it from training")
    from ..benchmark.manifest import assert_training_disjoint
    assert_training_disjoint(feedback_rows)


def dice_loss(logits, target, n: int):
    import torch
    import torch.nn.functional as F

    p = torch.softmax(logits.float(), 1)
    oh = F.one_hot(target, n).permute(0, 3, 1, 2).float()
    inter = (p * oh).sum((0, 2, 3))
    den = p.sum((0, 2, 3)) + oh.sum((0, 2, 3))
    d = 1 - (2 * inter + 1) / (den + 1)
    return d[1:].mean()


def run_validation(model, loader, device, n: int):
    import numpy as np
    import torch

    from .metrics import confusion, from_confusion

    cm = np.zeros((n, n), np.int64)
    model.eval()
    with torch.no_grad():
        for x, y in loader:
            pred = model(x.to(device)).argmax(1).cpu().numpy()
            cm += confusion(pred, y.numpy(), n)
    return from_confusion(cm)


def train(*, root: Path, profile: str, only: list[str] | None, preset: str = "quick", overrides: dict | None = None, seed: int = 0,
          max_minutes: float | None = None, workers: int | None = None, run_tag: str | None = None, runs_dir: Path | None = None,
          evaluate_after: bool = True, initialize_from: Path | None = None, threads: int | None = None,
          feedback_batch: Path | None = None, feedback_intakes: Path | None = None) -> Path:
    try:
        import numpy as np
        import torch
        from torch.utils.data import DataLoader
    except ImportError as e:
        raise SystemExit("PyTorch is not installed. Use 'Train AI.cmd' → 2 (install training tools), "
                         f"or: python tools/install_train.py  ({e})") from None
    from ..datasets import registry as R
    from . import runs
    from .data import SegDataset
    from .model import ARCH, build, n_params, save_checkpoint, load_checkpoint

    cfg = {**PRESETS[preset], **{k: v for k, v in (overrides or {}).items() if v is not None}}
    if any(cfg[key] <= 0 for key in ("size", "base", "epochs", "batch", "lr", "patience")) or cfg["size"] % 16:
        raise ValueError("Training sizes must be positive; input size must be a multiple of 16")
    if threads is not None and threads <= 0 or workers is not None and workers < 0 or max_minutes is not None and max_minutes <= 0:
        raise ValueError("Threads and training time must be positive; workers must be nonnegative")
    reg = R.load()
    datasets = R.datasets_for(reg, profile, only)
    if not datasets:
        raise SystemExit(f"profile '{profile}' has no ingested datasets")
    lineage = R.lineage(datasets)
    feedback_rows, feedback_record = [], None
    if bool(feedback_batch) != bool(feedback_intakes):
        raise ValueError("Feedback training requires both a verified batch and a current intake export")
    if feedback_batch:
        import json
        from ..feedback_batch import load_batch

        feedback_rows, feedback_record = load_batch(feedback_batch, json.loads(feedback_intakes.read_text(encoding="utf-8")))
        if not feedback_rows:
            raise ValueError("Feedback batch contains no eligible training drawings")
        if cfg["size"] < feedback_record.get("imageSize", 512):
            raise ValueError("Community training input size must preserve full-mask resolution; use --size 512 or larger")
        guard_feedback_leakage(root, datasets, feedback_rows)
        feedback_lineage = feedback_record["lineage"]
        for key in ("datasets", "researchOnlyBecause", "reviewFlags"):
            lineage[key] = list(dict.fromkeys([*lineage[key], *feedback_lineage.get(key, [])]))
        for key in ("licences", "attribution"):
            lineage[key] = {**lineage[key], **feedback_lineage.get(key, {})}
        lineage["reviewFlags"] = list(dict.fromkeys([*lineage["reviewFlags"], "Community feedback requires independent real-plan benchmark evaluation before release"]))
    parent = None
    initialized_model = None
    if initialize_from:
        import hashlib

        initialized_model, checkpoint = load_checkpoint(initialize_from)
        parent_lineage = checkpoint.get("lineage")
        if not isinstance(parent_lineage, dict):
            raise ValueError("Initialization checkpoint must record its dataset licence lineage")
        if parent_lineage.get("licenceClass") != "commercial_compatible" and profile != "research_only":
            raise ValueError("A commercial model cannot initialize from research-only or unknown data")
        from ..datasets.example import SEG_CLASSES

        if checkpoint["config"]["classes"] != list(SEG_CLASSES) or checkpoint["config"]["base"] != cfg["base"]:
            raise ValueError("Initialization checkpoint classes and base width must match the new model")
        for key in ("datasets", "researchOnlyBecause", "reviewFlags"):
            lineage[key] = list(dict.fromkeys([*lineage[key], *parent_lineage.get(key, [])]))
        for key in ("licences", "attribution"):
            lineage[key] = {**parent_lineage.get(key, {}), **lineage[key]}
        parent = {"runId": checkpoint.get("runId"), "sha256": hashlib.sha256(initialize_from.read_bytes()).hexdigest(), "epoch": checkpoint.get("epoch")}
    run_id = runs.new_run_id(run_tag or f"{profile}-{preset}")
    run_dir = (runs_dir or runs.RUNS_DIR) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    log = Logger(run_dir / "train.log")
    log(f"run {run_id}: profile {profile}, preset {preset}, datasets {', '.join(d.id for d in datasets)}")
    log(f"licence class of this model: {lineage['licenceClass']}" + (f" (research-only data: {', '.join(lineage['researchOnlyBecause'])})" if lineage["researchOnlyBecause"] else ""))
    for f in lineage["reviewFlags"]:
        log(f"review flag: {f}")

    train_rows, records = collect(root, datasets, "train", cfg["trainLimit"], seed)
    public_train_count = len(train_rows)
    if feedback_record and not public_train_count:
        raise ValueError("Community training requires existing public replay drawings")
    train_rows.extend(feedback_rows)
    val_rows, _ = collect(root, datasets, "validation", cfg["valLimit"], seed)
    if not train_rows or not val_rows:
        raise SystemExit(f"no prepared training/validation examples (train {len(train_rows)}, validation {len(val_rows)}): run 'python -m ghai datasets prepare <dataset>' first")
    test_count = sum((r.get("bySplit") or {}).get("test", 0) for r in records)
    log(f"examples: train {len(train_rows)}, validation {len(val_rows)} (test {test_count} held out, not loaded)")
    if feedback_record:
        log(f"community feedback: {len(feedback_rows)} independently annotated drawings added to {public_train_count} replay drawings; public validation unchanged")

    torch.manual_seed(seed)
    np.random.seed(seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if device.type == "cpu":
        torch.set_num_threads(max(1, threads if threads is not None else min(4, os.cpu_count() or 1)))
    from ..datasets.example import SEG_CLASSES

    n = len(SEG_CLASSES)
    config = {"arch": ARCH, "base": cfg["base"], "classes": list(SEG_CLASSES), "inputSize": cfg["size"], "preset": preset, **{k: cfg[k] for k in ("epochs", "batch", "lr", "trainLimit", "valLimit", "patience")},
              "seed": seed, "loss": "cross-entropy (class weights 1/sqrt(freq)) + 0.5 x soft dice (foreground classes)", "optimizer": "AdamW wd=1e-4, one-cycle LR",
              "augmentation": "rot90/mirror, zoom-crop 0.8-1, ink weight, contrast/brightness, blur, noise, downsample", "selection": "best validation mean IoU (foreground)"}
    model = (initialized_model or build(config)).to(device)
    if parent:
        log(f"initialized weights from {parent['runId']} ({parent['sha256']}); optimizer and schedule start fresh")
    log(f"model {ARCH} base {cfg['base']}: {n_params(model) / 1e6:.2f} M parameters; device {device}")
    w = torch.tensor(class_weights(train_rows, n), dtype=torch.float32, device=device)
    log("class weights: " + ", ".join(f"{c} {v:.2f}" for c, v in zip(SEG_CLASSES, w.tolist())))
    ds_train = SegDataset([(a, b) for a, b, _ in train_rows], cfg["size"], train=True, seed=seed)
    ds_val = SegDataset([(a, b) for a, b, _ in val_rows], cfg["size"], train=False)
    nw = workers if workers is not None else (0 if sys.platform == "win32" else 2)
    g = torch.Generator()
    g.manual_seed(seed)
    dl_train = DataLoader(ds_train, batch_size=cfg["batch"], shuffle=True, num_workers=nw, generator=g, drop_last=len(ds_train) > cfg["batch"])
    dl_val = DataLoader(ds_val, batch_size=cfg["batch"], shuffle=False, num_workers=nw)
    opt = torch.optim.AdamW(model.parameters(), lr=cfg["lr"], weight_decay=1e-4)
    steps = max(1, len(dl_train)) * cfg["epochs"]
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=cfg["lr"], total_steps=steps, pct_start=0.15)
    ce = torch.nn.CrossEntropyLoss(weight=w)
    use_amp = device.type == "cuda"
    scaler = torch.amp.GradScaler("cuda") if use_amp else None

    rec = {
        "schema": "ghx.training-run/1", "runId": run_id, "status": "training", "startedAt": runs.now(), "profile": profile, "preset": preset,
        "lineage": lineage, "shippable": lineage["licenceClass"] == "commercial_compatible" and not lineage["reviewFlags"],
        "datasets": [{k: r.get(k) for k in ("dataset", "group", "license", "preparedAt", "prepareVersion", "examplesSha256", "sourceVersions", "bySplit", "nearDuplicatesRemovedFromEval", "imageSize", "limits")} for r in records],
        "counts": {"train": len(train_rows), "validation": len(val_rows), "testHeldOut": test_count},
        "config": config, "parameters": n_params(model), "git": runs.git_info(), "hardware": runs.hardware(torch), "history": [], "initializedFrom": parent,
        "note": "Scores measure the public datasets listed under 'datasets' (vector plans rendered as drawings, unless a dataset says otherwise). They are not accuracy on Guyanese plans.",
    }
    if feedback_record:
        rec["feedbackBatch"] = feedback_record
        rec["counts"]["communityTrain"] = len(feedback_rows)
        rec["counts"]["publicTrain"] = public_train_count
    runs.write(run_dir, rec)
    t0 = time.time()
    best, best_epoch, stale = -1.0, -1, 0
    stopped = "completed all epochs"
    for epoch in range(cfg["epochs"]):
        model.train()
        ds_train.set_epoch(epoch)
        tot, nb, te = 0.0, 0, time.time()
        for x, y in dl_train:
            x, y = x.to(device), y.to(device)
            opt.zero_grad(set_to_none=True)
            if use_amp:
                with torch.autocast("cuda", dtype=torch.float16):
                    logits = model(x)
                    loss = ce(logits.float(), y) + 0.5 * dice_loss(logits, y, n)
                scaler.scale(loss).backward()
                scaler.step(opt)
                scaler.update()
            else:
                logits = model(x)
                loss = ce(logits, y) + 0.5 * dice_loss(logits, y, n)
                loss.backward()
                opt.step()
            sched.step()
            tot += float(loss.detach())
            nb += 1
            if max_minutes and (time.time() - t0) / 60 > max_minutes:
                break
        val = run_validation(model, dl_val, device, n)
        miou = val["mean"]["iou"] or 0.0
        row = {"epoch": epoch + 1, "trainLoss": round(tot / max(nb, 1), 4), "val": {c: val[c]["iou"] for c in ("wall", "door", "window", "room")}, "valMeanIoU": miou,
               "seconds": round(time.time() - te, 1)}
        rec["history"].append(row)
        log(f"epoch {epoch + 1}/{cfg['epochs']}: loss {row['trainLoss']:.4f}  val IoU wall {row['val']['wall']} door {row['val']['door']} window {row['val']['window']} room {row['val']['room']}  mean {miou:.4f}  ({row['seconds']} s)")
        if miou > best:
            best, best_epoch, stale = miou, epoch + 1, 0
            save_checkpoint(run_dir / "model.pt", model, config, {"runId": run_id, "epoch": epoch + 1, "valMeanIoU": miou, "lineage": lineage})
        else:
            stale += 1
        runs.write(run_dir, rec)
        if stale >= cfg["patience"]:
            stopped = f"early stop: no validation improvement for {stale} epochs"
            break
        if max_minutes and (time.time() - t0) / 60 > max_minutes:
            stopped = f"time limit {max_minutes} min reached"
            break
    save_checkpoint(run_dir / "last.pt", model, config, {"runId": run_id, "epoch": len(rec["history"]), "lineage": lineage})
    rec.update({"status": "trained", "finishedAt": runs.now(), "trainingSeconds": round(time.time() - t0, 1), "stopped": stopped, "bestEpoch": best_epoch, "bestValMeanIoU": round(best, 4)})
    runs.write(run_dir, rec)
    log(f"done in {rec['trainingSeconds'] / 60:.1f} min ({stopped}); best validation mean IoU {best:.4f} at epoch {best_epoch} -> {run_dir / 'model.pt'}")
    if evaluate_after:
        from .evaluate import evaluate_run

        evaluate_run(run_dir, root=root, split="validation", log=log)
    return run_dir
