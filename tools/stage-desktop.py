"""Stage the prepared desktop runtime without replacing an app that is running."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import os

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "frontend" / "src-tauri" / "runtime"
TARGET = ROOT / "desktop-runtime" / "stage3"


def main():
    if not TARGET.resolve().is_relative_to(ROOT / "desktop-runtime"):
        raise RuntimeError("Unexpected desktop staging path")
    executable = ROOT / "frontend" / "src-tauri" / "target" / "release" / "guyana-house-3d.exe"
    if not executable.is_file() or not (SOURCE / "frontend" / ".next" / "BUILD_ID").is_file():
        raise RuntimeError("Prepare desktop resources and build the Tauri shell first")
    TARGET.mkdir(parents=True, exist_ok=True)
    shutil.copy2(executable, TARGET / executable.name)
    def copy_changed(source, destination):
        src, dst = Path(source), Path(destination)
        if dst.is_file() and src.stat().st_size == dst.stat().st_size and src.stat().st_mtime_ns == dst.stat().st_mtime_ns:
            return str(dst)
        return shutil.copy2(src, dst)
    shutil.copytree(SOURCE, TARGET / "runtime", dirs_exist_ok=True, copy_function=copy_changed, ignore=shutil.ignore_patterns("__pycache__"))
    pin = json.loads((ROOT / "ai/runs/active-model.json").read_text())
    model = TARGET / "runtime/ai/runs" / pin["runId"] / "model.pt"
    if hashlib.sha256(model.read_bytes()).hexdigest() != pin["sha256"]:
        raise RuntimeError("Staged model differs from selected checkpoint")
    # Verify/prewarm the final path as well: Windows scans newly copied DLLs.
    # This imports libraries only; no optimizer, training data or inference runs.
    checked = subprocess.run([str(TARGET / "runtime/python/python.exe"), "-c", "import torch,cv2; print(torch.__version__,cv2.__version__)"],
                             env={**os.environ, "OMP_NUM_THREADS": "4", "MKL_NUM_THREADS": "4"}, capture_output=True, text=True, timeout=300, check=True)
    manifest = {"stage": 3, "executable": str(TARGET / executable.name), "model": pin,
                "frontendBuild": (SOURCE / "frontend/.next/BUILD_ID").read_text().strip(), "verifiedImports":checked.stdout.strip()}
    (TARGET / "stage3.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
