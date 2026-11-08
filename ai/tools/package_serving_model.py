"""Package the pinned model for Docker, preserving its metadata and licence lineage."""
import hashlib
import json
import shutil
import sys
from pathlib import Path

AI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AI))
from ghai.nn import runs


def main():
    selected = runs.resolve_inference()
    record = runs.read(selected)
    if record.get("status") not in ("trained", "evaluated"):
        raise SystemExit("Cannot package an unfinished run")
    output = AI.parent / "deploy" / "model"
    target = output / selected.name
    target.mkdir(parents=True, exist_ok=True)
    for filename in ("run.json", "model.pt"):
        shutil.copy2(selected / filename, target / filename)
    selection = {"runId": selected.name, "sha256": hashlib.sha256((target / "model.pt").read_bytes()).hexdigest(), "selectedAt": runs.now()}
    (output / "active-model.json").write_text(json.dumps(selection, indent=2), encoding="utf-8")
    print(f"Packaged {selected.name}: {selection['sha256']}")
    if record.get("lineage", {}).get("reviewFlags"):
        print("Release review flags remain recorded; packaging does not approve a commercial release.")


if __name__ == "__main__":
    main()
