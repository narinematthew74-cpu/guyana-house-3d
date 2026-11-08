"""Real-plan evaluation set: stage-by-stage verdicts and the valid-3D-house rate (no torch:
inference is replaced by recorded results)."""

import json

import pytest
from conftest import tiny_png

from ghai.nn import realeval as RE


def _img(tmp_path, name="p.png", w=40):
    f = tmp_path / name
    f.write_bytes(tiny_png(w, 30))
    return f


def test_add_plan_copies_and_records_rights(tmp_path):
    src = _img(tmp_path)
    e = RE.add_plan(tmp_path / "root", src, category="scan", rights="evaluation_only", width="40ft", doors=7)
    assert e["id"] == "RP-001" and e["trainingUse"] is False and e["expected"] == {"doors": 7}
    assert (tmp_path / "root" / "real-eval" / e["file"]).read_bytes() == src.read_bytes()
    with pytest.raises(ValueError):  # same image twice
        RE.add_plan(tmp_path / "root", src, category="scan", rights="own")
    with pytest.raises(ValueError):  # a width must have a unit
        RE.add_plan(tmp_path / "root", _img(tmp_path, "q.png", 41), category="scan", rights="own", width="40")
    with pytest.raises(ValueError):
        RE.add_plan(tmp_path / "root", _img(tmp_path, "r.png", 42), category="scan", rights="found it online")


GOOD = {"inputPreparation": {"crop": [30, 30, 500, 360], "paperLevelBefore": 208}, "objects": {"wall": 14, "door": 7, "window": 6, "room": 6},
        "warnings": [], "scale": {"metresPerPixel": 0.03, "basis": "user-stated overall width 40ft"}, "files": {"normalizedPlan": "x"},
        "relationships": {"connects": 7}, "house": {"ok": True, "errors": [], "walls": 14, "openings": 13, "rooms": 6, "footprintM": [12.2, 9.1], "wallThicknessMedianM": 0.15}}


def test_judge_separates_stages():
    plan = {"width": "40ft", "expected": {"doors": 8, "windows": 6}}
    v = RE.judge(plan, GOOD)
    assert v["C"][0] == "ok" and v["D"][0] == "ok" and v["E"][0] == "n/a" and v["F"][0] == "n/a"
    assert RE.valid_3d(v)
    bad = json.loads(json.dumps(GOOD))
    bad["objects"]["door"] = 1
    bad["objects"]["window"] = 10
    v = RE.judge(plan, bad)
    assert v["C"][0] == "FAIL" and v["D"][0] == "FAIL" and v["B"][0] == "ok" and RE.valid_3d(v)  # door/window errors ≠ "the AI failed"
    no_scale = json.loads(json.dumps(GOOD))
    no_scale["scale"] = {"metresPerPixel": None}
    no_scale["house"] = {"ok": False, "errors": ["Sheet x has no scale. Add metresPerPixel"]}
    v = RE.judge({"width": None}, no_scale)
    assert v["G"][0] == "FAIL" and v["J"][0] == "FAIL" and v["K"][0] == "n/a" and v["B"][0] == "ok"
    whole = json.loads(json.dumps(GOOD))
    whole["inputPreparation"] = {"crop": [0, 0, 533, 382], "paperLevelBefore": 207}
    assert RE.judge(plan, whole)["A"][0] == "check"
    thick = json.loads(json.dumps(GOOD))
    thick["house"]["wallThicknessMedianM"] = 0.9
    assert RE.judge(plan, thick)["G"][0] == "check"


def test_usable_needs_the_house_to_match_the_real_one(tmp_path):
    """Regression (eval 2026-10-03): raw input also gave "valid" houses from junk (6 walls, 17
    windows). Valid is not enough: the footprint and counts must match what is known."""
    plan = {"width": "40ft", "depth": "30ft", "expected": {"doors": 7, "windows": 6}}
    v = RE.judge(plan, GOOD)  # 12.2 x 9.1 m vs 12.19 x 9.14 m
    assert v["L"][0] == "ok" and RE.usable_3d(v) is True
    squashed = json.loads(json.dumps(GOOD))
    squashed["house"]["footprintM"] = [12.2, 7.67]  # the RP-005 photo: right width, wrong depth
    v = RE.judge(plan, squashed)
    assert v["L"][0] == "FAIL" and "-16%" in v["L"][1] and RE.valid_3d(v) and RE.usable_3d(v) is False
    junk = json.loads(json.dumps(GOOD))
    junk["objects"]["window"] = 17
    v = RE.judge(plan, junk)
    assert RE.valid_3d(v) and RE.usable_3d(v) is False
    v = RE.judge({"width": "40ft"}, GOOD)  # nothing independent known: cannot be called usable either way
    assert v["L"][0] == "ok" and RE.usable_3d(RE.judge({"width": None}, GOOD)) is None
    root = tmp_path / "root"
    e = RE.add_plan(root, _img(tmp_path), category="photo", rights="own", width="36ft", depth="30ft")
    assert e["depth"] == "30ft"
    e = RE.update_plan(root, e["id"], windows=9, depth="31ft")
    assert e["depth"] == "31ft" and e["expected"] == {"windows": 9} and e["width"] == "36ft"
    with pytest.raises(ValueError):
        RE.update_plan(root, e["id"], depth="30")
    with pytest.raises(ValueError):
        RE.update_plan(root, "RP-999", depth="30ft")


def test_evaluate_reports_rate_and_compares_with_previous(tmp_path):
    root = tmp_path / "root"
    RE.add_plan(root, _img(tmp_path, "a.png", 40), category="screenshot", rights="evaluation_only", width="40ft", doors=7)
    RE.add_plan(root, _img(tmp_path, "b.png", 41), category="photo", rights="own")
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    hist = tmp_path / "hist.json"

    def fake(img, run_dir, out_dir, *, width=None, adapt=True, house_id=None):
        r = json.loads(json.dumps(GOOD))
        if not width:
            r["scale"] = {"metresPerPixel": None}
            r["house"] = {"ok": False, "errors": ["Sheet has no scale"]}
        if not adapt:
            r["objects"]["door"] = 1
        return r

    e = RE.evaluate(root, run_dir, history=hist, infer=fake, log=lambda m: None)
    s = e["summary"]
    assert s["prepared"]["real_plan_to_valid_3d_house_rate"] == 0.5 and s["prepared"]["stageFailures"]["G"] == 1
    assert s["raw"]["stageFailures"]["C"] == 1 and s["prepared"]["stageFailures"]["C"] == 0
    assert s["prepared"]["real_plan_to_usable_3d_house_rate"] == 0.5 and s["prepared"]["usableScored"] == 2 and s["raw"]["real_plan_to_usable_3d_house_rate"] == 0.0
    e2 = RE.evaluate(root, run_dir, history=hist, infer=fake, log=lambda m: None)
    assert len(json.loads(hist.read_text())) == 2
    reports = sorted((run_dir / "real-eval").glob("*/report.md"))
    assert reports and "real_plan_to_valid_3d_house_rate" in reports[-1].read_text(encoding="utf-8")
    assert e2["summary"] == e["summary"]


def test_plan_to_house_command_for_the_website(tmp_path, monkeypatch):
    """The website's AI import calls this command and reads ai-plan.json: a HouseModel when one
    was built, plain-language problems otherwise (never a crash)."""
    from ghai.cli import main
    from ghai.nn import infer, runs

    run_dir = tmp_path / "R1"
    run_dir.mkdir()
    (run_dir / "run.json").write_text(json.dumps({"runId": "R1", "lineage": {"licenceClass": "commercial_compatible", "datasets": ["resplan"]}}))
    monkeypatch.setattr(runs, "resolve_inference", lambda r: run_dir)
    house = {"id": "ai-x", "walls": []}

    def fake_run(img, rd, out, *, width=None, **kw):
        r = json.loads(json.dumps(GOOD))
        if width:
            r["houseModel"] = house
        else:
            r["house"] = {"ok": False, "errors": ["Sheet x has no scale."]}
        return r

    monkeypatch.setattr(infer, "run", fake_run)
    out = tmp_path / "o"
    assert main(["plan-to-house", "--input", "p.png", "--width", "40ft", "--out", str(out)]) == 0
    r = json.loads((out / "ai-plan.json").read_text())
    assert r["ok"] and r["house"] == house and r["model"]["run"] == "R1"
    assert main(["plan-to-house", "--input", "p.png", "--out", str(out)]) == 0
    r = json.loads((out / "ai-plan.json").read_text())
    assert not r["ok"] and r["house"] is None and "No overall width" in r["problems"][0]

    def boom(*a, **k):
        raise ValueError("not an image")

    monkeypatch.setattr(infer, "run", boom)
    assert main(["plan-to-house", "--input", "p.png", "--width", "40ft", "--out", str(out)]) == 0
    assert "could not read" in json.loads((out / "ai-plan.json").read_text())["problems"][0]
