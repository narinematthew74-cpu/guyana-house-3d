"""Bounded, local-only intake for the coverage-isolation experiment.

Selection is explicit. Templates do not read drawing bytes or infer rights,
building families, genuine/synthetic status, labels, floors, or dimensions.
Outputs are new metadata artifacts; the selected private files are never copied.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat

from ..benchmark.manifest import canonical
from .coverage_isolation_data import (LABELS, MANIFEST_SCHEMA, PERMISSION_USES,
                                     PERMISSION_VALUES, SPLITS, ManifestError,
                                     validate_manifest)

CONFIG_SCHEMA = "ghai.coverage-local-intake-config/1"
READINESS_SCHEMA = "ghai.coverage-local-intake-readiness/1"
MAXIMUM_CASES = 100
MAXIMUM_DIRECTORY_ENTRIES = 512
MAXIMUM_SOURCE_BYTES = 64 * 1024 * 1024
MAXIMUM_ANNOTATION_BYTES = 8 * 1024 * 1024
MAXIMUM_SOURCE_PIXELS = 12_000_000
RASTER_SUFFIXES = frozenset((".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"))
RASTER_FORMATS = frozenset(("PNG", "JPEG", "TIFF", "BMP", "WEBP"))
_HASH = re.compile(r"^[0-9a-f]{64}$")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_CASE_FIELDS = ("caseId", "familyId", "sourceGroup", "split", "kind", "source", "annotation",
                "permissions", "labelEligibility", "scale", "sheetId", "floorId", "viewId", "tags", "priorExposure")
_IDENTITIES = ("familyId", "sourceGroup", "kind", "sheetId", "floorId", "viewId")


class IntakeError(ManifestError):
    """Unsafe or contradictory local intake metadata; no evaluation is authorized."""


def _record(value, fields, name):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise IntakeError(f"{name} requires exactly: {', '.join(fields)}")


def _text(value, name, *, nullable=False):
    if nullable and value is None:
        return
    if not isinstance(value, str) or not value.strip() or value != value.strip() or len(value) > 1024:
        raise IntakeError(f"{name} must be a nonempty trimmed string" + (" or null" if nullable else ""))


def _identifier(value, name):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise IntakeError(f"{name} must be a safe ASCII identifier")


def _relative(value, name, *, allow_root=False):
    _text(value, name)
    if allow_root and value == ".":
        return value
    path = PurePosixPath(value)
    if (path.is_absolute() or "\\" in value or ":" in value or "\x00" in value
            or any(part in (".", "..") for part in value.split("/"))
            or path.as_posix() != value or value.startswith("~")):
        raise IntakeError(f"{name} must be a normalized relative path using forward slashes")
    return value


def _root(private_root):
    try:
        root = Path(private_root).resolve(strict=True)
    except (OSError, RuntimeError, TypeError) as error:
        raise IntakeError(f"Explicit private root is unavailable: {error}") from error
    if not root.is_dir():
        raise IntakeError("Explicit private root must be a directory")
    return root


def _resolve(root, value, name, *, allow_root=False):
    _relative(value, name, allow_root=allow_root)
    try:
        target = (root / value).resolve()
    except (OSError, RuntimeError) as error:
        raise IntakeError(f"Cannot resolve {name}: {error}") from error
    if not target.is_relative_to(root):
        raise IntakeError(f"{name}: symlink/private path escapes private_root")
    return target


def _asset(value, name, *, annotation=False):
    _record(value, ("path", "sha256"), name)
    _relative(value["path"], f"{name}.path")
    suffix = PurePosixPath(value["path"]).suffix.lower()
    if suffix not in ({".json"} if annotation else RASTER_SUFFIXES):
        raise IntakeError(f"{name}: select an annotation JSON file" if annotation else
                          f"{name}: only known raster extensions are supported; no PDF conversion is performed")
    if value["sha256"] is not None and (not isinstance(value["sha256"], str) or not _HASH.fullmatch(value["sha256"])):
        raise IntakeError(f"{name}.sha256 must be a lowercase SHA-256 or null before fingerprinting")


def _case_template(path, index):
    return {"caseId": f"local-{index:04d}", "familyId": None, "sourceGroup": None,
            "split": "development", "kind": None, "source": {"path": path, "sha256": None},
            "annotation": None, "permissions": {use: "unknown" for use in PERMISSION_USES},
            "labelEligibility": {label: "unknown" for label in LABELS},
            "scale": {"metresPerPixel": None, "coordinateFrame": "prepared-sheet-pixels", "basis": "unknown", "evidence": None},
            "sheetId": None, "floorId": None, "viewId": None, "tags": [], "priorExposure": "unknown"}


def create_template(private_root, *, files=None, directory=None, cohort_id="local-intake"):
    """List only selected files or one bounded, nonrecursive directory.

    Paths in the config are POSIX-relative to the explicit private root. This
    function checks names and containment, but never opens drawing bytes.
    """
    root = _root(private_root)
    _identifier(cohort_id, "cohortId")
    if (files is None) == (directory is None):
        raise IntakeError("Select exactly one explicit files list or directory")
    not_selected = []
    if directory is not None:
        target = _resolve(root, directory, "directory", allow_root=True)
        if not target.is_dir():
            raise IntakeError("Selected directory does not exist")
        paths = []
        for index, child in enumerate(target.iterdir()):
            if index >= MAXIMUM_DIRECTORY_ENTRIES:
                raise IntakeError(f"Selected directory exceeds {MAXIMUM_DIRECTORY_ENTRIES} immediate entries; choose an explicit smaller list")
            relative = (PurePosixPath(directory) / child.name).as_posix()
            resolved = _resolve(root, relative, "selected entry")
            if resolved.is_file() and child.suffix.lower() in RASTER_SUFFIXES:
                paths.append(relative)
            else:
                not_selected.append({"path": relative, "reason": "Not a supported immediate raster; directories are not traversed and PDFs are not converted"})
        paths.sort()
        not_selected.sort(key=lambda item: item["path"])
        mode = "directory"
    else:
        if not isinstance(files, (list, tuple)) or not files or len(files) > MAXIMUM_CASES:
            raise IntakeError(f"files must explicitly select between 1 and {MAXIMUM_CASES} raster paths")
        paths = list(files)
        for path in paths:
            _asset({"path": path, "sha256": None}, "selected source")
            if not _resolve(root, path, "selected source").is_file():
                raise IntakeError(f"Selected source is missing or not a regular file: {path}")
        mode = "files"
    if len(paths) > MAXIMUM_CASES or len(set(paths)) != len(paths):
        raise IntakeError(f"Select at most {MAXIMUM_CASES} distinct raster paths")
    return {"schema": CONFIG_SCHEMA, "cohortId": cohort_id, "researchOnly": True, "trainingAllowed": False,
            "cases": [_case_template(path, index + 1) for index, path in enumerate(paths)],
            "discovery": {"mode": mode, "directory": directory, "notSelected": not_selected}}


def validate_config(config):
    """Validate editable metadata before opening any selected asset."""
    _record(config, ("schema", "cohortId", "researchOnly", "trainingAllowed", "cases", "discovery"), "Config")
    if config["schema"] != CONFIG_SCHEMA or config["researchOnly"] is not True or config["trainingAllowed"] is not False:
        raise IntakeError("Config must preserve the local intake schema and research-only/non-training flags")
    _identifier(config["cohortId"], "cohortId")
    discovery = config["discovery"]
    _record(discovery, ("mode", "directory", "notSelected"), "discovery")
    if discovery["mode"] not in ("files", "directory"):
        raise IntakeError("discovery.mode must be files or directory")
    if discovery["mode"] == "directory":
        _relative(discovery["directory"], "discovery.directory", allow_root=True)
    elif discovery["directory"] is not None:
        raise IntakeError("Files selection must retain a null discovery.directory")
    if not isinstance(discovery["notSelected"], list) or len(discovery["notSelected"]) > MAXIMUM_DIRECTORY_ENTRIES:
        raise IntakeError("discovery.notSelected must be a bounded list")
    for item in discovery["notSelected"]:
        _record(item, ("path", "reason"), "discovery.notSelected entry")
        _relative(item["path"], "notSelected.path")
        _text(item["reason"], "notSelected.reason")
    cases = config["cases"]
    if not isinstance(cases, list) or len(cases) > MAXIMUM_CASES:
        raise IntakeError(f"cases must be a list of at most {MAXIMUM_CASES} selected rasters")
    for case in cases:
        _record(case, _CASE_FIELDS, "Config case")
        _identifier(case["caseId"], "caseId")
        for field in _IDENTITIES:
            _text(case[field], field, nullable=True)
        if case["kind"] not in (None, "genuine", "synthetic-regression"):
            raise IntakeError("kind must be explicitly genuine or synthetic-regression, or null while pending")
        if case["split"] not in SPLITS or case["priorExposure"] not in ("unseen", "development", "training", "unknown"):
            raise IntakeError("Invalid split or priorExposure")
        if case["split"] == "final" and case["priorExposure"] != "unseen":
            raise IntakeError("Final cases require explicitly unseen priorExposure")
        _asset(case["source"], "source")
        if case["annotation"] is not None:
            _asset(case["annotation"], "annotation", annotation=True)
        _record(case["permissions"], PERMISSION_USES, "permissions")
        if any(value not in PERMISSION_VALUES for value in case["permissions"].values()):
            raise IntakeError("Every permission use must be explicitly granted, denied or unknown")
        _record(case["labelEligibility"], LABELS, "labelEligibility")
        if any(value not in ("complete", "unknown") for value in case["labelEligibility"].values()):
            raise IntakeError("Every class must be complete or unknown")
        if case["annotation"] is None and "complete" in case["labelEligibility"].values():
            raise IntakeError("Complete class labels require an explicit annotation asset")
        scale = case["scale"]
        _record(scale, ("metresPerPixel", "coordinateFrame", "basis", "evidence"), "scale")
        if scale["coordinateFrame"] != "prepared-sheet-pixels":
            raise IntakeError("Scale must refer to prepared-sheet-pixels")
        mpp = scale["metresPerPixel"]
        if mpp is None:
            if scale["basis"] != "unknown" or scale["evidence"] is not None:
                raise IntakeError("Unknown scale requires null value/evidence and unknown basis")
        elif (type(mpp) not in (int, float) or not math.isfinite(mpp) or mpp <= 0
              or scale["basis"] != "confirmed"):
            raise IntakeError("Known scale requires a positive finite value and confirmed basis")
        else:
            _text(scale["evidence"], "scale.evidence")
        tags = case["tags"]
        if (not isinstance(tags, list) or len(tags) > 64 or any(not isinstance(t, str) or not t.strip() or t != t.strip() for t in tags)
                or len(set(tags)) != len(tags)):
            raise IntakeError("tags must be a bounded list of distinct trimmed strings")
    if len({case["caseId"] for case in cases}) != len(cases):
        raise IntakeError("Duplicate caseId")
    if len({case["source"]["path"] for case in cases}) != len(cases):
        raise IntakeError("A selected source path cannot appear twice")
    return copy.deepcopy(config)


def _strict_json(raw):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise IntakeError(f"Duplicate JSON key: {key}")
            value[key] = item
        return value

    def invalid(value):
        raise IntakeError(f"Nonfinite JSON number: {value}")

    try:
        return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise IntakeError(f"Invalid JSON: {error}") from error


def _fingerprint(path, maximum, expected):
    # No unbounded read_bytes, image decode, or following special files.
    with path.open("rb") as source:
        size = os.fstat(source.fileno())
        if not stat.S_ISREG(size.st_mode) or size.st_size <= 0 or size.st_size > maximum:
            raise IntakeError(f"Asset must be a nonempty regular file of at most {maximum} bytes")
        total, digest = 0, hashlib.sha256()
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            total += len(chunk)
            if total > maximum:
                raise IntakeError("Asset grew beyond the bounded intake byte limit")
            digest.update(chunk)
    result = digest.hexdigest()
    if expected is not None and expected != result:
        raise IntakeError("SHA-256 mismatch; selected evidence changed, expected identity is not rewritten")
    return result, total


def _inspect_source(path):
    from PIL import Image
    with Image.open(path) as image:
        if image.format not in RASTER_FORMATS:
            raise IntakeError("Selected bytes are not a supported raster format")
        if image.width * image.height > MAXIMUM_SOURCE_PIXELS:
            raise IntakeError(f"Source exceeds {MAXIMUM_SOURCE_PIXELS} pixels; intake does not resize drawings")
        # Detect a second frame directly. TIFF n_frames can scan the entire
        # file, which is unnecessary for this single-page intake contract.
        try:
            image.seek(1)
        except EOFError:
            image.seek(0)
        else:
            raise IntakeError("Multi-frame rasters require an explicitly selected page; intake does not convert pages")
        width, height = image.size
        if image.getexif().get(274) in (5, 6, 7, 8):
            width, height = height, width
        result = {"format": image.format, "orientedSize": [width, height], "frames": 1}
    # PNG EXIF access can consume its stream; verify a newly opened stream.
    with Image.open(path) as verifier:
        verifier.verify()
    return result


def _inspect_annotation(path, case, source_hash, source_size):
    from ..schemas import SheetAnnotation
    from ..validate import validate_annotation
    with path.open("rb") as source:
        raw = source.read(MAXIMUM_ANNOTATION_BYTES + 1)
    if len(raw) > MAXIMUM_ANNOTATION_BYTES:
        raise IntakeError("Annotation exceeds the bounded JSON byte limit")
    annotation = SheetAnnotation.model_validate(_strict_json(raw))
    validation = validate_annotation(annotation)
    if not validation.ok:
        raise IntakeError("Annotation validation failed: " + "; ".join(validation.errors))
    if annotation.documentId != case["sheetId"]:
        raise IntakeError("Annotation documentId does not match explicit sheetId")
    if annotation.image.sha256 != source_hash:
        raise IntakeError("Annotation image.sha256 must identify the selected source bytes; intake never rewrites reference labels")
    if [annotation.image.width, annotation.image.height] != source_size:
        raise IntakeError("Annotation image dimensions must match EXIF-oriented source pixels")
    return {"schema": "ghx.annotation/1", "objects": len(annotation.objects), "sourceIdentityVerified": True,
            "validation": validation.as_dict()}


def prepare_intake(config, private_root):
    """Fingerprint permitted inputs and produce a full cohort or blocked empty draft.

    Every selected row remains in readiness. A partially completed selection
    never emits a smaller, apparently complete cohort. No labels or scale are
    inferred from file contents. Existing expected hashes cannot be replaced.
    """
    config = validate_config(config)
    root = _root(private_root)
    rows, candidates = [], []
    for case in config["cases"]:
        issues = [f"Explicit {field} is required" for field in _IDENTITIES if case[field] is None]
        paths = {role: _resolve(root, case[role]["path"], role) for role in ("source", "annotation") if case[role] is not None}
        row = {"caseId": case["caseId"], "sourcePath": case["source"]["path"], "status": "blocked", "problems": issues,
               "sourceInspection": None, "annotationInspection": None}
        excluded = case["split"] == "excluded"
        if excluded:
            for role in paths:
                if case[role]["sha256"] is None:
                    issues.append(f"Excluded {role} requires an existing declared hash; its bytes are never opened")
        else:
            if case["permissions"]["evaluation"] != "granted":
                issues.append("Evaluation permission is not granted; source bytes are not opened")
            if case["annotation"] is not None and case["permissions"]["annotation"] != "granted":
                issues.append("Annotation permission is not granted; reference bytes are not opened")
        if not issues and not excluded:
            try:
                for role, path in paths.items():
                    if not path.is_file():
                        raise IntakeError(f"Missing or non-regular selected {role}: {case[role]['path']}")
                source_hash, byte_count = _fingerprint(paths["source"], MAXIMUM_SOURCE_BYTES, case["source"]["sha256"])
                row["sourceInspection"] = {**_inspect_source(paths["source"]), "bytes": byte_count, "sha256": source_hash}
                case["source"]["sha256"] = source_hash
                if case["annotation"] is not None:
                    annotation_hash, count = _fingerprint(paths["annotation"], MAXIMUM_ANNOTATION_BYTES, case["annotation"]["sha256"])
                    row["annotationInspection"] = {**_inspect_annotation(paths["annotation"], case, source_hash,
                                                        row["sourceInspection"]["orientedSize"]), "bytes": count, "sha256": annotation_hash}
                    case["annotation"]["sha256"] = annotation_hash
            except Exception as error:
                issues.append(f"{type(error).__name__}: {error}")
        if not issues:
            candidates.append({**copy.deepcopy(case), "oracle": None, "cache": None})
            row["status"] = "excluded" if excluded else "prepared"
        rows.append(row)
    pending = [row for row in rows if row["problems"]]
    manifest = {"schema": MANIFEST_SCHEMA, "cohortId": config["cohortId"], "researchOnly": True,
                "trainingAllowed": False, "cases": [] if pending else candidates}
    validation = validate_manifest(manifest, root)
    problems = [f"{row['caseId']}: {problem}" for row in rows for problem in row["problems"]]
    if pending:
        problems.append("Selected intake is incomplete: the draft cohort intentionally contains zero cases; no selected row was silently dropped")
    problems.extend(validation["problems"])
    readiness = {"schema": READINESS_SCHEMA, "researchOnly": True, "trainingAllowed": False,
                 "status": "ready" if not problems and validation["status"] == "ready" else "blocked",
                 "problems": problems, "selectedCaseCount": len(rows), "pendingCaseCount": len(pending),
                 "preparedCaseCount": sum(row["status"] == "prepared" for row in rows),
                 "excludedCaseCount": sum(row["status"] == "excluded" for row in rows),
                 "manifest": {"path": "cohort-manifest.json", "sha256": canonical(manifest),
                              "caseCount": len(manifest["cases"]), "selectionComplete": not pending},
                 "cases": rows, "discovery": copy.deepcopy(config["discovery"]), "validation": validation,
                 "claims": "Local input readiness only. Unknown labels and scale remain unknown. No recognition accuracy, training rights or independent-family coverage is inferred."}
    return {"config": config, "manifest": manifest, "readiness": readiness}


def write_intake(config, private_root, out_dir):
    """Create a fresh output directory; never copy inputs or overwrite receipts."""
    output = Path(out_dir)
    if output.exists():
        raise IntakeError("Intake output must be a new directory; existing artifacts are never overwritten")
    result = prepare_intake(config, private_root)
    output.mkdir(parents=True, exist_ok=False)
    for name, key in (("intake-config.json", "config"), ("cohort-manifest.json", "manifest"), ("readiness.json", "readiness")):
        with (output / name).open("x", encoding="utf-8") as target:
            json.dump(result[key], target, sort_keys=True, indent=2, allow_nan=False)
            target.write("\n")
    return result


def load_config(path):
    path = Path(path)
    if not path.is_file() or path.stat().st_size > MAXIMUM_ANNOTATION_BYTES:
        raise IntakeError("Config must be a bounded regular JSON file")
    with path.open("rb") as source:
        raw = source.read(MAXIMUM_ANNOTATION_BYTES + 1)
    if len(raw) > MAXIMUM_ANNOTATION_BYTES:
        raise IntakeError("Config grew beyond the JSON byte limit")
    return validate_config(_strict_json(raw))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-root", required=True, help="Explicit private drawing root; never scanned recursively")
    parser.add_argument("--out", required=True, help="New private output directory")
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--files", nargs="+", help="Explicit raster paths relative to private root, using forward slashes")
    choice.add_argument("--directory", help="One relative directory (or .); at most 512 immediate entries, no recursion")
    choice.add_argument("--config", help="Edited local intake config JSON")
    parser.add_argument("--cohort-id", default=None, help="Template identity; when --config is used it must match")
    args = parser.parse_args(argv)
    try:
        if args.config:
            config = load_config(args.config)
            if args.cohort_id is not None and args.cohort_id != config["cohortId"]:
                raise IntakeError("--cohort-id cannot silently change a supplied config identity")
        else:
            config = create_template(args.private_root, files=args.files, directory=args.directory,
                                     cohort_id=args.cohort_id or "local-intake")
        result = write_intake(config, args.private_root, args.out)
        print(json.dumps({"status": result["readiness"]["status"], "selectedCases": result["readiness"]["selectedCaseCount"],
                          "manifestCases": len(result["manifest"]["cases"]), "readiness": str(Path(args.out) / "readiness.json")}))
        return 0 if result["readiness"]["status"] == "ready" else 2
    except (ManifestError, OSError, RuntimeError) as error:
        print(json.dumps({"status": "blocked", "error": f"{type(error).__name__}: {error}"}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
