"""Constructed local inputs test intake contracts, never recognition accuracy."""
import copy
import hashlib
import json
from pathlib import Path

import pytest

from conftest import human_sheet, tiny_png
from ghai.realworld import coverage_intake as intake
from ghai.realworld.coverage_isolation_data import ManifestError, validate_manifest


def sources(tmp_path, count=1):
    private = tmp_path / "private"
    private.mkdir()
    files = []
    for index in range(count):
        name = f"plan-{index + 1}.png"
        (private / name).write_bytes(tiny_png(w=20 + index, h=10, value=255 - index))
        files.append(name)
    return private, intake.create_template(private, files=files)


def complete(config, *, evaluation="granted"):
    config = copy.deepcopy(config)
    for index, case in enumerate(config["cases"]):
        case.update(familyId=f"authored-family-{index}", sourceGroup="test-provider", kind="synthetic-regression",
                    sheetId=f"authored-sheet-{index}", floorId="L0", viewId="floor-plan")
        case["permissions"]["evaluation"] = evaluation
    return config


def annotation(private, case, *, source_hash=None, width=20, document_id=None):
    source_hash = source_hash or hashlib.sha256((private / case["source"]["path"]).read_bytes()).hexdigest()
    sheet = human_sheet([], width=width, height=10, documentId=document_id or case["sheetId"],
                        image={"file": "plan.png", "width": width, "height": 10, "sha256": source_hash})
    path = private / "reference.json"
    path.write_text(sheet.model_dump_json(by_alias=True))
    case["annotation"] = {"path": path.name, "sha256": None}
    case["permissions"]["annotation"] = "granted"
    return path


def forbid_open(*args, **kwargs):
    raise AssertionError("Selected bytes must not be opened")


def test_discovery_template_infers_no_family_kind_rights_truth_or_scale(tmp_path, monkeypatch):
    private = tmp_path / "private"
    private.mkdir()
    (private / "selected.png").write_bytes(b"not read during discovery")
    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", forbid_open)
        config = intake.create_template(private, files=["selected.png"])
        result = intake.prepare_intake(config, private)
    case = config["cases"][0]
    assert case["kind"] is None and case["familyId"] is None and case["sourceGroup"] is None
    assert set(case["permissions"].values()) == {"unknown"}
    assert set(case["labelEligibility"].values()) == {"unknown"}
    assert case["scale"]["metresPerPixel"] is None
    assert result["manifest"]["cases"] == [] and result["readiness"]["status"] == "blocked"
    assert result["readiness"]["selectedCaseCount"] == result["readiness"]["pendingCaseCount"] == 1


@pytest.mark.parametrize("permission", ["unknown", "denied"])
def test_evaluation_permission_never_borrowed_from_other_grants(tmp_path, monkeypatch, permission):
    private, config = sources(tmp_path)
    config = complete(config, evaluation=permission)
    config["cases"][0]["permissions"].update(annotation="granted", training="granted", redistribution="granted")
    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", forbid_open)
        result = intake.prepare_intake(config, private)
    assert result["readiness"]["status"] == "blocked"
    assert result["readiness"]["validation"]["counts"]["readyCases"] == 0


def test_complete_explicit_metadata_fingerprints_without_inventing_scale_or_labels(tmp_path):
    private, config = sources(tmp_path)
    config = complete(config)
    before = copy.deepcopy(config)
    source_before = (private / "plan-1.png").read_bytes()
    result = intake.prepare_intake(config, private)
    assert config == before
    assert result["readiness"]["status"] == "ready"
    case = result["manifest"]["cases"][0]
    assert case["source"]["sha256"] == hashlib.sha256(source_before).hexdigest()
    assert case["kind"] == "synthetic-regression"
    assert case["scale"]["metresPerPixel"] is None
    assert set(case["labelEligibility"].values()) == {"unknown"}
    assert validate_manifest(result["manifest"], private)["status"] == "ready"
    assert (private / "plan-1.png").read_bytes() == source_before


def test_one_unfinished_case_cannot_silently_shrink_an_apparently_ready_cohort(tmp_path):
    private, config = sources(tmp_path, 2)
    config = complete(config)
    config["cases"][1]["kind"] = None
    result = intake.prepare_intake(config, private)
    readiness = result["readiness"]
    assert readiness["status"] == "blocked" and readiness["selectedCaseCount"] == 2
    assert readiness["preparedCaseCount"] == readiness["pendingCaseCount"] == 1
    assert len(readiness["cases"]) == 2 and result["manifest"]["cases"] == []
    assert readiness["manifest"]["selectionComplete"] is False


def test_revisions_can_explicitly_share_one_family_without_independence_inflation(tmp_path):
    private, config = sources(tmp_path, 2)
    config = complete(config)
    config["cases"][1]["familyId"] = config["cases"][0]["familyId"]
    result = intake.prepare_intake(config, private)
    assert result["readiness"]["status"] == "ready"
    assert result["readiness"]["validation"]["counts"]["genuineFamilies"] == 0
    assert len(result["manifest"]["cases"]) == 2


def test_directory_selection_is_nonrecursive_and_reports_unsupported_entries(tmp_path):
    private, _ = sources(tmp_path)
    (private / "child").mkdir()
    (private / "child" / "nested.png").write_bytes(tiny_png())
    (private / "drawing.pdf").write_bytes(b"%PDF no conversion")
    config = intake.create_template(private, directory=".")
    assert [case["source"]["path"] for case in config["cases"]] == ["plan-1.png"]
    assert {entry["path"] for entry in config["discovery"]["notSelected"]} == {"child", "drawing.pdf"}


def test_directory_and_case_budgets_fail_instead_of_truncating(tmp_path, monkeypatch):
    private, _ = sources(tmp_path, 2)
    monkeypatch.setattr(intake, "MAXIMUM_DIRECTORY_ENTRIES", 1)
    with pytest.raises(intake.IntakeError, match="immediate entries"):
        intake.create_template(private, directory=".")
    monkeypatch.setattr(intake, "MAXIMUM_DIRECTORY_ENTRIES", 512)
    monkeypatch.setattr(intake, "MAXIMUM_CASES", 1)
    with pytest.raises(intake.IntakeError, match="at most"):
        intake.create_template(private, directory=".")


@pytest.mark.parametrize("path", ["../outside.png", "/outside.png", "C:/outside.png", "child\\plan.png", "child//plan.png", "./plan-1.png", "plan-1.png/.."])
def test_unsafe_selected_paths_rejected_before_opening(tmp_path, path):
    private, _ = sources(tmp_path)
    with pytest.raises(intake.IntakeError, match="relative path"):
        intake.create_template(private, files=[path])


def test_source_and_directory_symlinks_cannot_escape_explicit_root(tmp_path):
    private, config = sources(tmp_path)
    outside = tmp_path / "outside.png"
    outside.write_bytes(tiny_png())
    (private / "escaped.png").symlink_to(outside)
    with pytest.raises(intake.IntakeError, match="escapes"):
        intake.create_template(private, files=["escaped.png"])
    with pytest.raises(intake.IntakeError, match="escapes"):
        intake.create_template(private, directory=".")
    config["cases"][0]["source"]["path"] = "escaped.png"
    with pytest.raises(intake.IntakeError, match="escapes"):
        intake.prepare_intake(config, private)


def test_explicit_file_selection_does_not_probe_unselected_paths(tmp_path):
    private, _ = sources(tmp_path)
    (private / "unselected.png").symlink_to(tmp_path / "outside-not-present")
    config = intake.create_template(private, files=["plan-1.png"])
    assert len(config["cases"]) == 1


@pytest.mark.parametrize("problem", ["bad-bytes", "too-many-pixels", "too-many-bytes", "multipage"])
def test_bounded_known_raster_content_is_required(tmp_path, monkeypatch, problem):
    private, config = sources(tmp_path)
    path = private / "plan-1.png"
    if problem == "bad-bytes":
        path.write_bytes(b"arbitrary bytes under a PNG name")
    elif problem == "too-many-pixels":
        monkeypatch.setattr(intake, "MAXIMUM_SOURCE_PIXELS", 199)
    elif problem == "too-many-bytes":
        monkeypatch.setattr(intake, "MAXIMUM_SOURCE_BYTES", 10)
    else:
        from PIL import Image
        path = private / "multipage.tiff"
        image = Image.new("L", (10, 10), 255)
        image.save(path, save_all=True, append_images=[image])
        config["cases"][0]["source"]["path"] = path.name
    result = intake.prepare_intake(complete(config), private)
    assert result["readiness"]["status"] == "blocked" and not result["manifest"]["cases"]
    assert result["readiness"]["cases"][0]["problems"]


def test_expected_source_hash_is_never_rewritten_on_changed_evidence(tmp_path):
    private, config = sources(tmp_path)
    config = complete(config)
    config["cases"][0]["source"]["sha256"] = "a" * 64
    result = intake.prepare_intake(config, private)
    assert result["readiness"]["status"] == "blocked"
    assert result["config"]["cases"][0]["source"]["sha256"] == "a" * 64
    assert "SHA-256 mismatch" in result["readiness"]["cases"][0]["problems"][0]


def test_annotation_requires_separate_permission_and_never_implies_complete_labels(tmp_path, monkeypatch):
    private, config = sources(tmp_path)
    config = complete(config)
    annotation(private, config["cases"][0])
    config["cases"][0]["permissions"]["annotation"] = "unknown"
    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", forbid_open)
        result = intake.prepare_intake(config, private)
    assert result["readiness"]["status"] == "blocked"
    config["cases"][0]["permissions"]["annotation"] = "granted"
    result = intake.prepare_intake(config, private)
    assert result["readiness"]["status"] == "ready"
    assert set(result["manifest"]["cases"][0]["labelEligibility"].values()) == {"unknown"}


@pytest.mark.parametrize("fault", ["wrong-source", "wrong-sheet", "wrong-size", "wrong-schema", "duplicate-json", "bad-reference", "changed-hash"])
def test_reference_identity_and_schema_must_be_verified_without_rewriting_labels(tmp_path, fault):
    private, config = sources(tmp_path)
    config = complete(config)
    case = config["cases"][0]
    path = annotation(private, case, source_hash="b" * 64 if fault == "wrong-source" else None,
                      width=22 if fault == "wrong-size" else 20,
                      document_id="other-sheet" if fault == "wrong-sheet" else None)
    raw = json.loads(path.read_text())
    if fault == "wrong-schema":
        raw["schema"] = "invented-reference/1"
    elif fault == "bad-reference":
        raw["objects"] = [{"id": "bad", "label": "room", "geometry": {"type": "polygon", "points": [[1, 1], [2, 2]]}}]
    if fault == "duplicate-json":
        path.write_text('{"schema":"ghx.annotation/1","schema":"fake"}')
    else:
        path.write_text(json.dumps(raw))
    if fault == "changed-hash":
        case["annotation"]["sha256"] = "c" * 64
    before = path.read_bytes()
    case["labelEligibility"]["room"] = "complete"
    result = intake.prepare_intake(config, private)
    assert result["readiness"]["status"] == "blocked" and not result["manifest"]["cases"]
    assert path.read_bytes() == before


def test_exif_orientation_is_checked_without_reassigning_scale(tmp_path):
    from PIL import Image
    private, config = sources(tmp_path)
    path = private / "rotated.jpg"
    image = Image.new("RGB", (20, 10), "white")
    exif = Image.Exif()
    exif[274] = 6
    image.save(path, exif=exif)
    config = complete(config)
    config["cases"][0]["source"]["path"] = path.name
    result = intake.prepare_intake(config, private)
    assert result["readiness"]["status"] == "ready"
    assert result["readiness"]["cases"][0]["sourceInspection"]["orientedSize"] == [10, 20]
    assert result["manifest"]["cases"][0]["scale"]["metresPerPixel"] is None


def test_existing_validator_enforces_split_family_and_source_hash_disjointness(tmp_path):
    private, config = sources(tmp_path, 2)
    config = complete(config)
    config["cases"][1].update(split="final", priorExposure="unseen")
    with pytest.raises(ManifestError, match="sourceGroup"):
        intake.prepare_intake(config, private)
    config["cases"][1]["sourceGroup"] = "different-provider"
    config["cases"][1]["familyId"] = config["cases"][0]["familyId"]
    with pytest.raises(ManifestError, match="familyId"):
        intake.prepare_intake(config, private)


def test_excluded_case_requires_predeclared_hash_and_never_opens_bytes(tmp_path, monkeypatch):
    private, config = sources(tmp_path)
    config = complete(config)
    case = config["cases"][0]
    case.update(split="excluded")
    case["source"]["sha256"] = "e" * 64
    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", forbid_open)
        result = intake.prepare_intake(config, private)
    assert result["readiness"]["status"] == "blocked"  # no nonexcluded cases
    assert result["readiness"]["cases"][0]["status"] == "excluded"
    assert result["readiness"]["validation"]["counts"]["readyGenuineFamilies"] == 0


def test_write_outputs_only_metadata_to_new_directory_and_preserves_inputs(tmp_path):
    private, config = sources(tmp_path)
    config = complete(config)
    original = {path.name: path.read_bytes() for path in private.iterdir()}
    output = tmp_path / "intake"
    result = intake.write_intake(config, private, output)
    assert result["readiness"]["status"] == "ready"
    assert {path.name for path in output.iterdir()} == {"intake-config.json", "cohort-manifest.json", "readiness.json"}
    assert original == {path.name: path.read_bytes() for path in private.iterdir()}
    with pytest.raises(intake.IntakeError, match="new directory"):
        intake.write_intake(config, private, output)


def test_cli_discovery_blocked_then_explicit_edit_ready(tmp_path, capsys):
    private, _ = sources(tmp_path)
    template_out = tmp_path / "template"
    assert intake.main(["--private-root", str(private), "--files", "plan-1.png", "--out", str(template_out)]) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "blocked"
    config = complete(intake.load_config(template_out / "intake-config.json"))
    edit = tmp_path / "edited.json"
    edit.write_text(json.dumps(config))
    ready_out = tmp_path / "ready"
    assert intake.main(["--private-root", str(private), "--config", str(edit), "--out", str(ready_out)]) == 0
    assert json.loads(capsys.readouterr().out)["manifestCases"] == 1
    assert json.loads((ready_out / "readiness.json").read_text())["status"] == "ready"


@pytest.mark.parametrize("fault", ["unknown-field", "missing-permission", "false-scale", "missing-annotation", "duplicate-id", "bad-kind"])
def test_invalid_metadata_rejected_before_source_bytes_open(tmp_path, monkeypatch, fault):
    private, config = sources(tmp_path)
    config = complete(config)
    case = config["cases"][0]
    if fault == "unknown-field": case["autoGrant"] = True
    elif fault == "missing-permission": del case["permissions"]["annotation"]
    elif fault == "false-scale": case["scale"]["metresPerPixel"] = True
    elif fault == "missing-annotation": case["labelEligibility"]["room"] = "complete"
    elif fault == "duplicate-id": config["cases"].append(copy.deepcopy(case))
    elif fault == "bad-kind": case["kind"] = "assumed-genuine"
    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", forbid_open)
        with pytest.raises(intake.IntakeError):
            intake.prepare_intake(config, private)


def test_empty_selected_directory_remains_blocked(tmp_path):
    private = tmp_path / "empty"
    private.mkdir()
    result = intake.prepare_intake(intake.create_template(private, directory="."), private)
    assert result["readiness"]["status"] == "blocked"
    assert result["readiness"]["selectedCaseCount"] == 0 and result["manifest"]["cases"] == []


def test_pdf_selection_is_rejected_without_conversion(tmp_path):
    private = tmp_path / "private"
    private.mkdir()
    path = private / "plan.pdf"
    path.write_bytes(b"%PDF-1.7 test fixture")
    before = path.read_bytes()
    with pytest.raises(intake.IntakeError, match="no PDF conversion"):
        intake.create_template(private, files=[path.name])
    assert path.read_bytes() == before and list(private.iterdir()) == [path]


@pytest.mark.parametrize("raw", ['{"schema":1,"schema":2}', '{"x":NaN}', '{"x":Infinity}'])
def test_config_json_rejects_duplicate_keys_and_nonfinite_constants(tmp_path, raw):
    path = tmp_path / "config.json"
    path.write_text(raw)
    with pytest.raises(intake.IntakeError):
        intake.load_config(path)
