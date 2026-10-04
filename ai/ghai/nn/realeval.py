"""Permanent real-plan evaluation set: the product metric, measured on real drawings.

    python -m ghai realplan add --image plan.png --category scan --width 40ft --rights own
    python -m ghai realplan list
    python -m ghai realplan set --id RP-003 --depth 30ft --windows 9
    python -m ghai realplan eval [--run R…] [--replay <earlier eval folder>]

The set lives in ``<root>/real-eval/`` (git-ignored): ``plans.json`` + ``images/RP-###.*``
(copies; originals are never touched). It is NEVER used for training or model selection
of training runs — it measures whether a real drawing becomes a valid 3D house.

Every plan is run through the full chain twice (with and without input preparation) and each
stage gets its own verdict, so one stage failing is not reported as "the AI failed":

    A preprocessing · B walls · C doors · D windows · E rooms · F OCR/text · G scale ·
    H geometry reconstruction · I NormalizedPlan · J HouseModel conversion · K 3D validity ·
    L footprint vs the real house's stated width/depth

Headline metrics:
  real_plan_to_valid_3d_house_rate   plans whose HouseModel passes the viewer's validation rules;
  real_plan_to_usable_3d_house_rate  valid AND matching what is known about the real house:
                                     footprint within 5% of the stated width/depth, door/window/room
                                     counts within tolerance. "Valid" alone also counts junk (a few
                                     stray walls make a valid house), so this is the one to trust.
Door/window/room/depth scores need the plan's known values (``--doors``, ``--depth`` etc.);
without them those checks are "not scored", never guessed, and a plan with nothing to check
against is left out of the usable rate's denominator. Results are appended to
``ai/runs/real-eval-history.json`` and every report compares with the previous one.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

CATEGORIES = ("clean_digital", "screenshot", "scan", "photo", "hand_drawn", "other")
RIGHTS = ("own", "permission", "evaluation_only")
STAGES = {
    "A": "preprocessing", "B": "walls", "C": "doors", "D": "windows", "E": "rooms", "F": "ocr_text", "G": "scale",
    "H": "geometry", "I": "normalized_plan", "J": "house_model", "K": "valid_3d", "L": "footprint",
}
USABLE_CHECKS = ("C", "D", "E", "L")  # stages compared with what is known about the real house
FOOTPRINT_TOL = 0.05
OK, CHECK, FAIL, NA = "ok", "check", "FAIL", "n/a"


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def set_dir(root: Path) -> Path:
    return Path(root) / "real-eval"


def load_set(root: Path) -> dict:
    p = set_dir(root) / "plans.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"schema": "ghx.real-eval-set/1", "note": "Evaluation only. Never used for training.", "plans": []}


def save_set(root: Path, data: dict) -> None:
    d = set_dir(root)
    d.mkdir(parents=True, exist_ok=True)
    (d / "plans.json").write_text(json.dumps(data, indent=2), encoding="utf-8")


def _check_length(name: str, v: str | None) -> None:
    if v:
        from ..dimensions import parse_length

        if parse_length(v).metres is None:
            raise ValueError(f"{name} {v!r} has no unit: write e.g. 40ft or 12.2m")


def add_plan(root: Path, image: Path, *, category: str, rights: str, width: str | None = None, guyanese: bool = False,
             doors: int | None = None, windows: int | None = None, rooms: int | None = None, notes: str | None = None,
             depth: str | None = None) -> dict:
    if category not in CATEGORIES:
        raise ValueError(f"category must be one of {', '.join(CATEGORIES)}")
    if rights not in RIGHTS:
        raise ValueError(f"rights must be one of {', '.join(RIGHTS)}")
    image = Path(image)
    if not image.is_file():
        raise FileNotFoundError(f"no such image: {image}")
    _check_length("width", width)
    _check_length("depth", depth)
    data = load_set(root)
    from ..dedupe import sha256_file

    sha = sha256_file(image)
    for p in data["plans"]:
        if p.get("sha256") == sha:
            raise ValueError(f"this image is already in the set as {p['id']}")
    n = max([int(p["id"].split("-")[1]) for p in data["plans"]] + [0]) + 1
    pid = f"RP-{n:03d}"
    dest = set_dir(root) / "images" / f"{pid}{image.suffix.lower()}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(image, dest)
    expected = {k: v for k, v in (("doors", doors), ("windows", windows), ("rooms", rooms)) if v is not None}
    entry = {"id": pid, "file": f"images/{dest.name}", "originalName": image.name, "sha256": sha, "category": category, "guyanese": bool(guyanese),
             "rights": rights, "trainingUse": False, "width": width, "depth": depth, "expected": expected or None, "notes": notes, "addedAt": _now()}
    data["plans"].append(entry)
    save_set(root, data)
    return entry


def update_plan(root: Path, pid: str, *, width: str | None = None, depth: str | None = None, doors: int | None = None,
                windows: int | None = None, rooms: int | None = None, notes: str | None = None) -> dict:
    """Fill in what is known about a plan already in the set (only the values given change)."""
    _check_length("width", width)
    _check_length("depth", depth)
    data = load_set(root)
    for p in data["plans"]:
        if p["id"] == pid:
            if width:
                p["width"] = width
            if depth:
                p["depth"] = depth
            exp = dict(p.get("expected") or {})
            exp.update({k: v for k, v in (("doors", doors), ("windows", windows), ("rooms", rooms)) if v is not None})
            p["expected"] = exp or None
            if notes:
                p["notes"] = notes
            save_set(root, data)
            return p
    raise ValueError(f"no plan {pid} in the set")


# --- stage verdicts (pure functions of an inference result; tested without torch) -------------------


def _count_stage(pred: int, exp: int | None) -> tuple[str, str]:
    if exp is None:
        return NA, f"{pred} found (expected count not given: not scored)"
    tol = max(1, round(0.25 * exp))
    v = OK if abs(pred - exp) <= tol else FAIL
    return v, f"{pred} found / {exp} expected"


def judge(plan: dict, res: dict) -> dict:
    """Stage-by-stage verdicts for one plan and one inference result (infer.run output)."""
    out: dict[str, tuple[str, str]] = {}
    diag = res.get("inputPreparation", {})
    crop = diag.get("crop")
    if res.get("error"):
        return {"A": (FAIL, res["error"])} | {k: (NA, "not reached") for k in STAGES if k != "A"}
    # A: preprocessing — the drawing must be found and the paper made white
    notes = []
    if crop:
        notes.append(f"crop {crop}")
    if diag.get("thickened"):
        notes.append("thickened: " + diag["thickened"])
    full_crop = bool(crop) and crop[0] == 0 and crop[1] == 0
    a = CHECK if (full_crop and diag.get("paperLevelBefore", 255) < 235) else OK
    if a == CHECK:
        notes.append("crop is the whole image on non-white paper: drawing not isolated")
    out["A"] = (a, "; ".join(notes) or "no changes needed")
    objs = res.get("objects", {})
    walls = objs.get("wall", 0)
    partial = any("less than half of the wall pixels" in w for w in res.get("warnings", []))
    out["B"] = (FAIL if walls == 0 else CHECK if partial else OK, f"{walls} wall segments" + ("; many wall pixels not turned into walls" if partial else ""))
    exp = plan.get("expected") or {}
    out["C"] = _count_stage(objs.get("door", 0), exp.get("doors"))
    out["D"] = _count_stage(objs.get("window", 0), exp.get("windows"))
    out["E"] = _count_stage(objs.get("room", 0), exp.get("rooms"))
    out["F"] = (NA, "no OCR in this model yet (room names, dimensions not read)")
    house = res.get("house", {})
    scale = res.get("scale", {})
    if not plan.get("width"):
        out["G"] = (FAIL, "no overall width given for this plan")
    elif not scale.get("metresPerPixel"):
        out["G"] = (FAIL, scale.get("basis") or "scale could not be set")
    else:
        t = house.get("wallThicknessMedianM")
        if t is None:
            out["G"] = (CHECK, scale.get("basis", ""))
        else:
            out["G"] = (OK if 0.08 <= t <= 0.45 else CHECK, f"{scale.get('basis', '')}; median wall {t} m" + ("" if 0.08 <= t <= 0.45 else " (implausible)"))
    out["H"] = (CHECK if partial else OK if walls else FAIL, "axis-aligned extraction" + ("; walls missing from reconstruction" if partial else ""))
    out["I"] = (OK if res.get("files", {}).get("normalizedPlan") else FAIL, f"relationships {res.get('relationships', {})}")
    if house.get("ok"):
        out["J"] = (OK, f"{house.get('walls')} walls, {house.get('openings')} openings, {house.get('rooms')} rooms, footprint {house.get('footprintM')} m")
        out["K"] = (OK, "passes the viewer's HouseModel validation (visual check still yours)")
    else:
        errs = "; ".join(house.get("errors", []))[:200]
        out["J"] = (FAIL, errs or "not converted")
        out["K"] = (NA if "no scale" in errs else FAIL, "no HouseModel")
    out["L"] = _footprint_stage(plan, house)
    return out


def _footprint_stage(plan: dict, house: dict) -> tuple[str, str]:
    """Built house's outside size vs the real one. The width also sets the scale, so it mostly
    checks that the scale was measured on the house; the depth is the independent check."""
    fp = house.get("footprintM") if house.get("ok") else None
    if not fp:
        return NA, "no house to measure"
    from ..dimensions import parse_length

    parts, bad, scored = [], False, False
    for name, got in (("width", fp[0]), ("depth", fp[1])):
        stated = plan.get(name)
        m = parse_length(stated).metres if stated else None
        if m is None:
            parts.append(f"{name} {got} m (not known: not scored)")
            continue
        scored = True
        err = (got - m) / m
        bad = bad or abs(err) > FOOTPRINT_TOL
        parts.append(f"{name} {got} m vs {round(m, 2)} m ({err:+.0%})")
    return (NA if not scored else FAIL if bad else OK), "; ".join(parts)


def valid_3d(verdicts: dict) -> bool:
    return verdicts["J"][0] == OK and verdicts["K"][0] == OK


def usable_3d(verdicts: dict) -> bool | None:
    """Valid and consistent with every known fact about the real house. None when nothing about
    the real house is known (counts, depth): then it cannot be called usable or not."""
    checks = [verdicts.get(k, (NA, ""))[0] for k in USABLE_CHECKS]
    if all(c == NA for c in checks):
        return None if valid_3d(verdicts) else False
    return valid_3d(verdicts) and FAIL not in checks


# --- running ----------------------------------------------------------------------------------------


def evaluate(root: Path, run_dir: Path, *, out_root: Path | None = None, history: Path | None = None, infer=None, log=print) -> dict:
    from . import runs

    if infer is None:
        from .infer import run as infer
    data = load_set(root)
    plans = data["plans"]
    if not plans:
        raise SystemExit(f"the real-plan set is empty: add plans with 'python -m ghai realplan add' (folder {set_dir(root)})")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out = (out_root or run_dir / "real-eval") / stamp
    rows = []
    for p in plans:
        img = set_dir(root) / p["file"]
        row = {"id": p["id"], "category": p["category"], "guyanese": p.get("guyanese", False), "variants": {}}
        for variant, adapt in (("prepared", True), ("raw", False)):
            try:
                res = infer(img, run_dir, out / variant, width=p.get("width"), adapt=adapt, house_id=p["id"])
            except Exception as e:  # noqa: BLE001 - one plan must not stop the evaluation
                res = {"error": f"{type(e).__name__}: {e}"}
            v = judge(p, res)
            row["variants"][variant] = {"verdicts": {k: list(x) for k, x in v.items()}, "valid3d": valid_3d(v), "usable3d": usable_3d(v), "objects": res.get("objects"),
                                        "overlay": res.get("files", {}).get("overlay")}
        rows.append(row)
        pv, rv = row["variants"]["prepared"], row["variants"]["raw"]
        log(f"  {p['id']} ({p['category']}): valid 3D house — prepared {'YES' if pv['valid3d'] else 'no'}, raw {'YES' if rv['valid3d'] else 'no'}; "
            f"usable — prepared {_yn(pv['usable3d'])}, raw {_yn(rv['usable3d'])}")
    summary = summarise(rows)
    rec = runs.read(run_dir) if (run_dir / "run.json").exists() else {}
    entry = {"at": _now(), "run": rec.get("runId", str(run_dir)), "git": runs.git_info(), "plans": len(rows), "summary": summary, "rows": rows}
    hist_path = history or runs.RUNS_DIR / "real-eval-history.json"
    hist = json.loads(hist_path.read_text(encoding="utf-8")) if hist_path.exists() else []
    prev = hist[-1] if hist else None
    hist.append(entry)
    hist_path.parent.mkdir(parents=True, exist_ok=True)
    hist_path.write_text(json.dumps(hist, indent=1), encoding="utf-8")
    out.mkdir(parents=True, exist_ok=True)
    md = report_markdown(entry, prev)
    (out / "report.md").write_text(md, encoding="utf-8")
    (out / "report.json").write_text(json.dumps(entry, indent=1), encoding="utf-8")
    log(md)
    log(f"report: {out / 'report.md'}")
    return entry


def _yn(v: bool | None) -> str:
    return "not scored" if v is None else "YES" if v else "no"


def replay_infer(src: Path):
    """An ``infer`` for evaluate() that re-runs everything after the model from a previous
    evaluation's saved model outputs (<src>/<variant>/<id>.replay.npz): no torch, no checkpoint.
    Used to test extraction/house-building changes on exactly the model output the plans got."""
    from .infer import replay

    src = Path(src)

    def infer(img, run_dir, out_dir, *, width=None, adapt=True, house_id=None):
        npz = src / ("prepared" if adapt else "raw") / f"{Path(img).stem}.replay.npz"
        if not npz.exists():
            raise FileNotFoundError(f"no saved model output {npz} (that evaluation predates replay files: run a normal evaluation once)")
        return replay(npz, out_dir, width=width, house_id=house_id)

    return infer


def summarise(rows: list[dict]) -> dict:
    s = {}
    for variant in ("prepared", "raw"):
        n = len(rows)
        ok = sum(1 for r in rows if r["variants"][variant]["valid3d"])
        stage_fail = {k: sum(1 for r in rows if r["variants"][variant]["verdicts"].get(k, [NA])[0] == FAIL) for k in STAGES}
        us = [r["variants"][variant].get("usable3d") for r in rows]
        scored = [u for u in us if u is not None]
        by_cat: dict[str, list[int]] = {}
        for r in rows:
            c = by_cat.setdefault(r["category"] + (" (Guyanese)" if r["guyanese"] else ""), [0, 0])
            c[0] += r["variants"][variant]["valid3d"]
            c[1] += 1
        s[variant] = {"real_plan_to_valid_3d_house_rate": round(ok / n, 4) if n else None, "valid": ok, "plans": n, "stageFailures": stage_fail,
                      "real_plan_to_usable_3d_house_rate": round(sum(scored) / len(scored), 4) if scored else None, "usable": sum(scored), "usableScored": len(scored),
                      "byCategory": {k: f"{a}/{b}" for k, (a, b) in by_cat.items()}}
    return s


def report_markdown(entry: dict, prev: dict | None) -> str:
    s = entry["summary"]
    L = [f"# Real-plan evaluation — {entry['at']}", "", f"Model run {entry['run']}; code {entry['git'].get('commit')} (dirty: {entry['git'].get('dirty')}); {entry['plans']} plans.", "",
         "| | prepared input | raw input |", "|---|---|---|",
         f"| **real_plan_to_valid_3d_house_rate** | **{s['prepared']['real_plan_to_valid_3d_house_rate']}** ({s['prepared']['valid']}/{s['prepared']['plans']}) | {s['raw']['real_plan_to_valid_3d_house_rate']} ({s['raw']['valid']}/{s['raw']['plans']}) |",
         f"| **real_plan_to_usable_3d_house_rate** | **{s['prepared'].get('real_plan_to_usable_3d_house_rate')}** ({s['prepared'].get('usable', 0)}/{s['prepared'].get('usableScored', 0)} scored) | "
         f"{s['raw'].get('real_plan_to_usable_3d_house_rate')} ({s['raw'].get('usable', 0)}/{s['raw'].get('usableScored', 0)} scored) |"]
    for k, name in STAGES.items():
        L.append(f"| {k} {name} failures | {s['prepared']['stageFailures'][k]} | {s['raw']['stageFailures'][k]} |")
    L += ["", "By category (prepared): " + ", ".join(f"{k} {v}" for k, v in s["prepared"]["byCategory"].items())]
    if prev:
        p = prev["summary"]["prepared"]["real_plan_to_valid_3d_house_rate"]
        L += ["", f"Previous evaluation ({prev['at']}, run {prev['run']}, {prev['plans']} plans): valid rate {p} → now {s['prepared']['real_plan_to_valid_3d_house_rate']}; "
              f"usable rate {prev['summary']['prepared'].get('real_plan_to_usable_3d_house_rate', 'not measured')} → now {s['prepared']['real_plan_to_usable_3d_house_rate']}."]
        before = {r["id"]: r for r in prev.get("rows", [])}
        for r in entry["rows"]:
            b = before.get(r["id"])
            if b:
                for k in STAGES:
                    old, new = b["variants"]["prepared"]["verdicts"].get(k, ["-"])[0], r["variants"]["prepared"]["verdicts"].get(k, ["-"])[0]
                    if old != new:
                        L.append(f"- {r['id']} stage {k} {STAGES[k]}: {old} → {new}")
    L += ["", "## Per plan (prepared input)", ""]
    for r in entry["rows"]:
        v = r["variants"]["prepared"]
        L.append(f"### {r['id']} — {r['category']}{' (Guyanese)' if r['guyanese'] else ''} — valid 3D house: {'YES' if v['valid3d'] else 'no'}; usable: {_yn(v.get('usable3d'))}")
        for k, (verdict, note) in v["verdicts"].items():
            L.append(f"- {k} {STAGES[k]}: **{verdict}** — {note}")
        if v.get("overlay"):
            L.append(f"- overlay: {v['overlay']}")
        L.append("")
    L += ["Legend: ok · check (works but suspicious) · FAIL · n/a (not scored / not reached). The set is evaluation-only and never used for training."]
    return "\n".join(L)
