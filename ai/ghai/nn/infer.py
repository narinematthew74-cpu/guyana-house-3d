"""Inference: an image of a plan → probabilities → prediction annotation → NormalizedPlan →
validation → HouseModel. This is the "AIInference → NormalizedPlan" input source, next to the
SVG importer; both meet at NormalizedPlan.

The model saw whole plans fitted into its input square, so an upload is treated the same way:
content-cropped, fitted (aspect kept) into the input size, predicted, and mapped back to the
original pixels. The real-world scale is NOT estimated by the model: give ``mpp`` (metres per
pixel of the input image) if known; otherwise the plan is produced with an unknown scale and the
HouseModel step reports that it needs one.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np


def predict_probs(model, gray: np.ndarray, input_size: int, device="cpu") -> np.ndarray:
    """(H, W, C) softmax probabilities at the resolution of ``gray`` (any size). The image is
    padded to a square with white, resized to input_size, predicted, and mapped back."""
    import cv2
    import torch

    H, W = gray.shape
    S = max(H, W)
    canvas = np.full((S, S), 255, np.uint8)
    oy, ox = (S - H) // 2, (S - W) // 2
    canvas[oy : oy + H, ox : ox + W] = gray
    small = cv2.resize(canvas, (input_size, input_size), interpolation=cv2.INTER_AREA if S > input_size else cv2.INTER_LINEAR)
    x = torch.from_numpy(small.astype(np.float32) / 255.0)[None, None].to(device)
    with torch.no_grad():
        p = torch.softmax(model(x), 1)[0].cpu().numpy().transpose(1, 2, 0)
    big = np.stack([cv2.resize(np.ascontiguousarray(p[..., c]), (S, S), interpolation=cv2.INTER_LINEAR) for c in range(p.shape[-1])], -1)
    big = big[oy : oy + H, ox : ox + W]
    return big / np.maximum(big.sum(-1, keepdims=True), 1e-6)


def content_crop(gray: np.ndarray, pad_frac: float = 0.04):
    """Crop to the drawn content (ink) with a small margin. Returns (crop, (x0, y0))."""
    ink = gray < 200
    ys, xs = np.nonzero(ink)
    if xs.size < 50:
        return gray, (0, 0)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    p = int(max(x1 - x0, y1 - y0) * pad_frac)
    x0, y0 = max(0, x0 - p), max(0, y0 - p)
    x1, y1 = min(gray.shape[1], x1 + p), min(gray.shape[0], y1 + p)
    return gray[y0:y1, x0:x1], (int(x0), int(y0))


def load_gray(path) -> np.ndarray:
    from PIL import Image, ImageOps

    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
            bg.alpha_composite(im.convert("RGBA"))
            im = bg
        return np.asarray(im.convert("L"))


def run(image_path: Path, run_dir: Path, out_dir: Path, *, mpp: float | None = None, max_side: int = 2048, house_id: str | None = None, log=print) -> dict:
    """Full chain for one image. Writes prediction / normalized plan / house / overlay to out_dir."""
    import json

    import cv2

    from ..dataset import write_annotation
    from ..normalize import normalize
    from ..schemas import Geometry
    from ..to_house import ConversionError, project_document, to_house, validate_house
    from ..validate import validate_annotation
    from . import viz
    from .extract import extract
    from .model import load_checkpoint

    model, ck = load_checkpoint(run_dir / "model.pt")
    cfg = ck["config"]
    gray0 = load_gray(image_path)
    gray, (cx, cy) = content_crop(gray0)
    f = 1.0
    if max(gray.shape) > max_side:
        f = max_side / max(gray.shape)
        gray = cv2.resize(gray, (round(gray.shape[1] * f), round(gray.shape[0] * f)), interpolation=cv2.INTER_AREA)
    probs = predict_probs(model, gray, cfg["inputSize"])
    stem = Path(image_path).stem
    hid = house_id or stem
    work_mpp = (mpp / f) if mpp else None
    ann = extract(probs, house_id=hid, document_id=f"{hid}-L0", image_file=Path(image_path).name, metres_per_pixel=work_mpp,
                  model_meta={"model": "ghai-unet", "runId": ck.get("runId")})
    # back to the original image's pixels (undo crop + resize)
    if f != 1.0 or cx or cy:
        objs = []
        for o in ann.objects:
            pts = [[round(p[0] / f + cx, 1), round(p[1] / f + cy, 1)] for p in o.geometry.points]
            objs.append(o.model_copy(update={"geometry": Geometry(type=o.geometry.type, points=pts)}))
        ann = ann.model_copy(update={"objects": objs, "metresPerPixel": mpp, "image": ann.image.model_copy(update={"width": gray0.shape[1], "height": gray0.shape[0]})})
    out_dir.mkdir(parents=True, exist_ok=True)
    lin = ck.get("lineage", {})
    ann = ann.model_copy(update={"warnings": ann.warnings + [f"model {ck.get('runId')} (licence class: {lin.get('licenceClass', 'unknown')}) trained on {', '.join(lin.get('datasets', []))}"]})
    write_annotation(ann, out_dir / f"{stem}.prediction.json")
    rep = validate_annotation(ann)
    result = {"image": str(image_path), "run": ck.get("runId"), "objects": {}, "annotationValid": rep.ok, "files": {"prediction": str(out_dir / f"{stem}.prediction.json")}}
    for o in ann.objects:
        result["objects"][o.label] = result["objects"].get(o.label, 0) + 1
    plan = normalize([ann], house_id=hid, scale_basis="user-supplied" if mpp else None)
    (out_dir / f"{stem}.normalized-plan.json").write_text(plan.model_dump_json(by_alias=True, indent=1, exclude_none=True), encoding="utf-8")
    result["files"]["normalizedPlan"] = str(out_dir / f"{stem}.normalized-plan.json")
    result["relationships"] = {}
    for r in plan.relationships:
        result["relationships"][r.type] = result["relationships"].get(r.type, 0) + 1
    try:
        h = to_house(plan)
        errs = validate_house(h.house)
        result["house"] = {"ok": not errs, "errors": errs, "walls": len(h.house["walls"]), "openings": len(h.house.get("openings", [])), "rooms": len(h.house.get("rooms", [])), "warnings": len(h.warnings)}
        if not errs:
            doc = project_document(h.house, f"ai-{stem}", f"AI draft — {stem}")
            (out_dir / f"{stem}.project.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
            result["files"]["project"] = str(out_dir / f"{stem}.project.json")
    except ConversionError as e:
        result["house"] = {"ok": False, "errors": [str(e)]}
    # overlay: input | prediction (no ground truth for an upload)
    full = predict_full_mask(probs, f, (cx, cy), gray0.shape)
    pred_rgb = viz.draw_objects(viz.colorize(gray0, full, 0.4), ann, max(1, int(max(gray0.shape) / 800)))
    viz.save(out_dir / f"{stem}.overlay.png", np.concatenate([np.repeat(gray0[..., None], 3, 2), np.full((gray0.shape[0], 6, 3), 200, np.uint8), pred_rgb], 1))
    result["files"]["overlay"] = str(out_dir / f"{stem}.overlay.png")
    (out_dir / f"{stem}.result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result


def predict_full_mask(probs: np.ndarray, f: float, offset: tuple[int, int], shape) -> np.ndarray:
    import cv2

    cls = probs.argmax(-1).astype(np.uint8)
    if f != 1.0:
        cls = cv2.resize(cls, (round(cls.shape[1] / f), round(cls.shape[0] / f)), interpolation=cv2.INTER_NEAREST)
    out = np.zeros(shape, np.uint8)
    x0, y0 = offset
    h, w = min(cls.shape[0], shape[0] - y0), min(cls.shape[1], shape[1] - x0)
    out[y0 : y0 + h, x0 : x0 + w] = cls[:h, :w]
    return out
