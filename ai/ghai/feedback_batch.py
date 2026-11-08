"""Verified dense-mask batches from independently curated feedback, never sparse labels.

Operator inputs are a current intake export, separate curator decisions, frozen
split ledger and a full-resolution mask manifest. Public model metadata omits
private owner identities; the private immutable batch retains the audit bindings.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from . import feedback
from .datasets.checks import fingerprint
from .datasets.example import ImageInfo, SEG_CLASSES, TrainingExample

SCHEMA = "ghx.feedback-batch/1"
SIZE = 512
BINDING = ("ownerId", "intakeId", "documentId", "sourceHash", "modelVersion", "pipelineVersion", "reviewChecksum")


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _identity(value):
    return tuple(value.get(k) for k in BINDING)


def _within(root, name):
    root = Path(root).resolve()
    path = (root / name).resolve()
    if not path.is_relative_to(root) or path == root:
        raise ValueError("file path escapes batch or mask root")
    return path


def _mask(raw, dimensions):
    with Image.open(io.BytesIO(raw)) as image:
        if image.format != "PNG" or image.size != dimensions or image.mode not in ("L", "P", "I", "I;16"):
            raise ValueError("mask must be a full-resolution single-channel PNG")
        values = np.asarray(image)
        if values.ndim != 2 or values.min() < 0 or values.max() >= len(SEG_CLASSES):
            raise ValueError("mask values must be class ids 0 through 4")
        if not np.any(values):
            raise ValueError("all-background mask is not a complete structural target")
        return Image.fromarray(values.astype(np.uint8))


def _drawing(record, sheet):
    key = feedback.asset_id(sheet)
    raw = base64.b64decode(record["assets"][key].split(",", 1)[1], validate=True)
    if _digest(raw) != record["prepared_image_hashes"][key]:
        raise ValueError("prepared image checksum mismatch")
    with Image.open(io.BytesIO(raw)) as image:
        if image.format != "PNG" or image.size != (sheet["width"], sheet["height"]):
            raise ValueError("prepared drawing dimensions mismatch")
        return image.convert("L")


def _letterbox(image, mask):
    ratio = SIZE / max(image.size)
    target = tuple(max(1, round(v * ratio)) for v in image.size)
    offset = tuple((SIZE - v) // 2 for v in target)
    drawing = Image.new("L", (SIZE, SIZE), 255)
    labels = Image.new("L", (SIZE, SIZE), 0)
    drawing.paste(image.resize(target, Image.Resampling.LANCZOS), offset)
    labels.paste(mask.resize(target, Image.Resampling.NEAREST), offset)
    if not np.any(np.asarray(labels)):
        raise ValueError("target disappeared during resizing")
    return drawing, labels, {"sourceSize": list(image.size), "resizedSize": list(target), "offset": list(offset)}


def _check_positive_targets(record, sheet, items, mask, transform=None):
    """An independently authored target must actually retain approved corrections.

    Bounding boxes may contain leaf/arcs and background, so this checks class
    presence inside the reviewed region, never fills that region as ground truth.
    """
    labels = np.asarray(mask)
    for item in items:
        example = next(e for e in reversed(record["review"]["examples"])
            if e["objectId"] == item["objectId"] and all(e[k] == sheet[k]
                for k in ("documentId", "sourceHash", "modelVersion", "pipelineVersion")))
        region = Image.new("L", mask.size, 0)
        draw = ImageDraw.Draw(region)
        geometry = example["humanGeometry"]
        points = geometry["points"]
        if transform:
            sx, sy = transform["sourceSize"]
            rx, ry = transform["resizedSize"]
            ox, oy = transform["offset"]
            points = [[x * rx / sx + ox, y * ry / sy + oy] for x, y in points]
        if geometry["type"] == "box":
            draw.rectangle([tuple(p) for p in points], fill=1)
        else:
            draw.polygon([tuple(p) for p in points], fill=1)
        class_id = SEG_CLASSES.index(item["humanLabel"])
        if not np.any((labels == class_id) & (np.asarray(region) != 0)):
            raise ValueError("independent full mask omits an approved class inside its reviewed region")


def _write_png(image, path):
    image.save(path, format="PNG")
    return _digest(path.read_bytes())


def _approved(records, decisions, ledger):
    report, updated = feedback.build_queue(records, decisions, ledger)
    return report, updated


def prepare_batch(records, decisions, ledger, mask_manifest, output, *, mask_root=None):
    """Create an immutable private batch; errors never leave a valid manifest.

    Mask manifest: {schema:'ghx.feedback-masks/1', classes:SEG_CLASSES,
    sheets:[{all BINDING fields, preparedImageSha256, path, sha256,
    completePixelMask:true, segmentationGeometryChecked:true}]}. The masks
    must be independently authored operator files, not client feedback rasters.
    """
    records, decisions = list(records), list(decisions)
    if mask_manifest.get("schema") != "ghx.feedback-masks/1" or mask_manifest.get("classes") != list(SEG_CLASSES):
        raise ValueError("invalid mask manifest schema or class ordering")
    masks = mask_manifest.get("sheets")
    if not isinstance(masks, list) or not masks or len({_identity(m) for m in masks}) != len(masks):
        raise ValueError("empty or duplicate mask manifest")
    report, updated = _approved(records, decisions, ledger)
    output = Path(output)
    if output.exists():
        raise ValueError("batch output already exists; batches are immutable")
    root = Path(mask_root or ".").resolve()
    prepared = []
    source_claims, image_claims = {}, set()
    for entry in masks:
        if any(not isinstance(entry.get(k), str) or not entry[k] for k in (*BINDING, "preparedImageSha256", "path", "sha256")):
            raise ValueError("missing full mask provenance binding")
        if entry.get("completePixelMask") is not True or entry.get("segmentationGeometryChecked") is not True:
            raise ValueError("independent complete pixel mask and target geometry checks required")
        record = next((r for r in records if r.get("owner_id") == entry["ownerId"] and r.get("id") == entry["intakeId"]), None)
        if not record:
            raise ValueError("mask has no matching current intake")
        sheet = next((s for s in record["review"]["sheets"] if all(s.get(k) == entry[k] for k in ("documentId", "sourceHash", "modelVersion", "pipelineVersion"))), None)
        if not sheet or feedback.review_checksum(record) != entry["reviewChecksum"]:
            raise ValueError("mask does not bind the current reviewed sheet")
        items = [i for i in report["items"] if _identity(i) == _identity(entry)]
        if not items or any(i["status"] != "approved_candidate" for i in items):
            raise ValueError("entire sheet must have current independent approval; sparse, excluded or superseded feedback is not trainable")
        decision = next(d for d in decisions if _identity(d) == _identity(entry))
        if decision["split"] != "train" or decision["benchmark"] is not False:
            raise ValueError("validation, test and benchmark sheets cannot be training data")
        image_hash = record["prepared_image_hashes"][feedback.asset_id(sheet)]
        if image_hash != entry["preparedImageSha256"]:
            raise ValueError("full mask prepared image binding mismatch")
        group = decision["houseGroup"]
        if image_hash in image_claims or (sheet["sourceHash"] in source_claims and source_claims[sheet["sourceHash"]] != group):
            raise ValueError("duplicate drawing or conflicting source house group")
        image_claims.add(image_hash)
        source_claims[sheet["sourceHash"]] = group
        mask_path = _within(root, entry["path"])
        if mask_path.stat().st_size > 32 * 1024 * 1024:
            raise ValueError("full mask exceeds byte limit")
        raw = mask_path.read_bytes()
        if _digest(raw) != entry["sha256"]:
            raise ValueError("independent mask checksum mismatch")
        full_mask = _mask(raw, (sheet["width"], sheet["height"]))
        _check_positive_targets(record, sheet, items, full_mask)
        image, mask, transform = _letterbox(_drawing(record, sheet), full_mask)
        _check_positive_targets(record, sheet, items, mask, transform)
        prepared.append((entry, record, decision, image, mask, transform))
    output.mkdir(parents=True)
    (output / "images").mkdir()
    (output / "masks").mkdir()
    examples = []
    for index, (entry, record, decision, image, mask, transform) in enumerate(prepared):
        identifier = f"feedback-{index:06d}"
        image_name, mask_name = f"images/{identifier}.png", f"masks/{identifier}.png"
        examples.append({**{k: entry[k] for k in BINDING}, "exampleId": identifier,
            "preparedImageSha256": entry["preparedImageSha256"], "originalMaskSha256": entry["sha256"],
            "houseGroup": decision["houseGroup"], "split": "train", "benchmark": False,
            "decision": decision, "consentSha256": _digest(_json(record["consent"])),
            "image": image_name, "imageSha256": _write_png(image, output / image_name),
            "mask": mask_name, "maskSha256": _write_png(mask, output / mask_name),
            "pixelCounts": np.bincount(np.asarray(mask).ravel(), minlength=len(SEG_CLASSES)).tolist(),
            "fingerprint": fingerprint(np.asarray(mask)),
            "transform": transform})
    manifest = {"schema": SCHEMA, "classes": list(SEG_CLASSES), "imageSize": SIZE,
        "examples": examples, "examplesSha256": _digest(_json(examples)), "splitLedger": updated}
    manifest["batchSha256"] = _digest(_json(manifest))
    (output / "manifest.json").write_bytes(_json(manifest))
    return manifest


def load_batch(path, current_intakes):
    """Recheck current consent/revisions and all files, returning collect()-compatible rows.

    Current intakes must be the latest trusted database export, including newer
    submissions and withdrawals. Cached snapshots cannot establish current consent.
    """
    root = Path(path)
    manifest_path = root if root.is_file() else root / "manifest.json"
    root = manifest_path.parent.resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    unsigned = {k: v for k, v in manifest.items() if k != "batchSha256"}
    if manifest.get("schema") != SCHEMA or manifest.get("classes") != list(SEG_CLASSES) or manifest.get("imageSize") != SIZE or _digest(_json(unsigned)) != manifest.get("batchSha256"):
        raise ValueError("batch manifest checksum, schema or class order mismatch")
    examples = manifest.get("examples")
    if not isinstance(examples, list) or not examples or _digest(_json(examples)) != manifest.get("examplesSha256"):
        raise ValueError("empty or changed batch examples")
    if len({_identity(e) for e in examples}) != len(examples) or len({e["preparedImageSha256"] for e in examples}) != len(examples):
        raise ValueError("duplicate batch sheet or prepared image")
    records = list(current_intakes)
    decisions = [e["decision"] for e in examples]
    report, _ = _approved(records, decisions, manifest["splitLedger"])
    dataset = "feedback-" + manifest["batchSha256"][:16]
    rows = []
    for e in examples:
        if e.get("split") != "train" or e.get("benchmark") is not False or _identity(e["decision"]) != _identity(e) or e["decision"].get("houseGroup") != e["houseGroup"] or e["decision"].get("split") != "train" or e["decision"].get("benchmark") is not False:
            raise ValueError("batch training split or decision binding changed")
        record = next((r for r in records if r.get("owner_id") == e["ownerId"] and r.get("id") == e["intakeId"]), None)
        if not record or _digest(_json(record.get("consent"))) != e["consentSha256"] or feedback.review_checksum(record) != e["reviewChecksum"]:
            raise ValueError("current consent or intake revision changed or withdrawn")
        items = [i for i in report["items"] if _identity(i) == _identity(e)]
        if not items or any(i["status"] != "approved_candidate" for i in items):
            raise ValueError("batch sheet no longer has current full approval")
        if any(i.get("preparedImageSha256") != e["preparedImageSha256"] for i in items):
            raise ValueError("current prepared image binding changed")
        image, mask = _within(root, e["image"]), _within(root, e["mask"])
        if image.stat().st_size > 32 * 1024 * 1024 or mask.stat().st_size > 32 * 1024 * 1024:
            raise ValueError("batch file exceeds byte limit")
        if _digest(image.read_bytes()) != e["imageSha256"] or _digest(mask.read_bytes()) != e["maskSha256"]:
            raise ValueError("batch drawing or mask checksum mismatch")
        with Image.open(image) as im:
            if im.format != "PNG" or im.mode != "L" or im.size != (SIZE, SIZE):
                raise ValueError("batch drawing dimensions or format mismatch")
            im.verify()
        verified = _mask(mask.read_bytes(), (SIZE, SIZE))
        sheet = next(s for s in record["review"]["sheets"] if all(s.get(k) == e[k]
            for k in ("documentId", "sourceHash", "modelVersion", "pipelineVersion")))
        _check_positive_targets(record, sheet, items, verified, e["transform"])
        if np.bincount(np.asarray(verified).ravel(), minlength=len(SEG_CLASSES)).tolist() != e["pixelCounts"]:
            raise ValueError("batch mask class counts changed")
        verified_fingerprint = fingerprint(np.asarray(verified))
        if verified_fingerprint != e.get("fingerprint"):
            raise ValueError("batch mask fingerprint changed")
        example = TrainingExample(exampleId=e["exampleId"], dataset=dataset, datasetGroup="commercial_compatible",
            sourceId=e["preparedImageSha256"], split="train", splitSource="group-hash", frame="image", units="px",
            image=ImageInfo(file=e["image"], width=SIZE, height=SIZE, rendered=False),
            metadata={"pixelCounts": e["pixelCounts"], "fingerprint": verified_fingerprint,
                "feedbackBatchSha256": manifest["batchSha256"]})
        rows.append((image, mask, example))
    lineage = {"datasets": [dataset], "licences": {dataset: "Private contributed drawings; independent commercial-rights review recorded in batch"},
        "attribution": {dataset: "Private contribution attribution retained in restricted batch manifest"},
        "reviewFlags": ["contributed_feedback_requires_release_review"], "licenceClass": "commercial_compatible", "researchOnlyBecause": []}
    metadata = {"dataset": dataset, "group": "commercial_compatible", "license": lineage["licences"][dataset],
        "bySplit": {"train": len(rows), "validation": 0, "test": 0}, "lineage": lineage,
        "batchSha256": manifest["batchSha256"], "examplesSha256": manifest["examplesSha256"], "imageSize": SIZE}
    return rows, metadata
