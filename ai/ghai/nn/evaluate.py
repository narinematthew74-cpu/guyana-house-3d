"""Evaluate a training run on the validation split (or, once and logged, the test split).

For every example: pixel confusion; extraction of the prediction AND of the ground-truth mask
("oracle") with the same rules; object P/R/F1 and AP@0.5 against the oracle; room IoU against
the dataset's own room polygons; NormalizedPlan + HouseModel for both and wall geometry error in
metres (when the dataset's scale is known); structured-output validity. Overlays for a fixed set
of examples go to ``<run>/visualizations/<split>/``.

Outputs: ``<run>/eval-<split>.json`` and ``.md``, and a summary in run.json.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np

from ..datasets.example import SEG_CLASSES
from . import metrics as M


class Aggregate:
    def __init__(self):
        n = len(SEG_CLASSES)
        self.cm = np.zeros((n, n), np.int64)
        self.ap = {"door": M.APAccumulator(), "window": M.APAccumulator()}
        self.obj: dict[str, dict[str, int]] = {}
        self.room_ious: list[float] = []
        self.geo_rows: list[dict] = []
        self.valid = {"annotation": 0, "normalizedPlan": 0, "houseModel": 0, "houseModelValid": 0, "n": 0}
        self.oracle_house = 0
        self.door_connect: list[float] = []
        self.room_count_err: list[int] = []
        self.per_example: list[dict] = []

    def summary(self) -> dict:
        pix = M.from_confusion(self.cm)
        objs = {}
        for label, c in self.obj.items():
            p = c["matched"] / c["predicted"] if c["predicted"] else None
            r = c["matched"] / c["groundTruth"] if c["groundTruth"] else None
            objs[label] = {**c, "precision": _r(p), "recall": _r(r), "f1": _r(2 * p * r / (p + r)) if p and r else (0.0 if (p is not None or r is not None) else None)}
        geo = [g for g in self.geo_rows if g.get("available")]

        def gmean(path):
            vals = []
            for g in geo:
                v = g
                for k in path:
                    v = v.get(k) if isinstance(v, dict) else None
                if isinstance(v, (int, float)):
                    vals.append(v)
            return _r(float(np.mean(vals))) if vals else None

        n = max(1, self.valid["n"])
        return {
            "examples": self.valid["n"],
            "pixel": pix,
            "objectsVsOracle": objs,
            "apAt50": {k: v.result() for k, v in self.ap.items()},
            "rooms": {"meanBestIoUWithDatasetRooms": _r(float(np.mean(self.room_ious))) if self.room_ious else None, "datasetRooms": len(self.room_ious),
                      "meanAbsRoomCountError": _r(float(np.mean(self.room_count_err))) if self.room_count_err else None},
            "geometry": {"examplesWithScale": len(geo), "wallRecallWithin0.3m": gmean(("walls", "recall")), "wallPrecisionWithin0.3m": gmean(("walls", "precision")),
                         "wallMeanEndpointError_m": gmean(("walls", "meanEndpointError_m")), "roomAreaRatio": gmean(("rooms", "areaRatio")),
                         "note": "prediction vs the same extraction applied to the ground-truth mask; isolates segmentation error from rule limits"},
            "structured": {"annotationSchemaValid": _r(self.valid["annotation"] / n), "normalizedPlanBuilt": _r(self.valid["normalizedPlan"] / n),
                           "houseModelBuilt": _r(self.valid["houseModel"] / n), "houseModelValid": _r(self.valid["houseModelValid"] / n),
                           "oracleHouseModelBuilt": _r(self.oracle_house / n),
                           "doorsConnectingTwoSpaces": _r(float(np.mean(self.door_connect))) if self.door_connect else None},
            "notMeasured": {"scaleError": "the model does not estimate scale (no OCR in this model); scale comes from the dataset or the user",
                            "relationshipAccuracy": "door/room connectivity is reported as a validity rate, not matched against ground-truth graphs yet",
                            "objectClassAccuracy": "room types are not predicted by this model"},
        }


def _r(v):
    return None if v is None else round(float(v), 4)


def score_example(probs: np.ndarray, gt_mask: np.ndarray, ex, agg: Aggregate) -> dict:
    """Score one example from its probabilities (H, W, C) at the mask's resolution."""
    from ..metrics import geometry_metrics, object_metrics
    from ..normalize import normalize
    from ..to_house import ConversionError, to_house, validate_house
    from ..validate import validate_annotation
    from .extract import extract, one_hot

    pred_cls = probs.argmax(-1)
    agg.cm += M.confusion(pred_cls, gt_mask)
    mpp = ex.metresPerPixel
    hid = ex.exampleId
    pred = extract(probs, house_id=hid, document_id=f"{hid}-L0", image_file=Path(ex.image.file).name, metres_per_pixel=mpp)
    oracle = extract(one_hot(gt_mask), house_id=hid, document_id=f"{hid}-L0", image_file=Path(ex.image.file).name, metres_per_pixel=mpp)
    agg.valid["n"] += 1
    agg.valid["annotation"] += int(validate_annotation(pred).ok)
    om = object_metrics(pred, oracle)
    for label, v in om.items():
        c = agg.obj.setdefault(label, {"predicted": 0, "groundTruth": 0, "matched": 0})
        for k in c:
            c[k] += v[k]
    for label in ("door", "window"):
        agg.ap[label].add([o for o in pred.objects if o.label == label], [o for o in oracle.objects if o.label == label], mpp)
    gt_rooms = [o.geometry.points for o in ex.rooms]
    pred_rooms = [o for o in pred.objects if o.label == "room"]
    ious = M.room_iou(pred_rooms, gt_rooms, gt_mask.shape[1], gt_mask.shape[0]) if gt_rooms else []
    agg.room_ious += ious
    agg.room_count_err.append(abs(len(pred_rooms) - len(gt_rooms)))
    row = {"exampleId": hid, "pixelAcc": _r(float((pred_cls == gt_mask).mean())), "objects": {k: v["f1"] for k, v in om.items()},
           "roomIoU": _r(float(np.mean(ious))) if ious else None}
    try:
        plan = normalize([pred], house_id=hid)
        agg.valid["normalizedPlan"] += 1
        doors = [d.id for d in plan.doors]
        if doors:
            via = {r.via for r in plan.relationships if r.type == "connects"}
            agg.door_connect.append(sum(1 for d in doors if d in via) / len(doors))
    except Exception as e:  # noqa: BLE001
        row["normalizeError"] = str(e)[:200]
        plan = None
    ph = oh = None
    if mpp and plan is not None:
        try:
            ph = to_house(plan)
            agg.valid["houseModel"] += 1
            if not validate_house(ph.house):
                agg.valid["houseModelValid"] += 1
        except ConversionError as e:
            row["houseError"] = str(e)[:200]
        try:
            oh = to_house(normalize([oracle], house_id=hid))
            agg.oracle_house += 1
        except (ConversionError, ValueError):
            oh = None
        if ph and oh:
            gm = geometry_metrics(ph.house, oh.house, pred_origin=ph.origin_m, gt_origin=oh.origin_m)
            agg.geo_rows.append(gm)
            row["wallRecall"] = gm["walls"]["recall"]
    agg.per_example.append(row)
    return {"pred": pred, "oracle": oracle, "row": row}


def report_markdown(rep: dict) -> str:
    s = rep["summary"]
    px = s["pixel"]
    L = [f"# Evaluation — run {rep['runId']} — {rep['split']} split", "",
         f"Data: {', '.join(rep['datasets'])} ({rep['licenceClass']}). {s['examples']} examples. Model {rep['arch']} (input {rep['inputSize']} px).", "",
         "**These numbers describe the public datasets above (vector plans rendered as drawings unless stated). They are not accuracy on real Guyanese drawings.**", "",
         "## Pixel segmentation", "", "| class | IoU | Dice/F1 | precision | recall |", "|---|---|---|---|---|"]
    for c in ("wall", "door", "window", "room"):
        v = px[c]
        L.append(f"| {c} | {v['iou']} | {v['dice']} | {v['precision']} | {v['recall']} |")
    L += [f"| **mean** | **{px['mean']['iou']}** | **{px['mean']['dice']}** | | |", "", f"Pixel accuracy (all classes incl. background): {px['mean']['pixelAccuracy']}", "",
          "## Objects (vs the same extraction on the ground-truth mask, IoU ≥ 0.5)", "", "| object | predicted | ground truth | matched | precision | recall | F1 | AP@0.5 | centre error |", "|---|---|---|---|---|---|---|---|---|"]
    for label, v in s["objectsVsOracle"].items():
        ap = s["apAt50"].get(label, {})
        ce = f"{ap.get('centreErrorPx')} px" + (f" / {ap.get('centreErrorM')} m" if ap.get("centreErrorM") is not None else "") if ap.get("centreErrorPx") is not None else ""
        L.append(f"| {label} | {v['predicted']} | {v['groundTruth']} | {v['matched']} | {v['precision']} | {v['recall']} | {v['f1']} | {ap.get('ap', '')} | {ce} |")
    r, g, st = s["rooms"], s["geometry"], s["structured"]
    L += ["", "## Rooms and geometry", "",
          f"- Mean best IoU of each dataset room with a predicted room: {r['meanBestIoUWithDatasetRooms']} ({r['datasetRooms']} rooms); mean |room count error| {r['meanAbsRoomCountError']}",
          f"- Walls within 0.3 m (HouseModel, {g['examplesWithScale']} examples with known scale): recall {g['wallRecallWithin0.3m']}, precision {g['wallPrecisionWithin0.3m']}, mean endpoint error {g['wallMeanEndpointError_m']} m; room area ratio {g['roomAreaRatio']}",
          f"  ({g['note']})", "", "## Structured output", "",
          f"- prediction annotation schema-valid: {st['annotationSchemaValid']}; NormalizedPlan built: {st['normalizedPlanBuilt']}; HouseModel built: {st['houseModelBuilt']} (valid: {st['houseModelValid']}; oracle: {st['oracleHouseModelBuilt']})",
          f"- doors that connect two spaces in the relationship graph: {st['doorsConnectingTwoSpaces']}", "", "## Not measured", ""]
    L += [f"- {k}: {v}" for k, v in s["notMeasured"].items()]
    L += ["", f"Overlays: {rep['visualizations']}", ""]
    return "\n".join(L)


def evaluate_run(run_dir: Path, *, root: Path, split: str = "validation", final: bool = False, by: str | None = None, max_examples: int | None = None,
                 overlays: int = 16, log=print) -> dict:
    import torch
    import torch.nn.functional as F

    from ..datasets import registry as R
    from . import runs, viz
    from .data import load_pair
    from .model import load_checkpoint
    from .train import collect

    run_dir = Path(run_dir)
    rec = runs.read(run_dir)
    if split == "test":
        if not final:
            raise SystemExit("REFUSED: the test split is for the final report only (never for choosing models or settings). Re-run with --final; the evaluation is logged in run.json.")
        rec.setdefault("testEvaluations", []).append({"at": runs.now(), "by": by or "unknown"})
        runs.write(run_dir, rec)
        log(f"test-set evaluation #{len(rec['testEvaluations'])} logged in {run_dir / 'run.json'}")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model, ck = load_checkpoint(run_dir / "model.pt", device)
    cfg = ck["config"]
    reg = R.load()
    # Ancestor datasets affect licences, but metrics describe the current run's data.
    dataset_ids = [item["dataset"] for item in rec.get("datasets", [])] or rec["lineage"]["datasets"]
    datasets = [reg.get(i) for i in dataset_ids]
    limit = max_examples if max_examples is not None else (cfg.get("valLimit") if split == "validation" else None)
    rows, _ = collect(root, datasets, split, limit, rec["config"]["seed"])
    if not rows:
        raise SystemExit(f"no prepared examples in split {split}")
    vis_dir = run_dir / "visualizations" / split
    vis_dir.mkdir(parents=True, exist_ok=True)
    pred_dir = run_dir / "predictions" / split
    agg = Aggregate()
    t0 = time.time()
    show = {r[2].exampleId for r in sorted(rows, key=lambda r: r[2].exampleId)[:overlays]}
    for k, (img, mask, ex) in enumerate(rows):
        size = ex.image.width
        g, m = load_pair(img, mask, size)
        x = torch.from_numpy(g.astype(np.float32) / 255.0)[None, None].to(device)
        with torch.no_grad():
            xi = F.interpolate(x, size=(cfg["inputSize"], cfg["inputSize"]), mode="area") if size != cfg["inputSize"] else x
            p = torch.softmax(model(xi), 1)
            if size != cfg["inputSize"]:
                p = F.interpolate(p, size=(size, size), mode="bilinear", align_corners=False)
        probs = p[0].cpu().numpy().transpose(1, 2, 0)
        out = score_example(probs, m, ex, agg)
        if ex.exampleId in show:
            row = out["row"]
            line = f"pixel acc {row['pixelAcc']}  F1 wall {row['objects'].get('wall')} door {row['objects'].get('door')} window {row['objects'].get('window')} room {row['objects'].get('room')}"
            viz.save(vis_dir / f"{ex.exampleId}.png", viz.panel(g, m, probs.argmax(-1).astype(np.uint8), out["pred"], ex.exampleId, line))
            pred_dir.mkdir(parents=True, exist_ok=True)
            (pred_dir / f"{ex.exampleId}.prediction.json").write_text(out["pred"].model_dump_json(by_alias=True, exclude_none=True), encoding="utf-8")
        if (k + 1) % 200 == 0:
            log(f"  evaluated {k + 1}/{len(rows)} ({time.time() - t0:.0f} s)")
    summary = agg.summary()
    rep = {"runId": rec["runId"], "split": split, "datasets": dataset_ids, "licenceClass": rec["lineage"]["licenceClass"], "arch": cfg["arch"],
           "inputSize": cfg["inputSize"], "at": runs.now(), "seconds": round(time.time() - t0, 1), "summary": summary,
           "visualizations": str(vis_dir), "perExample": agg.per_example}
    (run_dir / f"eval-{split}.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    md = report_markdown(rep)
    (run_dir / f"eval-{split}.md").write_text(md, encoding="utf-8")
    rec = runs.read(run_dir)
    rec.setdefault("evaluations", {})[split] = {"at": rep["at"], "examples": summary["examples"], "pixelMeanIoU": summary["pixel"]["mean"]["iou"],
                                                "iou": {c: summary["pixel"][c]["iou"] for c in ("wall", "door", "window", "room")},
                                                "doorAP50": summary["apAt50"]["door"]["ap"], "windowAP50": summary["apAt50"]["window"]["ap"],
                                                "houseModelBuilt": summary["structured"]["houseModelBuilt"], "report": str(run_dir / f"eval-{split}.md")}
    rec["status"] = "evaluated"
    runs.write(run_dir, rec)
    log(md)
    return rep
