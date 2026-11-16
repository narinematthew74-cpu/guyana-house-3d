"""Compare room-only research previews against complete saved-run references."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
from importlib import metadata
import json
from pathlib import Path
import platform
import re

from shapely.errors import ShapelyError

from . import coverage_isolation_metrics, coverage_room_recovery, coverage_room_reference, coverage_room_screening
from .coverage_review import ReviewError

SCHEMA = "ghai.local-room-evaluation/1"
REQUEST_SCHEMA = "ghai.local-room-evaluation-request/1"
FULL_ARMS = ("B", "C")
VARIANTS = ("baseline", "recovery", "screening", "combined")
MAX_CASES = 100
MAX_JSON_BYTES = 2 * 1024 * 1024
_INPUT_ERRORS = (OSError, TypeError, ValueError, KeyError, OverflowError, RecursionError, ShapelyError)
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


def _regular(path):
    path = Path(path)
    if not path.is_file():
        raise ReviewError("Expected an existing regular input file")
    return path


def _load_json(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ReviewError("Duplicate JSON key in local evaluation input")
            result[key] = value
        return result

    def reject_constant(token):
        raise ReviewError(f"Nonfinite JSON constant: {token}")

    with _regular(path).open("rb") as stream:
        raw = stream.read(MAX_JSON_BYTES + 1)
    if len(raw) > MAX_JSON_BYTES:
        raise ReviewError("Local evaluation input exceeds 2 MiB")
    return (json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject_constant),
            hashlib.sha256(raw).hexdigest())


def _versions():
    modules = (coverage_room_reference, coverage_isolation_metrics, coverage_room_recovery, coverage_room_screening)
    files = [Path(__file__), *(Path(module.__file__) for module in modules)]
    files.extend(Path(__file__).with_name(name) for name in ("coverage_room_exterior.py", "coverage_review.py"))
    files.append(Path(__file__).parents[1] / "benchmark" / "metrics.py")
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in files}


def _missing(reason, *, status="unavailable"):
    return {"status": status, "reason": reason, "metrics": None, "deltaFromBaseline": None,
            "change": {"splits": [], "screenedIds": [], "conflictedIds": []}}


def _observed(score, *, status="scored"):
    instances = score["instances"]
    if instances is None:
        return _missing(score.get("reason") or score["status"])
    return {"status": status, "reason": None, "metrics": {
                "matched": instances["matched"], "missed": len(instances["missedIds"]),
                "extra": len(instances["falsePositiveIds"]), "f1": instances["f1"],
                "predicted": instances["predicted"], "reference": instances["groundTruth"],
                "precision": instances["precision"], "recall": instances["recall"],
                "missedIds": instances["missedIds"], "extraIds": instances["falsePositiveIds"],
                "matches": instances["matches"], "roomOverlap": score["roomOverlap"],
            }, "deltaFromBaseline": None,
            "change": {"splits": [], "screenedIds": [], "conflictedIds": []}}


def _apply_preview(arm, splits, screened):
    """Create a room-only counterfactual without modifying the saved annotation."""
    annotation = arm["annotation"]
    objects = annotation["objects"]
    allocated = {obj["id"] for obj in objects}
    split_by_id = {proposal["parentId"]: proposal for proposal in splits}
    changed, details = [], []
    serial = 1
    for obj in objects:
        identity = obj["id"]
        if obj["label"] != "room" or (identity not in split_by_id and identity not in screened):
            changed.append(obj)
            continue
        if identity in screened:
            continue
        parts = []
        for part in split_by_id[identity]["parts"]:
            while f"preview-room-{serial}" in allocated:
                serial += 1
            part_id = f"preview-room-{serial}"
            serial += 1
            allocated.add(part_id)
            changed.append({**obj, "id": part_id, "geometry": part["geometry"]})
            parts.append({"id": part_id, "cropRoomId": part["cropRoomId"]})
        details.append({"parentId": identity, "parts": parts})
    return {**arm, "annotation": {**annotation, "objects": changed}}, details


def _preview(case, reference, name, arm, baseline, *, recovery=None, screening=None):
    if baseline["metrics"] is None:
        return _missing("baseline room evidence unavailable")
    for decision in (recovery, screening):
        if decision is not None and decision["status"] != "available":
            return _missing(decision["reason"], status=decision["status"])
    splits = recovery["proposals"] if recovery is not None else []
    screened = {key for key, row in screening["rooms"].items() if row["status"] == "screened"} if screening is not None else set()
    conflicts = screened & {proposal["parentId"] for proposal in splits}
    splits = [proposal for proposal in splits if proposal["parentId"] not in conflicts]
    screened -= conflicts
    if splits or screened:
        changed, splits_applied = _apply_preview(arm, splits, screened)
        _, scores = coverage_room_reference._score_room_arms(case, reference, {name: changed})
        row = _observed(scores[name])
    else:
        splits_applied = []
        row = {**baseline, "status": "unchanged", "reason": "no nonconflicting change proposed"}
    if row["metrics"] is not None:
        row["deltaFromBaseline"] = {
            key: row["metrics"][key] - baseline["metrics"][key]
            if row["metrics"][key] is not None and baseline["metrics"][key] is not None else None
            for key in ("matched", "missed", "extra", "f1")
        }
    row["change"] = {"splits": splits_applied, "screenedIds": sorted(screened), "conflictedIds": sorted(conflicts)}
    return row


def _decision(method, *args):
    try:
        return method(*args)
    except _INPUT_ERRORS as error:
        return {"status": "unavailable", "reason": str(error)}


def _paired_decisions(crop, target, pair_ready, notes, notes_error):
    unavailable = {"status": "unavailable", "reason": "paired baseline room evidence unavailable"}
    recovery = _decision(coverage_room_recovery.propose_pair, crop, target) if pair_ready else unavailable
    if notes_error:
        screening = {"status": "unavailable", "reason": notes_error}
    elif notes is None:
        screening = {"status": "not-requested", "reason": "no source-bound sheet annotations supplied"}
    elif pair_ready:
        screening = _decision(coverage_room_screening.screen_pair, crop, target, notes)
    else:
        screening = unavailable
    return recovery, screening


def evaluate_saved_rooms(report_path, reference_path, sheet_notes_path=None, *, synthetic_regression=False):
    """Score a single source/reference pair. Missing evidence is a retained row."""
    result = {"status": "blocked", "caseId": None, "familyId": None, "kind": None, "recordedKind": None,
              "evidence": {"reportSha256": None, "referenceSha256": None, "sourceSha256": None,
                           "protocolSha256": None, "sheetNotesSha256": None},
              "roomsTraced": None, "sheetNotesRequested": sheet_notes_path is not None,
              "arms": {"A": {"baseline": _missing("case evidence unavailable")},
                       **{name: {variant: _missing("case evidence unavailable") for variant in VARIANTS}
                          for name in FULL_ARMS}},
              "decisions": {}, "problems": []}
    try:
        if type(synthetic_regression) is not bool:
            raise ReviewError("synthetic_regression must be an explicit boolean")
        case, reference, saved, viewed, report_sha, reference_sha = coverage_room_reference._bound_room_reference(
            _regular(report_path), _regular(reference_path))
        result.update(caseId=case["caseId"], familyId=case["familyId"], recordedKind=viewed["kind"],
                      kind="synthetic-regression" if synthetic_regression else viewed["kind"])
        result["evidence"].update(reportSha256=report_sha, referenceSha256=reference_sha,
                                  sourceSha256=case["source"]["sha256"], protocolSha256=case["protocolSha256"])
        truth, scores = coverage_room_reference._score_room_arms(case, reference, saved["arms"])
        result["roomsTraced"] = truth["count"]
    except _INPUT_ERRORS as error:
        result["problems"].append(str(error))
        return result

    notes = notes_error = None
    if sheet_notes_path is not None:
        try:
            notes, result["evidence"]["sheetNotesSha256"] = _load_json(sheet_notes_path)
            if not isinstance(notes, dict):
                raise ReviewError("Sheet annotations must be a JSON object")
        except _INPUT_ERRORS as error:
            notes_error = str(error)

    baseline = {name: _observed(score) for name, score in scores.items()}
    result["arms"]["A"]["baseline"] = baseline["A"]
    for name in FULL_ARMS:
        target = saved["arms"].get(name, {})
        result["arms"][name]["baseline"] = baseline[name]
        pair_ready = baseline["A"]["metrics"] is not None and baseline[name]["metrics"] is not None
        recovery, screening = _paired_decisions(saved["arms"].get("A"), target, pair_ready, notes, notes_error)
        result["decisions"][name] = {"recovery": recovery, "screening": screening}
        requested = {"recovery": {"recovery": recovery}, "screening": {"screening": screening},
                     "combined": {"recovery": recovery, "screening": screening}}
        for variant, decisions in requested.items():
            try:
                if variant != "recovery" and sheet_notes_path is None:
                    row = _missing(screening["reason"], status="not-requested")
                else:
                    row = _preview(case, reference, name, target, baseline[name], **decisions)
            except _INPUT_ERRORS as error:
                row = _missing(str(error))
            result["arms"][name][variant] = row

    for name, variants in result["arms"].items():
        for variant, row in variants.items():
            if row["status"] == "unavailable":
                result["problems"].append(f"Arm {name} {variant}: {row['reason']}")
    if any(row["metrics"] is not None for row in baseline.values()):
        result["status"] = "partial" if result["problems"] else "completed"
    return result


def _request(path):
    batch = Path(path).resolve()
    payload, digest = _load_json(batch)
    if not isinstance(payload, dict) or set(payload) != {"schema", "cases"} or payload["schema"] != REQUEST_SCHEMA:
        raise ReviewError(f"Expected {REQUEST_SCHEMA} with a cases list")
    cases = payload["cases"]
    if not isinstance(cases, list) or not 1 <= len(cases) <= MAX_CASES:
        raise ReviewError(f"Batch must select between 1 and {MAX_CASES} saved run/reference pairs")
    paths = ("report", "reference", "sheetNotes")
    requests, identities = [], set()
    for row in cases:
        if not isinstance(row, dict) or set(row) != {"id", *paths, "syntheticRegression"}:
            raise ReviewError("Each request needs id, report, reference, sheetNotes and syntheticRegression")
        key = row["id"]
        if not isinstance(key, str) or not _ID.fullmatch(key) or key in identities:
            raise ReviewError("Request id must be a unique safe identifier")
        if type(row["syntheticRegression"]) is not bool:
            raise ReviewError("syntheticRegression must be an explicit boolean")
        for field in paths:
            value = row[field]
            if value is None and field == "sheetNotes":
                continue
            if not isinstance(value, str) or not value.strip() or len(value) > 4096 or "\x00" in value:
                raise ReviewError(f"{field} must identify an explicit local file")
        identities.add(key)
        requests.append((key, batch.parent / row["report"], batch.parent / row["reference"],
                         None if row["sheetNotes"] is None else batch.parent / row["sheetNotes"], row["syntheticRegression"]))
    return requests, digest


def _evaluate_request(requests, request_sha=None):
    rows, appearances, families = [], {}, {}
    for request_id, report, reference, notes, synthetic in requests:
        row = evaluate_saved_rooms(report, reference, notes, synthetic_regression=synthetic)
        source = row["evidence"]["sourceSha256"]
        repeat = appearances.setdefault(source, request_id) if source is not None else None
        row.update(requestId=request_id, repeatedSourceOf=None if repeat == request_id else repeat)
        rows.append(row)
        if row["familyId"] is not None:
            families.setdefault(row["familyId"], []).append(request_id)
    statuses = Counter(row["status"] for row in rows)
    status = "completed" if statuses["completed"] == len(rows) else "blocked" if statuses["blocked"] == len(rows) else "partial"
    runtime = {"python": platform.python_version(), **{name: metadata.version(name) for name in ("numpy", "shapely", "pydantic")}}
    return {"schema": SCHEMA, "status": status, "researchOnly": True, "realWorldAccuracyClaim": False,
            "matchIoUThreshold": .5, "requestSha256": request_sha, "codeSha256": _versions(),
            "runtimeVersions": runtime,
            "cases": rows, "summary": {"requestedCases": len(rows), "caseStatuses": dict(statuses),
                                         "observedFamilies": families, "distinctSourceHashes": len(appearances)},
            "scope": "Per-case research previews of saved room extraction in prepared-sheet pixels, scored against "
                     "human-declared complete source references."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--report", help="Raw saved local coverage report")
    selection.add_argument("--batch", help="JSON list of explicit local report/reference pairs")
    parser.add_argument("--reference", help="Complete human room reference JSON")
    parser.add_argument("--sheet-notes", help="Optional source-bound authored sheet notes JSON")
    parser.add_argument("--synthetic-regression", action="store_true", help="Record the known synthetic origin while retaining the saved kind")
    parser.add_argument("--out", required=True, type=Path, help="New local evaluation JSON path")
    args = parser.parse_args(argv)
    if args.report and not args.reference:
        parser.error("--report requires --reference")
    if args.batch and (args.reference or args.sheet_notes or args.synthetic_regression):
        parser.error("Supply per-case inputs and synthetic status inside --batch")
    try:
        if args.out.exists():
            raise ReviewError("Evaluation output must be a new file")
        if args.batch:
            requests, request_sha = _request(args.batch)
        else:
            requests = [("single", args.report, args.reference, args.sheet_notes, args.synthetic_regression)]
            request_sha = None
        result = _evaluate_request(requests, request_sha)
        payload = json.dumps(result, indent=2, allow_nan=False) + "\n"
        with args.out.open("x", encoding="utf-8") as stream:
            stream.write(payload)
    except _INPUT_ERRORS as error:
        print(f"Room evaluation blocked: {error}")
        return 2
    for case in result["cases"]:
        print(f"{case['requestId']} ({case['caseId'] or 'unknown case'}) {case['status']}")
        for name, variants in case["arms"].items():
            for variant, row in variants.items():
                metrics = row["metrics"]
                if metrics is None:
                    print(f"  {name} {variant}: {row['status']} ({row['reason']})")
                else:
                    f1 = "unavailable" if metrics["f1"] is None else f"{metrics['f1']:.3f}"
                    print(f"  {name} {variant} ({row['status']}): matched {metrics['matched']}, missed {metrics['missed']}, extra {metrics['extra']}, F1 {f1}")
    print(f"Room evaluation written to {args.out}")
    return 0 if result["status"] == "completed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
