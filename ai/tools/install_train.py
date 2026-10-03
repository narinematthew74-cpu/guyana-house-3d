"""Install the training requirements into the running Python, choosing the PyTorch build:
NVIDIA GPU present (nvidia-smi works) → CUDA wheels from download.pytorch.org; otherwise the
standard CPU wheels from PyPI.  Usage: python tools/install_train.py [--cpu]"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

AI = Path(__file__).resolve().parent.parent


def gpu_name() -> str | None:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True, timeout=20).stdout.strip()
        return out.splitlines()[0] if out else None
    except Exception:  # noqa: BLE001
        return None


def pip(*args) -> int:
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *args]
    print(">", " ".join(cmd), flush=True)
    return subprocess.call(cmd)


def main() -> int:
    force_cpu = "--cpu" in sys.argv
    gpu = None if force_cpu else gpu_name()
    try:
        import torch  # noqa: F401

        have = f"torch {torch.__version__} (cuda {'yes' if torch.cuda.is_available() else 'no'})"
    except ImportError:
        have = None
    print(f"Python {sys.version.split()[0]} at {sys.executable}")
    print(f"GPU: {gpu or 'none found (CPU training)'}; installed: {have or 'no torch yet'}")
    if gpu:
        # RTX 50-series (Blackwell) needs CUDA 12.8 wheels; older cards use 12.6.
        cu = "cu128" if any(k in gpu for k in ("RTX 50", "RTX PRO", "B100", "B200")) else "cu126"
        rc = pip("torch", "--index-url", f"https://download.pytorch.org/whl/{cu}")
        if rc != 0:
            print("CUDA build failed to install; falling back to the CPU build.")
            rc = pip("torch")
    else:
        rc = pip("torch")
    if rc != 0:
        return rc
    rc = pip("-r", str(AI / "requirements-train.txt"))
    if rc == 0:
        import importlib

        torch = importlib.import_module("torch")
        print(f"OK: torch {torch.__version__}, CUDA available: {torch.cuda.is_available()}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
