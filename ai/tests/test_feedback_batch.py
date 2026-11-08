import base64
import copy
import hashlib
import io
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from ghai.datasets.example import SEG_CLASSES
from ghai.feedback import asset_id, review_checksum
from ghai.feedback_batch import BINDING, load_batch, prepare_batch
from test_feedback_queue import decision, intake


def inputs(tmp_path):
    record = intake()
    curator = decision(record)
    labels = np.zeros((20, 20), dtype=np.uint8)
    labels[2:10, 2:10] = 2
    path = tmp_path / "operator-mask.png"
    Image.fromarray(labels).save(path)
    manifest = {"schema": "ghx.feedback-masks/1", "classes": list(SEG_CLASSES), "sheets": [{
        **{k: curator[k] for k in BINDING}, "preparedImageSha256": next(iter(record["prepared_image_hashes"].values())),
        "path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "completePixelMask": True, "segmentationGeometryChecked": True}]}
    ledger = {"schema": "ghx.feedback-splits/1", "groups": {}, "sources": {}}
    return record, curator, ledger, manifest


def build(tmp_path, values=None):
    record, curator, ledger, manifest = values or inputs(tmp_path)
    output = tmp_path / "batch"
    result = prepare_batch([record], [curator], ledger, manifest, output, mask_root=tmp_path)
    return record, output, result


def test_complete_operator_mask_loads_training_rows_without_private_model_metadata(tmp_path):
    record, output, result = build(tmp_path)
    rows, metadata = load_batch(output, [record])
    image, mask, example = rows[0]
    assert Image.open(image).size == Image.open(mask).size == (512, 512)
    assert set(np.unique(np.asarray(Image.open(mask)))) == {0, 2}
    assert example.split == "train" and example.image.rendered is False
    assert example.metadata["pixelCounts"] == result["examples"][0]["pixelCounts"]
    assert metadata["bySplit"] == {"train": 1, "validation": 0, "test": 0}
    assert metadata["lineage"]["reviewFlags"]
    assert record["owner_id"] not in json.dumps(metadata)
    assert record["id"] not in json.dumps(metadata)


def test_batch_output_is_immutable(tmp_path):
    values = inputs(tmp_path)
    build(tmp_path, values)
    with pytest.raises(ValueError, match="immutable"):
        build(tmp_path, values)


@pytest.mark.parametrize("patch", [{"split": "validation"}, {"split": "test"}, {"split": "test", "benchmark": True}])
def test_heldout_and_benchmark_never_become_training_data(tmp_path, patch):
    record, curator, ledger, manifest = inputs(tmp_path)
    curator.update(patch)
    with pytest.raises(ValueError, match="cannot be training"):
        build(tmp_path, (record, curator, ledger, manifest))


@pytest.mark.parametrize("field", ["completePixelMask", "segmentationGeometryChecked"])
def test_full_mask_operator_checks_required(tmp_path, field):
    values = inputs(tmp_path)
    values[3]["sheets"][0][field] = False
    with pytest.raises(ValueError, match="complete pixel mask"):
        build(tmp_path, values)


@pytest.mark.parametrize("variant", ["background", "invalid_class", "wrong_size", "rgb"])
def test_invalid_full_mask_is_rejected_even_with_matching_checksum(tmp_path, variant):
    values = inputs(tmp_path)
    array = np.zeros((20, 20), dtype=np.uint8)
    array[3:10, 3:10] = 5 if variant == "invalid_class" else 2
    if variant == "background":
        array[:] = 0
    image = Image.fromarray(array)
    if variant == "wrong_size":
        image = image.resize((19, 20))
    if variant == "rgb":
        image = image.convert("RGB")
    path = tmp_path / "operator-mask.png"
    image.save(path)
    values[3]["sheets"][0]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="mask"):
        build(tmp_path, values)


@pytest.mark.parametrize("field", ["sourceHash", "reviewChecksum", "preparedImageSha256", "sha256"])
def test_full_mask_bound_to_exact_intake_and_pixels(tmp_path, field):
    values = inputs(tmp_path)
    values[3]["sheets"][0][field] = "b" * 64
    with pytest.raises(ValueError):
        build(tmp_path, values)


def test_sparse_annotation_cannot_become_mask_by_omitting_operator_mask(tmp_path):
    values = inputs(tmp_path)
    values[3]["sheets"] = []
    with pytest.raises(ValueError, match="empty"):
        build(tmp_path, values)


@pytest.mark.parametrize("variant", ["wrong_class", "wrong_region"])
def test_full_mask_must_contain_approved_class_inside_corrected_region(tmp_path, variant):
    values = inputs(tmp_path)
    labels = np.zeros((20, 20), dtype=np.uint8)
    if variant == "wrong_class":
        labels[2:10, 2:10] = 1
    else:
        labels[12:18, 12:18] = 2
    path = tmp_path / "operator-mask.png"
    Image.fromarray(labels).save(path)
    values[3]["sheets"][0]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="omits an approved class"):
        build(tmp_path, values)


def test_one_approved_object_does_not_approve_uncertain_sheet(tmp_path):
    record, curator, ledger, manifest = inputs(tmp_path)
    uncertain = copy.deepcopy(record["review"]["examples"][0])
    uncertain.update(exampleId="e2", objectId="human-2", correctionType="uncertain", humanLabel=None, polarity="ambiguous")
    record["review"]["examples"].append(uncertain)
    curator = decision(record)
    manifest["sheets"][0]["reviewChecksum"] = curator["reviewChecksum"]
    with pytest.raises(ValueError, match="entire sheet"):
        build(tmp_path, (record, curator, ledger, manifest))


@pytest.mark.parametrize("kind", ["withdrawn", "consent", "revision", "missing"])
def test_load_rechecks_current_consent_and_revision(tmp_path, kind):
    record, output, _ = build(tmp_path)
    if kind == "withdrawn":
        record["status"] = "withdrawn"
    elif kind == "consent":
        record["consent"]["training"] = False
    elif kind == "revision":
        record["review"]["examples"][0]["humanLabel"] = "window"
    with pytest.raises(ValueError, match="consent|revision"):
        load_batch(output, [] if kind == "missing" else [record])


def test_newer_intake_supersedes_approved_snapshot_at_load(tmp_path):
    record, output, _ = build(tmp_path)
    newer = copy.deepcopy(record)
    newer.update(id="intake-2", created_at="2026-10-09T16:00:00Z")
    with pytest.raises(ValueError, match="full approval"):
        load_batch(output, [record, newer])


@pytest.mark.parametrize("file", ["image", "mask", "manifest"])
def test_load_detects_modified_batch_files(tmp_path, file):
    record, output, manifest = build(tmp_path)
    path = output / ("manifest.json" if file == "manifest" else manifest["examples"][0][file])
    if file == "manifest":
        manifest["examples"][0]["split"] = "test"
        path.write_text(json.dumps(manifest))
    else:
        path.write_bytes(path.read_bytes() + b"tampered")
    with pytest.raises(ValueError, match="checksum"):
        load_batch(output, [record])


def test_mask_path_cannot_escape_operator_root(tmp_path):
    values = inputs(tmp_path)
    values[3]["sheets"][0]["path"] = "../outside.png"
    with pytest.raises(ValueError, match="escapes"):
        build(tmp_path, values)


def test_class_order_is_fixed(tmp_path):
    values = inputs(tmp_path)
    values[3]["classes"] = list(reversed(SEG_CLASSES))
    with pytest.raises(ValueError, match="class ordering"):
        build(tmp_path, values)


def test_letterbox_preserves_drawing_mask_alignment_and_background_padding(tmp_path):
    record, curator, ledger, manifest = inputs(tmp_path)
    sheet = record["review"]["sheets"][0]
    sheet["width"] = 40
    record["review"]["examples"][0]["sourceImageRef"] = asset_id(sheet)
    pixels = np.full((20, 40), 255, dtype=np.uint8)
    pixels[2:10, 2:10] = 0
    stream = io.BytesIO()
    Image.fromarray(pixels).save(stream, "PNG")
    image_hash = hashlib.sha256(stream.getvalue()).hexdigest()
    record["assets"] = {asset_id(sheet): "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode()}
    record["prepared_image_hashes"] = {asset_id(sheet): image_hash}
    labels = np.zeros((20, 40), dtype=np.uint8)
    labels[2:10, 2:10] = 2
    path = tmp_path / "operator-mask.png"
    Image.fromarray(labels).save(path)
    curator = decision(record)
    manifest["sheets"][0].update(preparedImageSha256=image_hash, reviewChecksum=review_checksum(record), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    record, output, result = build(tmp_path, (record, curator, ledger, manifest))
    rows, _ = load_batch(output, [record])
    drawing, mask = [np.asarray(Image.open(path)) for path in rows[0][:2]]
    assert result["examples"][0]["transform"]["offset"] == [0, 128]
    assert (drawing[:128] == 255).all() and (mask[:128] == 0).all()
    assert drawing[180, 60] < 20 and mask[180, 60] == 2


def test_duplicate_prepared_sheet_not_counted_twice(tmp_path):
    values = inputs(tmp_path)
    values[3]["sheets"].append(copy.deepcopy(values[3]["sheets"][0]))
    with pytest.raises(ValueError, match="duplicate"):
        build(tmp_path, values)


def test_operator_cli_persists_frozen_claims_for_later_batches(tmp_path):
    record, curator, ledger, masks = inputs(tmp_path)
    files = {}
    for name, value in (("intakes", [record]), ("decisions", [curator]), ("ledger", ledger), ("masks", masks)):
        files[name] = tmp_path / f"{name}.json"
        files[name].write_text(json.dumps(value))
    script = Path(__file__).parents[1] / "tools" / "prepare_feedback_batch.py"
    command = [sys.executable, str(script)]
    for name, path in files.items():
        command.extend([f"--{name}", str(path)])
    command.extend(["--output", str(tmp_path / "cli-batch")])
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    assert json.loads(result.stdout)["examples"] == 1
    saved = json.loads(files["ledger"].read_text())
    assert saved["groups"][curator["houseGroup"]] == {"split": "train", "benchmark": False}
    assert saved["sources"]["source:" + "a" * 64] == curator["houseGroup"]
    assert not list(tmp_path.glob("feedback-ledger-*.tmp"))


def test_resizing_cannot_silently_drop_the_approved_correction(tmp_path):
    record, curator, ledger, manifest = inputs(tmp_path)
    sheet = record["review"]["sheets"][0]
    sheet.update(width=1024, height=1024)
    record["review"]["examples"][0]["sourceImageRef"] = asset_id(sheet)
    stream = io.BytesIO()
    Image.new("L", (1024, 1024), 255).save(stream, "PNG")
    image_hash = hashlib.sha256(stream.getvalue()).hexdigest()
    record["assets"] = {asset_id(sheet): "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode()}
    record["prepared_image_hashes"] = {asset_id(sheet): image_hash}
    labels = np.zeros((1024, 1024), dtype=np.uint8)
    labels[100:200, 100:200] = 1
    labels[2, 2] = 2  # Original target exists; nearest-neighbour reduction misses it.
    path = tmp_path / "operator-mask.png"
    Image.fromarray(labels).save(path)
    curator = decision(record)
    manifest["sheets"][0].update(preparedImageSha256=image_hash, reviewChecksum=review_checksum(record), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match="omits an approved class"):
        build(tmp_path, (record, curator, ledger, manifest))
