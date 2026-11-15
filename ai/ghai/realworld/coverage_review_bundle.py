"""Portable GEOMETRY-ONLY REVIEW bundles; local creation only, never upload.

Derived geometry and retained case/family identifiers are still private. This
policy is not anonymization or a certification that sharing is appropriate.
Hashes check integrity, not authorship. Verification never opens the HTML.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import zipfile

REPORT_SCHEMA = "ghai.coverage-isolation-report/1"
BUNDLE_SCHEMA = "ghai.geometry-review-bundle/1"
MAX_INPUT_BYTES = 32 * 1024 * 1024
MAX_REPORT_BYTES = 8 * 1024 * 1024
MAX_HTML_BYTES = 12 * 1024 * 1024
MAX_ZIP_BYTES = 24 * 1024 * 1024
MAX_MANIFEST_BYTES = 16 * 1024
MAX_TOTAL_BYTES = MAX_REPORT_BYTES + MAX_HTML_BYTES + MAX_MANIFEST_BYTES
ENTRY_NAMES = {"manifest.json", "report.json", "review.html"}
POLICY = {
    "name": "GEOMETRY-ONLY REVIEW",
    "privateDerivedGeometry": True,
    "anonymous": False,
    "sourceRastersIncluded": False,
    "rawFilesIncluded": False,
    "freeTextIncluded": False,
    "retainedIdentifiers": "Case and family identifiers remain visible; object and shared-source identifiers are opaque.",
    "sharing": "Private derived geometry may be sensitive. Publishing or uploading requires separate approval.",
    "excluded": ["source files and names", "source annotations", "images", "weights", "probability caches", "private intake", "local paths", "model provenance", "unfiltered warnings and errors"],
}
STATUSES = {
    "completed", "completed-with-failures", "partial", "blocked", "failed", "ready", "excluded", "empty", "reported", "ok",
    "invalid-evidence", "extraction-failed", "normalization-failed", "conversion-failed", "validation-failed", "missing-arm", "missing-status", "metrics-failed",
    "unknown", "unavailable", "complete", "scored", "unknown-reference-class", "missing-reference", "invalid-reference", "invalid-registration",
    "unavailable-reference-geometry", "unavailable-prediction-geometry", "unavailable-extraction", "unavailable-reconstruction", "invalid-reconstruction-evidence",
    "unverified-or-invalid-arm-evidence", "compared", "unavailable-reference", "incomplete-arm-pair", "partial-unavailable",
}
REASONS = {"removed-by-morphology", "removed-by-wall-or-opening-closure", "below-extraction-area-limit", "no-external-contour",
           "no-valid-simplified-contour", "not-normalized", "below-reconstruction-area-limit", "degenerate-after-rounding",
           "retained-in-house", "reconstruction-unavailable", "normalization-unavailable", "extracted", "other-diagnostic-reason"}
ERROR_TYPES = {"ValueError", "TypeError", "KeyError", "EvidenceError", "ConversionError", "HouseValidationError", "ManifestError",
               "FileNotFoundError", "PermissionError", "InferenceBlocked", "MemoryError", "RuntimeError", "Error"}
STAGES = {"evidence", "extraction", "annotationValidation", "normalization", "conversion", "validation", "trace", "metrics", "preparation", "unknown"}
METRIC_NUMBERS = set("count predicted groundTruth matched precision recall f1 iou centreErrorPx missingRoomRate mergedPredictedRooms splitReferenceSpaces mergedRoomRate splitRoomRate roomRegionIoU precisionWithin2Px recallWithin2Px meanDistancePx extraRasterPixels missingRasterPixels tolerancePreparedPixels rasterScale eligibleTruthOpenings unlabelledTruthOpenings matchedOpenings correctSupportingWalls supportRecall supportPrecisionAmongMatched caseCount familyCount plannedCaseCount eligibleCaseCount declaredCompleteCaseCount scoredCaseCount referenceInstanceCount comparedCaseCount falsePositives missed".split())
METRIC_CONTAINERS = set("reference arms extraction reconstruction classes instances boundary roomOverlap junctions openingSupport support metrics matches allCases families pairs stages meanMetrics scoredSubsetMeanMetrics scoredInstanceTotals metricAvailableCaseCounts delta comparedSubsetMeanDelta metricComparedCaseCounts cases kindCounts".split())
METRIC_ID_LISTS = set("falsePositiveIds missedIds invalidPredictionIds duplicatePredictionIds mergedPredictionIds splitReferenceIds".split())
METRIC_CASE_LISTS = set("failedOrUnavailableCaseIds ineligibleCaseIds unavailableReferenceCaseIds missingArmCaseIds failedReplayCaseIds regressionCaseIds improvementCaseIds incompleteCaseIds".split())
METRIC_BOOLS = {"eligible", "declaredComplete", "regression", "improvement"}
CLASS_KEYS = {"room", "wall", "door", "window", "A", "B", "C", "oracle", "A-to-B", "A-to-C", "B-to-C", "genuine", "synthetic-regression", "unspecified"}


class BundleError(ValueError):
    pass


def _canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False) + "\n").encode("utf-8")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _json(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result: raise BundleError("Duplicate JSON key")
            result[key] = value
        return result
    def invalid(_value):
        raise BundleError("Non-finite JSON number")
    def bounded(value, depth=0, budget=None):
        if budget is None: budget = [1_000_000]
        budget[0] -= 1
        if budget[0] < 0 or depth > 40: raise BundleError("JSON structure exceeds its limit")
        if isinstance(value, float) and not math.isfinite(value): raise BundleError("Non-finite JSON number")
        if isinstance(value, str) and len(value) > 131_072: raise BundleError("JSON text exceeds its limit")
        if isinstance(value, (dict, list)):
            for child in value.values() if isinstance(value, dict) else value: bounded(child, depth + 1, budget)
    try:
        result = json.loads(data.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid)
        bounded(result)
        return result
    except (UnicodeError, ValueError, RecursionError) as error:
        raise BundleError("Unreadable or excessively nested JSON") from error


def _no_symlinks(path):
    path = Path(path).absolute()
    for component in [path, *path.parents]:
        try:
            metadata = component.lstat()
            reparse = getattr(metadata, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
            if stat.S_ISLNK(metadata.st_mode) or reparse: raise BundleError("Symlinks and reparse points are not accepted for review inputs or destinations")
        except FileNotFoundError:
            continue
    return path


def _read(path, maximum):
    path = _no_symlinks(path)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode): raise BundleError("Review input must be a regular file")
        data = stream.read(maximum + 1)
    if len(data) > maximum: raise BundleError("Review input exceeds its byte limit")
    return data


def _count(value):
    if type(value) is not int or not 0 <= value <= 1_000_000_000: raise BundleError("Invalid review count")
    return value


def _identifier(value, prefix):
    if not isinstance(value, str) or not value or len(value) > 256: raise BundleError("Invalid review identifier")
    if prefix != "object" and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", value) and ".." not in value:
        return value
    if prefix == "object" and re.fullmatch(r"object-[a-f0-9]{64}", value): return value
    return prefix + "-" + _sha(value.encode("utf-8"))


def _status(value):
    return value if isinstance(value, str) and value in STATUSES else "unavailable"


def _metrics(value, *, parent=None, delta=False, depth=0):
    if depth > 32: raise BundleError("Metric structure exceeds its limit")
    if value is None: return None
    if not isinstance(value, dict): raise BundleError("Expected structured metric evidence")
    result = {}
    for key, item in value.items():
        if key in METRIC_NUMBERS or parent in ("metricAvailableCaseCounts", "metricComparedCaseCounts") and key in METRIC_NUMBERS:
            if item is not None and (type(item) not in (int, float) or not math.isfinite(item) or abs(item) > 1e15): raise BundleError("Invalid numeric metric")
            result[key] = item
        elif key in METRIC_BOOLS:
            if type(item) is not bool: raise BundleError("Invalid metric eligibility")
            result[key] = item
        elif key in ("status", "referenceCountStatus"):
            result[key] = _status(item)
        elif key == "schemaVersion":
            if item not in ("ghai.coverage-isolation-case-metrics/1", "ghai.coverage-isolation-paired-metrics/1"): raise BundleError("Unsupported metric schema")
            result[key] = item
        elif key in ("caseId", "familyId", "prediction", "truth"):
            result[key] = _identifier(item, "case" if key == "caseId" else "family" if key == "familyId" else "object")
        elif key == "kind":
            result[key] = item if item in ("genuine", "synthetic-regression", "unspecified") else "unspecified"
        elif key in METRIC_ID_LISTS or key in METRIC_CASE_LISTS:
            if not isinstance(item, list) or len(item) > 10_000: raise BundleError("Invalid metric identifier list")
            result[key] = [_identifier(v, "case" if key in METRIC_CASE_LISTS else "object") for v in item]
        elif key == "matches" or key == "cases":
            if not isinstance(item, list) or len(item) > 10_000: raise BundleError("Invalid metric record list")
            result[key] = [_metrics(v, depth=depth + 1) for v in item]
        elif key == "families":
            if not isinstance(item, dict) or len(item) > 256: raise BundleError("Invalid metric families")
            result[key] = {_identifier(k, "family"): _metrics(v, depth=depth + 1) for k, v in item.items()}
        elif key in METRIC_CONTAINERS or key in CLASS_KEYS:
            if key == "kindCounts":
                if not isinstance(item, dict): raise BundleError("Invalid kind counts")
                result[key] = {k: _count(v) for k, v in item.items() if k in ("genuine", "synthetic-regression", "unspecified")}
            else:
                result[key] = _metrics(item, parent=key, delta=delta or key in ("delta", "comparedSubsetMeanDelta"), depth=depth + 1)
    return result


def _trace(view, raw):
    if view is None: return None
    if view["counts"]["extracted"] is None: raise BundleError("Extracted diagnostic count must be present")
    original = {candidate["id"]: candidate for candidate in raw.get("candidates", [])}
    candidates = []
    for c in view["candidates"]:
        source = original[c["id"]].get("sourceObjectId")
        room_ids = original[c["id"]].get("houseRoomIds", [])
        if not isinstance(room_ids, list) or len(room_ids) > 128: raise BundleError("Invalid diagnostic owner IDs")
        candidates.append({**{key: c[key] for key in ("stage", "status", "geometryBasis", "geometry")}, "id": _identifier(c["id"], "object"),
                           "sourceObjectId": None if source is None else _identifier(source, "object"),
                           "houseRoomIds": [_identifier(identity, "object") for identity in room_ids],
                           "reason": c["reason"] if c["reason"] in REASONS else "other-diagnostic-reason"})
    return {"schemaVersion": "ghai.recognition-trace/1", "coordinateFrame": "prepared-sheet-pixels", "sourceCoordinateFrame": "exif-oriented-source-pixels",
            **{key: view[key] for key in ("preparedSize", "sourceSize", "sourceToPrepared", "processedBounds", "processedSourcePolygon", "sourceAreaFraction", "counts", "omittedCandidates")},
            "candidates": candidates, "notes": []}


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 12_000_000: raise BundleError("Invalid or unbounded derived geometry number")
    return value


def _world_points(value, minimum, budget):
    if not isinstance(value, list) or not minimum <= len(value) <= 1000: raise BundleError("Invalid derived geometry point list")
    budget[0] += len(value)
    if budget[0] > 250_000: raise BundleError("Derived house geometry exceeds its point limit")
    result = []
    for point in value:
        if not isinstance(point, list) or len(point) != 2: raise BundleError("Invalid derived geometry point")
        result.append([_number(number) for number in point])
    return result


def _house(value, budget):
    if value is None: return None
    if not isinstance(value, dict) or value.get("schemaVersion") != 1 or value.get("units") != "meters": raise BundleError("Unsupported derived house schema")
    def floor(raw):
        if not isinstance(raw, dict): raise BundleError("Invalid derived floor")
        result = {}
        for kind in ("walls", "openings", "rooms"):
            items = raw.get(kind)
            if not isinstance(items, list) or len(items) > 10_000: raise BundleError("Invalid derived floor objects")
            result[kind] = []
            for index, item in enumerate(items):
                if not isinstance(item, dict): raise BundleError("Invalid derived house object")
                obj = {"id": _identifier(item.get("id"), "object")}
                if kind == "walls":
                    points = _world_points([item.get("start"), item.get("end")], 2, budget)
                    if type(item.get("exterior")) is not bool: raise BundleError("Invalid wall exterior flag")
                    obj.update(start=points[0], end=points[1], exterior=item["exterior"])
                    for key in ("height", "thickness"):
                        if key in item: obj[key] = _number(item[key])
                elif kind == "rooms":
                    obj.update(name=f"Room {index + 1}", polygon=_world_points(item.get("polygon"), 3, budget))
                else:
                    if item.get("type") not in ("door", "window"): raise BundleError("Unsupported derived opening")
                    obj.update(type=item["type"], wallId=_identifier(item.get("wallId"), "object"))
                    for key in ("offset", "width", "height"):
                        obj[key] = _number(item.get(key))
                    for key in ("sillHeight", "swing"):
                        if key in item: obj[key] = _number(item[key])
                result[kind].append(obj)
        return result
    result = {"schemaVersion": 1, "id": _identifier(value.get("id"), "object"), "name": "Derived house", "units": "meters",
              "defaults": {key: _number(value.get("defaults", {}).get(key)) for key in ("wallHeight", "wallThickness")}, **floor(value)}
    roof = value.get("roof")
    if not isinstance(roof, dict) or roof.get("type") not in ("gable", "hip", "flat"): raise BundleError("Unsupported derived roof")
    result["roof"] = {"type": roof["type"], "pitchDeg": _number(roof.get("pitchDeg")), "overhang": _number(roof.get("overhang"))}
    if roof.get("ridgeAxis") not in ("x", "z", "auto"): raise BundleError("Unsupported derived ridge axis")
    result["roof"]["ridgeAxis"] = roof["ridgeAxis"]
    if "upperFloors" in value:
        if not isinstance(value["upperFloors"], list) or len(value["upperFloors"]) > 32: raise BundleError("Invalid derived floor count")
        result["upperFloors"] = [{"id": _identifier(item.get("id"), "object"), "name": f"Floor {index + 1}", "elevation": _number(item.get("elevation")), **floor(item)} for index, item in enumerate(value["upperFloors"])]
    return result


def _source_alias(provenance, allow_review_aliases):
    digest = provenance.get("sourceSha256")
    if isinstance(digest, str) and re.fullmatch(r"[a-fA-F0-9]{64}", digest):
        return "source-" + _sha(digest.lower().encode("ascii"))
    alias = provenance.get("reviewSourceId")
    if allow_review_aliases and isinstance(alias, str) and re.fullmatch(r"source-[a-f0-9]{64}", alias): return alias
    return None


def sanitize_report(report, *, allow_review_aliases=False):
    """Allowlist geometry/metrics; arbitrary free text is deliberately not exported."""
    from .coverage_review import review_payload, ReviewError
    try:
        view = review_payload(report)
    except (ReviewError, TypeError, KeyError, RecursionError) as error:
        raise BundleError("Invalid coverage review report") from error
    result = {"schemaVersion": REPORT_SCHEMA, "researchOnly": True, "trainingAllowed": False, "productionChangesAllowed": False,
              "realWorldAccuracyClaim": False, "reviewPolicy": POLICY, "status": _status(view["status"]),
              "mode": view["mode"] if view["mode"] in ("oracle", "cache", "model", "unspecified") else "unspecified",
              "problems": [], "problemCount": _count(report.get("problemCount", len(view["problems"]))), "cases": []}
    house_budget = [0]
    for case, raw_case in zip(view["cases"], report["cases"], strict=True):
        clean_case = {"caseId": _identifier(case["caseId"], "case"), "familyId": _identifier(case["familyId"], "family"),
                      "kind": case["kind"] if case["kind"] in ("genuine", "synthetic-regression") else "unspecified", "status": _status(case["status"]),
                      "problems": [], "problemCount": case["problemCount"], "arms": {}}
        for name, arm in case["arms"].items():
            raw_arm = raw_case["arms"][name]
            failures = raw_arm.get("failures") or []
            clean = {"status": _status(arm["status"]), "metresPerPreparedPixel": arm["scale"],
                     "provenance": {"coordinateFrame": "prepared-sheet-pixels", "preparedSize": arm["preparedSize"], "sourceSize": arm["sourceSize"], "sourceToPrepared": arm["sourceToPrepared"]},
                     "annotation": None if raw_arm.get("annotation") is None else {"image": {"width": arm["preparedSize"][0], "height": arm["preparedSize"][1]},
                         "objects": [{"id": _identifier(obj["id"], "object"), "label": obj["label"] if obj["label"] in ("wall", "room", "door", "window") else "other", "geometry": obj["geometry"]} for obj in arm["objects"]]},
                     "recognitionTrace": _trace(arm["trace"], raw_arm.get("recognitionTrace") or {}),
                     "diagnosticNoteCount": _count(raw_arm.get("diagnosticNoteCount", len((arm["trace"] or {}).get("notes", [])))),
                     "warnings": [], "warningCount": arm["warningCount"], "conversionErrors": [], "conversionErrorCount": arm["conversionErrorCount"],
                     "failures": [{"stage": entry.get("stage") if entry.get("stage") in STAGES else "unknown", "type": entry.get("type") if entry.get("type") in ERROR_TYPES else "Error"} for entry in failures],
                     "failureCount": _count(raw_arm.get("failureCount", len(failures)))}
            alias = _source_alias(raw_arm.get("provenance") or {}, allow_review_aliases)
            if alias is not None: clean["provenance"]["reviewSourceId"] = alias
            if "houseModel" in raw_arm: clean["houseModel"] = _house(raw_arm["houseModel"], house_budget)
            if raw_arm.get("reconstructionFrames") is not None:
                frames = raw_arm["reconstructionFrames"]
                if not isinstance(frames, list) or len(frames) > 32: raise BundleError("Invalid derived frame count")
                clean["reconstructionFrames"] = [{"documentId": _identifier(frame.get("documentId"), "object"),
                    "floorId": "ground" if frame.get("floorId") == "ground" else _identifier(frame.get("floorId"), "object"),
                    "metresPerPixel": _number(frame.get("metresPerPixel")), "originM": _world_points([frame.get("originM")], 1, house_budget)[0]} for frame in frames]
            clean_case["arms"][name] = clean
        if "metrics" in raw_case: clean_case["metrics"] = _metrics(raw_case["metrics"])
        result["cases"].append(clean_case)
    if "metrics" in report: result["metrics"] = _metrics(report["metrics"])
    availability = report.get("availability")
    if availability is not None:
        if not isinstance(availability, dict): raise BundleError("Invalid availability counts")
        result["availability"] = {key: _count(availability[key]) for key in ("genuineFamilies", "targetDiagnosticFamilies", "missingGenuineDiagnosticFamilies") if key in availability}
    # Re-validate frame coherence/point limits after projection, including opaque IDs.
    try: review_payload(result)
    except (ReviewError, TypeError, KeyError) as error: raise BundleError("Sanitized review evidence is inconsistent") from error
    if len(_canonical(result)) > MAX_REPORT_BYTES: raise BundleError("Sanitized review report exceeds 8 MiB")
    return result


def _html(report):
    from .coverage_review import render_review
    # The embedded view model must have the same key order at creation and
    # verification, irrespective of the original report writer's dictionary order.
    data = render_review(_json(_canonical(report))).encode("utf-8")
    if len(data) > MAX_HTML_BYTES: raise BundleError("Offline HTML exceeds 12 MiB")
    return data


def _exclusive(path):
    path = _no_symlinks(path)
    if not path.parent.is_dir(): raise BundleError("Output parent directory must already exist")
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600), "wb")


def build_bundle(report_path, out_zip):
    """Create an immutable allowlisted ZIP; never follows any path in the report."""
    report = sanitize_report(_json(_read(report_path, MAX_INPUT_BYTES)))
    entries = {"report.json": _canonical(report), "review.html": _html(report)}
    manifest = {"schemaVersion": BUNDLE_SCHEMA, "policy": POLICY, "caseCount": len(report["cases"]),
                "entries": {name: {"bytes": len(data), "sha256": _sha(data)} for name, data in entries.items()},
                "integrityOnly": True, "authenticityVerified": False}
    manifest["manifestPayloadSha256"] = _sha(_canonical(manifest))
    entries["manifest.json"] = _canonical(manifest)
    if len(entries["manifest.json"]) > MAX_MANIFEST_BYTES: raise BundleError("Review manifest exceeds its byte limit")
    destination = Path(out_zip)
    created = False
    try:
        with _exclusive(destination) as stream:
            created = True
            with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for name in sorted(entries):
                    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                    info.create_system = 3; info.external_attr = 0o100600 << 16; info.compress_type = zipfile.ZIP_DEFLATED
                    archive.writestr(info, entries[name])
                archive.comment = (BUNDLE_SCHEMA + ":" + _sha(entries["manifest.json"])).encode("ascii")
        if destination.stat().st_size > MAX_ZIP_BYTES: raise BundleError("Review ZIP exceeds 24 MiB")
    except Exception:
        if created: destination.unlink(missing_ok=True)
        raise
    return {"path": str(destination), "sha256": _sha(_read(destination, MAX_ZIP_BYTES)), "manifestSha256": _sha(entries["manifest.json"]),
            "caseCount": len(report["cases"]), "policy": POLICY["name"], "privateDerivedGeometry": True, "sourceRastersIncluded": False,
            "integrityOnly": True, "authenticityVerified": False}


def _verified_entries(path):
    raw = _read(path, MAX_ZIP_BYTES)
    import io
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            if not raw.startswith(b"PK\x03\x04") or not raw.endswith(archive.comment) or len(raw) < 22 + len(archive.comment) or raw[-22-len(archive.comment):-18-len(archive.comment)] != b"PK\x05\x06":
                raise BundleError("Unsupported ZIP preamble or trailing data")
            infos = archive.infolist()
            if len(infos) != 3 or {entry.filename for entry in infos} != ENTRY_NAMES: raise BundleError("Unsupported, duplicate or unsafe review ZIP entries")
            entries, total = {}, 0
            for entry in infos:
                limit = {"manifest.json": MAX_MANIFEST_BYTES, "report.json": MAX_REPORT_BYTES, "review.html": MAX_HTML_BYTES}[entry.filename]
                if entry.orig_filename != entry.filename or entry.extra or entry.comment or stat.S_IFMT(entry.external_attr >> 16) != stat.S_IFREG or entry.flag_bits & 1 or entry.compress_type != zipfile.ZIP_DEFLATED:
                    raise BundleError("Review ZIP entries must be unencrypted regular files")
                if entry.file_size > limit: raise BundleError("Review ZIP entry exceeds its byte limit")
                total += entry.file_size
                if total > MAX_TOTAL_BYTES: raise BundleError("Review ZIP exceeds its total uncompressed limit")
                with archive.open(entry) as stream: data = stream.read(limit + 1)
                if len(data) > limit or len(data) != entry.file_size: raise BundleError("Invalid review ZIP entry size")
                entries[entry.filename] = data
            manifest = _json(entries["manifest.json"])
            if _canonical(manifest) != entries["manifest.json"]: raise BundleError("Review manifest is not canonical JSON")
            if not isinstance(manifest, dict) or set(manifest) != {"schemaVersion", "policy", "caseCount", "entries", "integrityOnly", "authenticityVerified", "manifestPayloadSha256"} or manifest["schemaVersion"] != BUNDLE_SCHEMA or manifest["policy"] != POLICY or manifest["integrityOnly"] is not True or manifest["authenticityVerified"] is not False:
                raise BundleError("Unsupported review manifest or privacy policy")
            payload = {key: value for key, value in manifest.items() if key != "manifestPayloadSha256"}
            if manifest["manifestPayloadSha256"] != _sha(_canonical(payload)) or archive.comment != (BUNDLE_SCHEMA + ":" + _sha(entries["manifest.json"])).encode("ascii"):
                raise BundleError("Review manifest integrity hash mismatch")
            if not isinstance(manifest["entries"], dict) or set(manifest["entries"]) != {"report.json", "review.html"}: raise BundleError("Invalid review entry manifest")
            for name, descriptor in manifest["entries"].items():
                if descriptor != {"bytes": len(entries[name]), "sha256": _sha(entries[name])}: raise BundleError("Review entry integrity hash mismatch")
            report = _json(entries["report.json"])
            if _canonical(sanitize_report(report, allow_review_aliases=True)) != entries["report.json"]: raise BundleError("Review JSON violates its canonical allowlist policy")
            if _count(manifest["caseCount"]) != len(report["cases"]): raise BundleError("Review case count mismatch")
            if _html(report) != entries["review.html"]: raise BundleError("HTML differs from the supported offline renderer; hashes do not authenticate arbitrary HTML")
    except (zipfile.BadZipFile, RuntimeError, OSError, KeyError, TypeError) as error:
        raise BundleError("Invalid review ZIP") from error
    return entries, {"sha256": _sha(raw), "manifestSha256": _sha(entries["manifest.json"]), "caseCount": manifest["caseCount"],
                     "policy": POLICY["name"], "privateDerivedGeometry": True, "sourceRastersIncluded": False, "integrityOnly": True, "authenticityVerified": False}


def verify_bundle(path):
    """Validate the own format without executing/opening its HTML or extracting files."""
    _, receipt = _verified_entries(path)
    return receipt


def unpack_bundle(path, out_dir):
    """Write only verified fixed-name entries to a new directory, never extractall."""
    entries, receipt = _verified_entries(path)
    destination = _no_symlinks(out_dir)
    if not destination.parent.is_dir(): raise BundleError("Unpack parent directory must already exist")
    destination.mkdir(mode=0o700, exist_ok=False)
    written = []
    try:
        for name in sorted(entries):
            target = destination / name
            with _exclusive(target) as stream:
                written.append(target)
                stream.write(entries[name])
    except Exception:
        for target in written: target.unlink(missing_ok=True)
        destination.rmdir()
        raise
    return {**receipt, "directory": str(destination), "files": sorted(entries)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--report"); mode.add_argument("--verify"); mode.add_argument("--unpack")
    parser.add_argument("--out"); parser.add_argument("--directory")
    args = parser.parse_args(argv)
    if args.report and not args.out: parser.error("--report requires --out")
    if args.unpack and not args.directory: parser.error("--unpack requires --directory")
    try:
        receipt = build_bundle(args.report, args.out) if args.report else unpack_bundle(args.unpack, args.directory) if args.unpack else verify_bundle(args.verify)
        print(json.dumps(receipt, sort_keys=True)); return 0
    except (BundleError, OSError) as error:
        # Do not echo operating-system exception text containing private paths.
        print(json.dumps({"status": "blocked", "error": type(error).__name__, "policy": POLICY["name"]})); return 2


if __name__ == "__main__":
    raise SystemExit(main())
