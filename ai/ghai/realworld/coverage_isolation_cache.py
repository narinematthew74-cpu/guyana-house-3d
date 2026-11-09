"""Strict, non-pickled research caches for coverage-isolation arm evidence.

An external file SHA-256 establishes cache identity; embedded per-array hashes
detect corruption but are not signatures or permission to use the source data.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import re
import zipfile

import numpy as np

SCHEMA = "ghai.coverage-cache/1"
ARM_SCHEMA = "ghai.coverage-arm/1"
CLASSES = ["background", "wall", "door", "window", "room"]
ARRAY_DTYPES = {"workProbabilities": np.dtype("float32"), "workGray": np.dtype("uint8"),
                "workToPrepared": np.dtype("float64"), "coverage": np.dtype("uint16")}
MAXIMUM_PIXELS = 12_000_000
MAX_METADATA_BYTES = 512 * 1024


class EvidenceError(ValueError):
    pass


def json_sha256(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _positive_size(size, maximum_pixels):
    return (isinstance(size, list) and len(size) == 2
            and all(isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in size)
            and size[0] * size[1] <= maximum_pixels)


def validate_probabilities(probabilities, *, shape=None):
    if not isinstance(probabilities, np.ndarray) or probabilities.dtype != np.dtype("float32"):
        raise EvidenceError("Probabilities must be a float32 array; dtype changes must be explicit")
    if probabilities.ndim != 3 or probabilities.shape[-1] != 5 or (shape is not None and probabilities.shape != shape):
        raise EvidenceError("Probability shape must match H x W x five declared channels")
    if not np.isfinite(probabilities).all() or np.any(probabilities < 0) or np.any(probabilities > 1):
        raise EvidenceError("Probability values must be finite and between zero and one")
    if not np.allclose(probabilities.sum(axis=-1), 1., rtol=0, atol=1e-5):
        raise EvidenceError("Probability channels must sum to one at every working pixel")


def validate_evidence(evidence: dict, *, maximum_pixels=MAXIMUM_PIXELS) -> None:
    if type(maximum_pixels) is not int or not 1 <= maximum_pixels <= MAXIMUM_PIXELS:
        raise EvidenceError("Pixel budget must be between 1 and the bounded research maximum")
    if not isinstance(evidence, dict) or evidence.get("arm") not in ("A", "B", "C", "oracle"):
        raise EvidenceError("Unknown coverage arm")
    size = evidence.get("preparedSize")
    if not _positive_size(size, maximum_pixels):
        raise EvidenceError("Prepared image exceeds the explicit pixel bound")
    width, height = size
    for name, dtype in ARRAY_DTYPES.items():
        array = evidence.get(name)
        if not isinstance(array, np.ndarray) or array.dtype != dtype or array.dtype.hasobject:
            raise EvidenceError(f"Unexpected {name} array dtype")
    probabilities, gray = evidence["workProbabilities"], evidence["workGray"]
    if gray.ndim != 2 or not min(gray.shape) > 0 or gray.size > maximum_pixels:
        raise EvidenceError("Invalid or oversized working grayscale image")
    validate_probabilities(probabilities, shape=(*gray.shape, 5))
    transform = evidence["workToPrepared"]
    if transform.shape != (3, 3) or not np.isfinite(transform).all():
        raise EvidenceError("Invalid work-to-prepared transform")
    scale = float(transform[0, 0])
    if scale <= 0 or not np.allclose(transform, [[scale, 0, transform[0, 2]], [0, scale, transform[1, 2]], [0, 0, 1]], rtol=0, atol=1e-10):
        raise EvidenceError("E0 evidence requires positive uniform working scale and translation")
    coverage = evidence["coverage"]
    if coverage.shape != (height, width):
        raise EvidenceError("Coverage mask does not match the full prepared sheet")
    metadata = evidence.get("metadata")
    if not isinstance(metadata, dict) or metadata.get("schemaVersion") != ARM_SCHEMA or metadata.get("arm") != evidence["arm"]:
        raise EvidenceError("Invalid arm provenance metadata")
    if not isinstance(metadata.get("caseId"), str) or not metadata["caseId"]:
        raise EvidenceError("Arm evidence needs a case identity")
    if metadata.get("coordinateFrame") != "prepared-sheet-pixels" or metadata.get("preparedSize") != size:
        raise EvidenceError("Prepared coordinate-frame provenance mismatch")
    if not re.fullmatch(r"[a-fA-F0-9]{64}", str(metadata.get("sourceSha256", ""))):
        raise EvidenceError("Arm evidence needs an explicit source hash")
    source_size = metadata.get("sourceSize")
    source_matrix = np.asarray(metadata.get("sourceToPrepared"), dtype=float)
    if not _positive_size(source_size, maximum_pixels) or source_matrix.shape != (3, 3) or not np.isfinite(source_matrix).all():
        raise EvidenceError("Invalid source-to-prepared registration")
    determinant = float(np.linalg.det(source_matrix))
    if not math.isfinite(determinant) or determinant == 0:
        raise EvidenceError("Singular source-to-prepared registration")
    sw, sh = source_size
    corners = source_matrix @ np.array([[0, sw, sw, 0], [0, 0, sh, sh], [1, 1, 1, 1]], dtype=float)
    denominators = corners[2]
    if (not np.isfinite(corners).all() or np.any(np.abs(denominators) < 1e-12)
            or not (np.all(denominators > 0) or np.all(denominators < 0))
            or not np.isfinite(corners[:2] / denominators).all()):
        raise EvidenceError("Source registration crosses a projective horizon or has nonfinite coverage")
    model = metadata.get("model")
    if not isinstance(model, dict) or model.get("classes") != CLASSES or model.get("kind") not in ("callback", "checkpoint", "oracle"):
        raise EvidenceError("Model provenance must declare the five-channel order and evidence origin")
    if type(model.get("inputSize")) is not int or not 1 <= model["inputSize"] <= 4096:
        raise EvidenceError("Model input size is outside the explicit network budget")
    if not isinstance(model.get("config"), dict) or model.get("configSha256") != json_sha256(model["config"]):
        raise EvidenceError("Model configuration identity mismatch")
    if model["config"].get("classes") != CLASSES or model["config"].get("inputSize") != model.get("inputSize"):
        raise EvidenceError("Model channel/input configuration mismatch")
    if model["kind"] == "checkpoint" and (not re.fullmatch(r"[a-fA-F0-9]{64}", str(model.get("checkpointSha256", "")))
                                           or not re.fullmatch(r"[a-fA-F0-9]{64}", str(model.get("runMetadataSha256", "")))):
        raise EvidenceError("Checkpoint and run-metadata hashes are required")
    if not re.fullmatch(r"[a-fA-F0-9]{64}", str(metadata.get("protocolSha256", ""))):
        raise EvidenceError("Protocol identity hash is required")
    if not isinstance(metadata.get("preprocessing"), dict) or metadata.get("preprocessingSha256") != json_sha256(metadata["preprocessing"]):
        raise EvidenceError("Preprocessing identity hash mismatch")
    factor = metadata.get("workResizeFactor")
    if isinstance(factor, bool) or not isinstance(factor, (int, float)) or not math.isfinite(factor) or not 0 < factor <= 1 or not math.isclose(1 / factor, scale, rel_tol=1e-12, abs_tol=1e-12):
        raise EvidenceError("Recorded production resize factor and transform disagree")
    mpp = evidence.get("metresPerPreparedPixel")
    if mpp is not None and (isinstance(mpp, bool) or not isinstance(mpp, (int, float)) or not math.isfinite(mpp) or mpp <= 0):
        raise EvidenceError("Scale must be positive prepared-sheet metres per pixel or unknown")
    bounds = metadata.get("processedBounds")
    if not isinstance(bounds, list) or len(bounds) != 4 or not all(isinstance(v, int) and not isinstance(v, bool) for v in bounds):
        raise EvidenceError("Processed bounds must be integer prepared-sheet pixel edges")
    x0, y0, x1, y1 = bounds
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        raise EvidenceError("Processed bounds lie outside the prepared sheet")
    if evidence["arm"] == "A":
        if not np.allclose(transform[:2, 2], [x0, y0], rtol=0, atol=1e-10):
            raise EvidenceError("Arm A crop offset and working transform disagree")
        expected_shape = (round((y1 - y0) * factor), round((x1 - x0) * factor))
        if gray.shape != expected_shape:
            raise EvidenceError("Arm A working shape disagrees with production resize rounding")
        if np.any(coverage[y0:y1, x0:x1] != 1) or np.count_nonzero(coverage) != (x1 - x0) * (y1 - y0):
            raise EvidenceError("Arm A has missing or invented cropped coverage")
    else:
        if bounds != [0, 0, width, height] or gray.shape != (height, width) or not np.array_equal(transform, np.eye(3)):
            raise EvidenceError("Whole-sheet evidence must retain its complete prepared frame")
        if np.any(coverage == 0):
            raise EvidenceError("Uncovered full-sheet pixel; partial coverage cannot pass")
    try:
        text = json.dumps(metadata, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise EvidenceError("Arm provenance must be finite JSON") from error
    if len(text.encode("utf-8")) > MAX_METADATA_BYTES:
        raise EvidenceError("Arm provenance exceeds the metadata budget")


def _descriptor(array):
    return {"dtype": array.dtype.str, "shape": list(array.shape),
            "sha256": hashlib.sha256(memoryview(np.ascontiguousarray(array)).cast("B")).hexdigest()}


def save_cache(path, evidence: dict) -> dict:
    """Write a new immutable cache. Existing cache files are never overwritten."""
    validate_evidence(evidence)
    path = Path(path)
    envelope = {"schemaVersion": SCHEMA, "arm": evidence["arm"], "preparedSize": evidence["preparedSize"],
                "metresPerPreparedPixel": evidence.get("metresPerPreparedPixel"), "metadata": evidence["metadata"],
                "arrays": {name: _descriptor(evidence[name]) for name in ARRAY_DTYPES}}
    payload = json.dumps(envelope, allow_nan=False, sort_keys=True, separators=(",", ":"))
    if len(payload.encode("utf-8")) > MAX_METADATA_BYTES:
        raise EvidenceError("Cache metadata exceeds its size bound")
    path.parent.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        with path.open("xb") as stream:
            created = True
            np.savez_compressed(stream, metadata=np.asarray(payload), **{name: evidence[name] for name in ARRAY_DTYPES})
    except Exception:
        # Remove only this new incomplete file; never remove a pre-existing cache.
        if created and path.exists():
            path.unlink()
        raise
    return {"path": str(path), "sha256": sha256_file(path), "arrays": envelope["arrays"], "schemaVersion": SCHEMA}


def _preflight_archive(path: Path, maximum_pixels: int):
    expected = {name + ".npy" for name in ARRAY_DTYPES} | {"metadata.npy"}
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) != len(expected) or {entry.filename for entry in entries} != expected:
            raise EvidenceError("Cache archive has missing, duplicate or unexpected members")
        if sum(entry.file_size for entry in entries) > maximum_pixels * 23 + MAX_METADATA_BYTES * 4 + 4096:
            raise EvidenceError("Cache exceeds the declared uncompressed memory bound")
        for entry in entries:
            with archive.open(entry) as stream:
                version = np.lib.format.read_magic(stream)
                if version == (1, 0):
                    shape, _, dtype = np.lib.format.read_array_header_1_0(stream)
                elif version == (2, 0):
                    shape, _, dtype = np.lib.format.read_array_header_2_0(stream)
                else:
                    raise EvidenceError("Unsupported cache array header version")
            if dtype.hasobject:
                raise EvidenceError("Pickled/object arrays are forbidden")
            elements = math.prod(shape)
            if entry.filename == "metadata.npy":
                if shape != () or dtype.kind != "U" or dtype.itemsize > MAX_METADATA_BYTES * 4:
                    raise EvidenceError("Invalid cache metadata array")
            else:
                name = entry.filename[:-4]
                if dtype != ARRAY_DTYPES[name] or elements > (maximum_pixels * 5 if name == "workProbabilities" else maximum_pixels if name in ("workGray", "coverage") else 9):
                    raise EvidenceError("Oversized or incorrectly typed cache array")


def load_cache(path, expected_sha256: str | None = None, *, maximum_pixels=MAXIMUM_PIXELS, expected_identity: dict | None = None) -> dict:
    path = Path(path)
    if not isinstance(maximum_pixels, int) or not 1 <= maximum_pixels <= MAXIMUM_PIXELS:
        raise EvidenceError("Invalid cache pixel budget")
    if expected_sha256 is not None and (not re.fullmatch(r"[a-fA-F0-9]{64}", expected_sha256) or sha256_file(path) != expected_sha256.lower()):
        raise EvidenceError("Cache file identity hash mismatch")
    try:
        _preflight_archive(path, maximum_pixels)
        with np.load(path, allow_pickle=False) as archive:
            envelope = json.loads(str(archive["metadata"]))
            if not isinstance(envelope, dict) or envelope.get("schemaVersion") != SCHEMA or set(envelope.get("arrays", {})) != set(ARRAY_DTYPES):
                raise EvidenceError("Unsupported cache metadata")
            evidence = {name: archive[name] for name in ARRAY_DTYPES}
        for name in ARRAY_DTYPES:
            if _descriptor(evidence[name]) != envelope["arrays"][name]:
                raise EvidenceError(f"Cached {name} hash, dtype or shape mismatch")
        evidence.update({key: envelope[key] for key in ("arm", "preparedSize", "metresPerPreparedPixel", "metadata")})
        validate_evidence(evidence, maximum_pixels=maximum_pixels)
        for key, expected in (expected_identity or {}).items():
            if evidence["metadata"].get(key) != expected:
                raise EvidenceError(f"Cached {key} does not match the requested experiment identity")
        return evidence
    except EvidenceError:
        raise
    except (ValueError, TypeError, KeyError, OSError, zipfile.BadZipFile) as error:
        raise EvidenceError(f"Cache could not be validated: {type(error).__name__}") from error


BUNDLE_SCHEMA = "ghai.coverage-cache-bundle/1"
SHARED_IDENTITY = ("caseId", "sourceSha256", "sourceSize", "sourceToPrepared", "preparedSize",
                   "protocolSha256", "preprocessing", "preprocessingSha256", "model", "parameters")


def save_bundle(path, evidence: dict, receipts: dict) -> dict:
    """Pin a set of immutable arm files with a small, externally hashable index."""
    path = Path(path)
    if not evidence or set(evidence) != set(receipts) or not set(evidence) <= {"A", "B", "C", "oracle"}:
        raise EvidenceError("Cache bundle needs matching declared arms and receipts")
    first = next(iter(evidence.values()))
    identity = {key: first["metadata"].get(key) for key in SHARED_IDENTITY}
    arms = {}
    for name, arm in evidence.items():
        validate_evidence(arm)
        if arm["arm"] != name or any(arm["metadata"].get(key) != value for key, value in identity.items()):
            raise EvidenceError("Paired caches disagree on shared experiment identity")
        member = Path(receipts[name]["path"]).resolve()
        try:
            relative = member.relative_to(path.parent.resolve())
        except ValueError as error:
            raise EvidenceError("Cache bundle members must be within their index directory") from error
        if sha256_file(member) != receipts[name]["sha256"]:
            raise EvidenceError("Cache bundle member changed before indexing")
        arms[name] = {"path": relative.as_posix(), "sha256": receipts[name]["sha256"]}
    payload = {"schemaVersion": BUNDLE_SCHEMA, "sharedIdentity": identity, "arms": arms}
    encoded = json.dumps(payload, sort_keys=True, indent=2, allow_nan=False).encode() + b"\n"
    if len(encoded) > MAX_METADATA_BYTES:
        raise EvidenceError("Cache bundle index exceeds metadata bound")
    with path.open("xb") as stream:
        stream.write(encoded)
    return {"path": str(path), "sha256": sha256_file(path), "schemaVersion": BUNDLE_SCHEMA}


def load_bundle(path, expected_sha256, *, private_root, maximum_pixels=MAXIMUM_PIXELS, expected_identity=None) -> dict:
    """Load a pinned JSON index; child paths cannot leave the private input root."""
    path, root = Path(path).resolve(), Path(private_root).resolve()
    try:
        path.relative_to(root)
    except ValueError as error:
        raise EvidenceError("Cache index lies outside the private input root") from error
    if path.stat().st_size > MAX_METADATA_BYTES or sha256_file(path) != expected_sha256:
        raise EvidenceError("Cache bundle index hash/size mismatch")
    try:
        bundle = json.loads(path.read_text())
        identity, members = bundle["sharedIdentity"], bundle["arms"]
        if bundle.get("schemaVersion") != BUNDLE_SCHEMA or not isinstance(identity, dict) or set(identity) != set(SHARED_IDENTITY):
            raise EvidenceError("Unsupported cache bundle identity")
        if not isinstance(members, dict) or not members or not set(members) <= {"A", "B", "C", "oracle"}:
            raise EvidenceError("Unsupported cache bundle arms")
        for key, value in (expected_identity or {}).items():
            if identity.get(key) != value:
                raise EvidenceError(f"Cache bundle {key} differs from requested experiment")
        result = {}
        for name, member in members.items():
            if not isinstance(member, dict) or set(member) != {"path", "sha256"} or not isinstance(member["path"], str):
                raise EvidenceError("Invalid cache bundle member")
            relative = Path(member["path"])
            if relative.is_absolute() or ".." in relative.parts:
                raise EvidenceError("Cache bundle child path must be relative without parent traversal")
            child = (path.parent / relative).resolve()
            try:
                child.relative_to(root)
                child.relative_to(path.parent)
            except ValueError as error:
                raise EvidenceError("Cache bundle child escaped its private index directory") from error
            arm = load_cache(child, member["sha256"], maximum_pixels=maximum_pixels, expected_identity=identity)
            if arm["arm"] != name:
                raise EvidenceError("Cache bundle arm label mismatch")
            result[name] = arm
        return result
    except EvidenceError:
        raise
    except (ValueError, TypeError, KeyError, OSError) as error:
        raise EvidenceError(f"Cache bundle could not be validated: {type(error).__name__}") from error
