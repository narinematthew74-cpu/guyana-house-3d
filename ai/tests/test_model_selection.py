import json

import pytest

from ghai.nn import runs


def make_run(root, name, status="evaluated", content=b"checkpoint"):
    folder = root / name
    folder.mkdir()
    (folder / "run.json").write_text(json.dumps({"status": status}))
    (folder / "model.pt").write_bytes(content)
    return folder


def test_training_does_not_replace_selected_model(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "RUNS_DIR", tmp_path)
    monkeypatch.delenv("GHAI_MODEL_RUN", raising=False)
    serving = make_run(tmp_path, "R001")
    runs.select_model("R001")
    make_run(tmp_path, "R002")
    assert runs.resolve_inference() == serving
    assert runs.resolve_inference("R002") == tmp_path / "R002"


def test_selected_checkpoint_change_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "RUNS_DIR", tmp_path)
    monkeypatch.delenv("GHAI_MODEL_RUN", raising=False)
    serving = make_run(tmp_path, "R001")
    runs.select_model("R001")
    (serving / "model.pt").write_bytes(b"different")
    with pytest.raises(ValueError, match="checkpoint changed"):
        runs.resolve_inference()


def test_unfinished_runs_are_not_selected(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "RUNS_DIR", tmp_path)
    monkeypatch.delenv("GHAI_MODEL_RUN", raising=False)
    serving = make_run(tmp_path, "R001")
    make_run(tmp_path, "R002", "training")
    assert runs.resolve_inference() == serving
    with pytest.raises(ValueError, match="completed"):
        runs.select_model("R002")


def test_environment_override_requires_a_checkpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "RUNS_DIR", tmp_path)
    folder = make_run(tmp_path, "R001")
    (folder / "model.pt").unlink()
    monkeypatch.setenv("GHAI_MODEL_RUN", "R001")
    with pytest.raises(FileNotFoundError, match="checkpoint"):
        runs.resolve_inference()
