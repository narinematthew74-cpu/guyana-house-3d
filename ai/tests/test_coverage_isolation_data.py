"""Input-integrity tests; constructed bytes are synthetic, never accuracy data."""
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from ghai.benchmark.manifest import assert_training_disjoint
from ghai.realworld.coverage_isolation_data import (
    ManifestError, load_manifest, load_protocol, reservation_manifest,
    validate_manifest, validate_protocol, write_reservations,
)

EXPERIMENT = Path(__file__).resolve().parents[1] / "experiments" / "coverage-isolation-v1"


def asset(root, name, content):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return {"path": name, "sha256": hashlib.sha256(content).hexdigest()}


def case(root, name="independent-a", split="development"):
    return {
        "caseId": name, "familyId": f"family-{name}", "sourceGroup": f"provider-{name}",
        "split": split, "kind": "synthetic-regression",
        "source": asset(root, f"private/{name}.png", f"synthetic regression source {name}".encode()),
        "annotation": None, "oracle": None, "cache": None,
        "permissions": {"evaluation": "granted", "annotation": "unknown", "training": "denied", "redistribution": "denied"},
        "labelEligibility": {label: "unknown" for label in ("room", "wall", "door", "window")},
        "scale": {"metresPerPixel": None, "coordinateFrame": "prepared-sheet-pixels", "basis": "unknown", "evidence": None},
        "sheetId": "ground-plan", "floorId": "L0", "viewId": "plan",
        "tags": ["synthetic", "integrity-only"], "priorExposure": "unseen",
    }


def manifest(*cases):
    return {"schema": "ghai.coverage-isolation-cohort/1", "cohortId": "independent-integrity-tests",
            "researchOnly": True, "trainingAllowed": False, "cases": list(cases)}


def test_committed_empty_intake_is_valid_and_explicitly_blocked(tmp_path):
    report = load_manifest(EXPERIMENT / "intake-template.json", tmp_path)
    assert report["status"] == "blocked"
    assert report["cases"] == []
    assert report["counts"]["genuineFamilies"] == 0
    assert report["counts"]["readyCases"] == 0
    assert "No cases supplied" in report["problems"][0]
    assert list(tmp_path.iterdir()) == []


def test_protocol_is_explicit_bounded_and_does_not_change_the_input():
    protocol = load_protocol(EXPERIMENT / "protocol.json")
    original = copy.deepcopy(protocol)
    validated = validate_protocol(protocol)
    assert validated == original and protocol == original and validated is not protocol
    assert validated["extractorId"] == "production-e0"
    assert validated["arms"] == ["A", "B", "C"]


@pytest.mark.parametrize("key,value", [("trainingAllowed", True), ("researchOnly", 1),
    ("productionChangesAllowed", True), ("extractorId", "experimental"), ("arms", ["A", "C"]),
    ("classes", ["background", "room", "door", "window", "wall"]), ("inputSize", True),
    ("maxSide", 0), ("tileOverlap", 1024), ("adapt", "yes")])
def test_unsafe_or_confounded_protocol_changes_are_rejected(key, value):
    protocol = load_protocol(EXPERIMENT / "protocol.json")
    protocol[key] = value
    with pytest.raises(ManifestError):
        validate_protocol(protocol)


def test_protocol_resource_limits_cannot_be_unbounded():
    protocol = load_protocol(EXPERIMENT / "protocol.json")
    protocol["limits"]["maximumTiles"] = 10**20
    with pytest.raises(ManifestError, match="maximumTiles"):
        validate_protocol(protocol)


@pytest.mark.parametrize("key,value", [("maximumSourcePixels", 12_000_001), ("maximumTiles", 197)])
def test_protocol_never_exceeds_cache_capacity(key, value):
    protocol = load_protocol(EXPERIMENT / "protocol.json")
    protocol["limits"][key] = value
    with pytest.raises(ManifestError, match=key):
        validate_protocol(protocol)


def test_ready_synthetic_case_keeps_unknown_labels_and_scale_without_accuracy_claim(tmp_path):
    item = case(tmp_path)
    data = manifest(item)
    original = copy.deepcopy(data)
    report = validate_manifest(data, tmp_path)
    assert report["status"] == "ready"
    assert report["counts"]["genuineFamilies"] == 0
    assert report["counts"]["syntheticCases"] == 1
    assert report["caseResults"][0]["unscorableClasses"] == ["room", "wall", "door", "window"]
    assert report["caseResults"][0]["assets"]["source"]["verified"] is True
    assert report["cases"][0]["scale"]["metresPerPixel"] is None
    assert data == original
    report["cases"][0]["familyId"] = "edited report"
    assert data == original


def test_metadata_only_validation_is_not_permission_to_process(tmp_path):
    item = case(tmp_path)
    result = validate_manifest(manifest(item), tmp_path, verify_files=False)
    assert result["status"] == "blocked"
    assert result["caseResults"][0]["assets"]["source"]["verified"] is False


def test_missing_roots_files_and_requested_assets_are_blocked_not_success(tmp_path):
    item = case(tmp_path)
    no_root = validate_manifest(manifest(item))
    assert no_root["status"] == "blocked" and "Private root" in no_root["problems"][0]
    Path(tmp_path / item["source"]["path"]).unlink()
    missing = validate_manifest(manifest(item), tmp_path, required_assets=("source", "oracle", "cache"))
    assert missing["status"] == "blocked"
    assert any("Missing or non-regular source" in issue for issue in missing["problems"])
    assert any("Required oracle" in issue for issue in missing["problems"])
    assert any("Required cache" in issue for issue in missing["problems"])


@pytest.mark.parametrize("role", ["source", "annotation", "oracle", "cache"])
def test_source_reference_oracle_and_cache_hash_tampering_is_rejected(tmp_path, role):
    item = case(tmp_path)
    if role != "source":
        item[role] = asset(tmp_path, f"private/{role}.bin", f"frozen {role}".encode())
        item["permissions"]["annotation"] = "granted"
    (tmp_path / item[role]["path"]).write_bytes(b"changed evidence")
    with pytest.raises(ManifestError, match="SHA-256 mismatch"):
        validate_manifest(manifest(item), tmp_path)


@pytest.mark.parametrize("identity", ["familyId", "sourceGroup", "source", "annotation", "oracle", "cache"])
def test_relabelling_cannot_move_shared_identity_across_splits(tmp_path, identity):
    first, second = case(tmp_path, "first"), case(tmp_path, "second", "final")
    if identity in ("familyId", "sourceGroup", "source"):
        second[identity] = first[identity]
    else:
        shared = asset(tmp_path, f"private/shared-{identity}.bin", identity.encode())
        first[identity] = second[identity] = shared
        first["permissions"]["annotation"] = second["permissions"]["annotation"] = "granted"
    with pytest.raises(ManifestError, match="Split leakage"):
        validate_manifest(manifest(first, second), tmp_path)


def test_duplicate_source_cannot_inflate_independent_family_count(tmp_path):
    first, second = case(tmp_path, "first"), case(tmp_path, "second")
    second["source"] = first["source"]
    with pytest.raises(ManifestError, match="conflicting familyId"):
        validate_manifest(manifest(first, second), tmp_path)


def test_related_sheets_with_one_family_and_split_remain_one_family(tmp_path):
    first, second = case(tmp_path, "original"), case(tmp_path, "updated")
    for item in (first, second):
        item["kind"] = "genuine"
        item["familyId"] = "same-house"
        item["sourceGroup"] = "same-drafter"
    report = validate_manifest(manifest(first, second), tmp_path)
    assert report["status"] == "ready"
    assert report["counts"]["genuineFamilies"] == 1
    assert report["counts"]["readyGenuineFamilies"] == 1


@pytest.mark.parametrize("unsafe", ["../other.png", "/absolute.png", "C:\\private\\scan.png", "a\\b.png", "a//b.png", "a/./b.png", "a/../b.png", "~private/source.png", "."])
def test_private_paths_cannot_traverse_or_alias_the_root(tmp_path, unsafe):
    item = case(tmp_path)
    item["source"]["path"] = unsafe
    with pytest.raises(ManifestError, match="relative private path"):
        validate_manifest(manifest(item), tmp_path)


def test_private_path_cannot_escape_through_a_symlink(tmp_path):
    private = tmp_path / "private-root"
    private.mkdir()
    item = case(private)
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"outside")
    link = private / "escape.bin"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("Test environment does not permit symlink creation")
    item["source"] = {"path": "escape.bin", "sha256": hashlib.sha256(b"outside").hexdigest()}
    with pytest.raises(ManifestError, match="escapes private_root"):
        validate_manifest(manifest(item), private)


def test_output_case_identity_cannot_be_used_as_a_path_traversal(tmp_path):
    item = case(tmp_path)
    item["caseId"] = "../output-escape"
    with pytest.raises(ManifestError, match="safe ASCII identifier"):
        validate_manifest(manifest(item), tmp_path)


def test_each_permission_is_explicit_and_training_rights_do_not_authorize_evaluation(tmp_path):
    item = case(tmp_path)
    item["permissions"]["training"] = "granted"
    item["permissions"]["evaluation"] = "unknown"
    report = validate_manifest(manifest(item), tmp_path)
    assert report["status"] == "blocked"
    assert report["trainingAllowed"] is False
    assert any("Evaluation permission" in problem for problem in report["problems"])
    del item["permissions"]["redistribution"]
    with pytest.raises(ManifestError, match="permissions requires exactly"):
        validate_manifest(manifest(item), tmp_path)


def test_denied_evaluation_and_exclusions_do_not_open_source_pixels(tmp_path, monkeypatch):
    from ghai.realworld import coverage_isolation_data
    item = case(tmp_path)
    def forbidden(_):
        raise AssertionError("Source pixels must remain unopened")
    monkeypatch.setattr(coverage_isolation_data, "digest", forbidden)
    item["permissions"]["evaluation"] = "denied"
    assert validate_manifest(manifest(item), tmp_path)["status"] == "blocked"
    item["permissions"]["evaluation"] = "granted"
    item["split"] = "excluded"
    assert validate_manifest(manifest(item), tmp_path)["status"] == "blocked"


def test_unknown_and_incomplete_class_declarations_are_never_fabricated_truth(tmp_path):
    item = case(tmp_path)
    del item["labelEligibility"]["window"]
    with pytest.raises(ManifestError, match="labelEligibility requires exactly"):
        validate_manifest(manifest(item), tmp_path)
    item["labelEligibility"]["window"] = "complete"
    with pytest.raises(ManifestError, match="require an annotation asset"):
        validate_manifest(manifest(item), tmp_path)


def test_reference_use_is_blocked_when_annotation_permission_is_not_granted(tmp_path):
    item = case(tmp_path)
    item["annotation"] = asset(tmp_path, "private/reference.json", b"synthetic reference")
    item["labelEligibility"]["room"] = "complete"
    report = validate_manifest(manifest(item), tmp_path)
    assert report["status"] == "blocked"
    assert any("Annotation/oracle permission" in problem for problem in report["problems"])


@pytest.mark.parametrize("mpp", [True, False, 0, -0.1, float("nan"), float("inf")])
def test_confirmed_scale_must_be_finite_and_explicitly_measured(tmp_path, mpp):
    item = case(tmp_path)
    item["scale"] = {"metresPerPixel": mpp, "coordinateFrame": "prepared-sheet-pixels", "basis": "confirmed", "evidence": "Independent prepared-sheet anchor"}
    with pytest.raises(ManifestError):
        validate_manifest(manifest(item), tmp_path)


def test_prepared_scale_cannot_be_silently_interpreted_as_source_scale(tmp_path):
    item = case(tmp_path)
    item["scale"] = {"metresPerPixel": 0.025, "coordinateFrame": "source-image-pixels", "basis": "confirmed", "evidence": "Measured anchor"}
    with pytest.raises(ManifestError, match="coordinateFrame"):
        validate_manifest(manifest(item), tmp_path)
    item["scale"]["coordinateFrame"] = "prepared-sheet-pixels"
    assert validate_manifest(manifest(item), tmp_path)["status"] == "ready"
    item["scale"]["basis"] = "unknown"
    with pytest.raises(ManifestError, match="scale.basis"):
        validate_manifest(manifest(item), tmp_path)


def test_final_cases_cannot_be_previously_exposed_development_data(tmp_path):
    item = case(tmp_path, split="final")
    item["priorExposure"] = "development"
    with pytest.raises(ManifestError, match="explicitly unseen"):
        validate_manifest(manifest(item), tmp_path)


def test_exclusions_remain_visible_and_do_not_invent_ready_data(tmp_path):
    item = case(tmp_path, split="excluded")
    report = validate_manifest(manifest(item), tmp_path)
    assert report["status"] == "blocked"
    assert report["counts"]["excludedCases"] == 1
    assert report["caseResults"][0]["excluded"] is True
    assert report["caseResults"][0]["status"] == "blocked"


def test_duplicate_json_keys_and_nonfinite_json_are_rejected(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text('{"schema":"first","schema":"second"}')
    with pytest.raises(ManifestError, match="Duplicate JSON key"):
        load_manifest(path, tmp_path)
    path.write_text('{"untrusted":NaN}')
    with pytest.raises(ManifestError, match="Nonfinite JSON"):
        load_manifest(path, tmp_path)


def test_reservations_use_existing_exclusion_contract_without_opening_sealed_assets(tmp_path):
    item = case(tmp_path)
    data = manifest(item)
    reservations = tmp_path / "reservations"
    path = reservations / "coverage.json"
    created = write_reservations(path, data)
    assert created["schema"] == "ghx.benchmark-manifest/1"
    assert created["examples"] == []
    assert created["syntheticDiagnostics"][0]["kind"] == "synthetic-regression"
    row = SimpleNamespace(exampleId="relabelled", dataset="different-dataset", sourceId="different-family", metadata={})
    with pytest.raises(ValueError, match="Benchmark leakage"):
        assert_training_disjoint([(tmp_path / item["source"]["path"], None, row)], reservations)
    original = path.read_bytes()
    with pytest.raises(FileExistsError):
        write_reservations(path, data)
    assert path.read_bytes() == original
    # Building reservation metadata does not read or require sealed pixels.
    (tmp_path / item["source"]["path"]).unlink()
    assert reservation_manifest(data) == created


def test_unknown_fields_and_duplicate_case_ids_are_rejected(tmp_path):
    item = case(tmp_path)
    data = manifest(item, copy.deepcopy(item))
    with pytest.raises(ManifestError, match="Duplicate caseId"):
        validate_manifest(data, tmp_path)
    data = manifest(item)
    data["allowTraining"] = True
    with pytest.raises(ManifestError, match="requires exactly"):
        validate_manifest(data, tmp_path)
