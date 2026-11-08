"""Copy the existing CPU inference environment into a relocatable Windows runtime.

No pip install, network access, training, or model selection takes place here.
Run with backend/.venv/Scripts/python.exe after the Next standalone build.
"""
from __future__ import annotations

import hashlib
import importlib.metadata as metadata
import json
import shutil
import subprocess
import sys
from pathlib import Path

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "frontend" / "src-tauri" / "runtime"


def copy_python(output: Path) -> dict[str, str]:
    if sys.platform != "win32":
        raise RuntimeError("Build the Windows runtime on Windows")
    base = Path(sys.base_prefix)
    output.mkdir(parents=True, exist_ok=True)
    for name in ("python.exe", "pythonw.exe", "LICENSE.txt"):
        shutil.copy2(base / name, output / name)
    for dll in base.glob("*.dll"):
        shutil.copy2(dll, output / dll.name)
    ignore = shutil.ignore_patterns("site-packages", "__pycache__", "test", "tests", "idlelib", "tkinter", "ensurepip")
    shutil.copytree(base / "Lib", output / "Lib", dirs_exist_ok=True, ignore=ignore)
    shutil.copytree(base / "DLLs", output / "DLLs", dirs_exist_ok=True)
    site = output / "Lib" / "site-packages"
    pending = ["torch", "numpy", "Pillow", "opencv-python-headless", "pydantic", "scikit-learn", "joblib", "shapely"]
    versions = {}
    if '--reuse-python' in sys.argv:
        versions = {d.metadata['Name'].lower(): d.version for d in metadata.distributions(path=[str(OUT / 'python' / 'Lib' / 'site-packages')])}
        if not {'torch', 'numpy', 'pillow', 'opencv-python-headless', 'pydantic', 'scikit-learn', 'joblib', 'shapely'}.issubset(versions) or any(metadata.version(name) != version for name, version in versions.items()):
            raise RuntimeError('Existing copied dependencies do not match the build environment')
    while pending:
        name = pending.pop()
        dist = metadata.distribution(name)
        name = dist.metadata["Name"]
        if name.lower() in versions:
            continue
        versions[name.lower()] = dist.version
        for raw in dist.requires or []:
            requirement = Requirement(raw)
            if requirement.marker is None or requirement.marker.evaluate({"extra": ""}):
                pending.append(requirement.name)
        origin = Path(dist.locate_file("")).resolve()
        for relative in dist.files or []:
            source = Path(dist.locate_file(relative)).resolve()
            if not source.is_relative_to(origin) or not source.is_file() or "__pycache__" in source.parts:
                continue
            destination = site / source.relative_to(origin)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
        print(f"Packaged {name} {dist.version}", flush=True)
    return versions


def sha(file: Path) -> str:
    return hashlib.file_digest(file.open("rb"), "sha256").hexdigest()


def main():
    # Never remove an arbitrary path; this directory is the generated build resource.
    if OUT.resolve() != ROOT / "frontend" / "src-tauri" / "runtime":
        raise RuntimeError("Unexpected output path")
    OUT.mkdir(parents=True, exist_ok=True)
    cached = OUT / 'manifest.json'
    versions = {}
    if cached.is_file():
        previous = json.loads(cached.read_text(encoding='utf-8'))
        if previous.get('python') == sys.version and all(metadata.version(name) == version for name, version in previous.get('packages', {}).items()):
            versions = previous['packages']
    if not versions:
        versions = copy_python(OUT / "python")
    else:
        print('Reusing the previously verified inference dependencies', flush=True)
    ai = OUT / "ai"
    for name in ("ghai", "schemas", "taxonomy"):
        destination = ai / name
        # Only this generated code cache may be cleared. Keep the independently
        # staged working app and all source/model/project directories intact.
        if destination.resolve() != OUT.resolve() / 'ai' / name:
            raise RuntimeError('Unexpected generated code destination')
        if destination.exists():
            shutil.rmtree(destination)
        shutil.copytree(ROOT / "ai" / name, destination,
                        ignore=shutil.ignore_patterns("__pycache__", "architecture", "pilots", "preparation", "realworld"))
    sys.path.insert(0, str(ROOT / "ai"))
    from ghai.nn import runs

    if not (ROOT / 'ai' / 'runs' / 'active-model.json').is_file():
        raise RuntimeError('No explicitly selected AI model. Packaging cannot select one automatically.')
    selected = runs.resolve_inference()  # Includes the selected checkpoint's hash validation.
    record = runs.read(selected)
    if record.get("status") not in ("trained", "evaluated"):
        raise RuntimeError("Cannot package an unfinished model")
    model = ai / "runs" / selected.name
    model.mkdir(parents=True, exist_ok=True)
    for name in ("run.json", "model.pt"):
        shutil.copy2(selected / name, model / name)
    shutil.copy2(ROOT / "ai" / "runs" / "active-model.json", ai / "runs" / "active-model.json")
    # Runtime schemas import the canonical backend contract.
    shutil.copytree(ROOT / "backend" / "app", OUT / "backend" / "app", dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "contract", OUT / "contract", dirs_exist_ok=True)
    print('Checking packaged Python imports (first-run DLL scanning may take several minutes)', flush=True)
    result = subprocess.run([str(OUT / "python" / "python.exe"), "-I", "-u", "-c", "import torch,cv2,numpy,PIL,pydantic,sklearn,shapely; print(torch.__version__)"], capture_output=True, text=True, timeout=300)
    if result.returncode:
        raise RuntimeError(f"Packaged Python failed verification: {result.stderr}")
    manifest = {"format": "gh3d-desktop-runtime/1", "python": sys.version, "packages": versions, "model": {"runId": selected.name, "sha256": sha(model / "model.pt")}, "runtimeCheck": result.stdout.strip()}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    from runtime_identity import write,assert_source_match
    assert_source_match(OUT,ROOT)
    write(OUT)
    print(f"Verified offline Python runtime and selected model: {selected.name}", flush=True)


if __name__ == "__main__":
    main()
