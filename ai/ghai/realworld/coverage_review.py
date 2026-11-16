"""Create a bounded, self-contained offline review of saved coverage evidence.

Only selected geometry/diagnostic fields enter the HTML. Source rasters,
structured asset/cache/model path fields and the original report are omitted.
Local free-text warnings/errors may retain private paths or details. Portable
bundles apply a separate sanitization policy. Derived geometry is not anonymous.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
from pathlib import Path
import re

REPORT_SCHEMA = "ghai.coverage-isolation-report/1"
MAX_REPORT_BYTES = 32 * 1024 * 1024
MAX_CASES = 256
MAX_OBJECTS_PER_ARM = 10_000
MAX_TOTAL_POINTS = 250_000
MAX_DIMENSION = 12_000_000
ARMS = ("A", "B", "C", "oracle")
CLASSES = ("room", "wall", "door", "window")
ASSETS = Path(__file__).with_name("coverage_review_assets")


class ReviewError(ValueError):
    pass


def _text(value, name, *, maximum=4096, default=None):
    if value is None and default is not None:
        return default
    if not isinstance(value, str) or not value or len(value) > maximum:
        raise ReviewError(f"Invalid {name}")
    return value


def _count(value, name):
    if type(value) is not int or not 0 <= value <= 1_000_000_000:
        raise ReviewError(f"Invalid {name}")
    return value


def _strings(value, name):
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 10_000:
        raise ReviewError(f"Invalid {name}")
    return [_text(item, name, maximum=16_384) for item in value]


def _size(value, name):
    if value is None:
        return None
    if not isinstance(value, list) or len(value) != 2 or any(type(n) is not int or not 0 < n <= MAX_DIMENSION for n in value):
        raise ReviewError(f"Invalid {name}")
    return list(value)


def _finite_json(value, depth=0, budget=None):
    if budget is None:
        budget = [1_000_000]
    budget[0] -= 1
    if budget[0] < 0 or depth > 40:
        raise ReviewError("Report structure exceeds the review limit")
    if isinstance(value, float) and not math.isfinite(value):
        raise ReviewError("Nonfinite report number")
    if isinstance(value, str) and len(value) > 131_072:
        raise ReviewError("Report text exceeds the review limit")
    if isinstance(value, (list, dict)):
        for item in value.values() if isinstance(value, dict) else value:
            _finite_json(item, depth+1, budget)


def _matrix(value):
    if value is None:
        return None
    if not isinstance(value, list) or len(value) != 3 or any(not isinstance(row, list) or len(row) != 3 or any(type(n) not in (int, float) or not math.isfinite(n) for n in row) for row in value):
        raise ReviewError("Invalid source-to-prepared matrix")
    a, b, c = value
    determinant = a[0]*(b[1]*c[2]-b[2]*c[1])-a[1]*(b[0]*c[2]-b[2]*c[0])+a[2]*(b[0]*c[1]-b[1]*c[0])
    if not math.isfinite(determinant) or determinant == 0:
        raise ReviewError("Singular source-to-prepared matrix")
    return value


def _registration(matrix, prepared):
    if matrix is None or prepared is None:
        return
    a, b, c = matrix
    determinant = a[0]*(b[1]*c[2]-b[2]*c[1])-a[1]*(b[0]*c[2]-b[2]*c[0])+a[2]*(b[0]*c[1]-b[1]*c[0])
    inverse = [[b[1]*c[2]-b[2]*c[1], a[2]*c[1]-a[1]*c[2], a[1]*b[2]-a[2]*b[1]],
               [b[2]*c[0]-b[0]*c[2], a[0]*c[2]-a[2]*c[0], a[2]*b[0]-a[0]*b[2]],
               [b[0]*c[1]-b[1]*c[0], a[1]*c[0]-a[0]*c[1], a[0]*b[1]-a[1]*b[0]]]
    inverse = [[number/determinant for number in row] for row in inverse]
    corners = [[0, 0], [prepared[0], 0], prepared, [0, prepared[1]]]
    denominators = [inverse[2][0]*x+inverse[2][1]*y+inverse[2][2] for x, y in corners]
    if any(not math.isfinite(n) or abs(n) < 1e-12 for n in denominators) or min(denominators) < 0 < max(denominators):
        raise ReviewError("Source registration crosses a projection horizon inside the prepared frame")
    for (x, y), z in zip(corners, denominators):
        mapped = [(row[0]*x+row[1]*y+row[2])/z for row in inverse[:2]]
        if any(not math.isfinite(n) or abs(n) > MAX_DIMENSION for n in mapped):
            raise ReviewError("Unbounded source registration projection")


def _geometry(value, size, budget, *, maximum=1000):
    if not isinstance(value, dict) or value.get("type") not in ("polygon", "polyline", "box", "points"):
        raise ReviewError("Unsupported saved geometry")
    kind, points = value["type"], value.get("points")
    minimum = 3 if kind == "polygon" else 1 if kind == "points" else 2
    if not isinstance(points, list) or not minimum <= len(points) <= maximum or (kind == "box" and len(points) != 2):
        raise ReviewError("Invalid saved geometry point count")
    budget[0] += len(points)
    if budget[0] > MAX_TOTAL_POINTS:
        raise ReviewError("Saved geometry exceeds the total point limit")
    for point in points:
        if not isinstance(point, list) or len(point) != 2 or any(type(n) not in (int, float) or abs(n) > MAX_DIMENSION or not math.isfinite(n) for n in point):
            raise ReviewError("Invalid or unbounded saved geometry coordinates")
        if size and not (0 <= point[0] <= size[0] and 0 <= point[1] <= size[1]):
            raise ReviewError("Saved geometry lies outside its declared drawing frame")
    if kind == "box" and (points[1][0] <= points[0][0] or points[1][1] <= points[0][1]):
        raise ReviewError("Invalid saved geometry box")
    return {"type": kind, "points": points}


def _trace(value, prepared, budget):
    if value is None:
        return None
    if not isinstance(value, dict) or value.get("schemaVersion") != "ghai.recognition-trace/1" or value.get("coordinateFrame") != "prepared-sheet-pixels" or value.get("sourceCoordinateFrame") != "exif-oriented-source-pixels":
        raise ReviewError("Invalid recognition trace schema/frame")
    if len(json.dumps(value, allow_nan=False).encode("utf-8")) > 128*1024:
        raise ReviewError("Recognition trace exceeds its byte limit")
    size = _size(value.get("preparedSize"), "trace prepared size")
    if not size or (prepared and size != prepared):
        raise ReviewError("Recognition trace does not match the prepared drawing")
    bounds = value.get("processedBounds")
    if not isinstance(bounds, list) or len(bounds) != 4 or any(type(n) not in (int, float) or not math.isfinite(n) for n in bounds) or not (0 <= bounds[0] < bounds[2] <= size[0] and 0 <= bounds[1] < bounds[3] <= size[1]):
        raise ReviewError("Invalid processed drawing region")
    counts = value.get("counts")
    names = ("rawComponents", "afterMorphology", "afterClosure", "extracted", "normalized", "reconstructed")
    if not isinstance(counts, dict) or set(counts) != set(names):
        raise ReviewError("Invalid diagnostic stage counts")
    for name in names:
        if name == "extracted" and counts[name] is None:
            raise ReviewError("Extracted count must be explicit")
        if counts[name] is not None:
            _count(counts[name], name)
    candidates = value.get("candidates")
    if not isinstance(candidates, list) or len(candidates) > 128:
        raise ReviewError("Invalid diagnostic candidate limit")
    result, ids = [], set()
    for candidate in candidates:
        if not isinstance(candidate, dict):
            raise ReviewError("Invalid diagnostic candidate")
        identity = _text(candidate.get("id"), "candidate ID", maximum=256)
        if identity in ids:
            raise ReviewError("Duplicate diagnostic candidate ID")
        ids.add(identity)
        if candidate.get("status") not in ("retained", "excluded", "unresolved") or candidate.get("stage") not in ("morphology", "closure", "extraction", "normalization", "reconstruction") or candidate.get("geometryBasis") not in ("extracted-polygon", "component-envelope"):
            raise ReviewError("Invalid diagnostic candidate outcome")
        if not isinstance(candidate.get("geometry"), dict) or candidate["geometry"].get("type") != "polygon":
            raise ReviewError("Diagnostic candidates require recorded polygons/envelopes")
        result.append({"id": identity, "status": candidate["status"], "stage": candidate["stage"],
                       "reason": _text(candidate.get("reason"), "candidate reason", maximum=500),
                       "geometryBasis": candidate["geometryBasis"], "geometry": _geometry(candidate.get("geometry"), size, budget, maximum=96)})
    source_size = _size(value.get("sourceSize"), "trace source size")
    polygon = value.get("processedSourcePolygon")
    if polygon is not None:
        if source_size is None:
            raise ReviewError("Source coverage needs a declared source frame")
        polygon = _geometry({"type": "polygon", "points": polygon}, source_size, budget, maximum=8)["points"]
    fraction = value.get("sourceAreaFraction")
    if fraction is not None and (source_size is None or type(fraction) not in (int, float) or not 0 <= fraction <= 1):
        raise ReviewError("Invalid source spatial coverage fraction")
    if not isinstance(value.get("notes"), list) or len(value["notes"]) > 32:
        raise ReviewError("Invalid processing notes")
    for note in value["notes"]:
        _text(note, "processing note", maximum=500)
    return {"preparedSize": size, "sourceSize": source_size, "sourceToPrepared": _matrix(value.get("sourceToPrepared")),
            "processedBounds": bounds, "processedSourcePolygon": polygon, "sourceAreaFraction": fraction,
            "counts": counts, "candidates": result, "omittedCandidates": _count(value.get("omittedCandidates"), "omitted candidates"),
            "notes": _strings(value.get("notes"), "processing note")}


def _view_arm(value, name, budget, case_id, allow_review_aliases):
    if not isinstance(value, dict):
        raise ReviewError("Invalid saved arm")
    provenance = value.get("provenance")
    if provenance is None:
        provenance = {}
    if not isinstance(provenance, dict):
        raise ReviewError("Invalid arm frame provenance")
    for record in (value, provenance):
        if record.get("arm", name) != name or record.get("caseId", case_id) != case_id:
            raise ReviewError("Saved arm/case identity mismatch")
    if provenance.get("coordinateFrame", "prepared-sheet-pixels") != "prepared-sheet-pixels":
        raise ReviewError("Saved annotation must declare prepared-sheet coordinates")
    source_hash, source_key = provenance.get("sourceSha256"), provenance.get("reviewSourceId")
    if source_key is not None and (not isinstance(source_key, str) or not re.fullmatch(r"source-[a-f0-9]{64}", source_key)):
        raise ReviewError("Invalid opaque review source identity")
    if source_hash is not None:
        if not isinstance(source_hash, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", source_hash):
            raise ReviewError("Invalid declared source identity")
        derived_key = "source-" + hashlib.sha256(source_hash.lower().encode("ascii")).hexdigest()
        if source_key is not None and source_key != derived_key:
            raise ReviewError("Conflicting source identities")
        source_key = derived_key
    elif not allow_review_aliases:
        # An arbitrary raw alias is not evidence of a common source. Only the
        # explicit sanitized-review policy can carry a hash-derived alias alone.
        source_key = None
    annotation = value.get("annotation")
    prepared = _size(provenance.get("preparedSize"), "prepared size")
    objects = []
    if annotation is not None:
        if not isinstance(annotation, dict) or not isinstance(annotation.get("image"), dict):
            raise ReviewError("Invalid saved annotation")
        image = annotation["image"]
        size = _size([image.get("width"), image.get("height")], "annotation image size")
        if prepared and prepared != size:
            raise ReviewError("Annotation and prepared frame sizes disagree")
        prepared = size
        records = annotation.get("objects")
        if not isinstance(records, list) or len(records) > MAX_OBJECTS_PER_ARM:
            raise ReviewError("Annotation object limit exceeded")
        for obj in records:
            if not isinstance(obj, dict):
                raise ReviewError("Invalid saved annotation object")
            objects.append({"id": _text(obj.get("id"), "object ID", maximum=256),
                            "label": _text(obj.get("label"), "object class", maximum=128),
                            "geometry": _geometry(obj.get("geometry"), prepared, budget)})
    trace = _trace(value.get("recognitionTrace"), prepared, budget)
    if prepared is None and trace:
        prepared = trace["preparedSize"]
    source_size = _size(provenance.get("sourceSize"), "source size") or (trace or {}).get("sourceSize")
    transform = _matrix(provenance.get("sourceToPrepared")) or (trace or {}).get("sourceToPrepared")
    if trace and trace["sourceSize"] and source_size != trace["sourceSize"]:
        raise ReviewError("Trace and arm source frames disagree")
    if trace and trace["sourceToPrepared"] and transform and any(not math.isclose(a, b, rel_tol=0, abs_tol=1e-9) for row_a, row_b in zip(transform, trace["sourceToPrepared"]) for a, b in zip(row_a, row_b)):
        raise ReviewError("Trace and arm source registrations disagree")
    if transform and not source_size:
        raise ReviewError("Source registration needs source dimensions")
    _registration(transform, prepared)
    scale = value.get("metresPerPreparedPixel")
    if scale is not None and (type(scale) not in (int, float) or not math.isfinite(scale) or scale <= 0):
        raise ReviewError("Invalid saved prepared-sheet scale")
    failures = value.get("failures")
    if failures is None:
        failures = []
    if not isinstance(failures, list) or len(failures) > 10_000:
        raise ReviewError("Invalid failure ledger")
    failure_text = []
    for entry in failures:
        if not isinstance(entry, dict):
            raise ReviewError("Invalid saved failure")
        text = ": ".join(_text(entry[key], f"failure {key}", maximum=16_384) for key in ("stage", "type", "message") if entry.get(key) is not None)
        if text:
            failure_text.append(text)
    return {"name": name, "status": _text(value.get("status"), "arm status", maximum=128), "preparedSize": prepared,
            "sourceSize": source_size, "sourceToPrepared": transform, "sourceKey": source_key, "objects": objects, "trace": trace,
            "scale": scale, "failures": failure_text, "conversionErrors": _strings(value.get("conversionErrors"), "conversion error"),
            "conversionErrorCount": _count(value.get("conversionErrorCount", len(value.get("conversionErrors") or [])), "conversion error count"),
            "warnings": _strings(value.get("warnings"), "arm warning"),
            "warningCount": _count(value.get("warningCount", len(value.get("warnings") or [])), "warning count")}


def _source_attachment(arms, views):
    registered = [name for name, arm in views.items() if arm["sourceToPrepared"]]
    if not registered:
        return None
    first = views[registered[0]]
    width, height = first["sourceSize"]
    if width * height > 12_000_000:
        return None
    for name in registered:
        provenance = arms[name].get("provenance") or {}
        if (provenance.get("sourceHashKind") != "original-file" or not provenance.get("sourceSha256")
                or views[name]["sourceKey"] != first["sourceKey"] or views[name]["sourceSize"] != first["sourceSize"]):
            return None
    return {"key": first["sourceKey"], "size": [width, height]}


def _room_trace_target(report, case_id, attachment):
    intake = report.get("intake")
    if report.get("mode") not in ("model", "cache") or not isinstance(intake, dict):
        return None
    cases = intake.get("cases")
    if not isinstance(cases, list):
        return None
    hits = [case for case in cases if isinstance(case, dict) and case.get("caseId") == case_id]
    if len(hits) != 1:
        return None
    case = hits[0]
    source = case.get("source")
    digest = source.get("sha256") if isinstance(source, dict) else None
    if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
        return None
    if "source-" + hashlib.sha256(digest.encode("ascii")).hexdigest() != attachment["key"]:
        return None
    permissions = case.get("permissions")
    if not isinstance(permissions, dict) or permissions.get("evaluation") != "granted":
        return None
    if not isinstance(case.get("sheetId"), str) or not case["sheetId"] or len(case["sheetId"]) > 256:
        return None
    return case


def review_payload(report):
    """Validate bounded input and project only fields needed for offline inspection."""
    _finite_json(report)
    if not isinstance(report, dict) or report.get("schemaVersion") != REPORT_SCHEMA or report.get("researchOnly") is not True or report.get("trainingAllowed", False) is not False or report.get("productionChangesAllowed", False) is not False:
        raise ReviewError("Unsupported or non-research coverage report")
    cases = report.get("cases")
    if not isinstance(cases, list) or len(cases) > MAX_CASES:
        raise ReviewError("Invalid coverage case limit")
    policy = report.get("reviewPolicy")
    allow_review_aliases = isinstance(policy, dict) and policy.get("name") == "GEOMETRY-ONLY REVIEW" and policy.get("privateDerivedGeometry") is True and policy.get("anonymous") is False and all(policy.get(key) is False for key in ("sourceRastersIncluded", "rawFilesIncluded", "freeTextIncluded"))
    result, ids, budget = [], set(), [0]
    for case in cases:
        if not isinstance(case, dict):
            raise ReviewError("Invalid coverage case")
        identity = _text(case.get("caseId"), "case ID", maximum=256)
        if identity in ids:
            raise ReviewError("Duplicate coverage case ID")
        ids.add(identity)
        arms = case.get("arms")
        if arms is None:
            arms = {}
        if not isinstance(arms, dict) or any(name not in ARMS for name in arms):
            raise ReviewError("Unsupported coverage arm")
        metrics = case.get("metrics")
        if metrics is not None and not isinstance(metrics, dict):
            raise ReviewError("Invalid case metrics record")
        references = (metrics or {}).get("reference")
        if references is not None and not isinstance(references, dict):
            raise ReviewError("Invalid reference eligibility record")
        references = references or {}
        truth = {}
        for label in CLASSES:
            fact = references.get(label)
            if fact is None:
                fact = {}
            if not isinstance(fact, dict):
                raise ReviewError("Invalid truth eligibility record")
            if any(key in fact and type(fact[key]) is not bool for key in ("eligible", "declaredComplete")):
                raise ReviewError("Truth eligibility flags must be explicit booleans")
            count = fact.get("count")
            truth[label] = {"eligible": fact.get("eligible") is True, "declaredComplete": fact.get("declaredComplete") is True,
                            "status": _text(fact.get("status"), "truth status", maximum=256, default="unknown"),
                            "count": None if count is None else _count(count, "truth count")}
        views = {name: _view_arm(arms[name], name, budget, identity, allow_review_aliases) for name in ARMS if name in arms}
        result.append({"caseId": identity, "familyId": _text(case.get("familyId"), "family ID", maximum=256, default="Unavailable"),
                       "kind": _text(case.get("kind"), "case kind", maximum=128, default="unspecified"),
                       "status": _text(case.get("status"), "case status", maximum=128),
                       "problems": _strings(case.get("problems"), "case problem"),
                       "problemCount": _count(case.get("problemCount", len(case.get("problems") or [])), "case problem count"),
                       "truth": truth, "arms": views})
        attachment = None if allow_review_aliases else _source_attachment(arms, views)
        if attachment:
            result[-1]["sourceAttachment"] = attachment
            for name, arm in views.items():
                arm["annotationRecorded"] = arms[name].get("annotation") is not None
            target = _room_trace_target(report, identity, attachment)
            if target:
                from ..taxonomy import CURRENT_VERSION
                result[-1]["roomTrace"] = {"documentId": target["sheetId"], "taxonomyVersion": CURRENT_VERSION}
    return {"schemaVersion": "ghai.coverage-offline-review/1", "status": _text(report.get("status"), "report status", maximum=128),
            "mode": _text(report.get("mode"), "report mode", maximum=128, default="unspecified"),
            "problems": _strings(report.get("problems"), "report problem"),
            "problemCount": _count(report.get("problemCount", len(report.get("problems") or [])), "report problem count"), "cases": result,
            "sourceRastersIncluded": False, "geometryOnly": True}


def _read_report(path):
    path = Path(path)
    with path.open("rb") as stream:
        raw = stream.read(MAX_REPORT_BYTES+1)
    if len(raw) > MAX_REPORT_BYTES:
        raise ReviewError("Coverage report exceeds 32 MiB review limit")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ReviewError("Duplicate JSON key in coverage report")
            result[key] = value
        return result
    def invalid(value):
        raise ReviewError("Nonfinite JSON constant: " + value)
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid), hashlib.sha256(raw).hexdigest()
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ReviewError("Unreadable or excessively nested coverage report") from error


def _render(payload):
    css = (ASSETS / "review.css").read_text(encoding="utf-8")
    script = (ASSETS / "review.js").read_text(encoding="utf-8")
    # Portable v1 bundles verify the exact geometry-only renderer bytes.
    # Insert these layers only when the raw report has a verifiable original.
    attach = any(case.get("sourceAttachment") for case in payload["cases"])
    sources = {"SOURCE_REVIEW": "", "SOURCE_CANVAS": "", "SOURCE_ARM": "", "SOURCE_STATUS": "", "SOURCE_PANELS": "",
               "SOURCE_ROOM_SUPPORT": "", "SOURCE_SCREEN_FILTER": ""}
    controls = ""
    if attach:
        css += (ASSETS / "source.css").read_text(encoding="utf-8")
        controls = (ASSETS / "source.html").read_text(encoding="utf-8")
        sources = {
            "SOURCE_REVIEW": "\n".join((ASSETS / asset).read_text(encoding="utf-8")
                                       for asset in ("source.js", "room.js", "room_support.js", "room_recovery.js", "room_screening.js")),
            "SOURCE_CANVAS": "decorateSourceCanvas(svg,f);",
            "SOURCE_ARM": "appendDetectionSummary(body,arm);appendRoomSupportSummary(body,arm);appendRoomRecoverySummary(body,arm);appendSheetScreeningSummary(body,arm);",
            "SOURCE_STATUS": "renderSourceControls();renderRoomSupportControls();renderRoomRecoveryControls();renderSheetScreeningControls();if(renderRoomControls()){renderPanels();return;}",
            "SOURCE_PANELS": "if(renderReferencePanel(target))return;",
            "SOURCE_ROOM_SUPPORT": "drawRoomSupport(svg,arm,matrix);drawRoomRecovery(svg,arm,matrix);",
            "SOURCE_SCREEN_FILTER": "&&(object.label!=='room'||!roomScreened(arm,object.id))",
        }
    script = re.sub(r"/\*__(SOURCE_[A-Z_]+)__\*/", lambda match: sources[match.group(1)], script)
    encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    for character, escape in (("&", "\\u0026"), ("<", "\\u003c"), (">", "\\u003e"), ("\u2028", "\\u2028"), ("\u2029", "\\u2029")):
        encoded = encoded.replace(character, escape)
    digest = lambda text: base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode("ascii")
    template = (ASSETS / "review.html").read_text(encoding="utf-8")
    img_src = "blob:" if attach else "'none'"
    substitutions = {"STYLE_HASH": digest(css), "SCRIPT_HASH": digest(script), "IMG_SRC": img_src, "REVIEW_CSS": css,
                     "REVIEW_DATA": encoded, "REVIEW_JS": script, "SOURCE_CONTROLS": controls}
    # One substitution pass: user text resembling a template token stays data.
    return re.sub(r"__(STYLE_HASH|SCRIPT_HASH|IMG_SRC|REVIEW_CSS|REVIEW_DATA|REVIEW_JS|SOURCE_CONTROLS)__",
                  lambda match: substitutions[match.group(1)], template)


def render_review(report: dict) -> str:
    """Deterministic HTML from a report mapping; independent of local paths/time."""
    return _render(review_payload(report))


def generate_review(report_path, out_html, *, room_support=False, room_recovery=False, sheet_notes_path=None) -> dict:
    """Create one immutable self-contained HTML file; retain blocked/partial cases."""
    report, _ = _read_report(report_path)
    payload = review_payload(report)
    if room_support:
        from .coverage_room_exterior import analyze_arm

        annotated = 0
        for case, raw in zip(payload["cases"], report["cases"]):
            if not case.get("sourceAttachment"):
                continue
            for name, view in case["arms"].items():
                view["roomSupport"] = analyze_arm(raw["arms"][name])
                annotated += 1
        if not annotated:
            raise ReviewError("Room support review requires a raw saved run with verified source registration")
    if room_recovery:
        from .coverage_room_recovery import propose_pair

        compared = 0
        for case, raw in zip(payload["cases"], report["cases"]):
            if not case.get("sourceAttachment") or "A" not in raw["arms"]:
                continue
            for name in ("B", "C"):
                if name in case["arms"]:
                    case["arms"][name]["roomRecovery"] = propose_pair(raw["arms"]["A"], raw["arms"][name])
                    compared += 1
        if not compared:
            raise ReviewError("Room split review requires verified registration for a saved crop and a whole-sheet or tiled result")
    if sheet_notes_path is not None:
        from .coverage_room_screening import screen_pair

        notes, _ = _read_report(sheet_notes_path)
        if not isinstance(notes, dict):
            raise ReviewError("Sheet annotations must be a JSON object")
        compared = 0
        for case, raw in zip(payload["cases"], report["cases"]):
            crop = raw["arms"].get("A")
            if not case.get("sourceAttachment") or not crop or (crop.get("provenance") or {}).get("sourceSha256") != notes.get("sourceSha256"):
                continue
            for name in ("B", "C"):
                if name in case["arms"]:
                    case["arms"][name]["sheetScreening"] = screen_pair(crop, raw["arms"][name], notes)
                    compared += 1
        if not compared:
            raise ReviewError("Sheet annotations do not match a saved comparison with verified registration")
    html = _render(payload)
    output = Path(out_html)
    with output.open("xb") as stream:
        stream.write(html.encode("utf-8"))
    return {"path": str(output), "sha256": hashlib.sha256(html.encode("utf-8")).hexdigest(),
            "caseCount": len(payload["cases"]), "armCount": sum(len(case["arms"]) for case in payload["cases"]),
            "sourceRastersIncluded": False, "geometryOnly": True}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--room-support", action="store_true", help="Add local research flags based on saved wall and room geometry")
    parser.add_argument("--room-recovery", action="store_true", help="Show proposed room partitions from paired saved wall evidence")
    parser.add_argument("--sheet-notes", help="Apply source-bound authored sheet annotations in a local room preview")
    args = parser.parse_args(argv)
    try:
        receipt = generate_review(args.report, args.out, room_support=args.room_support,
                                  room_recovery=args.room_recovery, sheet_notes_path=args.sheet_notes)
    except (OSError, ReviewError) as error:
        print(json.dumps({"status": "blocked", "error": str(error)}))
        return 2
    print(json.dumps({"status": "created", **receipt}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
