import json
from types import SimpleNamespace

import pytest


def test_feedback_requires_current_intake_export(tmp_path):
    pytest.importorskip("torch")
    from ghai.nn.train import train
    with pytest.raises(ValueError, match="both"):
        train(root=tmp_path, profile="all-allowed", only=["ghai-synthetic"], preset="smoke", feedback_batch=tmp_path / "batch")
    assert not (tmp_path / "runs").exists()


def test_feedback_guard_rejects_heldout_layout_without_reading_heldout_pixels(monkeypatch,tmp_path):
    np=pytest.importorskip("numpy")
    pytest.importorskip("cv2")
    from ghai.datasets.checks import fingerprint
    from ghai.nn.train import guard_feedback_leakage
    from ghai.datasets import prepare
    mask=np.zeros((128,128),dtype=np.uint8)
    mask[20:90,20:90]=4;mask[20:25,20:90]=1;mask[85:90,20:90]=1;mask[20:90,20:25]=1;mask[20:90,85:90]=1
    fp=fingerprint(mask)
    heldout=SimpleNamespace(split="test",documentKind="floor_plan",exampleId="heldout",metadata={"fingerprint":fp})
    monkeypatch.setattr(prepare,"load_prepared",lambda *_: ({},[heldout]))
    candidate=SimpleNamespace(metadata={"fingerprint":fp})
    with pytest.raises(ValueError,match="held-out"):
        guard_feedback_leakage(tmp_path,[object()],[(tmp_path/"missing.png",tmp_path/"missing-mask.png",candidate)])


def test_feedback_guard_requires_benchmark_fingerprints(monkeypatch,tmp_path):
    from ghai.datasets import prepare
    from ghai.nn.train import guard_feedback_leakage
    heldout=SimpleNamespace(split="validation",documentKind="floor_plan",exampleId="heldout",metadata={})
    monkeypatch.setattr(prepare,"load_prepared",lambda *_: ({},[heldout]))
    with pytest.raises(ValueError,match="Held-out fingerprint"):
        guard_feedback_leakage(tmp_path,[object()],[])


def test_feedback_cannot_train_without_public_replay(monkeypatch,tmp_path):
    pytest.importorskip("torch")
    from ghai import feedback_batch
    from ghai.nn import train as training
    metadata={"imageSize":64,"lineage":{"datasets":["community"],"researchOnlyBecause":[],"reviewFlags":[],"licences":{},"attribution":{}}}
    monkeypatch.setattr(feedback_batch,"load_batch",lambda *_:([(None,None,None)],metadata))
    monkeypatch.setattr(training,"guard_feedback_leakage",lambda *_:None)
    monkeypatch.setattr(training,"collect",lambda *_:([],[]))
    intake=tmp_path/"intakes.json";intake.write_text("[]")
    with pytest.raises(ValueError,match="public replay"):
        training.train(root=tmp_path,profile="all-allowed",only=["ghai-synthetic"],preset="smoke",runs_dir=tmp_path/"runs",
                       feedback_batch=tmp_path/"batch",feedback_intakes=intake)


def test_fullmask_feedback_training_keeps_validation_and_model_selection_separate(monkeypatch,tmp_path):
    pytest.importorskip("torch")
    pytest.importorskip("cv2")
    from ghai.datasets import registry,prepare
    from ghai import feedback_batch
    from ghai.nn import train as training
    prepare.prepare(registry.load().get("ghai-synthetic"),tmp_path,size=64,limits={"train":8,"validation":4,"test":2},log=lambda _:None)
    datasets=registry.datasets_for(registry.load(),"all-allowed",["ghai-synthetic"])
    rows,_=training.collect(tmp_path,datasets,"train",None)
    val,_=training.collect(tmp_path,datasets,"validation",None)
    assert rows and val
    meta={"imageSize":64,"batchSha256":"a"*64,"lineage":{"datasets":["community-feedback"],"licences":{"community-feedback":"Explicit verified training consent"},"attribution":{},"reviewFlags":[],"researchOnlyBecause":[]}}
    monkeypatch.setattr(feedback_batch,"load_batch",lambda *_:([rows[0]],meta))
    guard=[]
    monkeypatch.setattr(training,"guard_feedback_leakage",lambda *args:guard.append(args))
    intake=tmp_path/"current.json";intake.write_text("[]")
    run=training.train(root=tmp_path,profile="all-allowed",only=["ghai-synthetic"],preset="smoke",overrides={"epochs":1},
                       threads=1,runs_dir=tmp_path/"runs",evaluate_after=False,feedback_batch=tmp_path/"batch",feedback_intakes=intake)
    record=json.loads((run/"run.json").read_text())
    assert record["counts"]["communityTrain"]==1
    assert record["counts"]["publicTrain"]==len(rows)
    assert record["counts"]["validation"]==len(val)
    assert record["counts"]["testHeldOut"]==2
    assert record["feedbackBatch"]["batchSha256"]=="a"*64
    assert "community-feedback" in record["lineage"]["datasets"]
    assert not record["shippable"] and guard
    assert not (tmp_path/"runs"/"active-model.json").exists()


def test_feedback_training_cannot_shrink_reviewed_targets(monkeypatch,tmp_path):
    pytest.importorskip("torch")
    from ghai import feedback_batch
    from ghai.nn.train import train
    monkeypatch.setattr(feedback_batch,"load_batch",lambda *_:([(None,None,None)],{"imageSize":512}))
    intake=tmp_path/"intakes.json";intake.write_text("[]")
    with pytest.raises(ValueError,match="preserve full-mask resolution"):
        train(root=tmp_path,profile="all-allowed",only=["ghai-synthetic"],preset="smoke",runs_dir=tmp_path/"runs",
              feedback_batch=tmp_path/"batch",feedback_intakes=intake)
