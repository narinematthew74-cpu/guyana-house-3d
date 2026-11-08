"""Recompute saved examples without training, downloads, or model writes.

Usage (repo root, PYTHONPATH=ai):
  backend/.venv/Scripts/python.exe ai/tools/reproduce_benchmark.py RESULT_DIRECTORY
"""
import argparse
import json
from pathlib import Path

from ghai.benchmark.manifest import AI, canonical, digest, verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    parser.add_argument("--samples", type=int, default=3)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("samples must be positive")
    import torch
    from ghai.benchmark.__main__ import infer_example, dump
    from ghai.nn.evaluate import Aggregate
    from ghai.nn.model import load_checkpoint
    out = args.result.resolve()
    protocol = json.loads((out / "protocol.json").read_text())
    results = json.loads((out / "results.json").read_text())
    manifest = json.loads((out / "manifest.json").read_text())
    if canonical(protocol) != results["protocolHash"]:
        raise ValueError("Saved protocol changed")
    if digest(out / "manifest.json") != protocol["manifestSha256"]:
        # The copied manifest uses formatting chosen by the report writer. Compare
        # canonical content with the original versioned manifest as well.
        original = AI / "benchmarks" / "manifests" / (manifest["version"] + ".json")
        if digest(original) != protocol["manifestSha256"] or canonical(manifest) != canonical(json.loads(original.read_text())):
            raise ValueError("Frozen manifest changed")
    display_sources = {}
    for path, sha in protocol["pipeline"].items():
        if path == "ghai/benchmark/viewer.py":
            # Display labels/controls do not participate in inference or metrics.
            # Record any presentation revision separately; all numerical sources
            # must still match the measured protocol exactly.
            display_sources[path] = {"recorded": sha, "current": digest(AI / path)}
            continue
        if digest(AI / path) != sha:
            raise ValueError(f"Pipeline differs from recorded version: {path}")
    root = AI / "datasets"
    examples = verify(manifest, root)
    records = {r["id"]: r for r in manifest["examples"]}
    pin = (AI / "runs" / "active-model.json").read_bytes()
    torch.set_num_threads(protocol["environment"]["threads"])
    torch.manual_seed(0)
    torch.use_deterministic_algorithms(True)
    checked = []
    for info in results["models"]:
        path = AI / "runs" / info["runId"] / "model.pt"
        if digest(path) != info["sha256"]:
            raise ValueError("Checkpoint changed")
        model, ck = load_checkpoint(path, "cpu")
        rows = info["examples"]
        # Spread checks over the dataset rather than checking only its first rows.
        indices = sorted({round(i * (len(rows) - 1) / max(1, args.samples - 1)) for i in range(min(args.samples, len(rows)))})
        for index in indices:
            row = rows[index]
            record = records[row["id"]]
            target = out / "reproduction" / info["runId"] / row["id"]
            actual = infer_example(model, ck["config"], root / record["image"], root / record["mask"],
                                   examples[row["id"]], Aggregate(), target)
            expected = json.loads((out / row["path"] / "inspection.json").read_text())
            if canonical(actual) != canonical(expected):
                raise ValueError(f"Reproduction mismatch: {info['runId']} {row['id']}")
            checked.append({"model": info["runId"], "id": row["id"], "exactInspectionSha256": canonical(actual)})
    if (AI / "runs" / "active-model.json").read_bytes() != pin:
        raise ValueError("Selection changed externally")
    dump(out / "reproduction.json", {"passed": True, "checked": checked, "selectedModelUnchanged": True,
                                     "displaySources": display_sources,
                                     "scope": "Exact repeated inspection metrics, matches, confidence and HouseModel for spread-out examples; not a second full-dataset evaluation"})
    print(f"Exact reproduction passed for {len(checked)} model/example pairs")


if __name__ == "__main__":
    main()
