"""Strict, non-training input contracts for the isolated coverage experiment.

Only the standard library and the existing benchmark hash helpers are used.
Validation verifies a snapshot of private files; callers must use the verified
bytes or recheck their hashes before processing them. No model is selected here.
"""
from __future__ import annotations

import copy
import json
import math
import re
from pathlib import Path, PurePosixPath

from ..benchmark.manifest import canonical, digest

PROTOCOL_SCHEMA = "ghai.coverage-isolation-protocol/1"
MANIFEST_SCHEMA = "ghai.coverage-isolation-cohort/1"
CLASSES = ("background", "wall", "door", "window", "room")
LABELS = ("room", "wall", "door", "window")
ASSETS = ("source", "annotation", "oracle", "cache")
SPLITS = ("development", "validation", "final", "training", "excluded")
PERMISSION_USES = ("evaluation", "annotation", "training", "redistribution")
PERMISSION_VALUES = ("granted", "denied", "unknown")
_HASH = re.compile(r"^[0-9a-f]{64}$")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_MAX_ASSET_BYTES = 512 * 1024 * 1024


class ManifestError(ValueError):
    """Malformed identity, unsafe input or changed evidence; never a soft pass."""


def _record(value, fields, name):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise ManifestError(f"{name} requires exactly: {', '.join(fields)}")
    return value


def _text(value, name):
    if not isinstance(value, str) or not value.strip() or value != value.strip() or len(value) > 1024:
        raise ManifestError(f"{name} must be a nonempty, trimmed string")
    return value


def _identifier(value, name):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ManifestError(f"{name} must be a safe ASCII identifier")


def _choice(value, options, name):
    if not isinstance(value, str) or value not in options:
        raise ManifestError(f"{name} must be one of: {', '.join(options)}")


def _integer(value, low, high, name):
    if type(value) is not int or not low <= value <= high:
        raise ManifestError(f"{name} must be an integer between {low} and {high}")


def _flag(value, expected, name):
    if value is not expected:
        raise ManifestError(f"{name} must be {str(expected).lower()}")


def _json_file(path):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ManifestError(f"Duplicate JSON key: {key}")
            value[key] = item
        return value

    def invalid_constant(value):
        raise ManifestError(f"Nonfinite JSON number: {value}")

    try:
        return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique,
                          parse_constant=invalid_constant)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ManifestError(f"Cannot read JSON {path}: {error}") from error


def validate_protocol(protocol):
    """Validate exact A/B/C and E0 configuration without mutating its input."""
    fields = ("schema", "protocolId", "researchOnly", "trainingAllowed", "productionChangesAllowed",
              "classes", "arms", "extractorId", "inputSize", "adapt", "maxSide", "tileSide", "tileOverlap", "limits")
    p = _record(protocol, fields, "Protocol")
    _choice(p["schema"], (PROTOCOL_SCHEMA,), "protocol.schema")
    _identifier(p["protocolId"], "protocolId")
    _flag(p["researchOnly"], True, "researchOnly")
    _flag(p["trainingAllowed"], False, "trainingAllowed")
    _flag(p["productionChangesAllowed"], False, "productionChangesAllowed")
    if p["classes"] != list(CLASSES) or p["arms"] != ["A", "B", "C"]:
        raise ManifestError("Protocol must preserve class channel order and the A/B/C controls")
    _choice(p["extractorId"], ("production-e0",), "extractorId")
    _integer(p["inputSize"], 1, 4096, "inputSize")
    if type(p["adapt"]) is not bool:
        raise ManifestError("adapt must be an explicit boolean")
    _integer(p["maxSide"], 1, 32768, "maxSide")
    _integer(p["tileSide"], 2, 32768, "tileSide")
    _integer(p["tileOverlap"], 0, p["tileSide"] - 1, "tileOverlap")
    limits = _record(p["limits"], ("maximumSourcePixels", "maximumTiles"), "limits")
    _integer(limits["maximumSourcePixels"], 1, 12_000_000, "maximumSourcePixels")
    _integer(limits["maximumTiles"], 1, 196, "maximumTiles")
    return copy.deepcopy(p)


def load_protocol(path):
    return validate_protocol(_json_file(path))


def _asset(record, name):
    _record(record, ("path", "sha256"), name)
    text = _text(record["path"], f"{name}.path")
    path = PurePosixPath(text)
    if (path.is_absolute() or "\\" in text or ":" in text or "\x00" in text
            or any(part in (".", "..") for part in text.split("/"))
            or path.as_posix() != text or text.startswith("~")):
        raise ManifestError(f"{name}.path must be a safe, normalized relative private path")
    if not isinstance(record["sha256"], str) or not _HASH.fullmatch(record["sha256"]):
        raise ManifestError(f"{name}.sha256 must be a lowercase SHA-256 digest")


def _case(case):
    fields = ("caseId", "familyId", "sourceGroup", "split", "kind", *ASSETS, "permissions",
              "labelEligibility", "scale", "sheetId", "floorId", "viewId", "tags", "priorExposure")
    _record(case, fields, "Case")
    for name in ("caseId", "familyId", "sourceGroup", "sheetId", "floorId", "viewId"):
        _text(case[name], name)
    _identifier(case["caseId"], "caseId")
    _choice(case["split"], SPLITS, "split")
    _choice(case["kind"], ("genuine", "synthetic-regression"), "kind")
    _choice(case["priorExposure"], ("unseen", "development", "training", "unknown"), "priorExposure")
    if case["split"] == "final" and case["priorExposure"] != "unseen":
        raise ManifestError(f"{case['caseId']}: final cases must be explicitly unseen")
    for role in ASSETS:
        if case[role] is None and role != "source":
            continue
        _asset(case[role], f"{case['caseId']}.{role}")
    permissions = _record(case["permissions"], PERMISSION_USES, "permissions")
    for use in PERMISSION_USES:
        _choice(permissions[use], PERMISSION_VALUES, f"permissions.{use}")
    eligibility = _record(case["labelEligibility"], LABELS, "labelEligibility")
    for label in LABELS:
        _choice(eligibility[label], ("complete", "unknown"), f"labelEligibility.{label}")
    if case["annotation"] is None and any(v == "complete" for v in eligibility.values()):
        raise ManifestError(f"{case['caseId']}: complete class labels require an annotation asset")
    scale = _record(case["scale"], ("metresPerPixel", "coordinateFrame", "basis", "evidence"), "scale")
    _choice(scale["coordinateFrame"], ("prepared-sheet-pixels",), "scale.coordinateFrame")
    mpp = scale["metresPerPixel"]
    if mpp is None:
        if scale["basis"] != "unknown" or scale["evidence"] is not None:
            raise ManifestError("Unknown scale must retain null metresPerPixel/evidence and basis unknown")
    else:
        if type(mpp) not in (int, float) or not math.isfinite(mpp) or mpp <= 0:
            raise ManifestError("Confirmed metresPerPixel must be positive and finite")
        _choice(scale["basis"], ("confirmed",), "scale.basis")
        _text(scale["evidence"], "scale.evidence")
    tags = case["tags"]
    if not isinstance(tags, list) or len(tags) > 64 or any(not isinstance(t, str) or not t.strip() or t != t.strip() for t in tags) or len(set(tags)) != len(tags):
        raise ManifestError("tags must be a bounded list of distinct nonempty strings")


def _split_disjoint(cases):
    identities = {"familyId": {}, "sourceGroup": {}, "asset hash": {}}
    source_families = {}
    for case in cases:
        if case["split"] == "excluded":
            continue
        for kind in ("familyId", "sourceGroup"):
            value = case[kind]
            previous = identities[kind].setdefault(value, (case["split"], case["caseId"]))
            if previous[0] != case["split"]:
                raise ManifestError(f"Split leakage: {kind} {value} crosses {previous[0]} and {case['split']}")
        for role in ASSETS:
            if case[role] is None:
                continue
            value = case[role]["sha256"]
            previous = identities["asset hash"].setdefault(value, (case["split"], case["caseId"]))
            if previous[0] != case["split"]:
                raise ManifestError(f"Split leakage: {role} hash from {case['caseId']} already appears in {previous[0]}")
        source_hash = case["source"]["sha256"]
        previous_family = source_families.setdefault(source_hash, case["familyId"])
        if previous_family != case["familyId"]:
            raise ManifestError("Identical source hash has conflicting familyId; do not inflate independent-family counts")


def validate_manifest(manifest, private_root=None, *, verify_files=True, required_assets=("source",)):
    """Return a ready/blocked intake report; invalid identity or changed bytes raise.

    Unknown labels remain unknown. Evaluation permission and every requested
    asset are needed to process a case. Training/redistribution grants never
    cause those operations. Excluded cases remain in the report but are not run.
    """
    _record(manifest, ("schema", "cohortId", "researchOnly", "trainingAllowed", "cases"), "Manifest")
    _choice(manifest["schema"], (MANIFEST_SCHEMA,), "manifest.schema")
    _identifier(manifest["cohortId"], "cohortId")
    _flag(manifest["researchOnly"], True, "researchOnly")
    _flag(manifest["trainingAllowed"], False, "trainingAllowed")
    if type(verify_files) is not bool:
        raise ManifestError("verify_files must be a boolean")
    if not isinstance(required_assets, (tuple, list)) or any(role not in ASSETS for role in required_assets):
        raise ManifestError("required_assets must name known asset roles")
    cases = manifest["cases"]
    if not isinstance(cases, list) or len(cases) > 10000:
        raise ManifestError("cases must be a bounded list")
    for case in cases:
        _case(case)
    if len({case["caseId"] for case in cases}) != len(cases):
        raise ManifestError("Duplicate caseId")
    _split_disjoint(cases)
    try:
        root = Path(private_root).resolve() if private_root is not None else None
    except (OSError, RuntimeError) as error:
        raise ManifestError(f"Cannot resolve private root: {error}") from error
    results = []
    problems = []
    if not cases:
        problems.append("No cases supplied; genuine drawing intake and evaluation are blocked")
    for case in cases:
        issues = []
        resolved_assets = {}
        excluded = case["split"] == "excluded"
        if case["permissions"]["evaluation"] != "granted":
            issues.append("Evaluation permission is not granted")
        if (case["annotation"] is not None or case["oracle"] is not None) and case["permissions"]["annotation"] != "granted":
            issues.append("Annotation/oracle permission is not granted")
        if not verify_files:
            issues.append("Asset verification disabled; metadata-only intake cannot authorize processing")
        for role in ASSETS:
            asset = case[role]
            if asset is None:
                if role in required_assets:
                    issues.append(f"Required {role} asset is absent")
                continue
            try:
                target = (root / asset["path"]).resolve() if root is not None else None
            except (OSError, RuntimeError) as error:
                raise ManifestError(f"Cannot resolve {case['caseId']}.{role}: {error}") from error
            if target is not None and not target.is_relative_to(root):
                raise ManifestError(f"{case['caseId']}.{role}: symlink/private path escapes private_root")
            entry = {"path": str(target) if target is not None else None, "sha256": asset["sha256"], "verified": False}
            resolved_assets[role] = entry
            if not verify_files:
                continue
            if (excluded or case["permissions"]["evaluation"] != "granted"
                    or (role in ("annotation", "oracle") and case["permissions"]["annotation"] != "granted")):
                # Record metadata only; denied/unknown rights cannot authorize opening bytes.
                continue
            if target is None:
                issues.append(f"Private root is unavailable for {role}")
                continue
            if not target.is_file():
                issues.append(f"Missing or non-regular {role} asset: {asset['path']}")
                continue
            try:
                if target.stat().st_size > _MAX_ASSET_BYTES:
                    raise ManifestError(f"{role} asset exceeds the 512 MiB experiment byte limit")
                actual = digest(target)
            except OSError as error:
                issues.append(f"Cannot read {role} asset: {asset['path']}: {error}")
                continue
            if actual != asset["sha256"]:
                raise ManifestError(f"{case['caseId']}.{role}: SHA-256 mismatch; evidence changed")
            entry["verified"] = True
        if excluded:
            issues.append("Explicitly excluded case; never processed")
        status = "blocked" if issues else "ready"
        results.append({"caseId": case["caseId"], "status": status, "excluded": excluded,
                        "problems": issues, "assets": resolved_assets,
                        "unscorableClasses": [k for k in LABELS if case["labelEligibility"][k] == "unknown"]})
        if not excluded:
            problems.extend(f"{case['caseId']}: {issue}" for issue in issues)
    ready = {result["caseId"] for result in results if result["status"] == "ready"}
    if cases and not ready and not problems:
        problems.append("No eligible cases remain after explicit exclusions")
    genuine = [case for case in cases if case["kind"] == "genuine" and case["split"] != "excluded"]
    return {"schema": "ghai.coverage-isolation-intake/1", "researchOnly": True, "trainingAllowed": False,
            "status": "ready" if ready and not problems else "blocked", "problems": problems,
            "manifestSha256": canonical(manifest), "cases": copy.deepcopy(cases), "caseResults": results,
            "counts": {"declaredCases": len(cases), "readyCases": len(ready),
                       "blockedCases": sum(r["status"] == "blocked" and not r["excluded"] for r in results),
                       "excludedCases": sum(r["excluded"] for r in results),
                       "genuineCases": len(genuine),
                       "syntheticCases": sum(case["kind"] == "synthetic-regression" for case in cases),
                       "genuineFamilies": len({case["familyId"] for case in genuine}),
                       "readyGenuineFamilies": len({case["familyId"] for case in genuine if case["caseId"] in ready})}}


def load_manifest(path, private_root=None, **kwargs):
    return validate_manifest(_json_file(path), private_root, **kwargs)


def reservation_manifest(manifest):
    """Build compatible metadata-only exclusions, never a training manifest.

    Future collectors must map this dataset/sourceId namespace consistently.
    Exact bytes are excluded across datasets; unrecorded near-duplicates are
    not certified absent. This function does not inspect sealed source pixels.
    """
    validate_manifest(manifest, verify_files=False)
    examples, synthetic = [], []
    for case in manifest["cases"]:
        if case["split"] == "training":
            continue
        record = {"id": case["caseId"], "dataset": "coverage-isolation-v1", "sourceGroup": case["familyId"],
                  "imageSha256": case["source"]["sha256"], "fingerprint": None,
                  "sourceProviderGroup": case["sourceGroup"], "split": case["split"], "kind": case["kind"]}
        (synthetic if case["kind"] == "synthetic-regression" else examples).append(record)
    return {"schema": "ghx.benchmark-manifest/1", "version": manifest["cohortId"],
            "purpose": "Metadata-only evaluation exclusion; never permits training",
            "examples": examples, "syntheticDiagnostics": synthetic}


def write_reservations(path, manifest):
    """Exclusive create: an existing reservation must not be overwritten."""
    data = reservation_manifest(manifest)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as output:
        json.dump(data, output, sort_keys=True, indent=2, allow_nan=False)
        output.write("\n")
    return data
