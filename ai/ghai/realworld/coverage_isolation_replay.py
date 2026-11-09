"""Isolated E0 downstream replay: unchanged extraction, normalization and conversion.

No model registry, inference, research repair, calibration, or production writes.
Work probabilities and grayscale are consumed at their cached resolution. Only
the resulting annotation is restored to prepared pixels, as in nn.infer.finish.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import sys
import time

import numpy as np

SCHEMA = "ghai.coverage-e0-replay/1"
# Exact volatile timestamp/output/performance locations. Source names/errors stay.
_VOLATILE_PATHS = (
    ("normalizedPlan", "source", "createdAt"),
    ("houseModel", "source", "importedAt"),
    ("rejectedHouseModel", "source", "importedAt"),
    ("provenance", "outputPaths"),
    ("provenance", "measurements"),
)


def canonical_geometry(result: dict) -> dict:
    """Deterministic geometry/evidence payload; measurements remain in the result.

    Timing and process-memory observations are deliberately outside this geometry
    payload. Within its pipeline evidence only the listed timestamps/output paths
    and runner performance measurements are removed. Failed conversions, warnings,
    errors and all other provenance are retained.
    """
    value = copy.deepcopy(result)
    value.pop("timings", None)
    value.pop("resources", None)
    for *parents, key in _VOLATILE_PATHS:
        parent = value
        for name in parents:
            parent = parent.get(name) if isinstance(parent, dict) else None
        if isinstance(parent, dict):
            parent.pop(key, None)
    return value


def canonical_geometry_sha256(result: dict) -> str:
    encoded = json.dumps(canonical_geometry(result), sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _peak_rss_bytes() -> int | None:
    """Process-lifetime high-water mark, not an isolated allocation measurement."""
    try:
        import resource
        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(value if sys.platform == "darwin" else value * 1024)
    except (ImportError, AttributeError, OSError):
        return None


def _validate_evidence(evidence: dict):
    # Cache and live replay share one strict dtype/budget/coverage/provenance
    # contract. This adapter adds only assumptions needed by production restore.
    from .coverage_isolation_cache import validate_evidence
    validate_evidence(evidence)
    metadata = evidence["metadata"]
    if metadata.get("coordinateFrame") != "prepared-sheet-pixels":
        raise ValueError("E0 replay requires declared prepared-sheet coordinates")
    matrix = evidence["workToPrepared"]
    scale, cx, cy = float(matrix[0, 0]), float(matrix[0, 2]), float(matrix[1, 2])
    if not cx.is_integer() or not cy.is_integer():
        raise ValueError("Production crop origins must be integer pixels")
    factor = metadata.get("workResizeFactor", 1. / scale)
    if isinstance(factor, bool) or not isinstance(factor, (int, float)) or not math.isfinite(factor) or factor <= 0 or not math.isclose(1. / factor, scale, rel_tol=0, abs_tol=1e-12):
        raise ValueError("Exact resize factor and work-to-prepared scale disagree")
    mpp = evidence.get("metresPerPreparedPixel")
    return (evidence["workProbabilities"], evidence["workGray"], evidence["preparedSize"],
            float(factor), int(cx), int(cy), None if mpp is None else float(mpp), metadata)


def replay_arm(evidence: dict, *, now: str | None = None) -> dict:
    """Replay one verified arm; stage failures are retained as explicit results.

    `houseModel` is offered only after ordinary production validation. An invalid
    converted candidate remains in `rejectedHouseModel`, alongside its errors.
    Neither missing scale nor conversion failure becomes an empty successful house.
    """
    started = time.perf_counter()
    metadata = evidence.get("metadata", {}) if isinstance(evidence, dict) else {}
    result = {"schemaVersion": SCHEMA, "caseId": metadata.get("caseId") if isinstance(metadata, dict) else None,
              "arm": evidence.get("arm") if isinstance(evidence, dict) else None, "engine": "E0", "status": "invalid-evidence",
              "metresPerPreparedPixel": None, "provenance": {}, "annotation": None, "annotationValidation": None,
              "normalizedPlan": None, "houseModel": None, "rejectedHouseModel": None, "reconstructionFrames": [],
              "conversionErrors": [], "warnings": [], "failures": [], "roomDecisions": [], "recognitionTrace": None,
              "traceErrors": [], "timings": {}, "resources": {"measurement": "process-lifetime peak RSS; not isolated stage allocation",
              "beforeBytes": _peak_rss_bytes(), "afterBytes": None, "stagePeakBytes": {}}}

    def stage(name, function):
        begin = time.perf_counter()
        try:
            return function()
        finally:
            result["timings"][name + "Seconds"] = time.perf_counter() - begin
            result["resources"]["stagePeakBytes"][name] = _peak_rss_bytes()

    def fail(name, error):
        result["status"] = {"evidence": "invalid-evidence", "extraction": "extraction-failed", "normalization": "normalization-failed", "conversion": "conversion-failed"}[name]
        result["failures"].append({"stage": name, "type": type(error).__name__, "message": str(error)})
        if name == "conversion":
            result["conversionErrors"].append(str(error))

    try:
        try:
            probabilities, gray, prepared, factor, cx, cy, mpp, metadata = stage("evidence", lambda: _validate_evidence(evidence))
        except Exception as error:
            fail("evidence", error)
            return result
        result["provenance"] = copy.deepcopy(metadata)
        result["metresPerPreparedPixel"] = mpp
        from ..nn.extract import extract
        from ..schemas import Geometry
        from ..recognition_trace import extraction_trace, build_trace
        from ..normalize import normalize
        from ..to_house import to_house
        from ..validate import validate_annotation

        model = metadata["model"]
        case_id = metadata["caseId"]
        house_id, level = metadata.get("houseId", case_id), metadata.get("level", "L0")
        document_id = metadata.get("documentId", f"{house_id}-{level}")
        raw_trace = extraction_trace()

        def extract_prepared():
            annotation = extract(probabilities, house_id=house_id, document_id=document_id,
                                 image_file=metadata.get("imageName", f"{case_id}.png"),
                                 metres_per_pixel=None if mpp is None else mpp / factor, level=level,
                                 model_meta={"model": model.get("name", "ghai-unet"), "runId": model.get("runId")},
                                 gray=gray, diagnostics=raw_trace)
            if factor != 1. or cx or cy:
                objects = [obj.model_copy(update={"geometry": Geometry(type=obj.geometry.type,
                           points=[[round(p[0] / factor + cx, 1), round(p[1] / factor + cy, 1)] for p in obj.geometry.points])}) for obj in annotation.objects]
                annotation = annotation.model_copy(update={"objects": objects, "metresPerPixel": mpp,
                    "image": annotation.image.model_copy(update={"width": prepared[0], "height": prepared[1]})})
            annotation = annotation.model_copy(update={"image": annotation.image.model_copy(update={"sha256": metadata["sourceSha256"]})})
            rect = metadata.get("rect") or metadata.get("preparation", {}).get("rectified")
            notes = []
            if rect and rect.get("aspectFrom") == "edge lengths":
                notes.append("photo taken at an angle the sheet's proportions could not be recovered from: the house depth may be off — check it against the plan, or photograph the plan square-on")
            lineage = model.get("lineage") or {}
            notes.append(f"model {model.get('runId')} (licence class: {lineage.get('licenceClass', 'unknown')}) trained on {', '.join(lineage.get('datasets', []))}")
            return annotation.model_copy(update={"warnings": annotation.warnings + notes})

        try:
            annotation = stage("extraction", extract_prepared)
            result["annotation"] = annotation.model_dump(mode="json", by_alias=True, exclude_none=False)
            result["annotationValidation"] = stage("annotationValidation", lambda: validate_annotation(annotation).as_dict())
            result["warnings"].extend(annotation.warnings)
        except Exception as error:
            fail("extraction", error)
            return result
        try:
            basis = metadata.get("scaleBasis", "user-supplied metres per pixel") if mpp is not None else None
            plan = stage("normalization", lambda: normalize([annotation], house_id=house_id, scale_basis=basis, now=now))
            result["normalizedPlan"] = plan.model_dump(mode="json", by_alias=True, exclude_none=False)
        except Exception as error:
            fail("normalization", error)
            return result
        try:
            converted = stage("conversion", lambda: to_house(plan, level=level, now=now, room_trace=result["roomDecisions"]))
            result["warnings"].extend(converted.warnings)
            result["conversionErrors"] = list(converted.errors)
            result["reconstructionFrames"] = copy.deepcopy(converted.review_frames)
            if converted.errors:
                result["status"] = "validation-failed"
                result["rejectedHouseModel"] = converted.house
                result["failures"].extend({"stage": "validation", "type": "HouseValidationError", "message": message} for message in converted.errors)
            else:
                result["status"] = "ok"
                result["houseModel"] = converted.house
        except Exception as error:
            fail("conversion", error)
        try:
            x0, y0, x1, y1 = metadata["processedBounds"]
            result["recognitionTrace"] = stage("trace", lambda: build_trace(raw_trace, annotation, plan, result["roomDecisions"],
                meta={"cx": cx, "cy": cy, "f": factor, "sourceSize": metadata.get("sourceSize"), "sourceToPrepared": metadata.get("sourceToPrepared")},
                prepared_shape=(prepared[1], prepared[0]), crop_shape=(y1-y0, x1-x0),
                reconstructed_count=None if result["houseModel"] is None else len(result["houseModel"]["rooms"])))
        except Exception as error:
            result["traceErrors"].append({"type": type(error).__name__, "message": str(error)})
        return result
    finally:
        result["timings"]["totalSeconds"] = time.perf_counter() - started
        result["resources"]["afterBytes"] = _peak_rss_bytes()
