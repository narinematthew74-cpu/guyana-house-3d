import json

import pytest


def test_fine_tuning_retains_parent_dataset_provenance(tmp_path):
    torch = pytest.importorskip("torch")
    pytest.importorskip("cv2")
    from ghai.datasets import registry as registry
    from ghai.datasets.example import SEG_CLASSES
    from ghai.datasets.prepare import prepare
    from ghai.nn.model import build, save_checkpoint
    from ghai.nn.train import train

    config = {"arch": "unet-v1", "base": 8, "classes": list(SEG_CLASSES)}
    parent = tmp_path / "parent.pt"
    lineage = {"licenceClass": "commercial_compatible", "datasets": ["parent-data"], "licences": {"parent-data": "CC BY 4.0"}, "attribution": {"parent-data": "Parent author"}, "researchOnlyBecause": [], "reviewFlags": ["retained review flag"]}
    torch.manual_seed(1)
    save_checkpoint(parent, build(config), config, {"runId": "parent-run", "epoch": 2, "lineage": lineage})
    prepare(registry.load().get("ghai-synthetic"), tmp_path, size=64, limits={"train": 8, "validation": 4, "test": 2}, log=lambda _: None)
    run = train(root=tmp_path, profile="all-allowed", only=["ghai-synthetic"], preset="smoke", overrides={"epochs": 1},
                initialize_from=parent, threads=1, runs_dir=tmp_path / "runs", evaluate_after=True)
    record = json.loads((run / "run.json").read_text())
    assert record["initializedFrom"]["runId"] == "parent-run"
    assert len(record["initializedFrom"]["sha256"]) == 64
    assert "parent-data" in record["lineage"]["datasets"]
    assert record["lineage"]["attribution"]["parent-data"] == "Parent author"
    assert "retained review flag" in record["lineage"]["reviewFlags"]
    assert not record["shippable"]
    assert record["counts"]["testHeldOut"] == 2
    assert record["status"] == "evaluated"
    report = json.loads((run / "eval-validation.json").read_text())
    assert report["datasets"] == ["ghai-synthetic"]


def test_restricted_parent_cannot_initialize_commercial_model(tmp_path):
    pytest.importorskip("torch")
    from ghai.datasets.example import SEG_CLASSES
    from ghai.nn.model import build, save_checkpoint
    from ghai.nn.train import train

    config = {"arch": "unet-v1", "base": 8, "classes": list(SEG_CLASSES)}
    parent = tmp_path / "parent.pt"
    save_checkpoint(parent, build(config), config, {"lineage": {"licenceClass": "research_only"}})
    with pytest.raises(ValueError, match="cannot initialize"):
        train(root=tmp_path, profile="all-allowed", only=["ghai-synthetic"], preset="smoke", initialize_from=parent)


@pytest.mark.parametrize("overrides", [{"epochs": 0}, {"batch": -1}, {"size": 65}, {"lr": -0.1}])
def test_invalid_training_configuration_is_rejected_before_creating_a_run(tmp_path, overrides):
    pytest.importorskip("torch")
    from ghai.nn.train import train

    with pytest.raises(ValueError, match="positive"):
        train(root=tmp_path, profile="all-allowed", only=["ghai-synthetic"], preset="smoke", overrides=overrides)
    assert not (tmp_path / "runs").exists()


def test_uniform_wall_prediction_does_not_overflow_extraction():
    pytest.importorskip("cv2")
    import numpy as np
    from ghai.nn.extract import extract, one_hot, wall_thickness_px

    wall = np.ones((64, 64), dtype=np.uint8)
    thickness = wall_thickness_px(wall)
    assert thickness is None or np.isfinite(thickness) and thickness <= 128
    annotation = extract(one_hot(wall), house_id="uniform", document_id="uniform-L0", image_file="uniform.png", metres_per_pixel=None)
    assert annotation.houseId == "uniform"


def test_plan_pixel_limit_is_checked_before_decoding(monkeypatch):
    pytest.importorskip("PIL")
    from PIL import Image, ImageOps
    from ghai.nn.infer import load_gray

    class Header:
        width = 8000
        height = 8000
        def __enter__(self): return self
        def __exit__(self, *_): pass

    monkeypatch.setattr(Image, "open", lambda _: Header())
    monkeypatch.setattr(ImageOps, "exif_transpose", lambda _: pytest.fail("Decoded an oversized drawing"))
    with pytest.raises(ValueError, match="32 megapixels"):
        load_gray("oversized.png")
