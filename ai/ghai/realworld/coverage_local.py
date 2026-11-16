"""Read-only local inspection and an explicit research-evaluation launcher.

No arguments inspect the current repository and write a fresh local receipt.
This module imports no neural/geometry runtime until an authorized run is ready.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
from importlib import metadata, util
import json
from pathlib import Path
import platform
import re
import sys
import uuid

SCHEMA = "ghai.coverage-local-inspection/1"
DEFAULT_REPO = Path(__file__).resolve().parents[3]
PROTOCOL_RELATIVE = Path("ai/experiments/coverage-isolation-v1/protocol.json")
MAX_JSON_BYTES = 4 * 1024 * 1024
MAX_CHECKPOINT_BYTES = 4 * 1024 * 1024 * 1024
MAX_PROTECTED_FILES = 256
_HASH = re.compile(r"^[a-fA-F0-9]{64}$")
_RUN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _json_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _json_file(path, *, maximum_bytes=MAX_JSON_BYTES):
    path = Path(path)
    if not path.is_file():
        raise ValueError("JSON metadata must be a regular file")
    if path.stat().st_size > maximum_bytes:
        raise ValueError("JSON metadata exceeds the bounded local-inspection size")
    def unique(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"Duplicate metadata key: {key}")
            result[key] = value
        return result
    def invalid(value):
        raise ValueError(f"Nonfinite JSON value: {value}")
    result = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique, parse_constant=invalid)
    if not isinstance(result, dict):
        raise ValueError("Metadata must be a JSON object")
    return result


def _inside(path, root):
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except (ValueError, OSError, RuntimeError):
        return False


def _state(path, *, boundary=None):
    path = Path(path)
    result = {"path":str(path), "exists":path.exists(), "sha256":None, "sizeBytes":None}
    if boundary is not None and not _inside(path, boundary):
        result["error"] = "Known input path escaped its declared directory"
    elif result["exists"]:
        if not path.is_file():
            result["error"] = "Protected input is not a regular file"
        elif path.stat().st_size > MAX_CHECKPOINT_BYTES:
            result["error"] = "Protected input exceeds the explicit 4 GiB per-file bound"
        else:
            result.update(sha256=_sha256(path), sizeBytes=path.stat().st_size)
    return result


def dependency_probe():
    """Distribution metadata/module discovery only; no import or model load."""
    result = {}
    for name, module, distributions in (
        ("numpy","numpy",("numpy",)), ("opencv","cv2",("opencv-python-headless","opencv-python")),
        ("pillow","PIL",("Pillow",)), ("shapely","shapely",("shapely",)),
        ("pydantic","pydantic",("pydantic",)), ("torch","torch",("torch",))):
        version = None
        for distribution in distributions:
            try:
                version = metadata.version(distribution)
                break
            except metadata.PackageNotFoundError:
                pass
        try:
            discoverable = util.find_spec(module) is not None
        except (ImportError, ValueError, AttributeError):
            discoverable = False
        result[name] = {"version":version, "moduleDiscoverable":discoverable, "importExecuted":False}
    return result


def _model(repo, protocol, checkpoint, checkpoint_sha256, watch_paths=None):
    runs = repo / "ai/runs"
    pin_path = runs / "active-model.json"
    result = {"selectionSource":"explicit-checkpoint" if checkpoint is not None else "existing-pin",
              "checkpointContentsInspected":False, "modelLoaded":False, "directory":None}
    if (checkpoint is None) != (checkpoint_sha256 is None):
        raise ValueError("Provide both --checkpoint DIRECTORY and --checkpoint-sha256 SHA256")
    if checkpoint is None:
        if not _inside(runs, repo) or not _inside(pin_path, runs):
            raise ValueError("Pinned model path escaped the specified repository runs directory")
        if not pin_path.is_file():
            raise ValueError("No existing ai/runs/active-model.json pin; no run was automatically selected")
        pin = _json_file(pin_path)
        run_id, expected = pin.get("runId"), pin.get("sha256")
        if not isinstance(run_id, str) or not _RUN.fullmatch(run_id):
            raise ValueError("Pinned runId must name one safe child of ai/runs")
        directory = runs / run_id
        if not _inside(directory, runs) or directory.resolve().parent != runs.resolve():
            raise ValueError("Pinned run directory escaped ai/runs")
    else:
        directory, expected = Path(checkpoint).resolve(), checkpoint_sha256
        run_id = None
    if not isinstance(expected, str) or not _HASH.fullmatch(expected):
        raise ValueError("Explicit/pinned checkpoint SHA-256 must contain 64 hexadecimal characters")
    model_path, record_path = directory / "model.pt", directory / "run.json"
    for path in (model_path, record_path):
        if not _inside(path, directory) or not path.is_file():
            raise ValueError(f"Required bounded checkpoint metadata/file is missing or escaped: {path.name}")
    if watch_paths is not None:
        watch_paths.extend((path,directory) for path in (model_path,record_path))
    if model_path.stat().st_size > MAX_CHECKPOINT_BYTES:
        raise ValueError("Checkpoint exceeds the explicit 4 GiB local hash bound")
    actual = _sha256(model_path)
    if actual != expected.lower():
        raise ValueError("Selected/explicit checkpoint hash mismatch; no model was loaded")
    record = _json_file(record_path)
    if record.get("schema", "ghx.training-run/1") != "ghx.training-run/1":
        raise ValueError("Run metadata has an unsupported schema")
    if record.get("status") not in ("trained","evaluated"):
        raise ValueError("Selected/explicit run is incomplete; trained or evaluated status is required")
    if not isinstance(record.get("runId"), str) or not _RUN.fullmatch(record["runId"]):
        raise ValueError("Run metadata requires a safe explicit runId")
    if run_id is not None and record["runId"] != run_id:
        raise ValueError("Pin and run metadata identify different runs")
    config = record.get("config")
    if not isinstance(config, dict) or type(config.get("inputSize")) is not int or not 1 <= config["inputSize"] <= 4096:
        raise ValueError("Run metadata needs a bounded explicit network input configuration")
    if config.get("arch", "unet-v1") != "unet-v1" or type(config.get("base")) is not int or not 1 <= config["base"] <= 256:
        raise ValueError("Run metadata architecture/base configuration is unsupported or incomplete")
    if config.get("classes") != protocol["classes"]:
        raise ValueError("Selected model class order differs from the frozen protocol; no automatic change was made")
    result.update(directory=str(directory.resolve()), checkpointPath=str(model_path.resolve()), checkpointSha256=actual,
                  runMetadataPath=str(record_path.resolve()), runMetadataSha256=_sha256(record_path),
                  runId=record["runId"], status=record["status"], config=config, configSha256=_json_hash(config),
                  lineage=record.get("lineage", {}),
                  readinessScope="Pin/file hash and declared run configuration verified; checkpoint contents/runtime execution remain untested.")
    return result


def inspect_local(repo_root=DEFAULT_REPO, *, protocol_path=None, mode="model", checkpoint=None,
                  checkpoint_sha256=None, manifest=None, private_root=None, protect_files=(),
                  match_model_input=False):
    """Inspect only explicit inputs and the single existing pin; never write."""
    repo = Path(repo_root).resolve()
    protocol_path = Path(protocol_path).resolve() if protocol_path is not None else repo / PROTOCOL_RELATIVE
    report = {"schemaVersion":SCHEMA, "researchOnly":True, "trainingAllowed":False, "productionChangesAllowed":False,
              "status":"blocked", "mode":mode, "repoRoot":str(repo), "problems":[], "inputs":[],
              "dependencies":dependency_probe(), "model":None,
              "runtime":{"python":platform.python_version(), "executable":sys.executable, "platform":platform.system()},
              "launcherSha256":_sha256(Path(__file__)),
              "readinessScope":"Metadata and module discovery only; no dependency imported or model executed.",
              "selectionPolicy":"Existing pin or explicit checkpoint/hash only; no environment/newest-run lookup.",
              "projectProtectionScope":"Only explicit --protect-file paths are checked; application storage is not scanned."}
    runs = repo / "ai/runs"
    paths = [(runs / "active-model.json", runs if _inside(runs,repo) else repo), (protocol_path, None)]
    try:
        if mode not in ("model","oracle","cache"):
            raise ValueError("Unknown evaluation mode")
        if match_model_input and mode != "model":
            raise ValueError("Matching the selected model input requires model mode")
        if not repo.is_dir():
            raise ValueError("Specified repository directory is missing")
        from .coverage_isolation_data import load_manifest, load_protocol, validate_protocol
        _json_file(protocol_path)
        protocol = load_protocol(protocol_path)
        report["protocol"] = {"path":str(protocol_path), "sha256":_sha256(protocol_path),
                              "validatedSha256":_json_hash(protocol), "configuration":protocol}
        if mode == "model" or checkpoint is not None or checkpoint_sha256 is not None:
            try:
                model = _model(repo, protocol, checkpoint, checkpoint_sha256, paths)
                model_input = model["config"]["inputSize"]
                protocol_input = protocol["inputSize"]
                if model_input != protocol_input:
                    if not match_model_input:
                        hint = " Use --match-model-input to save a separate local protocol." if mode == "model" else ""
                        raise ValueError(
                            "Selected model inputSize differs from the frozen protocol "
                            f"(model {model_input} px, protocol {protocol_input} px).{hint}"
                        )
                    effective = validate_protocol({**protocol, "inputSize": model_input})
                    report["protocol"] = {
                        "path": None,
                        "sha256": None,
                        "validatedSha256": _json_hash(effective),
                        "configuration": effective,
                        "derivedFrom": report["protocol"],
                    }
                report["model"] = model
            except Exception as error:
                report["problems"].append(f"{type(error).__name__}: {error}")
        else:
            report["model"] = {"selectionSource":"not-required-for-"+mode, "modelLoaded":False, "checkpointContentsInspected":False}
        required_dependencies = ("numpy","opencv","pillow","shapely","pydantic") + (("torch",) if mode == "model" else ())
        for name in required_dependencies:
            if not report["dependencies"][name]["moduleDiscoverable"]:
                report["problems"].append(f"Required existing dependency is unavailable: {name}; nothing was installed")
        if (manifest is None) != (private_root is None):
            raise ValueError("Provide both --manifest and --private-root")
        if manifest is not None:
            manifest = Path(manifest).resolve()
            _json_file(manifest)
            required = ("source","oracle") if mode == "oracle" else ("source","cache") if mode == "cache" else ("source",)
            intake = load_manifest(manifest, private_root, required_assets=required)
            report["intake"] = intake
            paths.append((manifest,None))
            if intake["status"] != "ready":
                report["problems"].extend(intake["problems"] or ["Manifest intake is blocked"])
            for case in intake["caseResults"]:
                paths.extend((Path(asset["path"]), Path(private_root)) for asset in case["assets"].values() if asset.get("verified"))
    except Exception as error:
        report["problems"].append(f"{type(error).__name__}: {error}")
    report["protectedProjectPaths"] = []
    report["blockedProtectedProjectPaths"] = []
    if len(protect_files) > MAX_PROTECTED_FILES:
        report["problems"].append("Explicit protected project list exceeds 256 files; no directory scan was performed")
    else:
        unverified = [Path(asset["path"]) for case in report.get("intake",{}).get("caseResults",[])
                      for asset in case["assets"].values() if asset.get("path") and not asset.get("verified")]
        for requested in protect_files:
            path = Path(requested).resolve()
            def aliases(target):
                if path == target.resolve():
                    return True
                try:
                    return path.samefile(target)
                except OSError:
                    return False
            if any(aliases(target) for target in unverified):
                report["blockedProtectedProjectPaths"].append(str(path))
                report["problems"].append("Protected project path aliases an unverified/permission-blocked manifest asset; bytes were not opened")
            else:
                paths.append((path,None))
                report["protectedProjectPaths"].append(str(path))
    seen = set()
    for path, boundary in paths:
        if str(path) in seen:
            continue
        seen.add(str(path))
        try:
            state = _state(path, boundary=boundary)
            if state.get("error") or (not state["exists"] and path in map(Path,report["protectedProjectPaths"])):
                report["problems"].append(state.get("error") or f"Explicit protected project file is missing: {path}")
            report["inputs"].append({**state, "boundary":str(boundary) if boundary is not None else None})
        except Exception as error:
            report["problems"].append(f"Input fingerprint failed for {path.name}: {type(error).__name__}: {error}")
    report["status"] = "ready" if not report["problems"] else "blocked"
    return report


def verify_unchanged(inspection):
    comparisons = []
    for before in inspection["inputs"]:
        try:
            after = _state(before["path"], boundary=before.get("boundary"))
            comparable = not before.get("error") and not after.get("error")
            unchanged = comparable and all(before.get(key) == after.get(key) for key in ("exists","sha256","sizeBytes"))
            comparisons.append({"path":before["path"], "unchanged":bool(unchanged), "before":before, "after":after})
        except Exception as error:
            comparisons.append({"path":before["path"], "unchanged":False, "error":f"{type(error).__name__}: {error}"})
    return {"unchanged":all(row["unchanged"] for row in comparisons), "filesChecked":len(comparisons), "files":comparisons,
            "scope":"Explicit inputs, permitted manifest assets and the known pin only; no full-disk or application-storage scan."}


def _write_json(path, value):
    with Path(path).open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(value, indent=2, allow_nan=False) + "\n")


def _blocked_report(inspection, mode, problems):
    cases = [{"caseId":case["caseId"], "familyId":case["familyId"], "kind":case["kind"], "status":"blocked",
              "problems":list(problems), "arms":{}, "cacheReceipts":{}} for case in inspection.get("intake",{}).get("cases",[])]
    return {"schemaVersion":"ghai.coverage-isolation-report/1", "researchOnly":True, "trainingAllowed":False,
            "productionChangesAllowed":False, "mode":mode, "status":"blocked", "problems":list(problems), "cases":cases,
            "metrics":None, "realWorldAccuracyClaim":False,
            "scope":"Local preflight blocked execution. No probabilities or recognition accuracy were produced."}


def _prepare_single_drawing(drawing, kind, output):
    from .coverage_intake import create_template, write_intake

    source = Path(drawing).absolute()
    root = source.parent.resolve()
    config = create_template(root, files=[source.name], cohort_id="local-single-drawing")
    case = config["cases"][0]
    case.update(
        familyId="local-single-drawing", sourceGroup="owner-selection", kind=kind,
        sheetId=case["caseId"], floorId="unknown", viewId="floor-plan", priorExposure="development",
    )
    # --drawing is an explicit selection of a file the operator may evaluate.
    case["permissions"]["evaluation"] = "granted"
    intake_dir = output / "intake"
    readiness = write_intake(config, root, intake_dir)["readiness"]
    return intake_dir / readiness["manifest"]["path"], root, readiness["problems"]


def _print_single_drawing_summary(report):
    for case in report.get("cases", []):
        for problem in case.get("problems", []):
            print(f"Drawing problem: {problem}")
        for name, arm in case.get("arms", {}).items():
            annotation = arm.get("annotation")
            if annotation is None:
                print(f"Arm {name}: {arm['status']}")
                continue
            counts = Counter(item["label"] for item in annotation["objects"])
            detections = ", ".join(f"{label}s={counts[label]}" for label in ("wall", "door", "window", "room"))
            trace = arm.get("recognitionTrace") or {}
            fraction = trace.get("sourceAreaFraction")
            coverage = f", source coverage={fraction:.1%}" if fraction is not None else ""
            print(f"Arm {name}: {detections}{coverage}")
    print("This drawing has no reference labels or confirmed prepared-image scale. The review compares detections in image coordinates.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", choices=("inspect","run"), default="inspect")
    parser.add_argument("--repo-root", default=str(DEFAULT_REPO))
    parser.add_argument("--protocol")
    parser.add_argument("--match-model-input", action="store_true",
                        help="In model mode, save a separate protocol using the verified model input size")
    parser.add_argument("--out")
    parser.add_argument("--mode", choices=("model","oracle","cache"), default="model")
    parser.add_argument("--checkpoint")
    parser.add_argument("--checkpoint-sha256")
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--manifest")
    sources.add_argument("--drawing", help="Evaluate one local raster drawing you have permission to use")
    parser.add_argument("--drawing-kind", choices=("genuine", "synthetic-regression"))
    parser.add_argument("--private-root")
    parser.add_argument("--protect-file", action="append", default=[])
    args = parser.parse_args(argv)
    if args.drawing:
        if args.command != "run" or args.mode != "model" or args.private_root or not args.drawing_kind:
            parser.error("--drawing requires run in model mode and --drawing-kind. Its folder supplies the private root")
    elif args.drawing_kind:
        parser.error("--drawing-kind requires --drawing")
    elif args.command == "run" and (not args.manifest or not args.private_root):
        parser.error("run requires --drawing or both --manifest and --private-root")
    if args.match_model_input and args.mode != "model":
        parser.error("--match-model-input requires --mode model")
    repo = Path(args.repo_root).resolve()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:12]
    output = Path(args.out).resolve() if args.out else repo / ".verification/local-evaluation" / stamp
    forbidden = [repo / "ai/runs"] + ([Path(args.checkpoint).resolve()] if args.checkpoint else [])
    if any(_inside(output, folder) for folder in forbidden):
        parser.error("Evaluation output cannot be inside a model/checkpoint directory")
    try:
        output.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        parser.error(f"Cannot create a fresh evidence directory: {error}")
    if any(output.iterdir()):
        parser.error("Use a fresh or empty output directory; previous evidence is never overwritten")
    intake_problems = []
    if args.drawing:
        from .coverage_isolation_data import ManifestError
        try:
            args.manifest, args.private_root, intake_problems = _prepare_single_drawing(
                args.drawing, args.drawing_kind, output
            )
        except (ManifestError, OSError, RuntimeError) as error:
            parser.error(f"Cannot prepare the selected drawing: {error}")
    inspection = inspect_local(repo, protocol_path=args.protocol, mode=args.mode, checkpoint=args.checkpoint,
                               checkpoint_sha256=args.checkpoint_sha256, manifest=args.manifest,
                               private_root=args.private_root, protect_files=args.protect_file,
                               match_model_input=args.match_model_input)
    if intake_problems:
        inspection["status"] = "blocked"
        inspection["problems"].extend(problem for problem in intake_problems if problem not in inspection["problems"])
    protocol = inspection.get("protocol", {})
    if "derivedFrom" in protocol:
        derived_path = output / "model-input-protocol.json"
        _write_json(derived_path, protocol["configuration"])
        derived_state = _state(derived_path, boundary=output)
        protocol.update(path=str(derived_path), sha256=derived_state["sha256"])
        inspection["inputs"].append({**derived_state, "boundary": str(output)})
    _write_json(output / "inspection.json", inspection)
    exit_code = 0 if inspection["status"] == "ready" else 2
    receipt = {"schemaVersion":"ghai.coverage-local-run/1", "command":args.command, "status":inspection["status"],
               "inspectionPath":str(output / "inspection.json"), "engineInvoked":False, "engineExitCode":None,
               "problems":list(inspection["problems"]), "artifacts":{}}
    proof = None
    saved_report = None
    if args.command == "run":
        execution = output / "execution"
        engine_report = execution / "report.json"
        if inspection["status"] == "ready":
            model = inspection["model"]
            vector = ["--manifest",str(Path(args.manifest).resolve()), "--protocol",inspection["protocol"]["path"],
                      "--private-root",str(Path(args.private_root).resolve()), "--out",str(execution), "--mode",args.mode]
            if model.get("directory"):
                vector.extend(["--checkpoint",model["directory"], "--checkpoint-sha256",model["checkpointSha256"]])
            receipt.update(engineInvoked=True, engineArgv=vector)
            try:
                from .coverage_isolation import main as run_engine
                exit_code = run_engine(vector)
                receipt["engineExitCode"] = exit_code
            except Exception as error:
                exit_code = 2
                receipt["problems"].append(f"Engine unavailable: {type(error).__name__}: {error}")
            except SystemExit as error:
                exit_code = 2
                receipt["engineExitCode"] = error.code
                receipt["problems"].append(f"Engine stopped with exit code {error.code}")
        if not engine_report.exists():
            execution.mkdir(parents=True, exist_ok=True)
            _write_json(engine_report, _blocked_report(inspection,args.mode,receipt["problems"]))
        receipt["reportPath"] = str(engine_report)
        try:
            saved_report = _json_file(engine_report,maximum_bytes=64*1024*1024)
            receipt["status"] = saved_report.get("status","blocked")
            receipt["problems"].extend("Engine: "+problem for problem in saved_report.get("problems",[]) if isinstance(problem,str)
                                       and problem not in receipt["problems"])
            if receipt["status"] != "completed":
                exit_code = 2
                if not saved_report.get("problems") and receipt["engineInvoked"]:
                    receipt["problems"].append(f"Engine result is {receipt['status']}; retained failed/unavailable case details are in the report and review")
        except Exception as error:
            receipt["status"] = "blocked"
            exit_code = 2
            receipt["problems"].append(f"Engine report unavailable: {type(error).__name__}: {error}")
        # Establish input integrity before exporting portable derived evidence.
        # Original engine bytes are retained even when this gate fails.
        proof = verify_unchanged(inspection)
        if proof["unchanged"]:
            for name, module_name, function_name, target in (
                ("review","coverage_review","generate_review",output / "review.html"),
                ("reviewPack","coverage_review_bundle","build_bundle",output / "review-pack.zip")):
                try:
                    from importlib import import_module
                    function = getattr(import_module("."+module_name,__package__),function_name)
                    receipt["artifacts"][name] = function(engine_report,target)
                except Exception as error:
                    exit_code = 2
                    receipt["problems"].append(f"{name} unavailable: {type(error).__name__}: {error}")
        else:
            receipt["artifactsSkippedReason"] = "Protected input integrity failed; no portable review was exported"
    if proof is None:
        proof = verify_unchanged(inspection)
    receipt["inputIntegrity"] = proof
    if not proof["unchanged"]:
        exit_code = 2
        receipt["problems"].append("Protected inputs changed or could not be verified; inspect integrity receipt")
    if exit_code != 0 and receipt["status"] == "ready":
        receipt["status"] = "blocked"
    if receipt["problems"] and receipt["status"] == "completed":
        receipt["status"] = "partial"
    receipt["exitCode"] = 0 if exit_code == 0 else 2
    _write_json(output / "local-run.json", receipt)
    status_message = f"Local evaluation {receipt['status']}."
    if args.command == "inspect":
        status_message += " Metadata inspection does not prove the model can execute."
    print(status_message)
    if "derivedFrom" in protocol:
        original_input = protocol["derivedFrom"]["configuration"]["inputSize"]
        model_input = protocol["configuration"]["inputSize"]
        print(f"Evaluation input: {model_input} px from the selected model. Template: {original_input} px.")
    for problem in receipt["problems"]:
        print("Blocked: " + problem)
    if args.drawing and saved_report is not None:
        _print_single_drawing_summary(saved_report)
        if "review" in receipt["artifacts"]:
            print("Review: " + str(output / "review.html"))
    print("Evidence: " + str(output))
    return receipt["exitCode"]


if __name__ == "__main__":
    raise SystemExit(main())
