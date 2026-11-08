"""Compare terminal last.pt snapshots on the identical fixed validation subset.

Best-checkpoint subset scores are taken from the completed full benchmark; last.pt
scores use the same infer_example implementation. Never trains or selects models.
"""
import argparse
import hashlib
import json
from pathlib import Path

from ghai.benchmark.manifest import AI, canonical, digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    parser.add_argument("--samples", type=int, default=60)
    parser.add_argument("--finalize", action="store_true", help="Attach full-run best-checkpoint subset scores to already evaluated terminal snapshots")
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("samples must be positive")
    import torch
    from ghai.benchmark.__main__ import infer_example, summarize, dump
    from ghai.nn.evaluate import Aggregate
    from ghai.nn.model import load_checkpoint
    from ghai.datasets import registry as R
    from ghai.datasets.prepare import load_prepared
    root = AI / "datasets"
    manifest = json.loads((args.result / "manifest.json").read_text())
    ids = sorted([r["id"] for r in manifest["examples"]],
                 key=lambda s: hashlib.sha256(("resume-comparison-v1:" + s).encode()).hexdigest())[:args.samples]
    records = {r["id"]: r for r in manifest["examples"]}
    _, examples = load_prepared(root, R.load().get("resplan"))
    examples = {e.exampleId: e for e in examples}
    protocol = json.loads((args.result / "protocol.json").read_text())
    pin = (AI / "runs" / "active-model.json").read_bytes()
    out = args.result / "resume-comparison"
    if not args.finalize:
        out.mkdir(exist_ok=False)
    report = json.loads((out / "results.json").read_text()) if args.finalize else {"purpose": "Exploratory validation comparison of terminal snapshots, not a model selection decision",
              "exampleIds": ids, "manifestSha256": protocol["manifestSha256"], "models": [], "failures": []}
    torch.set_num_threads(2)
    torch.manual_seed(0)
    torch.use_deterministic_algorithms(True)
    for best in ([] if args.finalize else protocol["models"]):
        path = AI / "runs" / best["runId"] / "last.pt"
        before = digest(path)
        model, ck = load_checkpoint(path, "cpu")
        rows, agg = [], Aggregate()
        for i, eid in enumerate(ids):
            r = records[eid]
            row = infer_example(model, ck["config"], root / r["image"], root / r["mask"], examples[eid], agg,
                                out / best["runId"] / eid)
            rows.append(row)
            if (i + 1) % 20 == 0:
                print(f"last.pt {best['runId']}: {i+1}/{len(ids)}", flush=True)
        if digest(path) != before:
            raise ValueError("Terminal checkpoint changed")
        report["models"].append({"runId": best["runId"], "checkpoint": "last.pt", "epoch": ck.get("epoch"),
                                 "sha256": before, "summary": summarize(rows), "examples": rows})
        dump(out / "results.json", report)
    # Wait for the independent full evaluation to finish before running this tool.
    results = json.loads((args.result / "results.json").read_text())
    if len(results["models"]) < len(protocol["models"]):
        print("Terminal snapshots evaluated. Full best-checkpoint run still in progress; run with --finalize after it finishes.")
        return
    for m in results["models"]:
        selected = [r for r in m["examples"] if r["id"] in ids]
        if len(selected) != len(ids):
            raise ValueError("Full best-checkpoint comparison has not finished")
        report["models"].append({"runId": m["runId"], "checkpoint": "model.pt", "sha256": m["sha256"], "summary": summarize(selected)})
    report["selectedModelUnchanged"] = (AI / "runs" / "active-model.json").read_bytes() == pin
    if not report["selectedModelUnchanged"]:
        raise ValueError("Selected model changed externally")
    dump(out / "results.json", report)
    print(f"Compared four checkpoints on {len(ids)} identical validation examples")


if __name__ == "__main__":
    main()
