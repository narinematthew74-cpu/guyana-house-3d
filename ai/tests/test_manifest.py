import copy
import json
import struct
import zlib

import pytest
from conftest import AI
from pydantic import ValidationError

from ghai import manifest as mf
from ghai.schemas import ExternalDataset, Manifest, ManifestEntry
from ghai.synthetic import synthetic_manifest_entry

INTAKE = json.loads((AI / "templates" / "intake.example.json").read_text(encoding="utf-8"))


def tiny_png(w=3, h=2) -> bytes:
    """A valid greyscale PNG without needing Pillow."""
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\xff" * w for _ in range(h))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def entry(**over):
    """A valid real-plan entry (written permission, redacted) with overrides."""
    e = copy.deepcopy(INTAKE)
    e.update({"license": e["provenance"]["license"], "commercialUseAllowed": True, "permissionVerified": True, "fileType": "png",
              "hasFloorPlan": True, "hasElevation": False, "hasSection": False, "hasRoofPlan": False, "hasSitePlan": False,
              "sheets": [{"id": "gy-0001-L0", "kind": "floor_plan", "level": "L0", "file": "raw/gy-0001/gy-0001-L0.png", "fileType": "png", "sha256": "a" * 64}]})
    e["provenance"]["anonymizationStatus"] = "redacted"
    prov = over.pop("provenance", {})
    e["provenance"].update(prov)
    e.update(over)
    return e


def test_committed_manifests_are_valid():
    for p in (AI / "datasets" / "manifests").glob("*.json"):
        raw = json.loads(p.read_text(encoding="utf-8"))
        if raw.get("schema") == "ghx.external-datasets/1":
            for d in raw["datasets"]:
                ExternalDataset.model_validate(d)
            continue
        rep = mf.validate_manifest(raw)
        assert rep.ok, (p.name, rep.errors)


def test_real_plans_manifest_is_honest_about_being_empty():
    m = mf.load_manifest(AI / "datasets" / "manifests" / "real-plans.json")
    assert m.entries == []


def test_external_datasets_record_licences_and_cubicasa_is_not_production():
    raw = json.loads((AI / "datasets" / "manifests" / "external-datasets.json").read_text(encoding="utf-8"))
    cubi = next(d for d in raw["datasets"] if d["name"] == "CubiCasa5K")
    d = ExternalDataset.model_validate(cubi)
    assert d.commercialUseAllowed is False and d.inProductionDataset is False
    assert "production_training" not in d.allowedUse
    assert "NC" in d.license and d.licenseCheckedOn
    with pytest.raises(ValidationError):
        ExternalDataset.model_validate({**cubi, "allowedUse": ["production_training"]})
    with pytest.raises(ValidationError):
        ExternalDataset.model_validate({**cubi, "inProductionDataset": True})


def test_valid_entry():
    ManifestEntry.model_validate(entry(split="train"))


@pytest.mark.parametrize(
    "over,msg",
    [
        ({"provenance": {"permissionStatus": "granted_verbal"}, "permissionVerified": False}, "written permission"),
        ({"provenance": {"permissionStatus": "not_requested", "commercialUseAllowed": False}, "commercialUseAllowed": False, "permissionVerified": False}, "trainingUseAllowed"),
        ({"license": "something else"}, "license must match"),
        ({"commercialUseAllowed": False}, "commercialUseAllowed must match"),
        ({"permissionVerified": False}, "permissionVerified must be true"),
        ({"split": "train", "provenance": {"anonymizationStatus": "not_reviewed"}}, "personal data"),
        ({"split": "test", "provenance": {"anonymizationStatus": "contains_personal_data"}}, "personal data"),
        ({"sourceType": "synthetic"}, "not_needed_synthetic"),
        ({"id": "x"}, "id"),
        ({"storeys": 0}, "storeys"),
        ({"fileType": "gif"}, "fileType"),
    ],
)
def test_rights_rules(over, msg):
    with pytest.raises(ValidationError) as e:
        ManifestEntry.model_validate(entry(**over))
    assert msg in str(e.value)


def test_no_training_permission_means_no_split():
    e = entry(split="validation", commercialUseAllowed=False, permissionVerified=False,
              provenance={"permissionStatus": "requested", "commercialUseAllowed": False, "trainingUseAllowed": False})
    with pytest.raises(ValidationError, match="unassigned"):
        ManifestEntry.model_validate(e)
    e["split"] = "unassigned"
    ManifestEntry.model_validate(e)


def test_unknown_fields_are_rejected():
    e = entry()
    e["ownerPhone"] = "555-0100"
    with pytest.raises(ValidationError):
        ManifestEntry.model_validate(e)


def _manifest(entries):
    return {"schema": "ghx.manifest/1", "dataset": "t", "description": "t", "taxonomyVersion": "1.0.0", "entries": entries}


def test_dataset_level_checks():
    a = entry(id="gy-0001")
    b = entry(id="gy-0002")
    rep = mf.validate_manifest(_manifest([a, b]))
    assert any("same file" in e for e in rep.errors)
    with pytest.raises(ValidationError, match="duplicate"):
        Manifest.model_validate(_manifest([a, a]))
    c = entry(id="gy-0003", annotationStatus="annotated", annotationVersion=None)
    c["sheets"][0]["sha256"] = "b" * 64
    assert any("annotationVersion" in e for e in mf.validate_manifest(_manifest([c])).errors)


def test_synthetic_entries_are_labelled_synthetic():
    e = ManifestEntry.model_validate(synthetic_manifest_entry("synth-0001", "c" * 64, 100, 100, 0.025, "train"))
    assert e.sourceType == "synthetic" and e.provenance.permissionStatus == "not_needed_synthetic"
    assert "Not a real building" in e.sourceDescription


def test_ingest_copies_originals_untouched_and_starts_unassigned(tmp_path):
    src = tmp_path / "in" / "scan.png"
    src.parent.mkdir()
    src.write_bytes(tiny_png())
    before = src.read_bytes()
    intake = copy.deepcopy(INTAKE)
    intake["sheets"] = intake["sheets"][:1]
    intake["split"] = "train"  # ignored: ingest never assigns a split
    e = mf.ingest(intake, [src], root=tmp_path / "data")
    assert src.read_bytes() == before
    copied = tmp_path / "data" / e.sheets[0].file
    assert copied.read_bytes() == before
    assert e.sheets[0].sha256 == mf.sha256_file(src)
    assert e.split == "unassigned" and e.provenance.originalFilename == "scan.png"
    assert e.sheets[0].id == "gy-0001-L0" and e.hasFloorPlan
    rep = mf.validate_manifest(_manifest([e.model_dump()]), root=tmp_path / "data", check_files=True)
    assert rep.ok, rep.errors
    copied.write_bytes(b"edited")
    rep = mf.validate_manifest(_manifest([e.model_dump()]), root=tmp_path / "data", check_files=True)
    assert any("sha256" in x for x in rep.errors)


def test_ingest_rejects_unsupported_files(tmp_path):
    f = tmp_path / "plan.dwg"
    f.write_bytes(b"x")
    intake = copy.deepcopy(INTAKE)
    intake["sheets"] = intake["sheets"][:1]
    with pytest.raises(ValueError, match="unsupported"):
        mf.ingest(intake, [f], root=tmp_path)


def test_ingest_rejects_corrupt_images(tmp_path):
    pytest.importorskip("PIL")
    f = tmp_path / "plan.png"
    f.write_bytes(b"not a png")
    intake = copy.deepcopy(INTAKE)
    intake["sheets"] = intake["sheets"][:1]
    with pytest.raises(ValueError, match="not a readable"):
        mf.ingest(intake, [f], root=tmp_path / "data")


def test_split_assignment_is_deterministic_and_respects_rights():
    ok = entry(id="gy-0001", split="unassigned")
    no_rights = entry(id="gy-0002", split="unassigned", commercialUseAllowed=False, permissionVerified=False,
                      provenance={"permissionStatus": "requested", "commercialUseAllowed": False, "trainingUseAllowed": False})
    no_rights["sheets"][0]["sha256"] = "d" * 64
    pii = entry(id="gy-0003", split="unassigned", provenance={"anonymizationStatus": "not_reviewed"})
    pii["sheets"][0]["sha256"] = "e" * 64
    m = Manifest.model_validate(_manifest([ok, no_rights, pii]))
    m2, notes = mf.assign_splits(m)
    splits = {e.id: e.split for e in m2.entries}
    assert splits["gy-0001"] in ("train", "validation", "test")
    assert splits["gy-0002"] == "unassigned" and splits["gy-0003"] == "unassigned"
    assert mf.assign_splits(m)[0].model_dump() == m2.model_dump()
    assert mf.split_for("gy-0001") == splits["gy-0001"]
    counts = {}
    for i in range(2000):
        s = mf.split_for(f"p-{i}")
        counts[s] = counts.get(s, 0) + 1
    assert 0.65 < counts["train"] / 2000 < 0.75


def test_commercial_filter():
    a = entry(id="gy-0001", split="train")
    b = entry(id="gy-0002", split="train", commercialUseAllowed=False, license="Written permission — research only",
              provenance={"commercialUseAllowed": False, "license": "Written permission — research only"})
    b["sheets"][0]["sha256"] = "f" * 64
    m = Manifest.model_validate(_manifest([a, b]))
    assert [e.id for e in mf.training_entries(m, "train")] == ["gy-0001", "gy-0002"]
    assert [e.id for e in mf.training_entries(m, "train", commercial=True)] == ["gy-0001"]
