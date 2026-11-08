"""Isolate geometry-rule losses by supplying perfect annotated segmentation.

No model loading or training. Original source instances remain the independent
reference. Scores may expose both rule limits and source representation mismatch.
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from ghai.benchmark.manifest import AI, canonical
from ghai.benchmark.metrics import source_instances, occupancy, reconstructed_wall_mask
from ghai.datasets import registry as R
from ghai.datasets.prepare import load_prepared
from ghai.nn.extract import extract, one_hot
from ghai.normalize import normalize
from ghai.to_house import to_house


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    args = parser.parse_args()
    cv2.setNumThreads(2)
    manifest = json.loads((args.result / "manifest.json").read_text())
    root = AI / "datasets"
    _, examples = load_prepared(root, R.load().get("resplan"))
    examples = {e.exampleId: e for e in examples}
    rows = []
    for i, record in enumerate(manifest["examples"]):
        ex = examples[record["id"]]
        with Image.open(root / record["mask"]) as image:
            mask = np.asarray(image)
        ann = extract(one_hot(mask), house_id=ex.exampleId, document_id=ex.exampleId + "-L0",
                      image_file=Path(ex.image.file).name, metres_per_pixel=ex.metresPerPixel)
        row = {"id": ex.exampleId, "nativeInstances": source_instances(ann, ex)}
        try:
            house = to_house(normalize([ann], house_id=ex.exampleId), now="2026-10-21T00:00:00Z")
            wall_mask = reconstructed_wall_mask(house.house, house.origin_m, ex.metresPerPixel, mask.shape)
            row["reconstructedWallOccupancy"] = occupancy(wall_mask, mask == 1)
        except Exception as e:
            row["error"] = str(e)
        rows.append(row)
        if (i + 1) % 50 == 0:
            print(f"Perfect-mask extraction audit {i+1}/{len(manifest['examples'])}", flush=True)
    summary = {}
    for label in ("door", "window", "room"):
        p, g, t = (sum(r["nativeInstances"][label][k] for r in rows) for k in ("predicted", "groundTruth", "matched"))
        summary[label] = {"predicted": p, "groundTruth": g, "matched": t, "precision": t / p if p else None,
                          "recall": t / g if g else None, "f1": 2 * t / (p + g) if p + g else None}
    ious = [r["reconstructedWallOccupancy"]["iou"] for r in rows if "reconstructedWallOccupancy" in r]
    report = {"schema": "ghx.oracle-extraction-audit/1", "manifestContentSha256": canonical(manifest),
              "examples": len(rows), "note": "Perfect masks through unchanged extractor; native source polygon reference, not a trainable model or claimed true topology",
              "nativeInstances": summary, "reconstructedWallOccupancyIoU": float(np.mean(ious)) if ious else None,
              "reconstructedExamples": len(ious), "rows": rows}
    (args.result / "oracle-extraction-audit.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=1))


if __name__ == "__main__":
    main()
