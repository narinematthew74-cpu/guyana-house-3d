"""Frozen evaluation manifests and training exclusion checks, using existing registry."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

AI = Path(__file__).resolve().parents[2]
MANIFESTS = AI / "benchmarks" / "manifests"


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def assert_training_disjoint(rows, manifests=MANIFESTS):
    """Fail closed on reserved ids, source groups, files or near-duplicate layouts.

    Also called by the existing training collector, before any optimizer is built.
    Frozen manifests contain fingerprints so re-labelling a split cannot bypass it.
    """
    from ..datasets.checks import FingerprintIndex
    reserved = []
    for path in sorted(Path(manifests).glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("schema") != "ghx.benchmark-manifest/1":
            raise ValueError(f"Invalid benchmark exclusion manifest: {path}")
        reserved.extend(data["examples"])
        reserved.extend(data.get("syntheticDiagnostics", []))
    ids = {r["id"] for r in reserved}
    groups = {(r["dataset"], r["sourceGroup"]) for r in reserved}
    hashes = {r["imageSha256"] for r in reserved}
    index = FingerprintIndex([(r["id"], r["fingerprint"]) for r in reserved if r.get("fingerprint")])
    for image, _, ex in rows:
        fp = ex.metadata.get("fingerprint")
        if (ex.exampleId in ids or (ex.dataset, ex.sourceId) in groups or digest(image) in hashes
                or (fp and index.near(fp))):
            raise ValueError(f"Benchmark leakage: {ex.exampleId} is reserved for evaluation")


def freeze(path: Path, root: Path):
    from ..datasets import registry as R
    from ..datasets.prepare import load_prepared
    from ..datasets.checks import validate
    from ..nn.train import collect
    if path.exists():
        raise FileExistsError(f"Frozen manifests are immutable: {path}")
    registry = R.load()
    dataset = registry.get("resplan")
    if "benchmark" not in dataset.allowedUse:
        raise ValueError("Registry does not permit benchmarking this dataset")
    prepared, exs = load_prepared(root, dataset)
    base = R.prepared_dir(root, dataset)
    records = []
    for ex in sorted(exs, key=lambda e: e.exampleId):
        if ex.split != "validation":
            continue
        errors, _ = validate(ex)
        if errors:
            raise ValueError(f"Invalid annotation {ex.exampleId}: {errors}")
        if not ex.metadata.get("fingerprint"):
            raise ValueError(f"Missing duplicate fingerprint: {ex.exampleId}")
        img, mask = base / ex.image.file, base / "masks" / f"{ex.exampleId}.png"
        records.append({"id": ex.exampleId, "dataset": ex.dataset, "sourceGroup": ex.sourceId,
                        "split": "validation", "kind": "real_geometry_rendered",
                        "image": img.relative_to(root).as_posix(), "mask": mask.relative_to(root).as_posix(),
                        "imageSha256": digest(img), "maskSha256": digest(mask),
                        "annotationSha256": canonical(ex.model_dump(by_alias=True)),
                        "fingerprint": ex.metadata["fingerprint"],
                        "categories": {"buildingUse": "residential", "storeys": "single_floor_only",
                            "capture": "vector_render", "region": "South_Asia",
                            "rooms": "small_room_count" if len(ex.rooms) <= 6 else "large_room_count",
                            "wallStyle": ex.metadata.get("renderStyle", {}).get("walls", "unknown"),
                            "resolution": f"{ex.image.width}x{ex.image.height}",
                            "scale": "estimated" if ex.metadata.get("scaleEstimate") else "supplied"}})
    plans = json.loads((root / "real-eval" / "plans.json").read_text(encoding="utf-8"))["plans"]
    synthetic, excluded = [], []
    for p in plans:
        if p["id"] not in {"RP-003", "RP-004", "RP-005", "RP-006"} or p["rights"] != "own":
            excluded.append({"id": p["id"], "reason": "Drawing license/permission evidence unavailable; not evaluated or redistributed"})
            continue
        img = root / "real-eval" / p["file"]
        synthetic.append({"id": p["id"], "dataset": "gh3d-generated-test-plan", "sourceGroup": "generated-house-1",
                          "split": "validation", "kind": "synthetic", "category": p["category"],
                          "image": img.relative_to(root).as_posix(), "imageSha256": digest(img),
                          "width": p["width"], "depth": p.get("depth"), "expected": p["expected"],
                          "notes": p.get("notes"), "license": "project-owned generated drawing"})
    manifest = {"schema": "ghx.benchmark-manifest/1", "version": path.stem,
                "purpose": "Development comparison only; final test remains sealed; never train on these source groups",
                "dataset": dataset.model_dump(), "preparedMetadataSha256": digest(base / "prepared.json"),
                "preparedAnnotationFileSha256": digest(base / "examples.jsonl"),
                "examples": records, "syntheticDiagnostics": synthetic, "excluded": excluded,
                "originalSplits": prepared["bySplit"],
                "coverageGaps": ["permissioned Guyanese/Caribbean drawings", "commercial buildings", "multiple storeys",
                    "real scans and phone photographs", "elevated houses", "exterior stairs", "concrete columns",
                    "verandas/porches with reviewed structural annotations", "verified absolute scale", "roof geometry"]}
    # Audit train overlap before writing a new exclusion file. Existing prepare already
    # drops cross-split near duplicates; verify rather than assume it did so correctly.
    from ..datasets.checks import FingerprintIndex
    train = [e for e in exs if e.split == "train"]
    index = FingerprintIndex([(e.exampleId, e.metadata["fingerprint"]) for e in train])
    train_hashes = {digest(base / e.image.file) for e in train}
    for r in records:
        if r["imageSha256"] in train_hashes or index.near(r["fingerprint"]):
            raise ValueError(f"Cross-split duplicate: {r['id']}")
    if len({r["imageSha256"] for r in records}) != len(records):
        raise ValueError("Duplicate images within benchmark")
    manifest["audit"] = {"trainingExamplesChecked": len(train), "crossSplitMatches": 0,
                         "testPixelsRead": False, "finalTestExamplesUntouched": sum(e.split == "test" for e in exs)}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def verify(manifest, root):
    from ..datasets import registry as R
    from ..datasets.prepare import load_prepared
    dataset = R.load().get(manifest["dataset"]["id"])
    _, examples = load_prepared(root, dataset)
    by_id = {e.exampleId: e for e in examples}
    for r in manifest["examples"]:
        ex = by_id[r["id"]]
        if ex.split != "validation" or canonical(ex.model_dump(by_alias=True)) != r["annotationSha256"]:
            raise ValueError(f"Annotation or split changed: {r['id']}")
        for key in ("image", "mask"):
            if digest(root / r[key]) != r[key + "Sha256"]:
                raise ValueError(f"Changed {key}: {r['id']}")
    for r in manifest["syntheticDiagnostics"]:
        if digest(root / r["image"]) != r["imageSha256"]:
            raise ValueError(f"Changed synthetic diagnostic: {r['id']}")
    training, _ = __import__("ghai.nn.train", fromlist=["collect"]).collect(root, [dataset], "train", None)
    assert_training_disjoint(training)
    return by_id
