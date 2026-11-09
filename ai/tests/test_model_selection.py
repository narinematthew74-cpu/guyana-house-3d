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
    runs.select_model("R001")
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


@pytest.mark.parametrize("licence_class", ["commercial_compatible", "research_only"])
def test_missing_selection_never_promotes_a_completed_run(tmp_path, monkeypatch, licence_class):
    monkeypatch.setattr(runs, "RUNS_DIR", tmp_path)
    monkeypatch.delenv("GHAI_MODEL_RUN", raising=False)
    completed = make_run(tmp_path, "R001")
    (completed / "run.json").write_text(json.dumps({
        "status": "evaluated", "lineage": {"licenceClass": licence_class},
    }))
    selection = tmp_path / "active-model.json"
    checkpoint_before = (completed / "model.pt").read_bytes()

    with pytest.raises(FileNotFoundError, match="select-model --run RUN_ID"):
        runs.resolve_inference()

    assert not selection.exists()
    assert not selection.with_suffix(".tmp").exists()
    assert (completed / "model.pt").read_bytes() == checkpoint_before


def test_missing_selection_without_runs_gives_explicit_selection_guidance(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "RUNS_DIR", tmp_path)
    monkeypatch.delenv("GHAI_MODEL_RUN", raising=False)

    with pytest.raises(FileNotFoundError, match="No model is selected"):
        runs.resolve_inference()

    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("use_environment", [False, True])
@pytest.mark.parametrize("has_selection", [False, True])
def test_explicit_override_never_changes_default_selection(tmp_path, monkeypatch, use_environment, has_selection):
    monkeypatch.setattr(runs, "RUNS_DIR", tmp_path)
    monkeypatch.delenv("GHAI_MODEL_RUN", raising=False)
    make_run(tmp_path, "R001")
    override = make_run(tmp_path, "R002")
    selection = tmp_path / "active-model.json"
    if has_selection:
        runs.select_model("R001")
    before = selection.read_bytes() if selection.exists() else None

    if use_environment:
        monkeypatch.setenv("GHAI_MODEL_RUN", "R002")
    assert runs.resolve_inference(None if use_environment else "R002") == override

    assert (selection.read_bytes() if selection.exists() else None) == before
    assert not selection.with_suffix(".tmp").exists()
