"""Research-only coverage/sampling controls; never selects or trains a model.

python -m ghai.realworld.coverage_isolation --manifest ... --protocol ...
    --private-root ... --out ... --mode oracle|cache|model
"""
from __future__ import annotations

import argparse
import copy
import hashlib
from importlib import metadata as packages
import inspect
import json
import math
from pathlib import Path
import platform
import re
import sys
import time
import tracemalloc
import zipfile

import numpy as np

from .coverage_isolation_cache import (ARM_SCHEMA, CLASSES, MAXIMUM_PIXELS, EvidenceError, json_sha256,
                                      load_bundle, load_cache, save_bundle, save_cache, sha256_file, validate_evidence, validate_probabilities)

ROOT = Path(__file__).resolve().parents[2]
MAXIMUM_TILES = 196


class InferenceBlocked(RuntimeError):
    pass


def runtime_versions():
    result = {"python": platform.python_version()}
    for name, distributions in {"numpy": ["numpy"], "opencv": ["opencv-python-headless", "opencv-python"],
                                "shapely": ["shapely"], "pillow": ["Pillow"], "torch": ["torch"]}.items():
        result[name] = None
        for distribution in distributions:
            try:
                result[name] = packages.version(distribution)
                break
            except packages.PackageNotFoundError:
                pass
    return result


def code_hashes():
    files = sorted((ROOT / "ghai").rglob("*.py")) + sorted((ROOT / "taxonomy").glob("*.json"))
    return {str(path.relative_to(ROOT)): sha256_file(path) for path in files}


def _array_hash(array):
    return hashlib.sha256(memoryview(np.ascontiguousarray(array)).cast("B")).hexdigest()


def _source(gray, maximum_pixels):
    if not isinstance(maximum_pixels, int) or not 1 <= maximum_pixels <= MAXIMUM_PIXELS:
        raise EvidenceError("Explicit source pixel budget exceeds the bounded research policy")
    if not isinstance(gray, np.ndarray) or gray.dtype != np.uint8 or gray.ndim != 2 or not gray.size or gray.size > maximum_pixels:
        raise EvidenceError("Source must be a nonempty uint8 grayscale within the explicit pixel budget")


def _tile_count(width, height, side, overlap):
    def starts(size):
        if size <= side:
            return 1
        delta, step = size - side, side - overlap
        return delta // step + 1 + int(delta % step != 0)
    return starts(width) * starts(height)


def _sampling(gray, input_size):
    height, width = gray.shape
    side = max(height, width)
    ox, oy = (side - width) // 2, (side - height) // 2
    factor = input_size / side
    return {"workingSize": [width, height], "networkSize": input_size, "squareSize": side,
            "paddingLeftTop": [ox, oy],
            "workToNetwork": [[factor, 0., (ox + .5) * factor - .5], [0., factor, (oy + .5) * factor - .5], [0., 0., 1.]],
            "convention": "Pixel centres; exact existing square padding/probs_from_small resampling."}


def _callback_model(predict_small, input_size, model):
    config = {"inputSize": input_size, "classes": list(CLASSES)}
    if model is not None:
        result = copy.deepcopy(model)
        if result.get("kind") not in ("callback", "checkpoint"):
            raise EvidenceError("A/B/C require explicitly declared callback or checkpoint provenance")
        if result.get("classes") != CLASSES or result.get("inputSize") != input_size:
            raise EvidenceError("Prediction callback/checkpoint and protocol input configuration disagree")
        return result
    try:
        implementation = inspect.getsource(predict_small).encode()
    except (OSError, TypeError):
        code = getattr(predict_small, "__code__", None)
        implementation = code.co_code if code is not None else type(predict_small).__qualname__.encode()
    return {"kind": "callback", "runId": "supplied-callback", "lineage": {}, "inputSize": input_size,
            "classes": list(CLASSES), "config": config, "configSha256": json_sha256(config),
            "checkpointSha256": None, "implementationSha256": hashlib.sha256(implementation).hexdigest(),
            "identityLimit": "Implementation hash does not certify closure state, external weights or neural accuracy."}


def run_arms(source_gray, predict_small, input_size, *, case_id, metres_per_prepared_pixel=None,
             adapt=True, max_side=2048, tile_side=1024, tile_overlap=256,
             maximum_pixels=MAXIMUM_PIXELS, maximum_tiles=MAXIMUM_TILES,
             model=None, source_sha256=None, protocol_sha256=None) -> dict:
    """Return A/B/C work evidence. A is extracted later at exact production resolution.

    B/C see the same flattened full-sheet canvas, with A's exact adapted ROI
    pasted into it. Crop-dependent stroke adaptation is preserved and declared;
    this is not claimed to isolate adaptation from sampling/context.
    """
    _source(source_gray, maximum_pixels)
    if type(input_size) is not int or not 1 <= input_size <= 4096 or type(max_side) is not int or not 1 <= max_side <= 32768:
        raise EvidenceError("Invalid network input or production working-size bound")
    if type(adapt) is not bool or type(tile_side) is not int or tile_side < 2 or type(tile_overlap) is not int or not 0 <= tile_overlap < tile_side:
        raise EvidenceError("Invalid explicit adaptation/tile parameters")
    if type(maximum_tiles) is not int or not 1 <= maximum_tiles <= MAXIMUM_TILES:
        raise EvidenceError("Explicit tile count exceeds the bounded research policy")
    import cv2
    from ..nn.infer import deskew, prepare_input, probs_from_small, rectify_page
    from ..resolution import flatten_background
    from .stage6a_coverage import infer_coverage

    started = time.perf_counter()
    prepared = source_gray
    source_matrix = np.eye(3, dtype=np.float64)
    rect = skew = None
    if adapt:
        prepared, rect = rectify_page(prepared)
        if rect:
            source_matrix = np.asarray(rect["sourceToPrepared"], dtype=float) @ source_matrix
        prepared, skew = deskew(prepared)
        if skew:
            source_matrix = np.asarray(skew["sourceToPrepared"], dtype=float) @ source_matrix
    _source(prepared, maximum_pixels)
    height, width = prepared.shape
    if max(height, width) ** 2 > maximum_pixels:
        raise EvidenceError("Whole-sheet square sampling exceeds the explicit pixel allocation budget")
    if _tile_count(width, height, tile_side, tile_overlap) > maximum_tiles:
        raise EvidenceError("Tile budget exceeded before probability allocation or prediction")
    crop, (cx, cy), preparation = prepare_input(prepared, input_size, adapt=adapt)
    if rect:
        preparation["rectified"] = rect
    if skew:
        preparation["deskewed"] = skew
    crop_height, crop_width = crop.shape
    bounds = [int(cx), int(cy), int(cx + crop_width), int(cy + crop_height)]
    factor = 1.
    work_a = crop
    if max(crop.shape) > max_side:
        factor = max_side / max(crop.shape)
        work_a = cv2.resize(crop, (round(crop_width * factor), round(crop_height * factor)), interpolation=cv2.INTER_AREA)
    if not work_a.size:
        raise EvidenceError("Production resize produced an empty working image")
    # Reproduce the exact preparation prior to A's crop. Adapted pixels inside
    # the ROI are identical for all arms; outside it there is no invented detail.
    soft = flatten_background(prepared)
    shared = np.where(soft > 200, 255, soft).astype(np.uint8)
    shared[cy:cy + crop_height, cx:cx + crop_width] = crop
    effective = {"inputSize": input_size, "adapt": adapt, "maxSide": max_side, "tileSide": tile_side,
                 "tileOverlap": tile_overlap, "maximumSourcePixels": maximum_pixels, "maximumTiles": maximum_tiles}
    descriptor = {"policy": "shared-production-preparation/1", "parameters": effective,
                  "sourceToPrepared": source_matrix.tolist(), "preparedGraySha256": _array_hash(prepared),
                  "sharedGraySha256": _array_hash(shared), "productionCrop": bounds,
                  "productionWorkingShape": list(work_a.shape), "productionResizeFactor": factor,
                  "preparation": preparation}
    provenance = _callback_model(predict_small, input_size, model)
    confounds = ["B changes field of view/global sampling; C additionally changes tile context and blending.",
                 "Crop-dependent stroke adaptation is chosen by A and shared inside its ROI; outside that ROI only background flattening is applied."]
    if provenance["kind"] == "callback":
        confounds.append("Supplied callback evidence is a harness control; captured callback/weight state and neural accuracy are not certified.")
    if rect and rect.get("aspectFrom") == "edge lengths":
        confounds.append("Photo aspect could not be independently recovered; physical dimension fidelity is unresolved.")
    base = {"schemaVersion": ARM_SCHEMA, "caseId": str(case_id), "coordinateFrame": "prepared-sheet-pixels",
            "sourceSize": [int(source_gray.shape[1]), int(source_gray.shape[0])], "preparedSize": [width, height],
            "sourceToPrepared": source_matrix.tolist(), "sourceSha256": source_sha256 or _array_hash(source_gray),
            "sourceHashKind": "original-file" if source_sha256 else "decoded-gray-array",
            "protocolSha256": protocol_sha256 or json_sha256(effective), "protocolHashKind": "validated-protocol" if protocol_sha256 else "effective-run-configuration",
            "preprocessing": descriptor, "preprocessingSha256": json_sha256(descriptor), "preparation": preparation,
            "rect": rect, "model": provenance, "parameters": effective, "confounds": confounds,
            "scaleBasis": "user-supplied metres per pixel" if metres_per_prepared_pixel is not None else None,
            "scaleFrame": "prepared-sheet-pixels", "codeHashes": code_hashes(), "runtimeVersions": runtime_versions()}

    def predict(gray):
        result = predict_small(gray)
        validate_probabilities(result, shape=(input_size, input_size, 5))
        return result

    def arm(name, gray, probabilities, coverage, mapping, crop_bounds, resize_factor, sampling, elapsed):
        metadata = copy.deepcopy(base)
        metadata.update(arm=name, processedBounds=crop_bounds, workResizeFactor=resize_factor, sampling=sampling,
                        measurements={"predictionAndResamplingSeconds": elapsed, "sharedPreparationSeconds": preparation_seconds})
        evidence = {"arm": name, "workProbabilities": probabilities, "workGray": gray,
                    "workToPrepared": np.asarray(mapping, dtype=np.float64), "preparedSize": [width, height],
                    "coverage": coverage, "metresPerPreparedPixel": metres_per_prepared_pixel, "metadata": metadata}
        validate_evidence(evidence, maximum_pixels=maximum_pixels)
        return evidence

    preparation_seconds = time.perf_counter() - started
    tick = time.perf_counter()
    probabilities_a = probs_from_small(predict(work_a), *work_a.shape)
    coverage_a = np.zeros((height, width), dtype=np.uint16)
    coverage_a[cy:cy + crop_height, cx:cx + crop_width] = 1
    evidence_a = arm("A", work_a, probabilities_a, coverage_a,
                     [[1 / factor, 0., float(cx)], [0., 1 / factor, float(cy)], [0., 0., 1.]], bounds, factor,
                     [_sampling(work_a, input_size)], time.perf_counter() - tick)
    tick = time.perf_counter()
    probabilities_b = probs_from_small(predict(shared), *shared.shape)
    evidence_b = arm("B", shared, probabilities_b, np.ones((height, width), np.uint16), np.eye(3), [0, 0, width, height], 1.,
                     [_sampling(shared, input_size)], time.perf_counter() - tick)
    tick = time.perf_counter()
    tiled = infer_coverage(shared, predict, {"side": tile_side, "overlap": tile_overlap}, input_size,
                           {"maximumSourcePixels": maximum_pixels, "maximumTiles": maximum_tiles})
    evidence_c = arm("C", shared, tiled["probabilities"], tiled["coverage"], np.eye(3), [0, 0, width, height], 1.,
                     tiled["transforms"], time.perf_counter() - tick)
    return {"A": evidence_a, "B": evidence_b, "C": evidence_c}


def oracle_evidence(gray, mask, *, case_id, metres_per_prepared_pixel=None, source_sha256=None,
                    protocol_sha256=None, maximum_pixels=MAXIMUM_PIXELS, input_size=512) -> dict:
    """Authored five-class mask in the same prepared frame; not a trained A/B/C run."""
    _source(gray, maximum_pixels)
    if not isinstance(mask, np.ndarray) or mask.dtype != np.uint8 or mask.shape != gray.shape or np.any(mask > 4):
        raise EvidenceError("Oracle mask must be matching uint8 class IDs zero through four")
    height, width = gray.shape
    config = {"inputSize": input_size, "classes": list(CLASSES)}
    preprocessing = {"policy": "authored-prepared-mask-identity/1", "graySha256": _array_hash(gray), "maskSha256": _array_hash(mask)}
    metadata = {"schemaVersion": ARM_SCHEMA, "caseId": str(case_id), "arm": "oracle", "coordinateFrame": "prepared-sheet-pixels",
                "sourceSize": [width, height], "preparedSize": [width, height], "sourceToPrepared": np.eye(3).tolist(),
                "sourceSha256": source_sha256 or _array_hash(gray), "sourceHashKind": "original-file" if source_sha256 else "decoded-gray-array",
                "protocolSha256": protocol_sha256 or json_sha256(config), "preprocessing": preprocessing,
                "preprocessingSha256": json_sha256(preprocessing), "processedBounds": [0, 0, width, height], "workResizeFactor": 1.,
                "model": {"kind": "oracle", "runId": "authored-mask-control", "lineage": {"datasets": [], "licenceClass": "oracle-control-not-a-model"},
                          "inputSize": input_size, "classes": list(CLASSES), "config": config, "configSha256": json_sha256(config), "checkpointSha256": None},
                "scaleBasis": "user-supplied metres per pixel" if metres_per_prepared_pixel is not None else None,
                "scaleFrame": "prepared-sheet-pixels", "preparation": {}, "rect": None, "sampling": [],
                "confounds": ["Authored five-class oracle/E0 control only; no neural recognition or paired A/B/C accuracy improvement is measured."],
                "codeHashes": code_hashes(), "runtimeVersions": runtime_versions()}
    evidence = {"arm": "oracle", "workProbabilities": np.eye(5, dtype=np.float32)[mask], "workGray": gray,
                "workToPrepared": np.eye(3, dtype=np.float64), "preparedSize": [width, height],
                "coverage": np.ones(gray.shape, np.uint16), "metresPerPreparedPixel": metres_per_prepared_pixel, "metadata": metadata}
    validate_evidence(evidence, maximum_pixels=maximum_pixels)
    return evidence


def _checkpoint_predictor(directory, expected_sha256, protocol):
    if not directory or not expected_sha256:
        raise InferenceBlocked("Explicit checkpoint directory and SHA-256 are required; no model was automatically selected.")
    if not re.fullmatch(r"[a-fA-F0-9]{64}", expected_sha256):
        raise EvidenceError("Explicit checkpoint SHA-256 is malformed; model was not loaded")
    directory = Path(directory)
    checkpoint, record_path = directory / "model.pt", directory / "run.json"
    if not checkpoint.is_file() or not record_path.is_file():
        raise InferenceBlocked("Explicit model.pt/run.json are missing; no download or training was started.")
    if sha256_file(checkpoint) != expected_sha256.lower():
        raise EvidenceError("Explicit checkpoint hash mismatch; model was not loaded")
    record = json.loads(record_path.read_text())
    config = record.get("config")
    if record.get("status") not in ("trained", "evaluated") or not isinstance(config, dict):
        raise InferenceBlocked("A completed run with explicit model configuration is required")
    if config.get("inputSize") != protocol["inputSize"] or config.get("classes") != CLASSES:
        raise EvidenceError("Protocol input size/classes disagree with the actual production checkpoint configuration")
    try:
        from ..nn.model import load_checkpoint
        from ..nn.infer import small_probs
        network, checkpoint_metadata = load_checkpoint(checkpoint)
    except (ImportError, ModuleNotFoundError) as error:
        raise InferenceBlocked(f"Verified checkpoint cannot run because its existing inference dependency is unavailable: {error.name}") from error
    if checkpoint_metadata.get("config") != config or checkpoint_metadata.get("runId") != record.get("runId"):
        raise EvidenceError("Checkpoint and run metadata identify different model configurations")
    model = {"kind": "checkpoint", "runId": record.get("runId"), "lineage": checkpoint_metadata.get("lineage", {}),
             "inputSize": protocol["inputSize"], "classes": list(CLASSES), "config": config,
             "configSha256": json_sha256(config), "checkpointSha256": expected_sha256.lower(), "runMetadataSha256": sha256_file(record_path)}
    return lambda gray: small_probs(network, gray, protocol["inputSize"]), model


def _read_oracle(path, shape, maximum_pixels):
    path = Path(path)
    if path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
        from PIL import Image
        with Image.open(path) as image:
            if image.width * image.height > maximum_pixels or (image.height, image.width) != shape:
                raise EvidenceError("Oracle image dimensions do not match the source/prepared frame")
            mask = np.asarray(image).copy()
    else:
        def check_header(stream):
            version = np.lib.format.read_magic(stream)
            reader = {(1, 0): np.lib.format.read_array_header_1_0, (2, 0): np.lib.format.read_array_header_2_0}.get(version)
            if reader is None:
                raise EvidenceError("Unsupported oracle array header")
            dimensions, _, dtype = reader(stream)
            if dimensions != shape or dtype != np.dtype("uint8") or math.prod(dimensions) > maximum_pixels:
                raise EvidenceError("Oracle array shape/dtype exceeds declared source frame")
        if path.suffix.lower() == ".npz":
            with zipfile.ZipFile(path) as archive:
                entries = archive.infolist()
                if len(entries) != 1 or entries[0].filename != "mask.npy" or entries[0].file_size > maximum_pixels + 4096:
                    raise EvidenceError("Oracle NPZ must contain only a bounded mask array")
                with archive.open(entries[0]) as stream:
                    check_header(stream)
        else:
            with path.open("rb") as stream:
                check_header(stream)
        loaded = np.load(path, allow_pickle=False)
        if isinstance(loaded, np.lib.npyio.NpzFile):
            with loaded:
                if loaded.files != ["mask"]:
                    raise EvidenceError("Oracle NPZ must contain only a mask array")
                mask = loaded["mask"]
        else:
            mask = loaded
    if not isinstance(mask, np.ndarray) or mask.dtype != np.uint8 or mask.shape != shape or mask.size > maximum_pixels or np.any(mask > 4):
        raise EvidenceError("Oracle evidence must contain authored class IDs 0..4 at the source/prepared resolution")
    return mask


def _load_gray_bounded(path, maximum_pixels):
    # Pillow reads header dimensions without decoding the full image. The
    # production loader still owns EXIF orientation, transparency and gray.
    from PIL import Image
    from ..nn.infer import load_gray
    with Image.open(path) as image:
        if image.width * image.height > maximum_pixels:
            raise EvidenceError("Source exceeds the explicit pixel bound before decoding")
    gray = load_gray(path)
    _source(gray, maximum_pixels)
    return gray


def _cached_arms(path, digest, private_root, case, protocol, protocol_hash, checkpoint_hash=None, source_size=None):
    limit = protocol["limits"]["maximumSourcePixels"]
    identity = {"caseId": case["caseId"], "sourceSha256": case["source"]["sha256"], "protocolSha256": protocol_hash}
    if source_size is not None:
        identity["sourceSize"] = source_size
    if Path(path).suffix.lower() == ".json":
        evidence = load_bundle(path, digest, private_root=private_root, maximum_pixels=limit, expected_identity=identity)
    else:
        arm = load_cache(path, digest, maximum_pixels=limit, expected_identity=identity)
        evidence = {arm["arm"]: arm}
    shared = None
    effective = {"inputSize": protocol["inputSize"], "adapt": protocol["adapt"], "maxSide": protocol["maxSide"],
                 "tileSide": protocol["tileSide"], "tileOverlap": protocol["tileOverlap"],
                 "maximumSourcePixels": limit, "maximumTiles": protocol["limits"]["maximumTiles"]}
    for arm in evidence.values():
        meta, model = arm["metadata"], arm["metadata"]["model"]
        if model["inputSize"] != protocol["inputSize"] or arm["metresPerPreparedPixel"] != case["scale"]["metresPerPixel"]:
            raise EvidenceError("Cached network input/confirmed prepared scale does not match protocol/case")
        if arm["arm"] != "oracle" and (meta.get("parameters") != effective or meta["preprocessing"].get("parameters") != effective):
            raise EvidenceError("Cached preprocessing parameters differ from the requested production/sampling protocol")
        if checkpoint_hash and model.get("checkpointSha256") != checkpoint_hash.lower():
            raise EvidenceError("Cached checkpoint differs from the explicit expected checkpoint")
        key = (meta["preprocessingSha256"], json_sha256(model), meta["sourceToPrepared"], arm["preparedSize"])
        if shared is not None and shared != key:
            raise EvidenceError("Cached paired arms do not share preprocessing/model/registration identity")
        shared = key
    return evidence


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--protocol", required=True)
    parser.add_argument("--private-root", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--mode", choices=("model", "oracle", "cache"), default="model")
    parser.add_argument("--checkpoint")
    parser.add_argument("--checkpoint-sha256")
    args = parser.parse_args(argv)
    output = Path(args.out)
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        parser.error("Evidence output must be a new or empty directory; previous evidence is never overwritten")
    report = {"schemaVersion": "ghai.coverage-isolation-report/1", "researchOnly": True, "trainingAllowed": False,
              "productionChangesAllowed": False, "mode": args.mode, "status": "blocked", "problems": [], "cases": [],
              "runtimeVersions": runtime_versions(), "realWorldAccuracyClaim": False}
    began = time.perf_counter()
    was_tracing = tracemalloc.is_tracing()
    if not was_tracing:
        tracemalloc.start()
    try:
        from .coverage_isolation_data import load_manifest, load_protocol
        from .coverage_isolation_replay import replay_arm
        from .coverage_isolation_metrics import aggregate_cases, evaluate_case
        protocol = load_protocol(args.protocol)
        protocol_hash = json_sha256(protocol)
        required = ("source", "oracle") if args.mode == "oracle" else ("source", "cache") if args.mode == "cache" else ("source",)
        intake = load_manifest(args.manifest, args.private_root, required_assets=required)
        report.update(protocol=protocol, protocolSha256=protocol_hash, protocolFileSha256=sha256_file(Path(args.protocol)),
                      intake=intake, codeHashes=code_hashes())
        predictor = model = None
        model_blocker = None
        if args.mode == "model" and any(case["status"] == "ready" for case in intake["caseResults"]):
            try:
                predictor, model = _checkpoint_predictor(args.checkpoint, args.checkpoint_sha256, protocol)
            except Exception as error:
                model_blocker = f"{type(error).__name__}: {error}"
                report["problems"].append(model_blocker)
        case_reports = []
        for index, (case, verified) in enumerate(zip(intake["cases"], intake["caseResults"])):
            record = {"caseId": case["caseId"], "familyId": case["familyId"], "kind": case["kind"],
                      "status": "blocked", "problems": list(verified["problems"]), "arms": {}, "cacheReceipts": {}}
            reference = None
            frame, size = None, None
            if model_blocker:
                record["problems"].append(model_blocker)
            if verified["status"] == "ready" and not model_blocker:
                try:
                    for role, asset in verified["assets"].items():
                        if asset.get("verified") and sha256_file(Path(asset["path"])) != asset["sha256"]:
                            raise EvidenceError(f"{role} changed after intake validation")
                    source_path = Path(verified["assets"]["source"]["path"])
                    if case.get("annotation") and verified["assets"].get("annotation", {}).get("verified"):
                        from ..schemas import SheetAnnotation
                        reference = SheetAnnotation.model_validate_json(Path(verified["assets"]["annotation"]["path"]).read_text()).model_dump(by_alias=True)
                    limit = protocol["limits"]["maximumSourcePixels"]
                    gray = _load_gray_bounded(source_path, limit)
                    common = {"case_id": case["caseId"], "metres_per_prepared_pixel": case["scale"]["metresPerPixel"],
                              "source_sha256": case["source"]["sha256"], "protocol_sha256": protocol_hash, "maximum_pixels": limit}
                    if args.mode == "oracle":
                        mask = _read_oracle(verified["assets"]["oracle"]["path"], gray.shape, limit)
                        evidence = {"oracle": oracle_evidence(gray, mask, input_size=protocol["inputSize"], **common)}
                    elif args.mode == "cache":
                        evidence = _cached_arms(verified["assets"]["cache"]["path"], case["cache"]["sha256"], args.private_root,
                                                case, protocol, protocol_hash, args.checkpoint_sha256, [gray.shape[1], gray.shape[0]])
                    else:
                        evidence = run_arms(gray, predictor, protocol["inputSize"], adapt=protocol["adapt"], max_side=protocol["maxSide"],
                                            tile_side=protocol["tileSide"], tile_overlap=protocol["tileOverlap"],
                                            maximum_tiles=protocol["limits"]["maximumTiles"], model=model, **common)
                    for arm_name, arm in evidence.items():
                        arm["metadata"].update(documentId=case["sheetId"], houseId=case["caseId"], level="L0", imageName=source_path.name,
                                                scaleEvidence=case["scale"]["evidence"], sourceFloorId=case["floorId"],
                                                sourceViewId=case["viewId"], sourceSheetId=case["sheetId"],
                                                registrationScope="Isolated sheet projected as E0 level L0; multi-floor registration is not evaluated.")
                        record["cacheReceipts"][arm_name] = save_cache(output / f"case-{index:04d}" / f"{arm_name}.npz", arm)
                        record["arms"][arm_name] = replay_arm(arm)
                    record["cacheBundle"] = save_bundle(output / f"case-{index:04d}" / "bundle.json", evidence, record["cacheReceipts"])
                    example = next(iter(evidence.values()))
                    frame, size = example["metadata"]["sourceToPrepared"], example["preparedSize"]
                    record["status"] = "completed" if all(arm.get("status") == "ok" for arm in record["arms"].values()) else "completed-with-failures"
                except Exception as error:
                    record["status"] = "failed"
                    record["problems"].append(f"{type(error).__name__}: {error}")
            if not verified.get("excluded", False):
                try:
                    metric = evaluate_case(case, reference, record["arms"], source_to_prepared=frame, prepared_size=size)
                except Exception as error:
                    issue = f"Metrics unavailable: {type(error).__name__}: {error}"
                    record["status"] = "failed"
                    record["problems"].append(issue)
                    try:
                        metric = evaluate_case(case, None, {})
                    except Exception:
                        # Retain the planned denominator even if the metric
                        # implementation itself cannot produce its usual row.
                        metric = {"schemaVersion":"ghai.coverage-isolation-case-metrics/1", "caseId":case["caseId"],
                                  "familyId":case["familyId"], "kind":case["kind"], "registrationErrors":[issue],
                                  "reference":{label:{"eligible":False, "status":"metrics-failed", "count":None,
                                                      "declaredComplete":case["labelEligibility"][label] == "complete", "reason":issue}
                                               for label in ("room","wall","door","window")},
                                  "arms":{name:{"status":"metrics-failed"} for name in ("A","B","C")}}
                case_reports.append(metric)
                record["metrics"] = metric
            report["cases"].append(record)
        report["metrics"] = aggregate_cases(case_reports)
        report["problems"].extend(intake["problems"])
        ready = sum(case["status"] == "completed" for case in report["cases"])
        processed = sum(case["status"].startswith("completed") for case in report["cases"])
        report["armFailures"] = sum(arm.get("status") != "ok" for case in report["cases"] for arm in case["arms"].values())
        report["status"] = "completed" if ready == len(report["cases"]) and ready and not report["problems"] else "partial" if processed else "blocked"
        report["availability"] = {"genuineFamilies": intake["counts"]["readyGenuineFamilies"], "targetDiagnosticFamilies": 24,
                                  "missingGenuineDiagnosticFamilies": max(0, 24 - intake["counts"]["readyGenuineFamilies"])}
        if args.mode == "oracle":
            report["scope"] = "Authored-mask/E0 infrastructure controls only. A/B/C neural comparisons are unavailable; no real-world recognition gain is claimed."
        elif args.mode == "cache":
            report["scope"] = "Only explicitly supplied cache arms were replayed; missing paired arms remain unavailable."
    except Exception as error:
        report["problems"].append(f"{type(error).__name__}: {error}")
    finally:
        _, peak = tracemalloc.get_traced_memory()
        report["measurements"] = {"elapsedSeconds": time.perf_counter() - began, "pythonTracemallocPeakBytes": peak,
                                  "nativeProcessPeakBytes": None, "peakScope": "Python traced allocations since tracing began; not an isolated native or GPU peak."}
        if not was_tracing:
            tracemalloc.stop()
        (output / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(json.dumps({"status": report["status"], "cases": len(report["cases"]), "report": str(output / "report.json"), "problems": report["problems"]}))
    return 0 if report["status"] == "completed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
