"""Run a trained baseline over annotated sheets and aggregate the metrics.

Aggregation is micro-averaged (counts summed over all sheets) so large and small plans
weigh by their content. Every report states what data it was measured on; results on
synthetic data say nothing about real drawings.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import metrics, normalize, to_house, visualize
from .baseline import CLASSES
from .baseline import postprocess as pp
from .baseline.features import gt_mask, load_gray


def predict_sheet(model, gray, *, house_id, document_id, image_file, metres_per_pixel, normalise: bool = True):
    """Probabilities (at the original resolution) and a prediction annotation in original pixels.
    With normalise, the image is first brought to the model's canonical scale (ghai/resolution.py)."""
    import cv2

    from .augment import transform_annotation
    from .resolution import CANONICAL_MPP, canonical_factor, resize_gray

    f, method = canonical_factor(gray, metres_per_pixel, model.meta) if normalise else (1.0, "off")
    g2 = resize_gray(gray, f)
    probs = model.predict_proba(g2)
    work_mpp = CANONICAL_MPP if (f != 1.0 and model.meta.get("canonicalMetresPerPixel")) else metres_per_pixel
    from .resolution import flatten_background

    pred = pp.postprocess(probs, house_id=house_id, document_id=document_id, image_file=image_file, metres_per_pixel=work_mpp, model_meta=model.meta, gray=flatten_background(g2))
    if f != 1.0:
        h, w = gray.shape[:2]
        probs = np.stack([cv2.resize(probs[..., c], (w, h), interpolation=cv2.INTER_LINEAR) for c in range(probs.shape[-1])], axis=-1)
        sx, sy = w / g2.shape[1], h / g2.shape[0]
        pred = transform_annotation(pred, [[sx, 0, 0], [0, sy, 0], [0, 0, 1]], (w, h), None, f"mapped back from canonical scale (×{f:.3f}, {method})")
        pred = pred.model_copy(update={"metresPerPixel": metres_per_pixel, "warnings": [w_ for w_ in pred.warnings if not w_.startswith("augmented:")] + [f"input normalised ×{f:.3f} ({method})"]})
    return probs, pred


def evaluate(model, samples, *, data_label: str, overlay_dir: Path | None = None, max_overlays: int = 4, hide_scale: bool = False, normalise: bool = True) -> dict:
    """samples: iterable of (gray image, ground-truth SheetAnnotation).
    hide_scale: predict as if the drawing's scale were unknown (the usual case for an upload);
    the ground-truth scale is then only used to measure the result in metres."""
    pix = {c: {"tp": 0, "fp": 0, "fn": 0} for c in CLASSES[1:]}
    obj: dict[str, dict] = {}
    geo_rows = []
    per_sheet = []
    n = 0
    for gray, gt in samples:
        n += 1
        probs, pred = predict_sheet(model, gray, house_id=gt.houseId, document_id=gt.documentId, image_file=gt.image.file,
                                    metres_per_pixel=None if hide_scale else gt.metresPerPixel, normalise=normalise)
        if hide_scale:
            pred = pred.model_copy(update={"metresPerPixel": gt.metresPerPixel})
        cls = probs.argmax(-1)
        g = gt_mask(gt)
        for i, c in enumerate(CLASSES[1:], start=1):
            p_, g_ = cls == i, g == i
            pix[c]["tp"] += int((p_ & g_).sum())
            pix[c]["fp"] += int((p_ & ~g_).sum())
            pix[c]["fn"] += int((~p_ & g_).sum())
        om = metrics.object_metrics(pred, gt)
        for label, r in om.items():
            a = obj.setdefault(label, {"predicted": 0, "groundTruth": 0, "matched": 0, "iouSum": 0.0})
            a["predicted"] += r["predicted"]
            a["groundTruth"] += r["groundTruth"]
            a["matched"] += r["matched"]
            a["iouSum"] += (r["meanMatchedIoU"] or 0) * r["matched"]
        gm = {"available": False}
        if gt.metresPerPixel:
            try:
                ph = to_house.to_house(normalize.normalize([pred], gt.houseId))
                gh = to_house.to_house(normalize.normalize([gt], gt.houseId))
                gm = metrics.geometry_metrics(ph.house, gh.house, pred_origin=ph.origin_m, gt_origin=gh.origin_m)
                gm["predictionConvertsCleanly"] = not ph.errors
            except Exception as e:  # conversion failures are a result, not a crash
                gm = {"available": False, "reason": f"{type(e).__name__}: {e}"}
        geo_rows.append(gm)
        per_sheet.append({"sheet": gt.documentId, "objects": {k: {kk: v[kk] for kk in ("predicted", "groundTruth", "matched")} for k, v in om.items()}, "geometry": gm})
        if overlay_dir is not None and n <= max_overlays:
            from PIL import Image

            overlay_dir.mkdir(parents=True, exist_ok=True)
            visualize.overlay(Image.fromarray(gray), pred, gt, title=gt.documentId).save(overlay_dir / f"{gt.documentId}.overlay.png")

    def r(a, b):
        return round(a / b, 4) if b else None

    pixel = {c: {"precision": r(v["tp"], v["tp"] + v["fp"]), "recall": r(v["tp"], v["tp"] + v["fn"]), "iou": r(v["tp"], v["tp"] + v["fp"] + v["fn"])} for c, v in pix.items()}
    objects = {}
    for label, a in obj.items():
        p, rc = r(a["matched"], a["predicted"]), r(a["matched"], a["groundTruth"])
        objects[label] = {
            "predicted": a["predicted"],
            "groundTruth": a["groundTruth"],
            "matched": a["matched"],
            "precision": p,
            "recall": rc,
            "f1": round(2 * p * rc / (p + rc), 4) if p and rc else 0.0,
            "meanMatchedIoU": r(a["iouSum"], a["matched"]),
        }
    ok = [g for g in geo_rows if g.get("available")]
    geometry = {
        "sheetsConverted": len(ok),
        "sheetsCleanHouseModel": sum(1 for g in ok if g.get("predictionConvertsCleanly")),
        "wallRecallWithin_0_3m": r(sum(g["walls"]["matched"] for g in ok), sum(g["walls"]["groundTruth"] for g in ok)),
        "wallPrecisionWithin_0_3m": r(sum(g["walls"]["matched"] for g in ok), sum(g["walls"]["predicted"] for g in ok)),
        "meanWallEndpointError_m": _mean([g["walls"]["meanEndpointError_m"] for g in ok if g["walls"]["meanEndpointError_m"] is not None]),
        "roomCountExact": sum(1 for g in ok if g["rooms"]["predicted"] == g["rooms"]["groundTruth"]),
        "doorCountExact": sum(1 for g in ok if g["doors"]["predicted"] == g["doors"]["groundTruth"]),
        "windowCountExact": sum(1 for g in ok if g["windows"]["predicted"] == g["windows"]["groundTruth"]),
    }
    return {
        "data": data_label,
        "sheets": n,
        "model": model.meta,
        "pixel": pixel,
        "objects": objects,
        "objectMatchIoU": 0.5,
        "geometry": geometry,
        "perSheet": per_sheet,
    }


def _mean(xs):
    return round(float(np.mean(xs)), 3) if xs else None


def report_markdown(rep: dict) -> str:
    lines = [
        f"# Baseline evaluation — {rep['data']}",
        "",
        f"Sheets evaluated: **{rep['sheets']}**. Model: `{rep['model'].get('model')}` (features {rep['model'].get('featureVersion')}), "
        f"trained on {len(rep['model'].get('trainSheets', []))} sheets ({rep['model'].get('data', {}).get('description', 'see model metadata')}).",
        "",
        "## Pixel segmentation",
        "",
        "| class | precision | recall | IoU |",
        "|---|---|---|---|",
    ]
    for c, v in rep["pixel"].items():
        lines.append(f"| {c} | {v['precision']} | {v['recall']} | {v['iou']} |")
    lines += ["", f"## Objects (one-to-one match at IoU ≥ {rep['objectMatchIoU']})", "", "| label | predicted | ground truth | matched | precision | recall | F1 | mean IoU of matches |", "|---|---|---|---|---|---|---|---|"]
    for label, v in rep["objects"].items():
        lines.append(f"| {label} | {v['predicted']} | {v['groundTruth']} | {v['matched']} | {v['precision']} | {v['recall']} | {v['f1']} | {v['meanMatchedIoU']} |")
    g = rep["geometry"]
    lines += [
        "",
        "## Geometric reconstruction (after NormalizedPlan → HouseModel)",
        "",
        f"- Sheets converted: {g['sheetsConverted']} (valid HouseModel without errors: {g['sheetsCleanHouseModel']})",
        f"- Walls matched within 0.3 m: recall {g['wallRecallWithin_0_3m']}, precision {g['wallPrecisionWithin_0_3m']}",
        f"- Mean wall endpoint error of matched walls: {g['meanWallEndpointError_m']} m",
        f"- Exact counts — rooms: {g['roomCountExact']}/{g['sheetsConverted']}, doors: {g['doorCountExact']}/{g['sheetsConverted']}, windows: {g['windowCountExact']}/{g['sheetsConverted']}",
        "",
    ]
    return "\n".join(lines)


def write_report(rep: dict, out_dir: Path, name: str) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    j = out_dir / f"{name}.json"
    md = out_dir / f"{name}.md"
    j.write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
    md.write_text(report_markdown(rep), encoding="utf-8")
    return j, md


def load_samples(sheet_samples) -> list:
    out = []
    for s in sheet_samples:
        if s.annotation is None:
            continue
        out.append((load_gray(s.image_path), s.annotation))
    return out
