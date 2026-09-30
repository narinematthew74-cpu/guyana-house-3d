import json

from conftest import AI

from ghai.cli import main
from ghai.schemas import SCHEMA_MODELS


def test_committed_json_schemas_are_current():
    for name, model in SCHEMA_MODELS.items():
        committed = json.loads((AI / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8"))
        assert committed == json.loads(json.dumps(model.model_json_schema(by_alias=True))), f"ai/schemas/{name}.schema.json is stale: run python -m ghai schemas"


def test_cli_validates_the_committed_manifest(capsys):
    assert main(["validate-manifest", "--manifest", str(AI / "datasets" / "manifests" / "real-plans.json")]) == 0
    assert "manifest OK" in capsys.readouterr().out


def test_cli_cvat_import_writes_annotations(tmp_path, capsys):
    """Ingest-free path: a manifest that lists the two fixture sheets, then import the CVAT export."""
    root = tmp_path / "data"
    (root / "manifests").mkdir(parents=True)
    intake = json.loads((AI / "templates" / "intake.example.json").read_text(encoding="utf-8"))
    entry = {**intake, "id": "demo-0001", "license": intake["provenance"]["license"], "commercialUseAllowed": True, "permissionVerified": True,
             "fileType": "png", "hasFloorPlan": True, "hasElevation": False, "hasSection": False, "hasRoofPlan": False, "hasSitePlan": False,
             "sheets": [{"id": f"demo-0001-{l}", "kind": "floor_plan", "level": l, "file": f"raw/demo-0001/demo-0001-{l}.png", "fileType": "png", "sha256": c * 64, "metresPerPixel": 0.02} for l, c in (("L0", "a"), ("L1", "b"))]}
    man = root / "manifests" / "real-plans.json"
    man.write_text(json.dumps({"schema": "ghx.manifest/1", "dataset": "t", "description": "t", "taxonomyVersion": "1.0.0", "entries": [entry]}))
    rc = main(["--root", str(root), "import-cvat", str(AI / "tests" / "fixtures" / "cvat_two_storey.xml")])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "'furniture'" in out and "needs review" in out
    assert (root / "annotations" / "demo-0001" / "demo-0001-L0.ghx.json").exists()
    assert main(["--root", str(root), "normalize", "--plan", "demo-0001"]) == 0
    plan_file = root / "annotations" / "demo-0001" / "demo-0001.normalized-plan.json"
    assert main(["to-house", str(plan_file), "--out", str(tmp_path / "p.json")]) == 0
    doc = json.loads((tmp_path / "p.json").read_text())
    assert doc["kind"] == "guyana-house-3d/project" and doc["project"]["house"]["source"]["kind"] == "normalized-plan"
