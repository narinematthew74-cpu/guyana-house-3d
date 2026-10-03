"""Training-run records: ``ai/runs/<run_id>/`` (git-ignored).

run.json records what is needed to reproduce and to judge a run: dataset versions (prepared
checksums + upstream versions), licence lineage, code commit (and whether the tree was dirty),
configuration, architecture, seed, split counts, hardware, duration, per-epoch history and the
evaluation metrics. Test-set evaluations are appended to run.json["testEvaluations"] with who/when.
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path

AI_DIR = Path(__file__).resolve().parent.parent.parent
RUNS_DIR = AI_DIR / "runs"


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def new_run_id(tag: str) -> str:
    return datetime.now(timezone.utc).strftime("R%Y%m%d-%H%M%S") + "-" + "".join(c if c.isalnum() or c in "-_" else "-" for c in tag)[:40]


def git_info() -> dict:
    root = AI_DIR.parent

    def run(*args):
        try:
            return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=20).stdout.strip()
        except Exception:  # noqa: BLE001 - git may be missing
            return ""

    env_lock = os.environ.get("GIT_OPTIONAL_LOCKS")
    os.environ["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        commit = run("rev-parse", "HEAD")
        dirty = bool(run("status", "--porcelain", "--untracked-files=no"))
    finally:
        if env_lock is None:
            os.environ.pop("GIT_OPTIONAL_LOCKS", None)
        else:
            os.environ["GIT_OPTIONAL_LOCKS"] = env_lock
    return {"commit": commit or None, "dirty": dirty if commit else None}


def hardware(torch=None) -> dict:
    hw = {"platform": platform.platform(), "python": platform.python_version(), "processor": platform.processor() or platform.machine(), "cpuCount": os.cpu_count()}
    if torch is not None:
        hw["torch"] = torch.__version__
        hw["threads"] = torch.get_num_threads()
        if torch.cuda.is_available():
            hw["device"] = "cuda"
            hw["gpu"] = torch.cuda.get_device_name(0)
        elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            hw["device"] = "mps"
        else:
            hw["device"] = "cpu"
    return hw


def write(run_dir: Path, rec: dict) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    p = run_dir / "run.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    tmp.replace(p)
    return p


def read(run_dir: Path) -> dict:
    return json.loads((Path(run_dir) / "run.json").read_text(encoding="utf-8"))


def resolve(run: str | None) -> Path:
    """A run id, a run folder, or None for the newest run."""
    if run:
        p = Path(run)
        if p.is_dir():
            return p
        if (RUNS_DIR / run).is_dir():
            return RUNS_DIR / run
        raise FileNotFoundError(f"no run '{run}' in {RUNS_DIR}")
    runs = sorted(d for d in RUNS_DIR.glob("R*") if (d / "run.json").exists())
    if not runs:
        raise FileNotFoundError(f"no training runs in {RUNS_DIR} yet")
    return runs[-1]
