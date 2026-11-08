"""Usage: python -m ghai.benchmark --freeze | --verify | --run.

No downloads, training, run.json updates or active-model writes. CPU only.
"""
from __future__ import annotations

import argparse
import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from .manifest import AI, MANIFESTS, canonical, digest, freeze, verify
from .metrics import boundary_metrics, source_instances, reconstructed_wall_mask, occupancy


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, allow_nan=False), encoding="utf-8")


def mean(values):
    vals = [v for v in values if v is not None]
    return float(np.mean(vals)) if vals else None


def summarize(rows):
    from ..nn.metrics import from_confusion
    cm = np.sum([r["confusion"] for r in rows], axis=0)
    result = {"examples": len(rows), "pixel": from_confusion(cm), "nativeInstances": {}}
    for label in ("door", "window", "room"):
        items = [r["nativeInstances"][label] for r in rows]
        n, g, t = (sum(x[k] for x in items) for k in ("predicted", "groundTruth", "matched"))
        result["nativeInstances"][label] = {"predicted": n, "groundTruth": g, "matched": t,
            "falsePositives": n - t, "missed": g - t, "precision": t / n if n else None,
            "recall": t / g if g else None, "f1": 2 * t / (n + g) if n + g else None,
            "matchedCentreErrorPx": mean([m["centreErrorPx"] for x in items for m in x["matches"]])}
    result["diagnostics"] = {"wallBoundaryMeanDistancePx": mean([r["wallBoundary"]["meanDistancePx"] for r in rows]),
        "roomBoundaryMeanDistancePx": mean([r["roomBoundary"]["meanDistancePx"] for r in rows]),
        "wallWidthProxyAbsErrorPx": mean([r["wallWidthProxyAbsErrorPx"] for r in rows]),
        "reconstructedWallOccupancyIoU": mean([r.get("reconstructedWalls", {}).get("iou") for r in rows]),
        "houseValidRate": mean([float(r["houseValid"]) for r in rows]),
        "lowConfidenceForegroundFraction": mean([r["confidence"]["lowConfidenceForegroundFraction"] for r in rows])}
    return result


def infer_example(model, cfg, image, mask, ex, agg, directory):
    import torch
    import torch.nn.functional as F
    from PIL import Image
    from ..nn.data import load_pair
    from ..nn.evaluate import score_example
    from ..nn.extract import wall_thickness_px
    from ..nn.metrics import confusion
    from ..nn import viz
    from ..normalize import normalize
    from ..to_house import to_house, validate_house
    g, truth = load_pair(image, mask, ex.image.width)
    x = torch.from_numpy(g.astype(np.float32) / 255)[None, None]
    with torch.inference_mode():
        p = torch.softmax(model(F.interpolate(x, size=(cfg["inputSize"], cfg["inputSize"]), mode="area")), 1)
        p = F.interpolate(p, size=g.shape, mode="bilinear", align_corners=False)
    probs = p[0].numpy().transpose(1, 2, 0)
    pred = probs.argmax(-1)
    existing = score_example(probs, truth, ex, agg)
    ann = existing["pred"]
    native = source_instances(ann, ex)
    fg = pred > 0
    confidence = probs.max(-1)
    wp, wg = wall_thickness_px(pred == 1), wall_thickness_px(truth == 1)
    row = {"id": ex.exampleId, "confusion": confusion(pred, truth).tolist(), "nativeInstances": native,
           "wallBoundary": boundary_metrics(pred == 1, truth == 1),
           "roomBoundary": boundary_metrics(pred == 4, truth == 4),
           "wallWidthProxyAbsErrorPx": abs(wp - wg) if wp is not None and wg is not None else None,
           "confidence": {"meaning": "uncalibrated model softmax, not a probability of architectural correctness",
               "meanForegroundMaxSoftmax": float(confidence[fg].mean()) if fg.any() else None,
               "lowConfidenceForegroundFraction": float((confidence[fg] < .7).mean()) if fg.any() else None},
           "houseValid": False, "errors": [], "house": None}
    try:
        h = to_house(normalize([ann], house_id=ex.exampleId), now="2026-10-21T00:00:00Z")
        row["houseValid"] = not validate_house(h.house)
        row["house"] = h.house
        row["reconstructionWarnings"] = h.warnings
        hm = reconstructed_wall_mask(h.house, h.origin_m, ex.metresPerPixel, truth.shape)
        row["reconstructedWalls"] = occupancy(hm, truth == 1)
        row["reconstructionBoundary"] = boundary_metrics(hm, truth == 1)
    except Exception as e:
        row["errors"].append(f"reconstruction: {type(e).__name__}: {e}")
    directory.mkdir(parents=True, exist_ok=True)
    Image.fromarray(g).save(directory / "input.png")
    Image.fromarray(viz.colorize(g, truth)).save(directory / "truth.png")
    Image.fromarray(viz.draw_objects(viz.colorize(g, pred), ann)).save(directory / "prediction.png")
    # Separate missing / extra / misclassified colors; these are pixel differences.
    difference = np.full((*pred.shape, 3), 255, np.uint8)
    difference[(truth == pred) & (truth > 0)] = (40, 150, 75)
    difference[(truth > 0) & (pred == 0)] = (0, 175, 225)
    difference[(truth == 0) & (pred > 0)] = (230, 55, 65)
    difference[(truth > 0) & (pred > 0) & (truth != pred)] = (200, 40, 200)
    Image.fromarray(difference).save(directory / "difference.png")
    dump(directory / "prediction.json", ann.model_dump(by_alias=True, exclude_none=True))
    dump(directory / "ground-truth.json", ex.model_dump(by_alias=True, exclude_none=True))
    dump(directory / "inspection.json", row)
    return row


def run(manifest_path, root, output, limit=None, threads=4):
    import torch
    import cv2
    from ..nn.model import load_checkpoint
    from ..nn.evaluate import Aggregate
    from ..nn.infer import run as infer_image, load_gray
    from ..nn.realeval import judge
    from .viewer import write_viewer
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    examples = verify(manifest, root)
    selected_file = AI / "runs" / "active-model.json"
    pin_bytes = selected_file.read_bytes()
    pin = json.loads(pin_bytes)
    candidates = sorted(p for p in (AI / "runs").glob("*/model.pt") if (p.parent / "run.json").exists())
    if not candidates or not any(p.parent.name == pin["runId"] for p in candidates):
        raise ValueError("Selected checkpoint unavailable")
    models = [{"runId": p.parent.name, "sha256": digest(p), "selected": p.parent.name == pin["runId"]} for p in candidates]
    if next(m["sha256"] for m in models if m["selected"]) != pin["sha256"]:
        raise ValueError("Selected checkpoint does not match pin")
    source_files = sorted((AI / "ghai").rglob("*.py"))
    protocol = {"manifestSha256": digest(manifest_path), "models": models,
        "pipeline": {p.relative_to(AI).as_posix(): digest(p) for p in source_files},
        "environment": {"python": platform.python_version(), "torch": torch.__version__,
            "numpy": np.__version__, "opencv": cv2.__version__, "device": "cpu", "threads": threads},
        "limit": limit, "matching": "source polygons greedy one-to-one IoU>=0.5",
        "neuralProtocol": "existing evaluate.py: area resize to checkpoint input, bilinear probabilities to source mask",
        "syntheticProtocol": "production infer.run, adapt=True versus adapt=False; counts/validity/dimensions only"}
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out = output / (stamp + "-" + canonical(protocol)[:12])
    out.mkdir(parents=True, exist_ok=False)
    dump(out / "protocol.json", protocol)
    dump(out / "manifest.json", manifest)
    torch.set_num_threads(threads)
    torch.manual_seed(0)
    torch.use_deterministic_algorithms(True)
    results = {"schema": "ghx.benchmark-result/1", "protocolHash": canonical(protocol),
               "createdAt": stamp, "models": [], "failures": [], "selectedModelUnchanged": False}
    t0 = time.time()
    try:
        for path, info in zip(candidates, models):
            model, ck = load_checkpoint(path, "cpu")
            agg, rows, diagnostics = Aggregate(), [], []
            selected_rows = manifest["examples"][:limit] if limit else manifest["examples"]
            for i, record in enumerate(selected_rows):
                ex = examples[record["id"]]
                directory = out / info["runId"] / ex.exampleId
                try:
                    row = infer_example(model, ck["config"], root / record["image"], root / record["mask"], ex, agg, directory)
                    row["categories"] = record["categories"]
                    row["path"] = directory.relative_to(out).as_posix()
                    rows.append(row)
                except Exception as e:
                    results["failures"].append({"model": info["runId"], "id": ex.exampleId, "error": f"{type(e).__name__}: {e}"})
                if (i + 1) % 25 == 0:
                    print(f"{info['runId']}: {i+1}/{len(selected_rows)} ({time.time()-t0:.0f}s)", flush=True)
            for record in manifest["syntheticDiagnostics"]:
                for adapt in (False, True):
                    directory = out / info["runId"] / record["id"] / ("prepared" if adapt else "raw")
                    try:
                        res = infer_image(root / record["image"], path.parent, directory,
                            width=record["width"], house_id=record["id"], adapt=adapt, log=lambda _: None)
                        from PIL import Image
                        Image.fromarray(load_gray(root / record["image"])).save(directory / "input.png")
                        verdicts = judge(record, res)
                        diagnostics.append({"id": record["id"], "category": record["category"], "adapt": adapt,
                            "sourceGroup": record["sourceGroup"], "objects": res.get("objects"),
                            "expected": record["expected"], "preprocessing": res.get("inputPreparation"),
                            "overlay": Path(res["files"]["overlay"]).name if res.get("files", {}).get("overlay") else None,
                            "house": res.get("house"), "verdicts": verdicts,
                            "houseModel": res.get("houseModel"), "warnings": res.get("warnings", []) + res.get("houseWarnings", []),
                            "path": directory.relative_to(out).as_posix()})
                    except Exception as e:
                        results["failures"].append({"model": info["runId"], "id": record["id"], "adapt": adapt, "error": str(e)})
            if not rows:
                raise ValueError("No examples scored successfully")
            categories = {}
            for field in ("rooms", "wallStyle", "resolution", "buildingUse", "capture", "scale"):
                categories[field] = {value: summarize([r for r in rows if r["categories"][field] == value])
                    for value in sorted({r["categories"][field] for r in rows})}
            results["models"].append({**info, "summary": summarize(rows), "oracleDiagnostics": agg.summary(),
                "categories": categories, "examples": rows, "syntheticDiagnostics": diagnostics})
            dump(out / "results.json", results)
        results["selectedModelUnchanged"] = selected_file.read_bytes() == pin_bytes and all(digest(p) == m["sha256"] for p, m in zip(candidates, models))
        if not results["selectedModelUnchanged"]:
            raise ValueError("Checkpoint or model selection changed during evaluation")
        results["seconds"] = time.time() - t0
        dump(out / "results.json", results)
        write_viewer(out, results)
        compact = {k: v for k, v in results.items() if k != "models"}
        compact["models"] = [{k: v for k, v in m.items() if k != "examples"} for m in results["models"]]
        dump(out / "summary.json", compact)
        print(f"BENCHMARK: {out}\nFailures: {len(results['failures'])}", flush=True)
        return out
    finally:
        if selected_file.read_bytes() != pin_bytes:
            raise RuntimeError("Active model file changed externally during evaluation")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--freeze", action="store_true")
    action.add_argument("--verify", action="store_true")
    action.add_argument("--run", action="store_true")
    parser.add_argument("--manifest", type=Path, default=MANIFESTS / "stage2-v1.json")
    parser.add_argument("--root", type=Path, default=AI / "datasets")
    parser.add_argument("--output", type=Path, default=AI.parent / ".verification" / "stage2")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1 or args.threads < 1:
        parser.error("limit and threads must be positive")
    if args.freeze:
        m = freeze(args.manifest, args.root)
        print(f"Frozen {len(m['examples'])} validation examples and {len(m['syntheticDiagnostics'])} synthetic diagnostics")
    elif args.verify:
        verify(json.loads(args.manifest.read_text(encoding="utf-8")), args.root)
        print("Manifest hashes, annotations, and training separation verified; no test pixels read")
    else:
        run(args.manifest, args.root, args.output, args.limit, args.threads)


if __name__ == "__main__":
    main()
