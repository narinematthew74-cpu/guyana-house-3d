"""The command line, end to end: source → intake → redaction → scale → CVAT import → quality →
workflow → split → manifests → report; and the synthetic train/evaluate path."""

import json

import pytest
from conftest import AI, SOURCE, tiny_png

from ghai.cli import main
from ghai.schemas import SCHEMA_MODELS


def test_committed_json_schemas_are_current():
    names = {p.name.split(".")[0] for p in (AI / "schemas").glob("*.schema.json")}
    assert names == set(SCHEMA_MODELS)
    for name, model in SCHEMA_MODELS.items():
        committed = json.loads((AI / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8"))
        assert committed == json.loads(json.dumps(model.model_json_schema(by_alias=True))), f"ai/schemas/{name}.schema.json is stale: run python -m ghai schemas"


def test_committed_registry_is_valid_and_honest(capsys):
    root = AI / "datasets"
    assert main(["--root", str(root), "verify"]) == 0
    assert list((root / "registry" / "houses").glob("HP-*.json")) == []  # no real plans yet
    ext = json.loads((root / "registry" / "external-datasets.json").read_text(encoding="utf-8"))
    from ghai.schemas import ExternalDataset

    cubi = ExternalDataset.model_validate(next(d for d in ext["datasets"] if d["name"] == "CubiCasa5K"))
    assert not cubi.commercialUseAllowed and not cubi.inProductionDataset and "production_training" not in cubi.allowedUse


def test_full_real_plan_flow(tmp_path, capsys, monkeypatch):
    import ghai.intake as intake_mod
    import ghai.quality as quality_mod
    from ghai.schemas import DocQuality

    # Image checks need Pillow; make them deterministic here so the flow runs everywhere.
    monkeypatch.setattr(intake_mod, "check_document", lambda *a, **k: DocQuality(status="pass"))
    monkeypatch.setattr(quality_mod, "check_document", lambda *a, **k: DocQuality(status="pass"))
    root = tmp_path / "data"
    R = ["--root", str(root)]
    src = tmp_path / "source.json"
    src.write_text(json.dumps({k: v for k, v in SOURCE.items() if k != "sourceId"}))
    assert main([*R, "source-add", "--form", str(src)]) == 0
    incoming = tmp_path / "in"
    incoming.mkdir()
    for lvl, w in (("L0", 500), ("L1", 501)):
        (incoming / f"demo-0001-{lvl}.png").write_bytes(tiny_png(w, 400))
    form = json.loads((AI / "templates" / "intake.example.json").read_text(encoding="utf-8"))
    form["documents"] = [{"file": str(incoming / f"demo-0001-{l}.png"), "kind": "floor_plan", "level": l, "redaction": {"status": "not_reviewed"}} for l in ("L0", "L1")]
    fp = tmp_path / "intake.json"
    fp.write_text(json.dumps(form))
    assert main([*R, "intake", "--form", str(fp)]) == 0
    out = capsys.readouterr().out
    assert "House ID:     HP-000001" in out and "Ready for annotation? NO" in out
    for d in ("HP-000001-D01", "HP-000001-D02"):
        assert main([*R, "redact", "HP-000001", "--doc", d, "--none-found", "--by", "MN"]) == 0
        assert main([*R, "set-scale", "HP-000001", "--doc", d, "--mpp", "0.02", "--basis", "stated_scale"]) == 0
    assert main([*R, "quality-check"]) == 0
    assert "ready for annotation: 1" in capsys.readouterr().out
    # The fixture CVAT export uses the original file names; import maps them to the house's documents.
    assert main([*R, "import-cvat", str(AI / "tests" / "fixtures" / "cvat_two_storey.xml"), "--annotator", "AB"]) == 0
    out = capsys.readouterr().out
    assert "'furniture'" in out and "HP-000001-D01: 13 objects" in out
    assert main([*R, "normalize", "HP-000001"]) == 0
    assert "connects" in capsys.readouterr().out
    plan = root / "houses" / "HP-000001" / "annotations" / "HP-000001.normalized-plan.json"
    assert main(["to-house", str(plan), "--out", str(tmp_path / "p.json")]) == 0
    assert json.loads((tmp_path / "p.json").read_text())["project"]["house"]["source"]["kind"] == "normalized-plan"
    # workflow
    assert main([*R, "status", "HP-000001", "self_reviewed", "--by", "AB"]) == 0
    assert main([*R, "status", "HP-000001", "expert_reviewed", "--by", "AB"]) == 1
    assert main([*R, "status", "HP-000001", "expert_reviewed", "--by", "CD"]) == 0
    assert main([*R, "status", "HP-000001", "accepted", "--by", "CD"]) == 0
    assert main([*R, "split"]) == 0
    assert main([*R, "verify", "--check-files"]) == 0
    assert main([*R, "build-manifest"]) == 0
    assert main([*R, "dataset-report"]) == 0
    out = capsys.readouterr().out
    assert "Total unique houses | 1 (2 documents)" in out and "Accepted | 1" in out
    # the original files were never changed
    assert (incoming / "demo-0001-L0.png").read_bytes() == tiny_png(500, 400)


def test_synthetic_train_and_evaluate_path(tmp_path, capsys):
    pytest.importorskip("sklearn")
    pytest.importorskip("cv2")
    R = ["--root", str(tmp_path / "data"), "--synthetic"]
    assert main([*R, "synth", "--n", "12"]) == 0
    assert main([*R, "verify"]) == 0
    assert main([*R, "build-manifest"]) == 0
    mdir = tmp_path / "data" / "synthetic" / "registry" / "manifests"
    tm = next(mdir.glob("TM-*.json"))
    fe = next(mdir.glob("FE-*.json"))
    model = tmp_path / "m.joblib"
    assert main([*R, "train", "--manifest", str(fe), "--out", str(model)]) == 1  # the test set never trains
    assert main([*R, "train", "--manifest", str(tm), "--out", str(model), "--per-class", "600", "--augment-copies", "0"]) == 0
    meta = json.loads(model.with_suffix(".json").read_text())
    assert meta["data"]["manifestId"] == tm.stem and meta["canonicalMetresPerPixel"] == 0.025
    rep = tmp_path / "reports"
    assert main([*R, "evaluate", "--manifest", str(tm), "--model", str(model), "--report-dir", str(rep)]) == 0
    assert (rep / "synthetic-validation.md").exists()
    assert main([*R, "evaluate", "--manifest", str(fe), "--model", str(model), "--report-dir", str(rep)]) == 1
    assert "held-out test set" in capsys.readouterr().out
    assert main([*R, "evaluate", "--manifest", str(fe), "--model", str(model), "--report-dir", str(rep), "--final", "--by", "MN"]) == 0
    log = json.loads((tmp_path / "data" / "synthetic" / "registry" / "test-evaluations.json").read_text())
    assert len(log) == 1 and log[0]["by"] == "MN"


def test_templates_are_valid():
    from ghai.schemas import Source

    src = {k: v for k, v in json.loads((AI / "templates" / "source.example.json").read_text(encoding="utf-8")).items() if not k.startswith("$")}
    Source.model_validate({**src, "sourceId": "SRC-0001"})
    form = json.loads((AI / "templates" / "intake.example.json").read_text(encoding="utf-8"))
    from ghai.intake import REQUIRED

    assert all(k in form for k in REQUIRED) and form["documents"]


def test_box_redaction_keeps_the_original_and_records_metadata(tmp_path, capsys):
    pytest.importorskip("PIL")
    from PIL import Image

    from ghai.dedupe import sha256_file
    from ghai.registry import Registry

    root = tmp_path / "data"
    R = ["--root", str(root)]
    src = tmp_path / "source.json"
    src.write_text(json.dumps({k: v for k, v in SOURCE.items() if k != "sourceId"}))
    main([*R, "source-add", "--form", str(src)])
    img = tmp_path / "plan.png"
    Image.new("L", (1600, 1200), 255).save(img)
    form = {"sourceId": "SRC-0001", "permissionStatus": "granted_written", "license": SOURCE["license"], "commercialUseAllowed": True, "trainingUseAllowed": True,
            "acquisitionDate": "2026-09-30", "country": "GY", "documents": [{"file": str(img), "kind": "floor_plan", "level": "L0"}]}
    fp = tmp_path / "f.json"
    fp.write_text(json.dumps(form))
    assert main([*R, "intake", "--form", str(fp)]) == 0
    reg = Registry(root)
    before = sha256_file(root / reg.house("HP-000001").documents[0].sourceFile)
    assert main([*R, "redact", "HP-000001", "--doc", "HP-000001-D01", "--box", "10,10,300,80", "--by", "MN"]) == 0
    d = reg.house("HP-000001").documents[0]
    assert d.redaction.status == "contains_personal_data" and d.redaction.boxes == [[10, 10, 300, 80]]
    assert main([*R, "redact", "HP-000001", "--doc", "HP-000001-D01", "--box", "1200,1100,1590,1190", "--all-removed", "--by", "MN"]) == 0
    d = reg.house("HP-000001").documents[0]
    assert d.redaction.status == "redacted" and len(d.redaction.boxes) == 2 and d.redaction.by == "MN"
    red = Image.open(root / d.redaction.redactedFile).convert("L")
    assert red.getpixel((50, 40)) == 0 and red.getpixel((1300, 1150)) == 0 and red.getpixel((800, 600)) == 255
    assert sha256_file(root / d.sourceFile) == before == d.sha256  # the original copy is untouched
    assert sha256_file(root / d.redaction.redactedFile) == d.redaction.redactedSha256
    assert d.training_image() == d.redaction.redactedFile
