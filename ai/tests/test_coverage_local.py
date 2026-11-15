"""Local handoff contracts; fake checkpoints are hashed, never loaded."""
import builtins
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
from types import ModuleType

import pytest

from ghai.realworld import coverage_local as local

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / "repo with spaces"
    protocol = folder / local.PROTOCOL_RELATIVE
    protocol.parent.mkdir(parents=True)
    protocol.write_bytes((REPO / local.PROTOCOL_RELATIVE).read_bytes())
    return folder


def make_run(repo, name="R-existing", *, pin=True, status="evaluated", input_size=512):
    directory = repo / "ai/runs" / name
    directory.mkdir(parents=True)
    checkpoint = directory / "model.pt"
    checkpoint.write_bytes(b"Explicit hash fixture, not usable model weights")
    config = {"inputSize":input_size,"classes":["background","wall","door","window","room"],"arch":"unet-v1","base":16}
    record = {"schema":"ghx.training-run/1","runId":name,"status":status,"config":config,"lineage":{"licenceClass":"research_only","datasets":[]}}
    (directory / "run.json").write_text(json.dumps(record))
    digest = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    if pin:
        (directory.parent / "active-model.json").write_text(json.dumps({"runId":name,"sha256":digest,"selectedAt":"authored-test"}))
    return directory, digest


def ready_dependencies(monkeypatch, *, torch=True):
    monkeypatch.setattr(local,"dependency_probe",lambda:{name:{"version":"test-discovery","moduleDiscoverable":torch if name == "torch" else True,"importExecuted":False}
                                                       for name in ("numpy","opencv","pillow","shapely","pydantic","torch")})


@pytest.fixture
def assets(tmp_path):
    spec = importlib.util.spec_from_file_location("local_original_plan_generator", REPO / "tools/tests/independent-coverage-plans.py")
    generator = importlib.util.module_from_spec(spec); spec.loader.exec_module(generator)
    folder = tmp_path / "private drawing inputs"
    generator.emit(folder)
    return folder


@pytest.fixture
def artifact_stubs(monkeypatch):
    for module_name, function_name, payload in (("coverage_review","generate_review",b"<!doctype html>Authored helper stub"),
                                                ("coverage_review_bundle","build_bundle",b"Authored helper stub")):
        module = ModuleType("ghai.realworld."+module_name)
        def write(report, target, payload=payload):
            with Path(target).open("xb") as stream: stream.write(payload)
            return {"path":str(target),"sha256":hashlib.sha256(payload).hexdigest()}
        setattr(module,function_name,write)
        monkeypatch.setitem(sys.modules,module.__name__,module)


def test_inspection_imports_no_torch_geometry_or_registry_and_never_scans(repo, monkeypatch):
    make_run(repo); ready_dependencies(monkeypatch)
    original = builtins.__import__
    def guard(name,*args,**kwargs):
        if name in ("torch","numpy","cv2","shapely") or name.startswith("torch.") or "nn.runs" in name:
            raise AssertionError("Forbidden runtime import during metadata inspection: "+name)
        return original(name,*args,**kwargs)
    monkeypatch.setattr(builtins,"__import__",guard)
    monkeypatch.setattr(Path,"glob",lambda *a,**kw:pytest.fail("No run scan is allowed"))
    monkeypatch.setattr(Path,"rglob",lambda *a,**kw:pytest.fail("No disk scan is allowed"))
    report = local.inspect_local(repo)
    assert report["status"] == "ready", report["problems"]
    assert report["model"]["modelLoaded"] is False
    assert report["model"]["checkpointContentsInspected"] is False
    assert local.verify_unchanged(report)["unchanged"]


def test_no_pin_never_chooses_newer_completed_research_run(repo, monkeypatch):
    make_run(repo,"R-newest",pin=False); ready_dependencies(monkeypatch)
    report = local.inspect_local(repo)
    assert report["status"] == "blocked"
    assert any("No existing" in problem for problem in report["problems"])
    assert not (repo / "ai/runs/active-model.json").exists()
    assert not any("R-newest" in row["path"] for row in report["inputs"])


def test_existing_pin_is_used_without_newest_or_environment_override(repo, monkeypatch):
    selected, digest = make_run(repo)
    make_run(repo,"R-newest",pin=False)
    monkeypatch.setenv("GHAI_MODEL_RUN","R-newest"); ready_dependencies(monkeypatch)
    before = (selected.parent / "active-model.json").read_bytes()
    report = local.inspect_local(repo)
    assert report["status"] == "ready"
    assert report["model"]["directory"] == str(selected)
    assert report["model"]["checkpointSha256"] == digest
    assert (selected.parent / "active-model.json").read_bytes() == before


@pytest.mark.parametrize("fault", ["hash","training","run-id","input-size","classes","base","malformed-pin","traversal"])
def test_invalid_pinned_state_blocks_without_changing_inputs(repo, monkeypatch, fault):
    selected,_ = make_run(repo); ready_dependencies(monkeypatch)
    record_path, pin_path = selected / "run.json", selected.parent / "active-model.json"
    record = json.loads(record_path.read_text()); pin = json.loads(pin_path.read_text())
    if fault == "hash": (selected/"model.pt").write_bytes(b"stale pin")
    elif fault == "training": record["status"] = "training"
    elif fault == "run-id": record["runId"] = "R-other"
    elif fault == "input-size": record["config"]["inputSize"] = 256
    elif fault == "classes": record["config"]["classes"][1:3] = ["door","wall"]
    elif fault == "base": del record["config"]["base"]
    elif fault == "malformed-pin": pin["sha256"] = "bad"
    else: pin["runId"] = "../escape"
    record_path.write_text(json.dumps(record)); pin_path.write_text(json.dumps(pin))
    snapshots = {p:p.read_bytes() for p in (record_path,pin_path,selected/"model.pt")}
    # Matching the input size cannot bypass the other checkpoint checks.
    report = local.inspect_local(repo, match_model_input=fault != "input-size")
    assert report["status"] == "blocked" and report["problems"]
    assert all(p.read_bytes() == value for p,value in snapshots.items())


def test_explicit_checkpoint_override_does_not_create_or_change_pin(repo, monkeypatch):
    selected,_ = make_run(repo)
    explicit,digest = make_run(repo,"R-explicit",pin=False)
    before = (selected.parent/"active-model.json").read_bytes(); ready_dependencies(monkeypatch)
    report = local.inspect_local(repo,checkpoint=explicit,checkpoint_sha256=digest)
    assert report["status"] == "ready" and report["model"]["directory"] == str(explicit)
    assert report["model"]["selectionSource"] == "explicit-checkpoint"
    assert (selected.parent/"active-model.json").read_bytes() == before
    (selected.parent/"active-model.json").unlink()
    assert local.inspect_local(repo,checkpoint=explicit,checkpoint_sha256=digest)["status"] == "ready"
    assert not (selected.parent/"active-model.json").exists()


def test_runs_symlink_never_opens_external_pin_bytes(repo, tmp_path, monkeypatch):
    outside = tmp_path / "outside-models"; outside.mkdir()
    external_pin = outside / "active-model.json"; external_pin.write_text("{\"secret\":\"not for inspection\"}")
    (repo / "ai/runs").symlink_to(outside,target_is_directory=True)
    original = Path.open
    def guarded(path,*args,**kwargs):
        if path.resolve() == external_pin.resolve(): pytest.fail("External symlink pin bytes were opened")
        return original(path,*args,**kwargs)
    monkeypatch.setattr(Path,"open",guarded); ready_dependencies(monkeypatch)
    report = local.inspect_local(repo)
    assert report["status"] == "blocked" and any("escaped" in issue for issue in report["problems"])


def test_missing_pin_still_inspects_manifest_and_preserves_blocked_case_inventory(repo, assets, tmp_path, monkeypatch, artifact_stubs):
    ready_dependencies(monkeypatch,torch=False)
    out = tmp_path / "blocked execution"
    result = local.main(["run","--repo-root",str(repo),"--manifest",str(assets/"manifest.json"),"--private-root",str(assets),"--out",str(out)])
    report = json.loads((out/"execution/report.json").read_text())
    receipt = json.loads((out/"local-run.json").read_text())
    assert result == 2 and report["status"] == "blocked" and len(report["cases"]) == 3
    assert receipt["engineInvoked"] is False and receipt["inputIntegrity"]["unchanged"] is True
    assert (out/"review.html").is_file() and (out/"review-pack.zip").is_file()


def test_default_noargs_inspects_to_fresh_evidence_without_auto_selection(repo, monkeypatch):
    monkeypatch.setattr(local,"DEFAULT_REPO",repo); ready_dependencies(monkeypatch,torch=False)
    assert local.main([]) == 2
    assert local.main([]) == 2
    directories = list((repo/".verification/local-evaluation").iterdir())
    assert len(directories) == 2
    assert all((directory/"inspection.json").is_file() and (directory/"local-run.json").is_file() for directory in directories)
    assert not (repo/"ai/runs").exists()


def test_inspect_derives_protocol_from_verified_input_size_only(repo, tmp_path, monkeypatch, capsys):
    selected, digest = make_run(repo, input_size=256)
    ready_dependencies(monkeypatch)
    template_path = repo / local.PROTOCOL_RELATIVE
    source_paths = (template_path, selected.parent / "active-model.json", selected / "run.json", selected / "model.pt")
    original = {path: path.read_bytes() for path in source_paths}
    blocked = local.inspect_local(repo)
    assert blocked["status"] == "blocked" and "model 256 px, protocol 512 px" in blocked["problems"][0]
    out = tmp_path / "matched inspection"
    assert local.main(["inspect", "--repo-root", str(repo), "--out", str(out), "--match-model-input"]) == 0
    derived_path = out / "model-input-protocol.json"
    derived = json.loads(derived_path.read_bytes())
    assert derived == {**json.loads(original[template_path]), "inputSize": 256}
    inspection = json.loads((out / "inspection.json").read_bytes())
    assert inspection["model"]["checkpointSha256"] == digest
    assert inspection["model"]["modelLoaded"] is False
    assert inspection["protocol"]["path"] == str(derived_path)
    assert inspection["protocol"]["sha256"] == hashlib.sha256(derived_path.read_bytes()).hexdigest()
    assert inspection["protocol"]["derivedFrom"]["sha256"] == hashlib.sha256(original[template_path]).hexdigest()
    assert json.loads((out / "local-run.json").read_bytes())["inputIntegrity"]["unchanged"]
    assert all(path.read_bytes() == data for path, data in original.items())
    assert "Evaluation input: 256 px" in capsys.readouterr().out


def test_wrapper_passes_argv_paths_with_spaces_and_preserves_exit_two(repo, assets, tmp_path, monkeypatch, artifact_stubs):
    from ghai.realworld import coverage_isolation
    from ghai.realworld.coverage_isolation_data import load_protocol
    selected,digest = make_run(repo, input_size=256); ready_dependencies(monkeypatch)
    project = tmp_path/"my project.json"; project.write_text('{"owner":"authored protection fixture"}')
    before_pin = (selected.parent/"active-model.json").read_bytes(); before_project = project.read_bytes()
    seen = []
    def engine(vector):
        seen.extend(vector)
        output = Path(vector[vector.index("--out")+1]); output.mkdir()
        (output/"report.json").write_text(json.dumps({"schemaVersion":"ghai.coverage-isolation-report/1","status":"partial","cases":[],"problems":["retained engine blocker"]}))
        return 2
    monkeypatch.setattr(coverage_isolation,"main",engine)
    out = tmp_path/"new evaluation output"
    status = local.main(["run","--repo-root",str(repo),"--manifest",str(assets/"manifest.json"),"--private-root",str(assets),
                         "--protect-file",str(project),"--out",str(out),"--match-model-input"])
    receipt = json.loads((out/"local-run.json").read_text())
    assert status == receipt["engineExitCode"] == 2
    assert seen[seen.index("--checkpoint")+1] == str(selected)
    assert seen[seen.index("--checkpoint-sha256")+1] == digest
    assert seen[seen.index("--manifest")+1] == str(assets/"manifest.json")
    assert seen[seen.index("--protocol")+1] == str(out / "model-input-protocol.json")
    assert load_protocol(out / "model-input-protocol.json")["inputSize"] == 256
    assert receipt["inputIntegrity"]["unchanged"] and receipt["status"] == "partial"
    assert "Engine: retained engine blocker" in receipt["problems"]
    assert (selected.parent/"active-model.json").read_bytes() == before_pin and project.read_bytes() == before_project


def test_integrity_receipt_detects_explicit_project_or_pin_change(repo, tmp_path, monkeypatch):
    selected,_ = make_run(repo); ready_dependencies(monkeypatch)
    project = tmp_path/"project.json"; project.write_text("protected")
    inspection = local.inspect_local(repo,protect_files=[project])
    assert local.verify_unchanged(inspection)["unchanged"]
    project.write_text("changed")
    proof = local.verify_unchanged(inspection)
    assert not proof["unchanged"] and any(not row["unchanged"] and row["path"] == str(project) for row in proof["files"])
    (selected.parent/"active-model.json").unlink()
    assert not local.verify_unchanged(inspection)["unchanged"]


def test_input_mutation_during_engine_blocks_portable_exports_without_rewriting_engine_report(repo, assets, tmp_path, monkeypatch, artifact_stubs):
    from ghai.realworld import coverage_isolation
    make_run(repo); ready_dependencies(monkeypatch)
    project = tmp_path/"protected project.json"; project.write_text("original")
    authored_report = {"schemaVersion":"ghai.coverage-isolation-report/1","status":"completed","cases":[],"problems":[]}
    encoded = json.dumps(authored_report)
    def engine(vector):
        output = Path(vector[vector.index("--out")+1]); output.mkdir()
        (output/"report.json").write_text(encoded)
        project.write_text("changed during evaluation")
        return 0
    monkeypatch.setattr(coverage_isolation,"main",engine)
    out = tmp_path/"integrity failure"
    status = local.main(["run","--repo-root",str(repo),"--manifest",str(assets/"manifest.json"),"--private-root",str(assets),
                         "--protect-file",str(project),"--out",str(out)])
    receipt = json.loads((out/"local-run.json").read_text())
    assert status == 2 and receipt["status"] == "partial" and not receipt["inputIntegrity"]["unchanged"]
    assert receipt["artifacts"] == {} and "integrity failed" in receipt["artifactsSkippedReason"]
    assert not (out/"review-pack.zip").exists() and not (out/"review.html").exists()
    assert (out/"execution/report.json").read_text() == encoded


def test_existing_evidence_directory_cannot_be_overwritten(repo, tmp_path):
    output = tmp_path/"existing"; output.mkdir(); protected = output/"keep.txt"; protected.write_text("keep")
    with pytest.raises(SystemExit) as error:
        local.main(["inspect","--repo-root",str(repo),"--out",str(output)])
    assert error.value.code == 2 and protected.read_text() == "keep"


@pytest.mark.skipif(not hasattr(os,"mkfifo"), reason="FIFO mechanics are POSIX-only")
def test_nonregular_protocol_rejected_before_open(repo, tmp_path, monkeypatch):
    fifo = tmp_path/"protocol-fifo"; os.mkfifo(fifo)
    original = Path.open
    def guarded(path,*args,**kwargs):
        if path == fifo: pytest.fail("A metadata FIFO must never be opened")
        return original(path,*args,**kwargs)
    monkeypatch.setattr(Path,"open",guarded); ready_dependencies(monkeypatch)
    report = local.inspect_local(repo,mode="oracle",protocol_path=fifo)
    assert report["status"] == "blocked" and any("regular file" in error for error in report["problems"])


@pytest.mark.parametrize("alias",["same-path","symlink","hardlink"])
def test_project_hash_option_cannot_open_unverified_manifest_asset_alias(repo, assets, tmp_path, monkeypatch, alias):
    manifest_path = assets/"manifest.json"; manifest = json.loads(manifest_path.read_text())
    manifest["cases"][0]["permissions"]["evaluation"] = "unknown"
    source = assets/manifest["cases"][0]["source"]["path"]
    manifest_path.write_text(json.dumps(manifest))
    protected = source
    if alias != "same-path":
        protected = tmp_path/("project-"+alias)
        if alias == "symlink": protected.symlink_to(source)
        else: os.link(source,protected)
    original = Path.open
    def guarded(path,*args,**kwargs):
        if path.exists() and path.samefile(source): pytest.fail("Unverified drawing bytes must not be hashed through --protect-file")
        return original(path,*args,**kwargs)
    monkeypatch.setattr(Path,"open",guarded); ready_dependencies(monkeypatch)
    report = local.inspect_local(repo,mode="oracle",manifest=manifest_path,private_root=assets,protect_files=[protected])
    assert report["status"] == "blocked"
    assert report["protectedProjectPaths"] == [] and report["blockedProtectedProjectPaths"]


def test_actual_oracle_engine_runs_without_torch_and_preserves_failure_status(repo, assets, tmp_path, monkeypatch, artifact_stubs):
    ready_dependencies(monkeypatch,torch=False)
    original = builtins.__import__
    def guard(name,*args,**kwargs):
        if name == "torch" or name.startswith("torch.") or "nn.runs" in name:
            raise AssertionError("Oracle handoff attempted neural inference or model selection")
        return original(name,*args,**kwargs)
    monkeypatch.setattr(builtins,"__import__",guard)
    output = tmp_path/"oracle execution"
    result = local.main(["run","--repo-root",str(repo),"--manifest",str(assets/"manifest.json"),"--private-root",str(assets),
                         "--mode","oracle","--out",str(output)])
    receipt = json.loads((output/"local-run.json").read_text())
    report = json.loads((output/"execution/report.json").read_text())
    assert result == receipt["engineExitCode"] == 2 and report["status"] == "partial"
    assert receipt["engineInvoked"] and receipt["inputIntegrity"]["unchanged"]
    assert len(report["cases"]) == 3 and report["realWorldAccuracyClaim"] is False
    assert not (repo/"ai/runs/active-model.json").exists()


def test_single_drawing_runs_all_arms_and_exports_unknown_truth_and_scale(repo, tmp_path, monkeypatch, capsys):
    import numpy as np
    from PIL import Image, ImageDraw
    from ghai.realworld import coverage_isolation
    from ghai.realworld.coverage_review_bundle import verify_bundle
    from ghai.realworld.coverage_room_reference import score_saved_rooms

    selected, digest = make_run(repo, input_size=64)
    ready_dependencies(monkeypatch)
    drawing = tmp_path / "ground floor plan.png"
    image = Image.new("L", (420, 300), color=255)
    ImageDraw.Draw(image).rectangle((90, 70, 328, 230), outline=0, width=8)
    image.save(drawing)
    source_bytes = drawing.read_bytes()
    pin_path = selected.parent / "active-model.json"
    pin_bytes = pin_path.read_bytes()

    def authored_probabilities(gray):
        mask = np.zeros((64, 64), np.uint8)
        mask[9:-9, 9:-9] = 1
        mask[12:-12, 12:-12] = 4
        return np.eye(5, dtype=np.float32)[mask]

    def predictor(directory, expected_sha256, protocol):
        assert Path(directory) == selected and expected_sha256 == digest
        assert protocol["inputSize"] == 64
        model = coverage_isolation._callback_model(authored_probabilities, 64, None)
        return authored_probabilities, model

    monkeypatch.setattr(coverage_isolation, "_checkpoint_predictor", predictor)
    output = tmp_path / "one drawing evaluation"
    code = local.main([
        "run", "--repo-root", str(repo), "--drawing", str(drawing),
        "--drawing-kind", "synthetic-regression", "--match-model-input", "--out", str(output),
    ])

    manifest = json.loads((output / "intake/cohort-manifest.json").read_text())
    case, = manifest["cases"]
    assert case["kind"] == "synthetic-regression" and case["split"] == "development"
    assert case["source"] == {"path": drawing.name, "sha256": hashlib.sha256(source_bytes).hexdigest()}
    assert case["permissions"]["evaluation"] == "granted" and case["permissions"]["training"] == "unknown"
    assert set(case["labelEligibility"].values()) == {"unknown"} and case["scale"]["metresPerPixel"] is None
    report_path = output / "execution/report.json"
    raw_report = report_path.read_bytes()
    report = json.loads(raw_report)
    arms = report["cases"][0]["arms"]
    assert list(arms) == list("ABC")
    assert code == 2 and report["status"] == "partial"
    assert all(arm["annotation"]["objects"] and arm["houseModel"] is None for arm in arms.values())
    html = (output / "review.html").read_text(encoding="utf-8")
    assert 'id="source-file"' in html and "img-src blob:" in html
    assert '"roomTrace":{"documentId":' in html
    verify_bundle(output / "review-pack.zip")
    assert drawing.read_bytes() == source_bytes and pin_path.read_bytes() == pin_bytes
    console = capsys.readouterr().out
    assert all(f"Arm {arm}: walls=" in console for arm in "ABC")
    assert "source coverage=" in console

    case_id = case["caseId"]
    room = {"id": "room-1", "label": "room", "geometry": {"type": "polygon", "points": [[98, 78], [320, 78], [320, 222], [98, 222]]}}
    reference = {"schema": "ghai.local-room-reference/1", "caseId": case_id, "allRoomsTraced": True,
                 "annotation": {"schema": "ghx.annotation/1", "houseId": case_id, "documentId": case["sheetId"],
                                "image": {"file": drawing.name, "width": 420, "height": 300, "sha256": case["source"]["sha256"]},
                                "taxonomyVersion": "1.1.0", "producedBy": {"kind": "human"}, "objects": [room]}}
    reference_path = output / "room-reference.json"
    reference_path.write_text(json.dumps(reference))
    scoring = score_saved_rooms(report_path, reference_path)
    assert scoring["reportSha256"] == hashlib.sha256(raw_report).hexdigest() and scoring["roomsTraced"] == 1
    assert all(arm["instances"]["groundTruth"] == 1 for arm in scoring["arms"].values())

    reference["annotation"]["image"]["sha256"] = "0" * 64
    reference_path.write_text(json.dumps(reference))
    with pytest.raises(ValueError, match="image hash"):
        score_saved_rooms(report_path, reference_path)
    reference["annotation"]["image"]["sha256"] = case["source"]["sha256"]
    reference["annotation"]["objects"].append({**room, "id": "duplicate-room"})
    reference_path.write_text(json.dumps(reference))
    with pytest.raises(ValueError, match="Duplicate room boundary"):
        score_saved_rooms(report_path, reference_path)
    assert report_path.read_bytes() == raw_report
